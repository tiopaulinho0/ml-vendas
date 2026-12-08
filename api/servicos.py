"""Cálculos das telas do painel novo, em cima do core.py.

Cada função recebe a conexão do banco e devolve dicionários/listas só com tipos simples
(str, int, float, None, listas e dicionários), prontos para virar JSON. Nada aqui depende
de Streamlit nem de FastAPI, então dá para testar com pandas puro.

Preparado para várias contas: toda função recebe `conta` (hoje sempre 1). Quando o banco ganhar
a coluna conta_id (ver api/migracao_contas.sql), é aqui que o filtro por conta entra.
"""
import math
import os
import sys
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


def hoje():
    return datetime.now(BRT).date()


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
    """Intervalo (início, fim) de um atalho: 7d, 30d, mes, mes_passado, tudo."""
    h = hoje()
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


class Dados:
    """Vendas e publicidade carregadas uma vez por requisição."""

    def __init__(self, conn, conta=1):
        self.conn, self.conta = conn, conta
        self.v = core.carregar(conn)
        self.pub = core.listar_publicidade(conn)
        self.nomes = core.nomes_produtos(self.v) if not self.v.empty else {}

    def recorte(self, a, b, freq="Mensal", skus=None):
        """Vendas, publicidade rateada e totais de [a, b]. A publicidade da conta inteira é dividida
        pela receita de TODOS os produtos, mesmo com filtro de produtos."""
        a, b = pd.Timestamp(a), pd.Timestamp(b)
        v = self.v
        vp = v[(v["dia"] >= a) & (v["dia"] <= b)] if not v.empty else v
        p = core.publicidade_rateada(self.pub, vp, a, b, freq)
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
    tacos = float(d.pub["valor"].sum()) / rec_total * 100 if rec_total and not d.pub.empty else 0.0
    h = core.historico_sku(d.v, sku) if sku and not d.v.empty else None
    return limpo({"sku": sku, "nome": d.nomes.get(sku) if sku else None, "aliquota": aliquota, "tacos": tacos,
                  "historico": h})


def simular(custo, margem, preco=None, **args):
    """Preço mínimo, equilíbrio e a composição de um preço (o mínimo, se 'preco' não vier)."""
    p_min = core.preco_minimo(custo, margem, **args)
    p_zero = core.preco_minimo(custo, 0.0, **args)
    alvo = preco or p_min
    sim = core.simular_preco(alvo, custo, **args) if alvo else None
    return limpo({"preco_minimo": p_min, "preco_equilibrio": p_zero, "preco": alvo,
                  "lucro": sim["lucro"] if sim else None, "margem": sim["margem"] if sim else None,
                  "composicao": [{"item": k, "valor": v} for k, v in sim["linhas"].items()] if sim else []})
