"""Integração com a API do Mercado Livre: autorização (OAuth), tokens e busca de pedidos.

Configuração por variáveis de ambiente (servidor no Render e busca automática a cada 12 horas no GitHub Actions):
ML_APP_ID, ML_CLIENT_SECRET e ML_REDIRECT_URI (o endereço da tela Integrações do site, idêntico ao
cadastrado no DevCenter). As funções recebem isso como cfg = {"app_id", "client_secret", "redirect_uri"}.

Os tokens ficam na tabela 'config' do banco, separados por conta. O access token dura 6 horas e é renovado
sozinho com o refresh token (que o ML troca a cada renovação).

Valores vindos da API são ESTIMATIVAS: receita = preço × unidades; tarifa = sale_fee × unidades;
frete = custo cobrado do vendedor no envio (rateado entre os pedidos do mesmo envio). Impostos,
bônus e reembolsos parciais não vêm por aqui. Para fechar o mês com os valores exatos, importe o
relatório Excel: ele substitui as vendas que vieram pela API.
"""
import base64
import hashlib
import json
import re
import secrets as _secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import numpy as np
import pandas as pd
import requests

import core

API = "https://api.mercadolibre.com"
AUTH = "https://auth.mercadolivre.com.br/authorization"
BRT = timezone(timedelta(hours=-3))  # o Brasil não tem horário de verão desde 2019
TOKENS = "ml_tokens"
CONTA = "ml_conta"
FOTOS = "ml_fotos"
STATE = "ml_oauth_state"
VALIDADE_STATE = 15 * 60

STATUS = {"paid": "Paga", "cancelled": "Cancelada", "confirmed": "Confirmada",
          "payment_required": "Aguardando pagamento", "payment_in_process": "Pagamento em processo",
          "partially_paid": "Paga parcialmente", "partially_refunded": "Reembolso parcial",
          "pending_cancel": "Cancelamento pendente", "invalid": "Inválida"}


_SEGREDOS = re.compile(r"(access_token|refresh_token|client_secret|code_verifier|code)=[^&\s'\"]+|"
                       r"(APP_USR|TG)-[A-Za-z0-9-]+|Bearer\s+[A-Za-z0-9._-]+", re.I)


def sem_segredos(texto):
    """Tira tokens e segredos de um texto (o ML às vezes devolve a URL pedida, com o token, na mensagem de erro)."""
    return _SEGREDOS.sub(lambda m: (m.group(1) + "=***") if m.group(1) else "***", str(texto))


class ErroML(Exception):
    def __init__(self, mensagem="", status=None):
        super().__init__(sem_segredos(mensagem))
        self.status = status


# --------------------------------------------------------------------------- autorização
def link_autorizacao(conn, cfg):
    """Gera o link 'Conectar com o Mercado Livre'. O 'state' fica no banco para conferir na volta
    (a volta do Mercado Livre é uma nova visita ao site, então não dá para guardar na memória)."""
    state = _secrets.token_urlsafe(24)
    # PKCE: um segredo (verifier) fica guardado aqui; o ML recebe só o hash dele (challenge)
    verifier = _secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    core.gravar_config(conn, STATE, json.dumps({"state": state, "verifier": verifier, "criado": time.time()}))
    q = {"response_type": "code", "client_id": cfg["app_id"], "redirect_uri": cfg["redirect_uri"], "state": state,
         "code_challenge": challenge, "code_challenge_method": "S256"}
    return f"{AUTH}?{urlencode(q)}"


def concluir_autorizacao(conn, cfg, code, state):
    """Chamado quando o ML devolve ?code=...&state=... para o painel."""
    salvo = core.ler_config(conn, STATE)
    core.apagar_config(conn, STATE)  # o state vale uma vez só
    if not salvo:
        raise ErroML("Pedido de autorização não encontrado. Clique em 'Conectar' de novo.")
    salvo = json.loads(salvo)
    if not _secrets.compare_digest(str(state), salvo["state"]):
        raise ErroML("A resposta do Mercado Livre não confere com o pedido feito. Clique em 'Conectar' de novo.")
    if time.time() - salvo["criado"] > VALIDADE_STATE:
        raise ErroML("O pedido de autorização expirou. Clique em 'Conectar' de novo.")
    dados = {"grant_type": "authorization_code", "code": code, "redirect_uri": cfg["redirect_uri"]}
    if salvo.get("verifier"):
        dados["code_verifier"] = salvo["verifier"]
    tok = _token(cfg, dados)
    _salvar_tokens(conn, tok)
    try:
        conta(conn, cfg)  # guarda o apelido para o topo do painel
    except Exception:
        pass
    return tok


