"""Cálculos das telas do painel novo, em cima do core.py.

Cada função recebe a conexão do banco e devolve dicionários/listas só com tipos simples
(str, int, float, None, listas e dicionários), prontos para virar JSON. Nada aqui depende
do FastAPI, então dá para testar com pandas puro.

Separado por conta: a conexão (conn.conta) já filtra tudo pela conta de quem fez login.
"""
import copy
import functools
import json
import math
import os
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core  # noqa: E402

BRT = timezone(timedelta(hours=-3))
FREQS = {"dia": "Diário", "semana": "Semanal", "mes": "Mensal"}


# ------------------------------------------------------------------ utilidades
def limpo(x):
    """Converte numpy/pandas em tipos simples e NaN/inf em None (JSON não aceita NaN)."""
    if isinstance(x, dict):
        return {str(k): limpo(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [limpo(v) for v in x]
    if x is None:
        return None
    if isinstance(x, (pd.Timestamp, datetime, date)):
        return pd.Timestamp(x).strftime("%Y-%m-%d")
    if hasattr(x, "item"):  # numpy
        x = x.item()
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return None
    return x


def agora_brt():
    """Data e hora de agora em Brasília, sem fuso (o mesmo formato das datas das vendas)."""
    return datetime.now(BRT).replace(tzinfo=None, microsecond=0)


def hoje():
    return agora_brt().date()


def periodo_anterior(ini, fim):
    """Começando no dia 1 e dentro de um mês só: o mesmo trecho do mês anterior.
    Nos outros casos: o mesmo número de dias, logo antes do início."""
    ini, fim = pd.Timestamp(ini), pd.Timestamp(fim)
    if ini.day == 1 and ini.year == fim.year and ini.month == fim.month:
        a = ini - pd.DateOffset(months=1)
        fim_mes_ant = a + pd.offsets.MonthEnd(0)
        if fim == ini + pd.offsets.MonthEnd(0):
            return a, fim_mes_ant
        return a, min(a + pd.Timedelta(days=fim.day - 1), fim_mes_ant)
    dias = (fim - ini).days + 1
    return ini - pd.Timedelta(days=dias), ini - pd.Timedelta(days=1)


def atalho(nome, v=None):
    """Intervalo (início, fim) de um atalho: hoje, 7d, 30d, mes, mes_passado, tudo."""
    h = hoje()
    if nome == "hoje":
        return h, h
    if nome == "7d":
        return h - timedelta(days=6), h
    if nome == "30d":
        return h - timedelta(days=29), h
    if nome == "mes":
        return h.replace(day=1), h
    if nome == "mes_passado":
        f = h.replace(day=1) - timedelta(days=1)
        return f.replace(day=1), f
    if nome == "tudo" and v is not None and not v.empty:
        return v["dia"].min().date(), max(v["dia"].max().date(), h)
    return h - timedelta(days=29), h


def ultima_venda(conn):
    """Quando entrou a venda mais recente da conta e há quantos minutos (horário de Brasília).
    Serve para a Visão geral avisar se a integração está há muito tempo sem trazer vendas novas."""
    d = conn.df("SELECT MAX(data) AS d FROM vendas WHERE conta_id=?", (conn.conta,))
    bruto = d["d"].iloc[0] if not d.empty else None
    quando = None if bruto is None or pd.isna(bruto) else pd.Timestamp(bruto).to_pydatetime().replace(tzinfo=None)
    agora = agora_brt()
    minutos = max(0, int((agora - quando).total_seconds() // 60)) if quando else None
    return {"ultima_venda": quando.isoformat(timespec="minutes") if quando else None, "minutos": minutos,
            "agora": agora.isoformat(timespec="minutes"),
            "ultima_busca": core.ler_config(conn, "ml_ultima_sincronizacao"),
            "ultimo_resultado": core.ler_config(conn, "ml_ultimo_resultado")}


# ------------------------------------------------------------------ cache das vendas
# Carregar todas as vendas e calcular custo/imposto de cada uma é a parte mais pesada de cada tela.
# O resultado fica guardado na memória do servidor, por conta, e só é refeito quando algo muda no
# banco: antes de usar, uma consulta leve confere uma "assinatura" das tabelas (quantidade de linhas,
# maior id e somas). Gravações feitas pelo próprio servidor também limpam o cache (limpar_cache).
VALIDADE_CACHE = 600  # segundos; rede de segurança para mudanças que a assinatura não pega
_cache = {}
_travas = {}
_trava_geral = threading.Lock()

_SQL_ASSINATURA = (
    "SELECT (SELECT COUNT(*) FROM vendas WHERE conta_id=?) AS v_n, (SELECT MAX(id) FROM vendas WHERE conta_id=?) AS v_id, "
    "(SELECT SUM(total) FROM vendas WHERE conta_id=?) AS v_tot, (SELECT SUM(cancelada) FROM vendas WHERE conta_id=?) AS v_canc, "
    "(SELECT SUM(unidades) FROM vendas WHERE conta_id=?) AS v_un, "
    "(SELECT COUNT(*) FROM custos WHERE conta_id=?) AS c_n, (SELECT MAX(id) FROM custos WHERE conta_id=?) AS c_id, "
    "(SELECT SUM(custo) FROM custos WHERE conta_id=?) AS c_soma, "
    "(SELECT COUNT(*) FROM impostos WHERE conta_id=?) AS i_n, (SELECT MAX(id) FROM impostos WHERE conta_id=?) AS i_id, "
    "(SELECT SUM(aliquota) FROM impostos WHERE conta_id=?) AS i_soma, "
    "(SELECT COUNT(*) FROM publicidade WHERE conta_id=?) AS p_n, (SELECT MAX(id) FROM publicidade WHERE conta_id=?) AS p_id, "
    "(SELECT SUM(valor) FROM publicidade WHERE conta_id=?) AS p_soma, "
    "(SELECT valor FROM config WHERE conta_id=? AND chave='ml_ultima_sincronizacao') AS sinc, "
    "(SELECT COUNT(*) FROM ads_diario WHERE conta_id=?) AS a_n, (SELECT SUM(custo) FROM ads_diario WHERE conta_id=?) AS a_soma, "
    "(SELECT SUM(unidades) FROM ads_diario WHERE conta_id=?) AS a_un, "
    "(SELECT COUNT(*) FROM ads_campanhas WHERE conta_id=?) AS ac_n, "
    "(SELECT SUM(COALESCE(orcamento, 0) + COALESCE(acos_alvo, 0)) FROM ads_campanhas WHERE conta_id=?) AS ac_soma, "
    "(SELECT MAX(atualizado_em) FROM ads_campanhas WHERE conta_id=?) AS ac_at, "
    "(SELECT MAX(atualizado_em) FROM ads_anuncios WHERE conta_id=?) AS aa_at, "
    "(SELECT valor FROM config WHERE conta_id=? AND chave='ads_cobertura') AS a_cob")


def _assinatura(conn):
    d = conn.df(_SQL_ASSINATURA, (conn.conta,) * _SQL_ASSINATURA.count("?"))
    return tuple(None if pd.isna(x) else (round(float(x), 4) if isinstance(x, float) else str(x))
                 for x in d.iloc[0].tolist())


def limpar_cache():
    """Esquece as vendas guardadas (chamado depois de qualquer gravação)."""
    with _trava_geral:
        _cache.clear()


def _entrada(conn):
    """Dados da conta guardados e ainda válidos: {"dados": (v, pub, nomes, ads), "respostas": {...}}.
    A conferência é feita uma vez por requisição (fica anotada na própria conexão)."""
    e = getattr(conn, "_entrada_cache", None)
    if e is not None:
        return e
    chave = (conn.url or conn.path, conn.conta)
    with _trava_geral:
        trava = _travas.setdefault(chave, threading.Lock())
    with trava:  # pedidos simultâneos da mesma conta esperam um único carregamento
        assin = _assinatura(conn)
        e = _cache.get(chave)
        if not (e and e["assinatura"] == assin and time.monotonic() - e["momento"] < VALIDADE_CACHE):
            v = core.carregar(conn)
            pub = core.listar_publicidade(conn)
            nomes = core.nomes_produtos(v) if not v.empty else {}
            ads = core.ler_ads(conn)
            e = {"assinatura": assin, "momento": time.monotonic(), "dados": (v, pub, nomes, ads), "respostas": {}}
            with _trava_geral:
                _cache[chave] = e
    conn._entrada_cache = e
    return e


def _carregar_com_cache(conn):
    return _entrada(conn)["dados"]


def guardar_resposta(fn):
    """Guarda a resposta pronta de uma tela para os mesmos parâmetros enquanto os dados não mudam
    (voltar para uma tela ou trocar de período e voltar fica instantâneo)."""
    @functools.wraps(fn)
    def embrulho(conn, *args, **kwargs):
        respostas = _entrada(conn)["respostas"]
        chave = (fn.__name__, repr(args), repr(sorted(kwargs.items())))
        if chave in respostas:
            return copy.deepcopy(respostas[chave])
        r = fn(conn, *args, **kwargs)
        if len(respostas) > 300:
            respostas.clear()
        respostas[chave] = copy.deepcopy(r)
        return r
    return embrulho


class Dados:
    """Vendas, publicidade lançada e Product Ads da conta (vêm do cache quando nada mudou no banco). Não
    alterar self.v / self.pub / self.ads no lugar: são compartilhados entre requisições."""

    def __init__(self, conn, conta=1):
        self.conn, self.conta = conn, conta
        self.v, self.pub, self.nomes, self.ads = _carregar_com_cache(conn)

    def recorte(self, a, b, freq="Mensal", skus=None):
        """Vendas, publicidade e totais de [a, b]. Onde há gasto real do Product Ads, cada produto recebe o
        gasto dos seus anúncios; no resto, a publicidade lançada para a conta inteira é dividida pela receita
        de TODOS os produtos, mesmo com filtro de produtos."""
        a, b = pd.Timestamp(a), pd.Timestamp(b)
        v = self.v
        vp = v[(v["dia"] >= a) & (v["dia"] <= b)] if not v.empty else v
        p = core.publicidade_rateada(self.pub, vp, a, b, freq, ads=self.ads, v_ads=v)
        if skus:
            vp = vp[vp["sku"].isin(skus)]
            p = p[p["sku"].isin(skus)]
        tot = core.totais_conta(vp, float(p["publicidade"].sum())) if not vp.empty else None
        return vp, p, tot


def _var(atual, anterior, pontos=False):
    """Variação: em % (ou em pontos percentuais, para margem). None se não houver base."""
    if atual is None or anterior is None:
        return None
    try:
        a, b = float(atual), float(anterior)
    except (TypeError, ValueError):
        return None
    if math.isnan(a) or math.isnan(b):
        return None
    if pontos:
        return round(a - b, 2)
    if b == 0:
        return None
    return round((a - b) / abs(b) * 100, 2)


# ------------------------------------------------------------------ visão geral
@guardar_resposta
def resumo(conn, inicio, fim, skus=None, agrupar="dia", conta=1):
    """Tudo que a Visão geral mostra: indicadores com comparação, cascata, série e totais."""
    d = Dados(conn, conta)
    freq = FREQS.get(agrupar, "Diário")
    ini, fim = pd.Timestamp(inicio), pd.Timestamp(fim)
    ia, fa = periodo_anterior(ini, fim)
    base = {"periodo": {"inicio": ini, "fim": fim, "anterior_inicio": ia, "anterior_fim": fa},
            "produtos": skus or []}
    vf, pr, t = d.recorte(ini, fim, freq, skus)
    if t is None:
        return limpo({**base, "vazio": True})
    _, _, ta = d.recorte(ia, fa, "Mensal", skus)
    ta = ta or {}

    def k(chave, pontos=False):
        return {"valor": t.get(chave), "anterior": ta.get(chave), "variacao": _var(t.get(chave), ta.get(chave), pontos)}

    rec = float(t["receita"])
    custos = {"custo": float(t["custo"]), "frete": -float(t["frete"]), "tarifas": -float(t["tarifa_venda"]),
              "imposto": float(t["imposto"]), "publicidade": float(t["publicidade"])}
    lucro = float(t["lucro_final"])
    # o que sobra para fechar a conta: cancelamentos, ajustes e vendas sem custo
    outros = rec - sum(custos.values()) - lucro
    nomes_cascata = {"custo": "Custo dos produtos", "frete": "Frete", "tarifas": "Tarifas do Mercado Livre",
                     "imposto": "Imposto", "publicidade": "Publicidade",
                     "outros": "Outros (cancelamentos, ajustes, vendas sem custo)"}
    cascata = [{"chave": "receita", "rotulo": "Receita dos produtos", "valor": rec, "pct": 100.0}]
    for ch, val in sorted({**custos, "outros": outros}.items(), key=lambda x: -abs(x[1])):
        if round(val, 2) != 0:
            cascata.append({"chave": ch, "rotulo": nomes_cascata[ch], "valor": -val,
                            "pct": round(val / rec * 100, 2) if rec else None})
    cascata.append({"chave": "lucro", "rotulo": "Lucro", "valor": lucro, "pct": round(lucro / rec * 100, 2) if rec else None})

    rel = core.relatorio(vf, freq, False, pr, com_inicio=True)
    serie = [{"inicio": r.inicio, "rotulo": r.periodo, "receita": r.receita, "lucro": r.lucro_final, "vendas": r.vendas}
             for r in rel.sort_values("inicio").itertuples()]

    return limpo({
        **base, "vazio": False, "agrupar": agrupar,
        "indicadores": {"receita": k("receita"), "lucro": k("lucro_final"), "margem": k("margem", pontos=True),
                        "vendas": k("vendas")},
        "totais": {c: t.get(c) for c in ["unidades", "preco_medio", "liquido", "tarifa_venda", "frete", "custo",
                                         "imposto", "publicidade", "tacos", "lucro", "canceladas", "sem_custo"]},
        "lucro_por_venda": lucro / t["vendas"] if t["vendas"] else None,
        "cascata": cascata,
        "serie": serie,
    })


@guardar_resposta
def alertas(conn, inicio, fim, conta=1, margem_minima=5.0, unidades_minimas=5):
    """Avisos da Visão geral: produtos com margem baixa, SKUs sem custo e cancelamentos."""
    d = Dados(conn, conta)
    ini, fim = pd.Timestamp(inicio), pd.Timestamp(fim)
    vf, pr, t = d.recorte(ini, fim, "Mensal")
    out = []
    if t is None:
        return out
    pr_rank = pr.groupby("sku", as_index=False)["publicidade"].sum().assign(_p=core._TOTAL)
    r = core.ranking_produtos(vf, pr_rank, "lucro")
    baixa = r[(r["margem"].notna()) & (r["margem"] < margem_minima) & (r["unidades"] >= unidades_minimas)]
    for x in baixa.sort_values("unidades", ascending=False).itertuples():
        out.append({"tipo": "margem_baixa", "nivel": "alto", "sku": x.sku, "nome": d.nomes.get(x.sku),
                    "margem": x.margem, "unidades": x.unidades, "lucro": x.lucro_final})
    sem = core.skus_sem_custo(vf)  # só os SKUs com venda sem custo dentro do período
    if not sem.empty:
        out.append({"tipo": "sem_custo", "nivel": "medio", "quantidade": int(len(sem)),
                    "skus": sem["sku"].tolist()[:20]})
    total = int(t["vendas"]) + int(t["canceladas"])
    if t["canceladas"]:
        ia, fa = periodo_anterior(ini, fim)
        _, _, ta = d.recorte(ia, fa)
        taxa = t["canceladas"] / total * 100 if total else None
        taxa_ant = (ta["canceladas"] / (ta["vendas"] + ta["canceladas"]) * 100) if ta and (ta["vendas"] + ta["canceladas"]) else None
        out.append({"tipo": "cancelamentos", "nivel": "info", "quantidade": int(t["canceladas"]),
                    "taxa": taxa, "taxa_anterior": taxa_ant})
    return limpo(out)


# ------------------------------------------------------------------ produtos e ranking
def _fotos(conn, d):
    try:
        import ml_api
        fotos = ml_api.fotos_salvas(conn)
    except Exception:
        fotos = {}
    anuncios = core.anuncio_por_sku(d.v) if not d.v.empty else {}
    return {s: (fotos.get(a) or None) for s, a in anuncios.items()}


@guardar_resposta
def produtos(conn, conta=1):
    """Lista de produtos (SKU, nome, anúncio, foto, custo atual) para filtros e telas."""
    d = Dados(conn, conta)
    if d.v.empty:
        return []
    fotos = _fotos(conn, d)
    anuncios = core.anuncio_por_sku(d.v)
    hist = core.historico_custos(conn)
    custo_atual = hist.groupby("sku")["custo"].first().to_dict() if not hist.empty else {}
    ult = d.v.groupby("sku")["dia"].max()
    lista = [{"sku": s, "nome": d.nomes.get(s), "anuncio": anuncios.get(s), "foto": fotos.get(s),
              "custo": custo_atual.get(s), "ultima_venda": ult.get(s)} for s in sorted(d.v["sku"].unique())]
    return limpo(lista)


@guardar_resposta
def ranking(conn, inicio, fim, criterio="lucro", conta=1):
    """Ranking do período com posição, curva ABC (sempre pelo lucro), participação e foto."""
    if criterio not in core.CRITERIOS_RANKING:
        criterio = "lucro"
    d = Dados(conn, conta)
    ini, fim = pd.Timestamp(inicio), pd.Timestamp(fim)
    vf, pr, t = d.recorte(ini, fim, "Mensal")
    if t is None:
        return limpo({"vazio": True, "criterio": criterio, "itens": []})
    pr_rank = pr.groupby("sku", as_index=False)["publicidade"].sum().assign(_p=core._TOTAL)
    r = core.ranking_produtos(vf, pr_rank, criterio)
    # curva ABC sempre pelo lucro, para a cor da posição não mudar ao trocar o critério
    base = core.ranking_produtos(vf, pr_rank, "lucro")
    abc = dict(zip(base["sku"], base["curva"]))
    fotos = _fotos(conn, d)
    itens = [{"posicao": x.posicao, "sku": x.sku, "nome": d.nomes.get(x.sku), "foto": fotos.get(x.sku),
              "unidades": x.unidades, "vendas": x.vendas, "preco_medio": x.preco_medio, "receita": x.receita,
              "publicidade": x.publicidade, "imposto": x.imposto, "custo": x.custo, "lucro": x.lucro_final,
              "margem": x.margem, "curva": abc.get(x.sku, "C"), "participacao": x.participacao,
              "sem_custo": int(x.sem_custo)} for x in r.itertuples()]
    contagem = pd.Series(list(abc.values())).value_counts().to_dict()
    return limpo({"vazio": False, "criterio": criterio, "periodo": {"inicio": ini, "fim": fim},
                  "totais": {c: t.get(c) for c in ["receita", "lucro_final", "margem", "unidades", "vendas", "preco_medio"]},
                  "curva_abc": {c: int(contagem.get(c, 0)) for c in "ABC"}, "itens": itens})


# ------------------------------------------------------------------ calculadora
def calculadora_base(conn, sku=None, conta=1):
    """Valores para preencher a calculadora: histórico real do SKU (se houver), alíquota atual e TACoS da conta."""
    d = Dados(conn, conta)
    imps = core.listar_impostos(conn)
    aliquota = float(imps["aliquota"].iloc[0]) if not imps.empty else 0.0
    rec_total = float(d.v.loc[~d.v["cancelada"], "receita"].sum()) if not d.v.empty else 0.0
    tacos = 0.0
    if rec_total:
        a, b = d.v["dia"].min(), d.v["dia"].max()
        p = core.publicidade_rateada(d.pub, d.v, a, b, "Total", ads=d.ads)
        tacos = float(p["publicidade"].sum()) / rec_total * 100 if not p.empty else 0.0
    h = core.historico_sku(d.v, sku) if sku and not d.v.empty else None
    hist = core.historico_custos(conn, sku) if sku else None
    custo_atual = float(hist["custo"].iloc[0]) if hist is not None and not hist.empty else None
    return limpo({"sku": sku, "nome": d.nomes.get(sku) if sku else None, "aliquota": aliquota, "tacos": tacos,
                  "historico": h, "custo_atual": custo_atual})


def simular(custo, margem, preco=None, **args):
    """Preço mínimo, equilíbrio e a composição de um preço (o mínimo, se 'preco' não vier)."""
    p_min = core.preco_minimo(custo, margem, **args)
    p_zero = core.preco_minimo(custo, 0.0, **args)
    alvo = preco or p_min
    sim = core.simular_preco(alvo, custo, **args) if alvo else None
    return limpo({"preco_minimo": p_min, "preco_equilibrio": p_zero, "preco": alvo,
                  "lucro": sim["lucro"] if sim else None, "margem": sim["margem"] if sim else None,
                  "composicao": [{"item": k, "valor": v} for k, v in sim["linhas"].items()] if sim else []})


# ------------------------------------------------------------------ custos dos produtos
@guardar_resposta
def custos(conn, conta=1):
    """Tela Custos: todos os produtos vendidos com o custo atual e os que têm vendas sem custo."""
    d = Dados(conn, conta)
    if d.v.empty:
        return {"vazio": True, "sem_custo": [], "produtos": []}
    fotos = _fotos(conn, d)
    hist = core.historico_custos(conn)
    atual = {}
    if not hist.empty:
        for sku, g in hist.groupby("sku"):  # já vem da mais nova para a mais antiga
            atual[sku] = {"custo": g["custo"].iloc[0], "desde": g["vigencia_inicio"].iloc[0], "registros": len(g)}
    v = d.v
    ef = v[~v["cancelada"]]
    g = v.groupby("sku").agg(primeira=("dia", "min"), ultima=("dia", "max"))
    un = ef.groupby("sku")["unidades"].sum()
    sem = core.skus_sem_custo(v).set_index("sku") if v["sem_custo"].any() else pd.DataFrame()
    itens = []
    for sku in g.sort_values("ultima", ascending=False).index:
        a = atual.get(sku, {})
        itens.append({"sku": sku, "nome": d.nomes.get(sku), "foto": fotos.get(sku), "custo": a.get("custo"),
                      "desde": a.get("desde"), "registros": a.get("registros", 0),
                      "primeira_venda": g.at[sku, "primeira"], "ultima_venda": g.at[sku, "ultima"],
                      "unidades": un.get(sku, 0),
                      "vendas_sem_custo": int(sem.at[sku, "vendas"]) if sku in sem.index else 0,
                      "sem_custo_desde": sem.at[sku, "desde"] if sku in sem.index else None})
    return limpo({"vazio": False, "produtos": itens,
                  "sem_custo": [x for x in itens if x["vendas_sem_custo"]]})


def custo_sku(conn, sku, conta=1):
    """Histórico de custos de um SKU e as vendas efetivas por dia (o site calcula quantas vendas
    um novo custo afeta, conforme a data escolhida)."""
    d = Dados(conn, conta)
    h = core.historico_custos(conn, sku)
    v = d.v[(d.v["sku"] == sku) & ~d.v["cancelada"]] if not d.v.empty else d.v
    dias = v.groupby("dia").size() if not v.empty else pd.Series(dtype=int)
    return limpo({"sku": sku, "nome": d.nomes.get(sku),
                  "historico": [{"id": int(r.id), "vigencia_inicio": r.vigencia_inicio, "custo": r.custo}
                                for r in h.itertuples()],
                  "vendas_por_dia": [{"dia": k, "vendas": int(n)} for k, n in dias.items()],
                  "primeira_venda": d.v.loc[d.v["sku"] == sku, "dia"].min() if not d.v.empty else None})


def skus_conhecidos(conn):
    return set(conn.df("SELECT DISTINCT sku FROM vendas WHERE conta_id=?", (conn.conta,))["sku"])


# ------------------------------------------------------------------ imposto e publicidade
def impostos(conn, conta=1):
    i = core.listar_impostos(conn)
    p = conn.df("SELECT MIN(data) AS a FROM vendas WHERE conta_id=?", (conn.conta,))
    primeira = p["a"].iloc[0] if not p.empty else None
    return limpo({"itens": [{"id": int(r.id), "vigencia_inicio": r.vigencia_inicio, "aliquota": r.aliquota}
                            for r in i.itertuples()],
                  "primeira_venda": str(primeira)[:10] if primeira else None})


def publicidade(conn, conta=1):
    d = Dados(conn, conta)
    p = d.pub
    h = hoje()
    meses = set(d.v["dia"].dt.strftime("%Y-%m")) if not d.v.empty else set()
    for i in range(3):
        m = (pd.Timestamp(h) - pd.DateOffset(months=i)).strftime("%Y-%m")
        meses.add(m)
    meses |= set(p["mes"]) if not p.empty else set()
    por_mes = p.groupby("mes")["valor"].sum().sort_index(ascending=False) if not p.empty else pd.Series(dtype=float)
    rec = d.v[~d.v["cancelada"]].assign(mes=lambda x: x["dia"].dt.strftime("%Y-%m")).groupby("mes")["receita"].sum() \
        if not d.v.empty else pd.Series(dtype=float)
    return limpo({
        "itens": [{"id": int(r.id), "mes": r.mes, "sku": r.sku, "nome": d.nomes.get(r.sku) if r.sku else None,
                   "valor": r.valor} for r in p.itertuples()],
        "meses": sorted(meses, reverse=True),
        "por_mes": [{"mes": m, "total": x, "receita": rec.get(m),
                     "tacos": (x / rec[m] * 100) if m in rec.index and rec[m] else None} for m, x in por_mes.items()],
        "skus": [{"sku": s, "nome": d.nomes.get(s)} for s in sorted(d.v["sku"].unique())] if not d.v.empty else []})


# ------------------------------------------------------------------ Product Ads (aba Publicidade)
LIMITE_ORCAMENTO = 0.95   # gastou 95% ou mais do orçamento diário = campanha no limite
DIAS_PAROU = 7            # anúncio que não vende há 7 dias...
MIN_VENDAS_ANTES = 3      # ...depois de ter vendido pelo menos 3 vezes nos 30 dias anteriores


def _acos(custo, receita):
    return custo / receita * 100 if receita else None


def _situacao(gasto, unidades, acos, equilibrio, acos_alvo=None):
    """saudavel | acos_alto | sem_vendas (gasta e não vende) | parado (não gastou no período)."""
    if not gasto:
        return "parado"
    if not unidades:
        return "sem_vendas"
    limite = equilibrio if equilibrio is not None else acos_alvo
    if acos is not None and limite is not None and acos > limite:
        return "acos_alto"
    return "saudavel"


@guardar_resposta
def painel_ads(conn, inicio, fim, conta=1):
    """Tudo da aba Publicidade para o período: cartões, alertas, publicidade x orgânico, tabelas por campanha,
    anúncio e variação. Sem dado real do Product Ads, devolve só o que dá para calcular com os lançamentos
    manuais (gasto e TACOS) e 'tem_dados': False."""
    d = Dados(conn, conta)
    ini, fim = pd.Timestamp(inicio), pd.Timestamp(fim)
    ads = d.ads
    v = d.v
    vp = v[(v["dia"] >= ini) & (v["dia"] <= fim)] if not v.empty else v
    ef = vp[~vp["cancelada"]] if not vp.empty else vp
    receita_total = float(ef["receita"].sum()) if not ef.empty else 0.0
    unidades_total = int(ef["unidades"].sum()) if not ef.empty else 0
    base = {"periodo": {"inicio": ini, "fim": fim},
            "cobertura": ads["cobertura"], "skus": [{"sku": s_, "nome": d.nomes.get(s_)} for s_ in sorted(d.nomes)]}

    dia = ads["diario"]
    dp = dia[(dia["dia"] >= ini) & (dia["dia"] <= fim)] if not dia.empty else dia
    cob = ads["cobertura"]
    tem_dados = bool(cob) and (not ads["anuncios"].empty or not dp.empty)
    if not tem_dados:
        p = core.publicidade_rateada(d.pub, vp, ini, fim, "Total")
        gasto = float(p["publicidade"].sum()) if not p.empty else 0.0
        return limpo({**base, "tem_dados": False,
                      "cartoes": {"gasto": gasto, "acos": None, "roas": None,
                                  "tacos": gasto / receita_total * 100 if receita_total else None,
                                  "receita_total": receita_total, "receita_ads": None, "fonte": "manual"},
                      "alertas": [], "origem": None, "campanhas": [], "anuncios": [], "variacoes": [],
                      "produtos": []})

    # ---- totais do período
    gasto = float(dp["custo"].sum())
    rec_ads = float(dp["receita"].sum())
    un_ads = int(dp["unidades"].sum())
    # dias do período sem cobertura do Product Ads entram com o lançamento manual (como no lucro)
    p_tot = core.publicidade_rateada(d.pub, vp, ini, fim, "Total", ads=ads, v_ads=v)
    gasto_lucro = float(p_tot["publicidade"].sum()) if not p_tot.empty else gasto
    cartoes = {"gasto": gasto, "acos": _acos(gasto, rec_ads), "roas": rec_ads / gasto if gasto else None,
               "tacos": gasto_lucro / receita_total * 100 if receita_total else None,
               "receita_total": receita_total, "receita_ads": rec_ads, "unidades_ads": un_ads,
               "cliques": int(dp["cliques"].sum()), "impressoes": int(dp["impressoes"].sum()),
               "gasto_manual": round(max(gasto_lucro - gasto, 0.0), 2), "fonte": "ml"}
    origem = {"unidades_ads": min(un_ads, unidades_total) if unidades_total else un_ads,
              "unidades_organicas": max(unidades_total - un_ads, 0), "unidades_total": unidades_total,
              "receita_ads": rec_ads, "receita_organica": max(receita_total - rec_ads, 0.0)}

    # ---- equilíbrio (margem antes da publicidade) por SKU e por anúncio
    eq = core.acos_equilibrio(v, fim)
    eq_sku = dict(zip(eq["sku"], eq["equilibrio"]))
    skus_do_anuncio = {}
    if not v.empty:
        for item, g in v[v["anuncio"].notna()].groupby(v["anuncio"].astype(str)):
            skus_do_anuncio[item] = sorted(g["sku"].unique())
    eq_idx = eq.set_index("sku") if not eq.empty else None

    def eq_anuncio(item):
        if eq_idx is None:
            return None
        ss = [s_ for s_ in skus_do_anuncio.get(item, []) if s_ in eq_idx.index]
        if not ss:
            return None
        r = eq_idx.loc[ss]
        return float(r["sobra"].sum() / r["receita"].sum() * 100) if r["receita"].sum() else None

    # ---- por anúncio
    an = ads["anuncios"].set_index("item_id") if not ads["anuncios"].empty else pd.DataFrame()
    camp = ads["campanhas"].set_index("campanha_id") if not ads["campanhas"].empty else pd.DataFrame()
    g_an = dp.groupby("item_id").agg(gasto=("custo", "sum"), cliques=("cliques", "sum"), impressoes=("impressoes", "sum"),
                                     unidades=("unidades", "sum"), receita=("receita", "sum")) if not dp.empty else pd.DataFrame()
    itens = sorted(set(g_an.index) | set(an.index))
    fotos = {}
    try:
        import ml_api
        fotos = ml_api.fotos_salvas(conn)
    except Exception:
        pass
    # anúncio que parou de vender (vendas de verdade, orgânicas + publicidade, da tabela de vendas)
    parou = set()
    if not v.empty:
        evs = v[~v["cancelada"] & v["anuncio"].notna()]
        recente = evs[(evs["dia"] > fim - pd.Timedelta(days=DIAS_PAROU)) & (evs["dia"] <= fim)]
        antes = evs[(evs["dia"] <= fim - pd.Timedelta(days=DIAS_PAROU)) & (evs["dia"] > fim - pd.Timedelta(days=DIAS_PAROU + 30))]
        n_antes = antes.groupby(antes["anuncio"].astype(str)).size()
        vendeu = set(recente["anuncio"].astype(str))
        parou = {i for i, n in n_antes.items() if n >= MIN_VENDAS_ANTES and i not in vendeu}

    anuncios = []
    for item in itens:
        m = g_an.loc[item] if item in g_an.index else None
        meta = an.loc[item] if item in an.index else None
        cid = meta["campanha_id"] if meta is not None else None
        c_meta = camp.loc[cid] if cid is not None and cid in camp.index else None
        gasto_i = float(m["gasto"]) if m is not None else 0.0
        rec_i = float(m["receita"]) if m is not None else 0.0
        un_i = int(m["unidades"]) if m is not None else 0
        acos_i = _acos(gasto_i, rec_i)
        eq_i = eq_anuncio(item)
        alvo = float(c_meta["acos_alvo"]) if c_meta is not None and pd.notna(c_meta["acos_alvo"]) else None
        ss = skus_do_anuncio.get(item, [])
        anuncios.append({
            "item_id": item, "titulo": (meta["titulo"] if meta is not None else None) or (d.nomes.get(ss[0]) if ss else None),
            "foto": (meta["foto"] if meta is not None and meta["foto"] else None) or fotos.get(item) or None,
            "status": meta["status"] if meta is not None else None, "campanha_id": cid,
            "campanha": c_meta["nome"] if c_meta is not None else None, "skus": ss,
            "gasto": gasto_i, "cliques": int(m["cliques"]) if m is not None else 0,
            "impressoes": int(m["impressoes"]) if m is not None else 0, "unidades": un_i, "receita": rec_i,
            "acos": acos_i, "acos_equilibrio": eq_i, "acos_alvo": alvo,
            "situacao": _situacao(gasto_i, un_i, acos_i, eq_i, alvo), "parou_de_vender": item in parou})
    anuncios.sort(key=lambda x: -x["gasto"])

    # ---- por campanha
    if not dp.empty:
        cid_item = an["campanha_id"].to_dict() if not an.empty else {}
        dpc = dp.assign(cid=dp["item_id"].map(cid_item).fillna(dp["campanha_id"]))
    else:
        dpc = dp.assign(cid=pd.Series(dtype=str))
    g_c = dpc.groupby("cid").agg(gasto=("custo", "sum"), cliques=("cliques", "sum"), unidades=("unidades", "sum"),
                                 receita=("receita", "sum")) if not dpc.empty else pd.DataFrame()
    ultimo_dia = dpc["dia"].max() if not dpc.empty else None
    por_dia = dpc.groupby(["cid", "dia"])["custo"].sum() if not dpc.empty else pd.Series(dtype=float)
    campanhas = []
    for cid in sorted(set(g_c.index) | set(camp.index)):
        meta = camp.loc[cid] if cid in camp.index else None
        m = g_c.loc[cid] if cid in g_c.index else None
        orc = float(meta["orcamento"]) if meta is not None and pd.notna(meta["orcamento"]) else None
        dias_limite, ultimo_gasto = 0, None
        if orc and cid in por_dia.index.get_level_values(0):
            serie = por_dia.loc[cid]
            dias_limite = int((serie >= orc * LIMITE_ORCAMENTO).sum())
            ultimo_gasto = float(serie.get(ultimo_dia, 0.0))
        gasto_c = float(m["gasto"]) if m is not None else 0.0
        rec_c = float(m["receita"]) if m is not None else 0.0
        campanhas.append({
            "campanha_id": cid, "nome": (meta["nome"] if meta is not None else None) or f"Campanha {cid}",
            "status": meta["status"] if meta is not None else None, "orcamento": orc,
            "acos_alvo": float(meta["acos_alvo"]) if meta is not None and pd.notna(meta["acos_alvo"]) else None,
            "estrategia": meta["estrategia"] if meta is not None else None,
            "gasto": gasto_c, "cliques": int(m["cliques"]) if m is not None else 0,
            "unidades": int(m["unidades"]) if m is not None else 0, "receita": rec_c, "acos": _acos(gasto_c, rec_c),
            "anuncios": sum(1 for a in anuncios if a["campanha_id"] == cid),
            "dias_no_limite": dias_limite, "gasto_ultimo_dia": ultimo_gasto,
            "estourando": bool(orc and ultimo_gasto is not None and ultimo_gasto >= orc * LIMITE_ORCAMENTO
                               and (meta is None or meta["status"] == "active"))})
    campanhas.sort(key=lambda x: -x["gasto"])

    # ---- por variação (SKU): gasto do anúncio dividido pela receita de cada variação
    a_sku = core.ads_por_sku(dia, v, ini, fim)
    variacoes = []
    if not a_sku.empty:
        g_v = a_sku.groupby(["item_id", "sku"], as_index=False).agg(gasto=("custo", "sum"), estimado=("estimado", "max"))
        rec_sku = ef.groupby("sku").agg(receita=("receita", "sum"), unidades=("unidades", "sum")) if not ef.empty else pd.DataFrame()
        var_nome = (v[v["variacao"].fillna("") != ""].sort_values("data_dt").groupby("sku")["variacao"].last().to_dict()
                    if not v.empty and "variacao" in v.columns else {})
        for r in g_v.sort_values("gasto", ascending=False).itertuples():
            rs = rec_sku.loc[r.sku] if r.sku in rec_sku.index else None
            receita_s = float(rs["receita"]) if rs is not None else 0.0
            variacoes.append({"item_id": r.item_id, "sku": r.sku, "nome": d.nomes.get(r.sku),
                              "variacao": var_nome.get(r.sku), "gasto": float(r.gasto), "estimado": bool(r.estimado),
                              "receita": receita_s, "unidades": int(rs["unidades"]) if rs is not None else 0,
                              "tacos": float(r.gasto) / receita_s * 100 if receita_s else None,
                              "acos_equilibrio": eq_sku.get(r.sku)})

    # ---- por produto (SKU): todos os produtos com gasto real no período, com o lucro já descontando o gasto
    produtos = []
    if not a_sku.empty:
        g_p = a_sku.groupby("sku").agg(gasto=("custo", "sum"), estimado=("estimado", "max"),
                                       anuncios=("item_id", lambda x: sorted(set(x))))
        pub_sku = a_sku.groupby("sku", as_index=False)["custo"].sum().rename(columns={"custo": "publicidade"})
        rel = core.relatorio(vp, "Total", True, pub_sku.assign(_p=core._TOTAL)) if not vp.empty else pd.DataFrame()
        rel = rel.set_index("sku") if not rel.empty else rel
        fotos_sku = _fotos(conn, d)
        for sku_, r in g_p.sort_values("gasto", ascending=False).iterrows():
            x = rel.loc[sku_] if not rel.empty and sku_ in rel.index else None
            receita_s = float(x["receita"]) if x is not None else 0.0
            produtos.append({
                "sku": sku_, "nome": d.nomes.get(sku_) if sku_ != core.SEM_VENDAS else "Anúncios sem vendas registradas",
                "foto": fotos_sku.get(sku_), "anuncios": r["anuncios"], "gasto": float(r["gasto"]),
                "estimado": bool(r["estimado"]), "unidades": int(x["unidades"]) if x is not None else 0,
                "receita": receita_s, "tacos": float(r["gasto"]) / receita_s * 100 if receita_s else None,
                "lucro": float(x["lucro_final"]) if x is not None and not int(x["sem_custo"]) else None,
                "margem": float(x["margem"]) if x is not None and pd.notna(x["margem"]) else None,
                "acos_equilibrio": eq_sku.get(sku_)})

    # ---- alertas
    alertas = []
    for c in campanhas:
        if c["estourando"]:
            alertas.append({"tipo": "orcamento", "nivel": "medio", "campanha_id": c["campanha_id"], "nome": c["nome"],
                            "orcamento": c["orcamento"], "gasto_ultimo_dia": c["gasto_ultimo_dia"],
                            "dias_no_limite": c["dias_no_limite"]})
    altos = [a for a in anuncios if a["situacao"] == "acos_alto"]
    if altos:
        alertas.append({"tipo": "acos_alto", "nivel": "alto", "quantidade": len(altos),
                        "itens": [{"item_id": a["item_id"], "titulo": a["titulo"], "acos": a["acos"],
                                   "acos_equilibrio": a["acos_equilibrio"]} for a in altos[:10]]})
    sem = [a for a in anuncios if a["situacao"] == "sem_vendas"]
    if sem:
        alertas.append({"tipo": "sem_vendas", "nivel": "alto", "quantidade": len(sem),
                        "gasto": sum(a["gasto"] for a in sem),
                        "itens": [{"item_id": a["item_id"], "titulo": a["titulo"], "gasto": a["gasto"]} for a in sem[:10]]})
    parados = [a for a in anuncios if a["parou_de_vender"] and a["status"] != "paused"]
    if parados:
        alertas.append({"tipo": "parou_de_vender", "nivel": "info", "quantidade": len(parados), "dias": DIAS_PAROU,
                        "itens": [{"item_id": a["item_id"], "titulo": a["titulo"], "gasto": a["gasto"]} for a in parados[:10]]})

    return limpo({**base, "tem_dados": True, "cartoes": cartoes, "alertas": alertas, "origem": origem,
                  "campanhas": campanhas, "anuncios": anuncios, "variacoes": variacoes, "produtos": produtos,
                  "variacoes_estimadas": any(x["estimado"] for x in variacoes)})


# ------------------------------------------------------------------ vendas (lista)
FILTROS_VENDAS = ("todas", "efetivas", "canceladas", "sem_custo")
LIMITE_VENDAS = 3000


def vendas(conn, inicio, fim, filtro="todas", skus=None, busca=None, conta=1):
    """Vendas do período, uma linha por produto vendido, com os valores e o lucro de cada uma."""
    d = Dados(conn, conta)
    v = d.v
    if v.empty:
        return {"vazio": True, "linhas": [], "resumo": {}}
    a, b = pd.Timestamp(inicio), pd.Timestamp(fim)
    v = v[(v["dia"] >= a) & (v["dia"] <= b)]
    if skus:
        v = v[v["sku"].isin(skus)]
    if busca:
        t = str(busca).strip().lower()
        v = v[v["venda"].astype(str).str.contains(t, regex=False)
              | v["sku"].str.lower().str.contains(t, regex=False)
              | v["titulo"].fillna("").str.lower().str.contains(t, regex=False)]
    contagem = {"todas": len(v), "efetivas": int((~v["cancelada"]).sum()), "canceladas": int(v["cancelada"].sum()),
                "sem_custo": int(v["sem_custo"].sum())}
    if filtro == "efetivas":
        v = v[~v["cancelada"]]
    elif filtro == "canceladas":
        v = v[v["cancelada"]]
    elif filtro == "sem_custo":
        v = v[v["sem_custo"]]
    v = v.sort_values("data_dt", ascending=False)
    ef = v[~v["cancelada"]]
    resumo_ = {"linhas": len(v), "pedidos": v["venda"].nunique(), "unidades": int(ef["unidades"].sum()),
               "receita": float(ef["receita"].sum()), "liquido": float(v["total"].sum()),
               "lucro": float(v["lucro"].sum()), "sem_custo": int(v["sem_custo"].sum()),
               "api": int((v["origem"].fillna("excel") == "api").sum())}
    cortado = len(v) > LIMITE_VENDAS
    v = v.head(LIMITE_VENDAS)
    fotos = _fotos(conn, d)
    linhas = [{
        "data": r.data_dt.strftime("%Y-%m-%dT%H:%M"), "venda": str(r.venda), "pacote": r.pacote or None,
        "sku": r.sku, "nome": d.nomes.get(r.sku) or r.titulo, "foto": fotos.get(r.sku), "unidades": r.unidades,
        "estado": r.estado, "situacao": "cancelada" if r.cancelada else ("sem_custo" if r.sem_custo else "ok"),
        "receita": r.receita, "tarifa": r.tarifa_venda, "frete": (r.frete_recebido or 0) + (r.tarifa_envio or 0),
        "ajustes": r.ajustes, "liquido": r.total, "custo": None if r.sem_custo else r.custo_total,
        "imposto": r.imposto, "lucro": r.lucro, "origem": r.origem or "excel"} for r in v.itertuples()]
    return limpo({"vazio": False, "periodo": {"inicio": a, "fim": b}, "filtro": filtro, "contagem": contagem,
                  "resumo": resumo_, "cortado": cortado, "linhas": linhas})


def previa_importacao(conn, df):
    """O que a planilha vai fazer no banco, sem gravar nada."""
    ex = conn.df("SELECT venda, sku FROM vendas WHERE conta_id=?", (conn.conta,))
    existentes = set(zip(ex["venda"].astype(str), ex["sku"]))
    pares = list(zip(df["venda"].astype(str), df["sku"]))
    atualizadas = sum(p in existentes for p in pares)
    skus_novos = sorted(set(df["sku"]) - set(ex["sku"]))
    datas = df["data"].astype(str)
    return limpo({"linhas": len(df), "pedidos": df["venda"].nunique(), "em_pacotes": int(df["pacote"].notna().sum()),
                  "canceladas": int(df["cancelada"].sum()), "inicio": datas.min()[:10], "fim": datas.max()[:10],
                  "novas": len(df) - atualizadas, "atualizadas": atualizadas,
                  "receita": float(df.loc[df["cancelada"] == 0, "receita"].sum()), "skus_novos": skus_novos})


# ------------------------------------------------------------------ vendas canceladas
def _reembolso_linha(r):
    """Valor devolvido ao comprador (positivo). Vendas gravadas antes de existir a coluna 'reembolso'
    usam os ajustes negativos (onde o ML põe o cancelamento) até o Excel do mês ser reimportado."""
    reemb = r.get("reembolso")
    if reemb is None or (isinstance(reemb, float) and math.isnan(reemb)):
        if (r.get("origem") or "excel") == "api":
            return float(r.get("receita") or 0)
        reemb = min(float(r.get("ajustes") or 0), 0.0)
    return round(abs(float(reemb)), 2)


def canceladas(conn, inicio, fim, busca=None, conta=1, categoria=None, motivo=None):
    """Vendas canceladas/devolvidas do período: motivo, data e quanto foi reembolsado ou perdido.

    categoria = Cancelada antes da entrega, Devolvida pelo cliente, Problema na entrega, Defeito no produto
    ou Outros. Vem dos detalhes consultados no ML (motivos_ml); sem eles, do texto da planilha.
    'categoria' e 'motivo' filtram as linhas; 'categorias' traz a contagem de todas, para o filtro.

    valor_venda = quanto o comprador pagou pelos produtos; reembolsado = o que o ML devolveu a ele;
    perdido = o que saiu do seu bolso (Total do ML negativo: frete, tarifas não devolvidas)."""
    d = Dados(conn, conta)
    v = d.v
    vazio = {"vazio": True, "linhas": [], "motivos": [], "categorias": [], "resumo": {}}
    if v.empty:
        return vazio
    a, b = pd.Timestamp(inicio), pd.Timestamp(fim)
    v = v[v["cancelada"] & (v["dia"] >= a) & (v["dia"] <= b)]
    ml = core.motivos_ml(conn)
    ml = {str(r.venda): r for r in ml.itertuples()} if not ml.empty else {}
    v = v.sort_values("data_dt", ascending=False)
    fotos = _fotos(conn, d)
    linhas = []
    for r in v.to_dict("records"):
        reemb = _reembolso_linha(r)
        total = float(r.get("total") or 0)
        original = r.get("motivo")
        if not isinstance(original, str) or not original.strip():
            original = (r.get("estado") or "").strip() or "Motivo não informado"
        info = ml.get(str(r["venda"]))
        if info is not None:
            # reclassifica pelos dados guardados: melhorias nas regras valem sem consultar o ML de novo
            try:
                cat, det = core.classificar(json.loads(info.fatos or "{}"), f"{original} {r.get('estado') or ''}")
            except (TypeError, ValueError):
                cat, det = info.categoria, info.detalhe
            mot = det or original
        else:
            cat, mot = core.classificar_texto(f"{original} {r.get('estado') or ''}"), original
        linhas.append({
            "data": r["data_dt"].strftime("%Y-%m-%dT%H:%M"), "venda": str(r["venda"]), "pacote": r.get("pacote") or None,
            "sku": r["sku"], "nome": d.nomes.get(r["sku"]) or r.get("titulo"), "foto": fotos.get(r["sku"]),
            "unidades": int(r["unidades"]), "categoria": cat, "motivo": mot,
            "motivo_planilha": original if original != mot else None, "detalhado_ml": info is not None,
            "valor_venda": round(max(float(r.get("receita") or 0), reemb), 2), "reembolsado": reemb,
            "perdido": round(max(-total, 0.0), 2), "resultado": round(total, 2), "origem": r.get("origem") or "excel"})
    if busca:
        t = str(busca).strip().lower()
        linhas = [x for x in linhas if any(t in str(x[k] or "").lower()
                                           for k in ("venda", "sku", "nome", "motivo", "motivo_planilha", "categoria"))]
    pendentes = len({x["venda"] for x in linhas if not x["detalhado_ml"]})
    cont = {}
    for x in linhas:
        cont.setdefault(x["categoria"], set()).add(x["venda"])
    categorias = [{"categoria": c, "quantidade": len(cont.get(c, ()))} for c in core.CATEGORIAS]
    if categoria:
        linhas = [x for x in linhas if x["categoria"] == categoria]
    if motivo:
        linhas = [x for x in linhas if x["motivo"] == motivo]
    base = {"vazio": False, "periodo": {"inicio": a, "fim": b}, "categorias": categorias, "pendentes_ml": pendentes}
    if not linhas:
        return limpo({**base, "linhas": [], "motivos": [],
                      "resumo": {"linhas": 0, "pedidos": 0, "unidades": 0, "valor_venda": 0.0, "reembolsado": 0.0,
                                 "perdido": 0.0, "taxa": None}})
    df = pd.DataFrame(linhas)
    motivos = (df.groupby(["categoria", "motivo"]).agg(quantidade=("venda", "nunique"), reembolsado=("reembolsado", "sum"),
                                                       perdido=("perdido", "sum"))
               .reset_index().sort_values(["quantidade", "perdido"], ascending=False))
    todas = d.v[(d.v["dia"] >= a) & (d.v["dia"] <= b)]
    pedidos_total = todas["venda"].nunique()
    resumo_ = {"linhas": len(df), "pedidos": int(df["venda"].nunique()), "unidades": int(df["unidades"].sum()),
               "valor_venda": round(float(df["valor_venda"].sum()), 2),
               "reembolsado": round(float(df["reembolsado"].sum()), 2), "perdido": round(float(df["perdido"].sum()), 2),
               "taxa": round(df["venda"].nunique() / pedidos_total * 100, 2) if pedidos_total else None,
               "api": int((df["origem"] == "api").sum())}
    return limpo({**base, "resumo": resumo_, "motivos": motivos.round(2).to_dict("records"),
                  "linhas": linhas[:LIMITE_VENDAS], "cortado": len(linhas) > LIMITE_VENDAS})