def _token(cfg, dados):
    dados = {**dados, "client_id": cfg["app_id"], "client_secret": cfg["client_secret"]}
    r = requests.post(f"{API}/oauth/token", data=dados, timeout=30,
                      headers={"accept": "application/json", "content-type": "application/x-www-form-urlencoded"})
    if r.status_code != 200:
        try:
            msg = r.json().get("message") or r.json().get("error") or r.text
        except ValueError:
            msg = r.text
        raise ErroML(f"O Mercado Livre recusou a autorização ({r.status_code}): {msg}")
    return r.json()


def _salvar_tokens(conn, tok):
    core.gravar_config(conn, TOKENS, json.dumps({
        "access_token": tok["access_token"], "refresh_token": tok.get("refresh_token"),
        "user_id": tok.get("user_id"), "expira": time.time() + int(tok.get("expires_in", 21600)) - 120}))


def tokens(conn):
    t = core.ler_config(conn, TOKENS)
    return json.loads(t) if t else None


def desconectar(conn):
    core.apagar_config(conn, TOKENS)
    core.apagar_config(conn, CONTA)


def _access_token(conn, cfg):
    t = tokens(conn)
    if not t:
        raise ErroML("O painel não está conectado ao Mercado Livre.")
    if time.time() < t["expira"]:
        return t["access_token"]
    if not t.get("refresh_token"):
        desconectar(conn)
        raise ErroML("O acesso expirou e não há como renovar (ative 'offline access' na aplicação). Conecte de novo.")
    try:
        novo = _token(cfg, {"grant_type": "refresh_token", "refresh_token": t["refresh_token"]})
    except ErroML as e:
        # o painel e a busca automática usam os mesmos tokens: se o outro acabou de renovar, o refresh
        # token antigo deixa de valer. Nesse caso, usa o token novo que o outro gravou no banco.
        agora = tokens(conn)
        if agora and agora.get("refresh_token") != t["refresh_token"] and time.time() < agora["expira"]:
            return agora["access_token"]
        desconectar(conn)
        raise ErroML(f"Não consegui renovar o acesso; conecte de novo. Detalhe: {e}") from None
    _salvar_tokens(conn, {**novo, "user_id": novo.get("user_id", t.get("user_id"))})
    return novo["access_token"]


class Cliente:
    def __init__(self, conn, cfg):
        self.conn, self.cfg = conn, cfg
        self.s = requests.Session()

    def get(self, caminho, params=None, headers=None):
        return self._pedir("GET", caminho, params=params, headers=headers)

    def get_versao(self, caminho):
        """GET que devolve também o cabeçalho x-version (exigido pelo PUT de estoque por local do ML)."""
        return self._pedir("GET", caminho, com_versao=True)

    def post(self, caminho, corpo, headers=None):
        return self._pedir("POST", caminho, corpo=corpo, headers=headers)

    def put(self, caminho, corpo, headers=None):
        return self._pedir("PUT", caminho, corpo=corpo, headers=headers)

    def _pedir(self, metodo, caminho, params=None, corpo=None, headers=None, com_versao=False):
        for tentativa in range(4):
            h = {"Authorization": f"Bearer {_access_token(self.conn, self.cfg)}", **(headers or {})}
            r = self.s.request(metodo, f"{API}{caminho}", params=params, json=corpo, headers=h, timeout=30)
            if r.status_code == 429 or r.status_code >= 500:  # limite de chamadas ou instabilidade
                time.sleep(2 * (tentativa + 1))
                continue
            if r.status_code == 401 and tentativa == 0:  # token revogado/expirado antes da hora
                t = tokens(self.conn)
                if t:
                    t["expira"] = 0
                    core.gravar_config(self.conn, TOKENS, json.dumps(t))
                continue
            if r.status_code not in (200, 201, 204):
                raise ErroML(f"Erro {r.status_code} em {caminho.split('?')[0]}: {r.text[:300]}", r.status_code)
            try:
                dados = r.json() if r.content else {}
            except ValueError:
                dados = {}
            return (dados, r.headers.get("x-version")) if com_versao else dados
        raise ErroML(f"O Mercado Livre não respondeu em {caminho}. Tente de novo em alguns minutos.")


def conta(conn, cfg):
    """Apelido e id da conta conectada (consulta o ML e guarda no banco)."""
    me = Cliente(conn, cfg).get("/users/me")
    c = {"id": me.get("id"), "apelido": me.get("nickname")}
    core.gravar_config(conn, CONTA, json.dumps(c))
    return c


def conta_salva(conn, cfg=None):
    """Apelido guardado da conta conectada, sem chamar a API; se ainda não houver e der para
    consultar, consulta uma vez. None se não estiver conectado."""
    if not tokens(conn):
        return None
    c = core.ler_config(conn, CONTA)
    if c:
        return json.loads(c)
    if cfg:
        try:
            return conta(conn, cfg)
        except Exception:
            return None
    return None


# --------------------------------------------------------------------------- fotos dos anúncios
def fotos_salvas(conn):
    f = core.ler_config(conn, FOTOS)
    return json.loads(f) if f else {}


def fotos_anuncios(conn, cfg, ids, buscar=True):
    """{id_do_anúncio: url_da_miniatura}. Usa as fotos guardadas no banco e, se 'buscar', consulta no ML
    só as que faltam (20 por chamada). Anúncio sem foto ou que deu erro fica com '' para não repetir."""
    salvas = fotos_salvas(conn)
    faltam = sorted({str(i) for i in ids if i and str(i).startswith("MLB")} - set(salvas))
    if buscar and faltam and tokens(conn):
        cli = Cliente(conn, cfg)
        novas = {}
        for i in range(0, len(faltam), 20):
            lote = faltam[i:i + 20]
            try:
                r = cli.get("/items", {"ids": ",".join(lote), "attributes": "id,thumbnail,secure_thumbnail"})
            except ErroML:
                break  # tenta de novo numa próxima vez
            for x in r if isinstance(r, list) else []:
                b = x.get("body") or {}
                if x.get("code") == 200 and b.get("id"):
                    url = b.get("secure_thumbnail") or b.get("thumbnail") or ""
                    novas[b["id"]] = url.replace("http://", "https://", 1)
            for item in lote:  # sem resposta para o item: marca como sem foto
                novas.setdefault(item, "")
        if novas:
            salvas.update(novas)
            core.gravar_config(conn, FOTOS, json.dumps(salvas))
    return {k: v for k, v in salvas.items() if v}


# --------------------------------------------------------------------------- pedidos
def _iso(d, fim=False):
    hora = "23:59:59.999" if fim else "00:00:00.000"
    return f"{pd.Timestamp(d):%Y-%m-%d}T{hora}-03:00"


def buscar_pedidos(cli, seller_id, inicio, fim, progresso=None):
    """Todos os pedidos criados entre 'inicio' e 'fim' (datas), mês a mês, de 50 em 50."""
    pedidos = []
    ini = pd.Timestamp(inicio).normalize()
    fim = pd.Timestamp(fim).normalize()
    while ini <= fim:
        ate = min(fim, (ini + pd.offsets.MonthEnd(0)).normalize())
        offset = 0
        while True:
            r = cli.get("/orders/search", {"seller": seller_id, "order.date_created.from": _iso(ini),
                                           "order.date_created.to": _iso(ate, True), "sort": "date_asc",
                                           "limit": 50, "offset": offset})
            res = r.get("results", [])
            pedidos += res
            total = r.get("paging", {}).get("total", 0)
            offset += len(res)
            if progresso:
                progresso(f"Buscando pedidos de {ini:%m/%Y}: {offset} de {total}")
            if not res or offset >= total:
                break
        ini = ate + pd.Timedelta(days=1)
    # o mesmo pedido nunca conta duas vezes (ex.: a paginação mudou porque entrou venda nova no meio da busca)
    unicos = {}
    for p in pedidos:
        unicos[p["id"]] = p
    return list(unicos.values())


def custo_envio(cli, shipping_id):
    """Quanto o ML cobrou do vendedor pelo envio (senders[].cost)."""
    c = cli.get(f"/shipments/{shipping_id}/costs", headers={"x-format-new": "true"})
    return float(sum(float(s.get("cost") or 0) for s in c.get("senders", [])))


def _data_local(s):
    dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    if dt.tzinfo is not None:
        dt = dt.astimezone(BRT).replace(tzinfo=None)
    return dt.replace(second=0, microsecond=0).isoformat()


QUEM_CANCELOU = {"buyer": "comprador", "seller": "vendedor", "fraud": "prevenção a fraude", "mediator": "mediação do ML"}


def _motivo_cancelamento(p):
    """Texto do motivo a partir do cancel_detail do pedido (ex.: 'O comprador se arrependeu (comprador)')."""
    c = p.get("cancel_detail") or {}
    desc = (c.get("description") or c.get("reason") or "").strip()
    quem = QUEM_CANCELOU.get(str(c.get("requested_by") or "").lower(), "")
    if desc and quem:
        return f"{desc} ({quem})"
    if quem:
        return f"Cancelada pelo {quem}" if quem in ("comprador", "vendedor") else f"Cancelada ({quem})"
    return desc or "Cancelada"


def pedidos_para_vendas(pedidos, fretes):
    """Converte os pedidos da API para o mesmo formato das linhas do Excel (1 linha por produto).

    'fretes' = {shipping_id: custo cobrado do vendedor}. Um envio pode levar vários pedidos
    (pacote): o custo é rateado entre eles pela receita.
    """
    linhas = []
    for p in pedidos:
        cancelada = int(p.get("status") == "cancelled")
        motivo = _motivo_cancelamento(p) if cancelada else None
        ship = (p.get("shipping") or {}).get("id")
        for it in p.get("order_items") or []:
            item = it.get("item") or {}
            un = int(it.get("quantity") or 0)
            variacao = " / ".join(f"{a.get('name')}: {a.get('value_name')}"
                                  for a in item.get("variation_attributes") or [] if a.get("value_name"))
            linhas.append({
                "venda": str(p["id"]), "pacote": str(p["pack_id"]) if p.get("pack_id") else None,
                "data": _data_local(p["date_created"]), "estado": STATUS.get(p.get("status"), p.get("status") or ""),
                "sku": item.get("seller_sku") or item.get("seller_custom_field") or item.get("id") or "(sem SKU)",
                "anuncio": item.get("id") or "", "titulo": item.get("title") or "", "variacao": variacao,
                "unidades": un, "receita": round(float(it.get("unit_price") or 0) * un, 2),
                "tarifa_venda": -round(float(it.get("sale_fee") or 0) * un, 2),
                "frete_recebido": 0.0, "tarifa_envio": 0.0, "cancelada": cancelada, "motivo": motivo, "_ship": ship,
            })
    df = pd.DataFrame(linhas)
    if df.empty:
        return df
    # rateio do frete de cada envio entre as linhas dele (pedidos cancelados ficam fora do rateio)
    for ship, idx in df[df["_ship"].notna()].groupby("_ship").groups.items():
        custo = fretes.get(ship, 0.0)
        if not custo:
            continue
        g = df.loc[idx]
        ativos = g[g["cancelada"] == 0]
        if ativos.empty:
            continue
        partes = core._ratear(-custo, ativos["receita"].tolist())
        df.loc[ativos.index, "tarifa_envio"] = partes
    # mesmo pedido com duas linhas do mesmo SKU (variações sem SKU próprio): junta
    num = ["unidades", "receita", "tarifa_venda", "frete_recebido", "tarifa_envio"]
    resto = {c: "first" for c in df.columns if c not in num + ["venda", "sku"]}
    df = df.groupby(["venda", "sku"], as_index=False, sort=False).agg({**{c: "sum" for c in num}, **resto})
    # cancelada: o ML devolve o dinheiro ao comprador; sem o relatório não dá para saber a perda exata
    df["reembolso"] = np.where(df["cancelada"] == 1, -df["receita"], 0.0)
    for c in ("receita", "tarifa_venda", "tarifa_envio"):
        df.loc[df["cancelada"] == 1, c] = 0.0
    df["ajustes"] = 0.0
    df["total"] = (df["receita"] + df["tarifa_venda"] + df["frete_recebido"] + df["tarifa_envio"]).round(2)
    df["unidades"] = df["unidades"].astype(int)
    return df.drop(columns="_ship")


# --------------------------------------------------------------------------- motivo dos cancelamentos
class NaoEncontrado(ErroML):
    pass


def _get_opcional(cli, caminho, params=None):
    """GET que devolve None quando o recurso não existe ou não é acessível (404/403)."""
    try:
        return cli.get(caminho, params)
    except ErroML as e:
        if str(e).startswith(("Erro 404", "Erro 403", "Erro 400")):
            return None
        raise


def _nome_razao(cli, razao_id, cache):
    """Nome do motivo da reclamação (ex.: PDD9939 -> 'O produto tem defeito'). Guardado em 'cache'."""
    if not razao_id:
        return None, None
    if razao_id not in cache:
        r = _get_opcional(cli, f"/post-purchase/v1/claims/reasons/{razao_id}") or {}
        cache[razao_id] = (r.get("name"), r.get("detail"))
    return cache[razao_id]


def detalhes_venda(cli, venda, cache_razoes=None):
    """Junta o que o ML sabe de uma venda cancelada/devolvida: pedido (status e cancel_detail), envio
    (status/substatus), reclamações/mediações (motivo) e devolução. Só códigos e textos de status;
    nada de dados do comprador."""
    cache_razoes = {} if cache_razoes is None else cache_razoes
    p = _get_opcional(cli, f"/orders/{venda}")
    if p is None:
        raise NaoEncontrado(f"Venda {venda} não encontrada no Mercado Livre.")
    c = p.get("cancel_detail") or {}
    fatos = {"pedido": {"status": p.get("status"), "tags": p.get("tags") or [],
                        "cancel": {k: c.get(k) for k in ("group", "code", "description", "requested_by") if c.get(k)}},
             "envio": None, "reclamacoes": [], "devolucao": None}
    ship = (p.get("shipping") or {}).get("id")
    if ship:
        e = _get_opcional(cli, f"/shipments/{ship}") or {}
        if e:
            fatos["envio"] = {"status": e.get("status"), "substatus": e.get("substatus")}
    r = _get_opcional(cli, "/post-purchase/v1/claims/search", {"resource_id": venda}) or {}
    for cl in (r.get("data") or r.get("results") or [])[:5]:
        nome, det = _nome_razao(cli, cl.get("reason_id"), cache_razoes)
        res = cl.get("resolution") or {}
        fatos["reclamacoes"].append({
            "id": cl.get("id"), "tipo": cl.get("type"), "stage": cl.get("stage"), "status": cl.get("status"),
            "motivo_id": cl.get("reason_id"), "motivo_nome": nome, "motivo_detalhe": det,
            "resolucao": res.get("reason") if isinstance(res, dict) else None,
            "devolucao": "return" in (cl.get("related_entities") or [])})
        if fatos["devolucao"] is None and (cl.get("type") == "return" or "return" in (cl.get("related_entities") or [])):
            d = _get_opcional(cli, f"/post-purchase/v2/claims/{cl.get('id')}/returns")
            if isinstance(d, list):
                d = d[0] if d else None
            if d:
                fatos["devolucao"] = {"status": d.get("status"), "subtipo": d.get("subtype"),
                                      "dinheiro": d.get("status_money"),
                                      "revisao": (d.get("seller_review") or {}).get("reason_id")}
    return fatos


def _aberto(fatos):
    """Reclamação ou devolução ainda em andamento: vale consultar de novo mais tarde."""
    if any(c.get("status") == "opened" for c in fatos.get("reclamacoes") or []):
        return True
    d = fatos.get("devolucao") or {}
    return bool(d) and d.get("status") not in ("closed", "cancelled", "expired", "failed", "delivered", "not_delivered")


def detalhar_canceladas(conn, cfg, inicio=None, fim=None, limite=15, progresso=None):
    """Consulta no ML os detalhes das vendas canceladas que ainda não têm, classifica o motivo e grava
    em motivos_ml. Faz no máximo 'limite' vendas por vez (cada uma são 3 a 5 chamadas à API).
    Devolve {"detalhadas", "faltam", "erros"}."""
    pendentes = core.vendas_sem_detalhe(conn, inicio, fim)
    if not pendentes:
        return {"detalhadas": 0, "faltam": 0, "erros": 0}
    textos = conn.df("SELECT venda, motivo, estado FROM vendas WHERE conta_id=? AND cancelada=1", (conn.conta,))
    textos = {str(r.venda): f"{r.motivo or ''} {r.estado or ''}" for r in textos.itertuples()}
    cli = Cliente(conn, cfg)
    cache, feitas, erros = {}, 0, 0
    for venda in pendentes[:limite]:
        try:
            fatos = detalhes_venda(cli, venda, cache)
        except NaoEncontrado as e:
            fatos = {"erro": str(e)}
        except ErroML:
            erros += 1
            if erros >= 3 and feitas == 0:
                raise  # o ML está fora ou a conexão caiu: avisa em vez de seguir errando
            continue
        cat, det = core.classificar(fatos, textos.get(venda))
        core.salvar_motivo_ml(conn, venda, cat, det, fatos, _aberto(fatos))
        feitas += 1
        if progresso and feitas % 10 == 0:
            progresso(f"Motivos consultados: {feitas}")
    return {"detalhadas": feitas, "faltam": len(pendentes) - feitas, "erros": erros}


def sincronizar(conn, cfg, inicio, fim, progresso=None, rotulo=""):
    """Busca os pedidos do período e grava os que faltam no banco. Devolve um resumo."""
    cli = Cliente(conn, cfg)
    t = tokens(conn)
    seller = t.get("user_id") or conta(conn, cfg)["id"]
    pedidos = buscar_pedidos(cli, seller, inicio, fim, progresso)
    existentes = set(conn.df("SELECT DISTINCT venda FROM vendas WHERE conta_id=?", (conn.conta,))["venda"])
    # só consulta o frete dos envios que têm algum pedido novo (economiza chamadas)
    envios = sorted({(p.get("shipping") or {}).get("id") for p in pedidos
                     if str(p["id"]) not in existentes and (p.get("shipping") or {}).get("id")})
    fretes = {}
    for i, s in enumerate(envios, 1):
        try:
            fretes[s] = custo_envio(cli, s)
        except ErroML:
            fretes[s] = 0.0  # sem o custo do envio, a venda entra sem frete
        if progresso and (i % 10 == 0 or i == len(envios)):
            progresso(f"Consultando fretes: {i} de {len(envios)}")
    df = pedidos_para_vendas(pedidos, fretes)
    novas, canceladas = core.importar_api(conn, df)
    quando = datetime.now(BRT).strftime("%d/%m/%Y %H:%M")
    core.gravar_config(conn, "ml_ultima_sincronizacao", f"{quando} {rotulo}".strip())
    core.gravar_config(conn, "ml_ultimo_resultado", f"{len(pedidos)} pedidos, {novas} venda(s) nova(s), "
                                                     f"{canceladas} cancelada(s)")
    return {"pedidos": len(pedidos), "novas": novas, "canceladas": canceladas,
            "sem_frete": sum(1 for v in fretes.values() if not v)}


# --------------------------------------------------------------------------- Product Ads (publicidade)
# Documentação: developers.mercadolivre.com.br, "Product Ads" (leitura) e "New Product Ads" (gerenciamento).
# Métricas existem por campanha e por anúncio (item), por dia; não há métrica por variação. A API guarda
# só os últimos 90 dias. Para ler e mudar campanhas, o Product Ads precisa estar ativo na conta.
SITE = "MLB"
ANUNCIANTE = "ml_ads_anunciante"
ADS_ULTIMA = "ml_ads_ultima_sincronizacao"
MAX_DIAS_ADS = 90
METRICAS_ADS = ("clicks,prints,cost,acos,units_quantity,direct_units_quantity,indirect_units_quantity,"
                "total_amount,direct_amount,indirect_amount,organic_units_quantity")
V2 = {"api-version": "2"}


# O ML tem mais de um formato de endereço para o Product Ads (o documentado para o Brasil, o com o site no
# caminho e o do "marketplace"). O painel tenta na ordem e guarda o que funcionou (ROTA_ADS) para as próximas.
ROTA_ADS = "ml_ads_rota2"
# Desde 27/05/2026 o ML desligou os endereços antigos (/advertising/advertisers/{id}/product_ads/...); os
# novos têm o site no caminho e terminam em /search (api-version: 2). Os antigos ficam como reserva.
LEITURA = {  # nome -> formatos (adv = advertiser_id)
    "campanhas": ["/advertising/{site}/advertisers/{adv}/product_ads/campaigns/search",
                  "/advertising/advertisers/{adv}/product_ads/campaigns/search",
                  "/advertising/advertisers/{adv}/product_ads/campaigns",
                  "/marketplace/advertising/{site}/advertisers/{adv}/product_ads/campaigns"],
    "anuncios": ["/advertising/{site}/advertisers/{adv}/product_ads/ads/search",
                 "/advertising/advertisers/{adv}/product_ads/ads/search",
                 "/advertising/advertisers/{adv}/product_ads/items",
                 "/marketplace/advertising/{site}/advertisers/{adv}/product_ads/ads"],
}
ESCRITA = {
    "campanha": ["/advertising/{site}/product_ads/campaigns/{id}",
                 "/marketplace/advertising/{site}/product_ads/campaigns/{id}"],
    "anuncio": ["/advertising/{site}/product_ads/ads/{id}",
                "/marketplace/advertising/{site}/product_ads/ads/{id}?channel=marketplace"],
}


def _rota_inexistente(e):
    """404 de endereço que não existe (e não 'Product Ads desativado', que também é 404)."""
    t = str(e).lower()
    return getattr(e, "status", None) == 404 and "permission" not in t


def _tentar(conn, grupo, nome, chamar, **valores):
    """Chama 'chamar(caminho)' com os formatos de endereço do grupo até um responder."""
    formatos = grupo[nome]
    salvo = json.loads(core.ler_config(conn, ROTA_ADS) or "{}")
    ordem = sorted(range(len(formatos)), key=lambda i: i != salvo.get(nome))
    tentados = []
    for i in ordem:
        caminho = formatos[i].format(site=SITE, **valores)
        try:
            r = chamar(caminho)
        except ErroML as e:
            if _rota_inexistente(e):
                tentados.append(caminho.split("?")[0])
                continue
            raise
        if salvo.get(nome) != i:
            salvo[nome] = i
            core.gravar_config(conn, ROTA_ADS, json.dumps(salvo))
        return r
    raise ErroML(f"O Mercado Livre não encontrou o endereço do Product Ads ({nome}). Endereços tentados, todos com "
                 f"erro 404: {'; '.join(tentados)}", 404)


def anunciante(conn, cli):
    """advertiser_id da conta no Product Ads (consulta uma vez e guarda no banco)."""
    salvo = core.ler_config(conn, ANUNCIANTE)
    if salvo:
        return json.loads(salvo)["id"]
    try:
        r = cli.get("/advertising/advertisers", {"product_id": "PADS"}, headers={"Api-Version": "1"})
    except ErroML as e:
        if e.status in (403, 404):
            raise ErroML("O Product Ads não está ativo nesta conta do Mercado Livre (ou o app não tem permissão de "
                         "publicidade). Ative em Mercado Livre → Publicidade.", e.status) from None
        raise
    lista = r.get("advertisers") or []
    if not lista:
        raise ErroML("Nenhum anunciante de Product Ads encontrado nesta conta do Mercado Livre.")
    a = next((x for x in lista if x.get("site_id") == SITE), lista[0])
    core.gravar_config(conn, ANUNCIANTE, json.dumps({"id": a["advertiser_id"]}))
    return a["advertiser_id"]


MAX_RESULTADOS = 10000  # o ML recusa limit + offset acima de 10.000


def _paginas(cli, caminho, params, headers=V2, limite=50):
    """Todos os 'results' de uma lista paginada do Product Ads (no máximo 10.000, limite do ML). Para se a
    página vier repetida (o ML ignorou o offset) ou vazia."""
    out, offset, vistos = [], 0, set()
    while offset + limite <= MAX_RESULTADOS:
        r = cli.get(caminho, {**params, "limit": limite, "offset": offset}, headers=headers)
        res = r.get("results") or []
        chaves = {json.dumps(x, sort_keys=True, default=str) for x in res}
        novos = chaves - vistos
        if not novos:
            break
        vistos |= chaves
        out += res
        total = (r.get("paging") or {}).get("total")
        offset += limite
        if len(res) < limite or (total is not None and offset >= total):
            break
    return out


def _paginas_filtro(cli, caminho, params, filtro):
    """Como _paginas, mas tenta antes com um filtro (ex.: só anúncios ativos e pausados); se o ML recusar o
    filtro (erro 400), busca sem ele."""
    try:
        return _paginas(cli, caminho, {**params, **filtro})
    except ErroML as e:
        if e.status != 400:
            raise
        return _paginas(cli, caminho, params)


def _f(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def _linha_diaria(x, item_id=None, campanha_id=None):
    m = x.get("metrics") or x
    dia = str(x.get("date") or m.get("date") or "")[:10]
    return {"item_id": str(x.get("item_id") or item_id or ""), "dia": dia,
            "campanha_id": x.get("campaign_id") or campanha_id,
            "custo": _f(m.get("cost")), "cliques": int(_f(m.get("clicks"))), "impressoes": int(_f(m.get("prints"))),
            "unidades": int(_f(m.get("units_quantity")) or (_f(m.get("direct_units_quantity")) + _f(m.get("indirect_units_quantity")))),
            "receita": _f(m.get("total_amount")) or (_f(m.get("direct_amount")) + _f(m.get("indirect_amount"))),
            "unidades_organicas": int(_f(m.get("organic_units_quantity")))}


def sincronizar_ads(conn, cfg, inicio, fim, progresso=None, cli=None, hoje=None):
    """Busca campanhas, anúncios e o gasto diário de cada anúncio em [inicio, fim] (no máximo os últimos
    90 dias) e grava no banco (core.gravar_ads). Devolve um resumo.

    A lista de anúncios com aggregation_type=DAILY não diz de qual anúncio é cada linha; por isso o gasto
    diário é pedido anúncio por anúncio (filters[item_id]), só para os que gastaram no período."""
    cli = cli or Cliente(conn, cfg)
    hoje = hoje or datetime.now(BRT).date()
    inicio = max(pd.Timestamp(inicio).date(), hoje - timedelta(days=MAX_DIAS_ADS - 1))
    fim = min(pd.Timestamp(fim).date(), hoje)
    if fim < inicio:
        raise ErroML("O Product Ads só guarda os últimos 90 dias.")
    adv = anunciante(conn, cli)
    datas = {"date_from": f"{inicio:%Y-%m-%d}", "date_to": f"{fim:%Y-%m-%d}"}

    camps = _tentar(conn, LEITURA, "campanhas", lambda c: _paginas(cli, c, {}), adv=adv)
    campanhas = [{"campanha_id": str(c.get("id")), "nome": c.get("name"), "status": c.get("status"),
                  "orcamento": c.get("budget"), "acos_alvo": c.get("acos_target"), "estrategia": c.get("strategy")}
                 for c in camps if c.get("id") is not None]
    if progresso:
        progresso(f"Product Ads: {len(campanhas)} campanha(s)")
    caminho_ads = []
    ads = _tentar(conn, LEITURA, "anuncios",
                  lambda c: caminho_ads.append(c) or _paginas_filtro(cli, c, {**datas, "metrics": METRICAS_ADS},
                                                                     {"filters[statuses]": "active,paused"}), adv=adv)
    caminho_ads = caminho_ads[-1]
    anuncios = [{"item_id": str(a.get("item_id") or a.get("id")),
                 "campanha_id": str(a["campaign_id"]) if a.get("campaign_id") else None,
                 "titulo": a.get("title"), "status": a.get("status"), "preco": a.get("price"),
                 "foto": (a.get("thumbnail") or "").replace("http://", "https://", 1) or None,
                 "_custo": _f((a.get("metrics") or {}).get("cost"))}
                for a in ads if a.get("item_id") or a.get("id")]
    # anúncios fora de campanha e sem gasto não interessam (a conta pode ter milhares de anúncios)
    anuncios = list({a["item_id"]: a for a in anuncios if a["campanha_id"] or a["_custo"] > 0}.values())
    if progresso:
        progresso(f"Product Ads: {len(anuncios)} anúncio(s)")
    diario = []
    com_gasto = [a for a in anuncios if a["_custo"] > 0]
    for i, a in enumerate(com_gasto, 1):
        linhas = _paginas(cli, caminho_ads, {**datas, "metrics": METRICAS_ADS, "aggregation_type": "DAILY",
                                             "filters[item_id]": a["item_id"]})
        dias_item = [_linha_diaria(x, a["item_id"], a["campanha_id"]) for x in linhas]
        if not any(d["dia"] for d in dias_item):
            # o ML não devolveu o dia a dia: espalha o total do período igualmente pelos dias (aproximação)
            n = (fim - inicio).days + 1
            tot = {k: sum(_f(d[k]) for d in dias_item) for k in ("custo", "cliques", "impressoes", "unidades", "receita")}
            if not tot["custo"]:
                tot["custo"] = a["_custo"]
            dias_item = [{"item_id": a["item_id"], "dia": f"{inicio + timedelta(days=k):%Y-%m-%d}", "campanha_id": a["campanha_id"],
                          "custo": tot["custo"] / n, "cliques": 0, "impressoes": 0, "unidades": 0, "receita": tot["receita"] / n,
                          "unidades_organicas": 0} for k in range(n)]
        diario += dias_item
        if progresso and (i % 20 == 0 or i == len(com_gasto)):
            progresso(f"Product Ads: gasto diário de {i} de {len(com_gasto)} anúncios")
    for a in anuncios:
        a.pop("_custo", None)
    diario = [d for d in diario if d["item_id"] and d["dia"]]
    core.gravar_ads(conn, campanhas, anuncios, diario, inicio, fim)
    quando = datetime.now(BRT).strftime("%d/%m/%Y %H:%M")
    core.gravar_config(conn, ADS_ULTIMA, quando)
    return {"campanhas": len(campanhas), "anuncios": len(anuncios), "dias": len({d["dia"] for d in diario}),
            "gasto": round(sum(d["custo"] for d in diario), 2), "inicio": f"{inicio:%Y-%m-%d}", "fim": f"{fim:%Y-%m-%d}"}


def alterar_campanha(conn, cfg, campanha_id, orcamento=None, acos_alvo=None, status=None, cli=None):
    """Muda orçamento diário, ACOS alvo e/ou situação (active/paused) de uma campanha no Mercado Livre."""
    corpo = {k: v for k, v in (("budget", orcamento), ("acos_target", acos_alvo), ("status", status)) if v is not None}
    if not corpo:
        raise ErroML("Nada para alterar.")
    cli = cli or Cliente(conn, cfg)
    _tentar(conn, ESCRITA, "campanha", lambda c: cli.put(c, corpo, headers=V2), id=campanha_id)
    core.atualizar_campanha_local(conn, campanha_id, orcamento=orcamento, acos_alvo=acos_alvo, status=status)
    return corpo


def alterar_anuncio(conn, cfg, item_id, status, cli=None):
    """Pausa (paused) ou ativa (active) a publicidade de um anúncio no Mercado Livre."""
    cli = cli or Cliente(conn, cfg)
    _tentar(conn, ESCRITA, "anuncio", lambda c: cli.put(c, {"status": status}, headers=V2), id=item_id)
    core.atualizar_anuncio_local(conn, item_id, status)
    return {"status": status}
