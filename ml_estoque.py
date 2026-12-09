"""Estoque Pixel x Mercado Livre: anúncios, pedidos, perguntas, avisos (webhooks) e envio do disponível.

Fluxo dos avisos
1. O Mercado Livre avisa o site na Vercel (POST /api/ml/notificacoes). O site só grava o aviso na tabela
   ml_notificacoes e responde 200 na hora (o ML exige resposta rápida) e acorda este servidor.
2. processar_fila() lê os avisos pendentes, consulta o recurso no ML (o aviso só diz o que mudou) e atualiza
   pedidos, perguntas e anúncios. Depois recalcula o disponível e, se o envio estiver ligado, manda ao ML.

O envio do disponível começa DESLIGADO (modo ensaio): o app calcula e mostra o que enviaria. Ele só altera os
anúncios no ML depois que a pessoa liga em Configurações.
"""
import json
from datetime import datetime, timedelta, timezone

import core
import estoque as ep
import ml_api
from ml_api import ErroML

MAX_ENVIOS_POR_VEZ = 60
TOPICOS = ("orders_v2", "orders", "questions", "items", "shipments", "fbm_stock_operations")
CONFERIR_FULL_MIN = 30  # com envio a caminho do Full, confere o recebimento no ML a cada 30 min (pelo cron)


def _seller(conn, cfg):
    t = ml_api.tokens(conn)
    if not t:
        raise ErroML("O app não está conectado ao Mercado Livre.")
    return t.get("user_id") or ml_api.conta(conn, cfg)["id"]


def _get_ou_none(cli, caminho, params=None, headers=None):
    try:
        return cli.get(caminho, params, headers)
    except ErroML as e:
        if str(e).startswith(("Erro 404", "Erro 403", "Erro 410")):
            return None
        raise


# --------------------------------------------------------------------------- anúncios
def _sku_de(obj):
    if obj.get("seller_custom_field"):
        return str(obj["seller_custom_field"]).strip()
    for a in obj.get("attributes") or []:
        if a.get("id") == "SELLER_SKU" and a.get("value_name"):
            return str(a["value_name"]).strip()
    return None


def _saldo_inventario(cli, inv):
    """Disponível no Full de um inventory_id (GET /inventories/{id}/stock/fulfillment). None se o ML não respondeu."""
    if not cli or not inv:
        return None
    try:
        r = _get_ou_none(cli, f"/inventories/{inv}/stock/fulfillment")
    except ErroML:
        return None
    return int(r["available_quantity"]) if r and r.get("available_quantity") is not None else None


def _locais(cli, up_id):
    """Estoque do user_product por local: {"full": qtd no centro do ML ou None, "dep": qtd no endereço do vendedor
    ou None}. None se o ML não respondeu. Resposta do ML: {"locations": [{"type": "meli_facility", "quantity": 5},
    {"type": "selling_address", "quantity": 9}]}."""
    if not cli or not up_id:
        return None
    try:
        r = _get_ou_none(cli, f"/user-products/{up_id}/stock")
    except ErroML:
        return None
    if not r or not isinstance(r.get("locations"), list):
        return None
    full = [x for x in r["locations"] if x.get("type") == "meli_facility"]
    dep = [x for x in r["locations"] if x.get("type") in ("selling_address", "seller_warehouse")]
    soma = lambda xs: sum(int(x.get("quantity") or 0) for x in xs) if xs else None  # noqa: E731
    # local do depósito para o envio: selling_address (Flex) ou seller_warehouse (multi-origem, por loja)
    local = None
    if dep:
        d0 = dep[0]
        local = {"tipo": d0["type"], "store_id": d0.get("store_id"), "network_node_id": d0.get("network_node_id")}
    return {"full": soma(full), "dep": soma(dep), "local": local}


def item_para_anuncios(item, cli=None):
    """Um item do ML vira um anúncio no app; se tiver variações, cada variação vira um anúncio próprio
    (cada uma tem o seu disponível no ML).

    A origem vem do estoque do user_product no ML: local meli_facility = Full, selling_address = depósito do
    vendedor; com os dois, o anúncio é 'misto' (vende pelo Full e pelo depósito). Se o ML não informar os locais,
    vale a logística do item (fulfillment = Full; com a tag self_service_in, Full + Flex = misto). O saldo do Full
    é sempre o do ML (/inventories/{id}/stock/fulfillment ou o local meli_facility)."""
    ship = item.get("shipping") or {}
    full_item = ship.get("logistic_type") == "fulfillment"
    flex = "self_service_in" in (ship.get("tags") or []) or "self_service_in" in (item.get("tags") or [])
    base = {"item_id": item["id"], "titulo": item.get("title") or item["id"],
            "status": item.get("status"), "permalink": item.get("permalink"),
            "thumbnail": (item.get("secure_thumbnail") or item.get("thumbnail") or "").replace("http://", "https://", 1)}

    def origem(obj, qtd):
        inv = obj.get("inventory_id") or (None if obj is item else item.get("inventory_id"))
        up = obj.get("user_product_id") or (None if obj is item else item.get("user_product_id"))
        loc = _locais(cli, up)
        if loc and (loc["full"] is not None or loc["dep"] is not None):
            # o ML lista o centro do Full mesmo para anúncio que nunca mandou nada: só conta com saldo ou logística Full
            q_inv = _saldo_inventario(cli, inv) if loc["full"] is not None else None
            tem_full = loc["full"] is not None and (full_item or (loc["full"] or 0) > 0 or (q_inv or 0) > 0)
            tem_dep = loc["dep"] is not None
            o = "misto" if tem_full and tem_dep else "full" if tem_full else "dep"
            q_full = loc["full"] if q_inv is None else q_inv
            return {"origem": o, "qtd_ml": q_full if tem_full else loc["dep"], "qtd_dep_ml": loc["dep"],
                    "inventory_id": inv, "up_id": up, "dep_local": json.dumps(loc["local"]) if loc["local"] else None}
        if full_item:
            q_full = _saldo_inventario(cli, inv)
            return {"origem": "misto" if flex else "full", "qtd_ml": qtd if q_full is None else q_full,
                    "qtd_dep_ml": None, "inventory_id": inv, "up_id": up}
        return {"origem": "dep", "qtd_ml": qtd, "qtd_dep_ml": qtd, "inventory_id": inv, "up_id": up}

    vs = item.get("variations") or []
    if not vs:
        return [{**base, **origem(item, item.get("available_quantity")), "vendidos": item.get("sold_quantity"),
                 "chave": item["id"], "variacao_id": "",
                 "variacao_nome": None, "sku_ml": _sku_de(item)}]
    out = []
    for v in vs:
        nome = " / ".join(str(a.get("value_name")) for a in v.get("attribute_combinations") or [] if a.get("value_name"))
        out.append({**base, **origem(v, v.get("available_quantity")), "vendidos": v.get("sold_quantity"),
                    "chave": f"{item['id']}-{v['id']}",
                    "variacao_id": str(v["id"]), "variacao_nome": nome or None, "sku_ml": _sku_de(v) or _sku_de(item)})
    return out


def diagnostico_item(conn, cfg, item_id):
    cli = ml_api.Cliente(conn, cfg)
    item = _get_ou_none(cli, f"/items/{item_id}", {"include_attributes": "all"}) or {}

    def resumo(o):
        up, inv = o.get("user_product_id"), o.get("inventory_id")
        return {"id": o.get("id"), "available_quantity": o.get("available_quantity"), "user_product_id": up,
                "inventory_id": inv,
                "locais": _get_ou_none(cli, f"/user-products/{up}/stock") if up else None,
                "full": _get_ou_none(cli, f"/inventories/{inv}/stock/fulfillment") if inv else None}
    return {"item": {**resumo(item), "logistic_type": (item.get("shipping") or {}).get("logistic_type"),
                     "shipping_tags": (item.get("shipping") or {}).get("tags"), "tags": item.get("tags")},
            "variacoes": [resumo(v) for v in item.get("variations") or []],
            "no_app": item_para_anuncios(item, cli) if item else []}


def diagnostico_pedido(conn, cfg, order_id):
    cli = ml_api.Cliente(conn, cfg)
    order = _get_ou_none(cli, f"/orders/{order_id}") or {}
    sid = (order.get("shipping") or {}).get("id")

    def tenta(caminho, headers=None):
        try:
            return cli.get(caminho, None, headers)
        except ErroML as e:
            return {"erro": str(e)[:300]}
    return {"status": order.get("status"), "shipping": order.get("shipping"), "tags": order.get("tags"),
            "envio": tenta(f"/shipments/{sid}") if sid else None,
            "envio_formato_novo": tenta(f"/shipments/{sid}", {"x-format-new": "true"}) if sid else None,
            "lead_time": tenta(f"/shipments/{sid}/lead_time") if sid else None,
            "sla": tenta(f"/shipments/{sid}/sla") if sid else None}


def _gravar_item(conn, item, origem_evento=None, cli=None):
    novos = 0
    for d in item_para_anuncios(item, cli):
        novos += ep.gravar_anuncio_ml(conn, d, origem_evento)
    conn.commit()
    return novos


def atualizar_item(conn, cfg, item_id, origem_evento="webhook ML", cli=None):
    cli = cli or ml_api.Cliente(conn, cfg)
    item = _get_ou_none(cli, f"/items/{item_id}", {"include_attributes": "all"})
    if not item:
        return 0
    return _gravar_item(conn, item, origem_evento, cli)


def _ids_do_vendedor(cli, seller, status):
    ids, scroll = [], None
    while True:
        p = {"search_type": "scan", "limit": 100, "status": status}
        if scroll:
            p["scroll_id"] = scroll
        r = cli.get(f"/users/{seller}/items/search", p)
        res = r.get("results") or []
        ids += res
        scroll = r.get("scroll_id")
        if not res or not scroll:
            break
    return ids


def importar_anuncios(conn, cfg):
    """Traz todos os anúncios ativos e pausados do vendedor. Os novos chegam com sugestão de composição."""
    ep.garantir(conn)
    cli = ml_api.Cliente(conn, cfg)
    seller = _seller(conn, cfg)
    ids = []
    for st in ("active", "paused"):
        ids += _ids_do_vendedor(cli, seller, st)
    ids = list(dict.fromkeys(ids))
    novos, em_lote = 0, True
    for i in range(0, len(ids), 20):
        lote = ids[i:i + 20]
        itens = None
        if em_lote:
            try:
                r = cli.get("/items", {"ids": ",".join(lote), "include_attributes": "all"})
                itens = [x["body"] for x in (r if isinstance(r, list) else [])
                         if x.get("code") == 200 and (x.get("body") or {}).get("id")]
            except ErroML as e:
                # o ML desativou a consulta em lote (/items?ids=) para algumas aplicações: busca um por um
                if not str(e).startswith(("Erro 403", "Erro 400")):
                    raise
                em_lote = False
        if itens is None:
            itens = [x for x in (_get_ou_none(cli, f"/items/{i_}", {"include_attributes": "all"}) for i_ in lote) if x]
        for item in itens:
            novos += _gravar_item(conn, item, cli=cli)
    if not ep.config(conn, "ep_inicio"):
        core.gravar_config(conn, "ep_inicio", ep.agora())
    if novos:
        ep.evento(conn, "importados", f"{novos} anúncio(s) importados do Mercado Livre", {"n": novos}, "API ML")
        conn.commit()
    return {"anuncios": len(ids), "novos": novos}


# --------------------------------------------------------------------------- pedidos
ENVIADO = ("shipped", "delivered", "not_delivered")
# pronto para envio, mas já saiu das mãos do vendedor (entregue na agência ou coletado)
JA_DESPACHADO = ("in_hub", "dropped_off", "picked_up", "in_transit", "authorized_by_carrier")


def etapa_do_pedido(order, ship):
    if order.get("status") in ("cancelled", "invalid"):
        return "cancelada"
    if not ship:
        return "venda"
    st, sub = ship.get("status"), ship.get("substatus")
    full = ship.get("logistic_type") == "fulfillment"
    if st == "cancelled":
        return "cancelada"
    if st in ENVIADO or (st == "ready_to_ship" and sub in JA_DESPACHADO):
        return "env"
    if full:
        return "venda"
    if st == "ready_to_ship":
        return "nf" if sub == "invoice_pending" else "sep"
    return "venda"


def _data_limite(ship):
    for caminho in (("shipping_option", "estimated_handling_limit", "date"),
                    ("lead_time", "estimated_handling_limit", "date"), ("estimated_handling_limit", "date")):
        v = ship
        for k in caminho:
            v = (v or {}).get(k) if isinstance(v, dict) else None
        if v:
            return v
    return None


def _limite(conn, cli, ship, sid):
    """Prazo de despacho do envio. Primeiro o SLA do ML (/shipments/{id}/sla, expected_date: é o "despachar até"
    do Seller Center, já com o horário de corte); se não vier, o estimated_handling_limit."""
    if ship and sid:
        sla = _get_ou_none(cli, f"/shipments/{sid}/sla") or {}
        if sla.get("expected_date"):
            try:
                return ep.iso(sla["expected_date"])
            except ValueError:
                pass
    return _limite_handling(conn, cli, ship, sid)


def _limite_handling(conn, cli, ship, sid):
    """Prazo de despacho que o ML dá ao vendedor (estimated_handling_limit). No formato novo do /shipments ele só
    vem em /shipments/{id}/lead_time. O ML considera só a data: se vier meia-noite, o prazo é o horário de coleta
    das Configurações nesse dia (ou 23:59 sem horário configurado)."""
    if not ship:
        return None
    v = _data_limite(ship)
    if not v and sid:
        v = _data_limite(_get_ou_none(cli, f"/shipments/{sid}/lead_time") or {})
    if not v:
        return None
    try:
        local = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    if local.tzinfo is None:
        local = local.replace(tzinfo=ep.BRT)
    local = local.astimezone(ep.BRT)
    if (local.hour, local.minute) == (0, 0):
        corte = ep.config(conn, "ep_corte_ml", "") or ""
        h, m = map(int, corte.split(":")) if len(corte) == 5 and corte[2] == ":" else (23, 59)
        local = local.replace(hour=h, minute=m, second=0, microsecond=0)
    return ep.iso(local)


def processar_pedido(conn, cfg, order_id, origem="webhook ML", cli=None, forcar=False, order=None):
    """Lê o pedido (e o envio) no ML e atualiza o app. Pedidos criados antes do início do app são ignorados,
    a não ser em 'forcar' (pedidos abertos trazidos na importação inicial)."""
    cli = cli or ml_api.Cliente(conn, cfg)
    order = order or _get_ou_none(cli, f"/orders/{order_id}")
    if not order:
        return 0
    criado = ep.iso(order.get("date_created")) or ep.agora()
    inicio = ep.config(conn, "ep_inicio")
    sid = (order.get("shipping") or {}).get("id")
    ship = _get_ou_none(cli, f"/shipments/{sid}") if sid else None
    if sid and not ship:
        ship = _get_ou_none(cli, f"/shipments/{sid}", None, {"x-format-new": "true"})
    if ship and not ship.get("logistic_type"):
        ship["logistic_type"] = (ship.get("logistic") or {}).get("type")
    etapa = etapa_do_pedido(order, ship)
    novos = 0
    for it in order.get("order_items") or []:
        item = it.get("item") or {}
        if not item.get("id"):
            continue
        chave = f"{item['id']}-{item['variation_id']}" if item.get("variation_id") else item["id"]
        existe = ep._uma(conn, "SELECT etapa FROM ep_pedidos WHERE conta_id=? AND id=? AND chave=?",
                         (conn.conta, str(order["id"]), chave))
        if not existe and not forcar and (not inicio or criado < inicio):
            continue  # venda de antes do app começar a contar o estoque
        if not existe and forcar and etapa in ("env", "cancelada"):
            continue  # na importação inicial só entram os pedidos ainda não enviados
        if not ep._uma(conn, "SELECT chave FROM ep_anuncios WHERE conta_id=? AND chave=?", (conn.conta, chave)):
            atualizar_item(conn, cfg, item["id"], origem, cli)
        a = ep._uma(conn, "SELECT origem FROM ep_anuncios WHERE conta_id=? AND chave=?", (conn.conta, chave))
        # venda pelo Full: o ML separa e envia; não mexe no depósito. Sem o envio, vale a origem do anúncio
        full = (ship or {}).get("logistic_type") == "fulfillment" if ship else (a or {}).get("origem") == "full"
        novos += ep.gravar_pedido(conn, {
            "id": str(order["id"]), "chave": chave, "qtd": int(it.get("quantity") or 1), "titulo": item.get("title"),
            "valor": round(float(it.get("unit_price") or 0) * int(it.get("quantity") or 1), 2) or None,
            "criado_em": criado, "full_ml": full, "ml_status": order.get("status"), "envio_id": str(sid) if sid else None,
            "envio_status": (ship or {}).get("status"), "envio_substatus": (ship or {}).get("substatus"),
            "limite_em": None if full else _limite(conn, cli, ship, sid), "etapa": etapa}, origem)
        if etapa == "env" and not full:
            _gravar_despacho(conn, str(order["id"]), chave, ship)
        if full and not existe:
            atualizar_item(conn, cfg, item["id"], None, cli)  # o saldo do Full muda com a venda; o número vem do ML
    return novos


def pedidos_recentes(conn, cfg, dias=2, forcar=False, cli=None):
    cli = cli or ml_api.Cliente(conn, cfg)
    seller = _seller(conn, cfg)
    desde = (datetime.now(timezone.utc) - timedelta(days=dias)).strftime("%Y-%m-%dT%H:%M:%S.000-00:00")
    n, offset = 0, 0
    while True:
        r = cli.get("/orders/search", {"seller": seller, "order.date_created.from": desde, "sort": "date_desc",
                                       "limit": 50, "offset": offset})
        res = r.get("results") or []
        for o in res:
            n += processar_pedido(conn, cfg, o["id"], "API ML", cli, forcar=forcar, order=o)
        offset += len(res)
        if not res or offset >= (r.get("paging") or {}).get("total", 0) or offset >= 500:
            break
    return n


def _data_despacho(ship):
    """Quando o pedido saiu das mãos do vendedor, pelo histórico do envio no ML (entregue na agência, coletado
    ou enviado). None se o ML não informar."""
    datas = []
    for h in (ship or {}).get("substatus_history") or []:
        if h.get("substatus") in JA_DESPACHADO or h.get("status") in ENVIADO:
            datas.append(h.get("date"))
    datas.append(((ship or {}).get("status_history") or {}).get("date_shipped"))
    datas = [ep.iso(d) for d in datas if d]
    return min(datas) if datas else None


def _gravar_despacho(conn, oid, chave, ship):
    """Grava a data real de despacho e refaz a marca de atraso com o prazo certo (corrige pedidos que o app só
    soube depois que saíram, ou que foram marcados com um prazo errado)."""
    quando = _data_despacho(ship)
    if not quando:
        return
    o = ep._uma(conn, "SELECT limite_em FROM ep_pedidos WHERE conta_id=? AND id=? AND chave=?", (conn.conta, oid, chave))
    if not o:
        return
    atrasado = 1 if o["limite_em"] and quando > o["limite_em"] else 0
    conn.execute("UPDATE ep_pedidos SET enviado_em=?, atrasado=? WHERE conta_id=? AND id=? AND chave=?",
                 (quando, atrasado, conn.conta, oid, chave))
    conn.commit()


def revisar_abertos(conn, cfg, cli=None, limite=80):
    """Relê no ML os pedidos ainda não enviados (corrige prazo e etapa de pedidos gravados antes)."""
    cli = cli or ml_api.Cliente(conn, cfg)
    ids = [r["id"] for r in ep._linhas(conn, "SELECT DISTINCT id FROM ep_pedidos WHERE conta_id=? AND full_ml=0 "
                                             "AND (etapa IN ('venda','nf','sep') OR (etapa='env' AND atrasado=1 AND criado_em>=?)) LIMIT ?",
                    (conn.conta, ep.iso(datetime.now(timezone.utc) - timedelta(days=15)), int(limite)))]
    for oid in ids:
        processar_pedido(conn, cfg, oid, "API ML", cli)
    return len(ids)


# --------------------------------------------------------------------------- perguntas
def _pergunta(q):
    ans = q.get("answer") or {}
    return {"id": str(q["id"]), "item_id": q.get("item_id"), "texto": q.get("text"),
            "criado_em": ep.iso(q.get("date_created")), "status": q.get("status"),
            "resposta": ans.get("text"), "respondida_em": ep.iso(ans.get("date_created")) if ans.get("date_created") else None}


def processar_pergunta(conn, cfg, qid, origem="webhook ML", cli=None):
    cli = cli or ml_api.Cliente(conn, cfg)
    q = _get_ou_none(cli, f"/questions/{qid}", {"api_version": 4})
    if not q or q.get("status") in ("DELETED", "BANNED", "DISABLED"):
        ep.apagar_pergunta(conn, qid)
        return
    ep.gravar_pergunta(conn, _pergunta(q), origem)


def perguntas_abertas(conn, cfg, cli=None):
    cli = cli or ml_api.Cliente(conn, cfg)
    seller = _seller(conn, cfg)
    vistas, offset = set(), 0
    while True:
        r = cli.get("/questions/search", {"seller_id": seller, "status": "UNANSWERED", "api_version": 4,
                                          "limit": 50, "offset": offset, "sort_fields": "date_created", "sort_types": "DESC"})
        qs = r.get("questions") or []
        for q in qs:
            vistas.add(str(q["id"]))
            ep.gravar_pergunta(conn, _pergunta(q), "API ML")
        offset += len(qs)
        if not qs or offset >= r.get("total", 0) or offset >= 500:
            break
    # as que o app achava abertas e não vieram: foram respondidas ou apagadas fora do app
    for q in ep._linhas(conn, "SELECT id FROM ep_perguntas WHERE conta_id=? AND status='UNANSWERED'", (conn.conta,)):
        if q["id"] not in vistas:
            processar_pergunta(conn, cfg, q["id"], "API ML", cli)
    return len(vistas)


def responder(conn, cfg, qid, texto):
    texto = (texto or "").strip()
    if not texto:
        raise ep.ErroEstoque("Escreva a resposta antes de enviar")
    if len(texto) > 2000:
        raise ep.ErroEstoque("A resposta pode ter no máximo 2000 caracteres")
    ml_api.Cliente(conn, cfg).post("/answers", {"question_id": int(qid), "text": texto})
    ep.marcar_respondida_app(conn, qid, texto)


# --------------------------------------------------------------------------- envio do disponível
def enviar_disponivel(conn, cfg, limite=MAX_ENVIOS_POR_VEZ):
    """Manda ao ML o disponível calculado dos anúncios que mudaram. Só com o envio ligado."""
    if not cfg or not ep.sync_ativo(conn) or not ml_api.tokens(conn):
        return {"enviados": [], "erros": [], "faltam": 0}
    pend = ep.pendentes_envio(conn)
    cli = ml_api.Cliente(conn, cfg)
    enviados, erros, feitos = [], [], 0
    # anúncio misto (Full + depósito): só a parte do depósito, no local selling_address do user_product
    pelo_up = [x for x in pend if x["origem"] == "misto" or (x.get("up_id") and x.get("dep_local"))]
    for a in pelo_up:
        if feitos >= limite:
            break
        feitos += 1
        try:
            if not a.get("up_id"):
                raise ErroML("anúncio sem user_product_id no ML; importe os anúncios de novo")
            atual, versao = cli.get_versao(f"/user-products/{a['up_id']}/stock")
            locs = [x for x in (atual or {}).get("locations") or [] if x.get("type") in ("selling_address", "seller_warehouse")]
            h = {"x-version": str(versao)} if versao else None
            if locs and locs[0]["type"] == "seller_warehouse":
                # multi-origem: a parte do depósito vai para a primeira loja; as outras ficam como estão
                corpo = [{"store_id": x.get("store_id"), "network_node_id": x.get("network_node_id"),
                          "quantity": int(a["calculado"]) if i == 0 else int(x.get("quantity") or 0)}
                         for i, x in enumerate(locs)]
                cli.put(f"/user-products/{a['up_id']}/stock/type/seller_warehouse", {"locations": corpo}, headers=h)
            else:
                cli.put(f"/user-products/{a['up_id']}/stock/type/selling_address", {"quantity": int(a["calculado"])},
                        headers=h)
            conn.execute("UPDATE ep_anuncios SET enviado=?, enviado_em=?, erro_envio=NULL, qtd_dep_ml=? WHERE conta_id=? "
                         "AND chave=?", (a["calculado"], ep.agora(), a["calculado"], conn.conta, a["chave"]))
            enviados.append(f"{a['chave']} = {a['calculado']} no depósito")
        except ErroML as e:
            conn.execute("UPDATE ep_anuncios SET erro_envio=? WHERE conta_id=? AND chave=?", (str(e)[:300], conn.conta, a["chave"]))
            erros.append(a["chave"])
        conn.commit()
    ja = {a["chave"] for a in pelo_up}
    por_item = {}
    for a in pend:
        if a["origem"] == "dep" and a["chave"] not in ja:
            por_item.setdefault(a["item_id"], []).append(a)
    todos = {a["chave"]: a for a in ep.anuncios(conn)}
    for item_id, lista in por_item.items():
        if feitos >= limite:
            break
        feitos += 1
        try:
            if any(a["variacao_id"] for a in lista):
                item = cli.get(f"/items/{item_id}")
                vs = []
                for v in item.get("variations") or []:
                    a = todos.get(f"{item_id}-{v['id']}")
                    q = (a["calculado"] if a and a["comp"] and a["origem"] == "dep" and a["calculado"] is not None
                         else v.get("available_quantity", 0))
                    vs.append({"id": v["id"], "available_quantity": int(q)})
                cli.put(f"/items/{item_id}", {"variations": vs})
            else:
                cli.put(f"/items/{item_id}", {"available_quantity": int(lista[0]["calculado"])})
            for a in lista:
                conn.execute("UPDATE ep_anuncios SET enviado=?, enviado_em=?, erro_envio=NULL, qtd_ml=?, qtd_dep_ml=? "
                             "WHERE conta_id=? AND chave=?",
                             (a["calculado"], ep.agora(), a["calculado"], a["calculado"], conn.conta, a["chave"]))
                enviados.append(f"{a['chave']} = {a['calculado']}")
        except ErroML as e:
            for a in lista:
                conn.execute("UPDATE ep_anuncios SET erro_envio=? WHERE conta_id=? AND chave=?",
                             (str(e)[:300], conn.conta, a["chave"]))
                erros.append(a["chave"])
        conn.commit()
    if enviados:
        ep.evento(conn, "sync", "Disponível enviado ao Mercado Livre: " + ", ".join(enviados[:12])
                  + (f" e mais {len(enviados) - 12}" if len(enviados) > 12 else ""), {"ch": "ml", "n": len(enviados)}, "sync")
    if erros:
        ep.evento(conn, "erro_sync", f"O Mercado Livre recusou o disponível de {len(erros)} anúncio(s): "
                  + ", ".join(erros[:6]), {"chaves": erros}, "sync")
    conn.commit()
    return {"enviados": enviados, "erros": erros, "faltam": max(0, len(por_item) - feitos)}


def depois(conn, cfg, causa=None):
    """Depois de qualquer mudança: recalcula o disponível e envia ao ML o que mudou (se ligado)."""
    mud = ep.recalcular(conn, causa)
    conn.commit()
    r = enviar_disponivel(conn, cfg) if cfg else {"enviados": [], "erros": [], "faltam": 0}
    return {"mudancas": mud, **r}


# --------------------------------------------------------------------------- fila de avisos
def _contas_por_usuario_ml(conn):
    out = {}
    for r in ep._linhas(conn, "SELECT conta_id, valor FROM config WHERE chave=?", (ml_api.TOKENS,)):
        try:
            uid = json.loads(r["valor"]).get("user_id")
        except (TypeError, ValueError):
            uid = None
        if uid:
            out[str(uid)] = int(r["conta_id"])
    return out


def _na_conta(conn, conta):
    c = core.Banco(url=conn.url, path=conn.path, conta=conta, con=conn.con)
    c.versao_tabelas = core.VERSAO_TABELAS
    c.versao_estoque = ep.VERSAO
    return c


def processar_fila(conn, cfg, so_conta=None, limite=60):
    """Processa os avisos pendentes do ML. Com 'so_conta', só os da conta indicada."""
    ep.garantir(conn)
    if conn.pg:
        cur = conn.con.cursor()
        cur.execute("SELECT pg_try_advisory_lock(990001)")
        if not cur.fetchone()[0]:
            conn.con.commit()
            return {"processados": 0, "ocupado": True}
        conn.con.commit()
    try:
        return _processar_fila(conn, cfg, so_conta, limite)
    finally:
        if conn.pg:
            conn.execute("SELECT pg_advisory_unlock(990001)")
            conn.con.commit()


def _processar_fila(conn, cfg, so_conta, limite):
    contas = _contas_por_usuario_ml(conn)
    pend = ep._linhas(conn, "SELECT id, ml_user_id, topico, recurso FROM ml_notificacoes WHERE processado_em IS NULL "
                            "AND tentativas < 5 ORDER BY id LIMIT ?", (int(limite) * 4,))
    feitos, vistos = 0, set()
    por_conta = {}
    for n in pend:
        conta = contas.get(str(n["ml_user_id"]))
        if conta is None:
            conn.execute("UPDATE ml_notificacoes SET processado_em=?, erro=? WHERE id=?",
                         (ep.agora(), "usuário do ML sem conta conectada", n["id"]))
            continue
        if so_conta is not None and conta != int(so_conta):
            continue
        por_conta.setdefault(conta, []).append(n)
    conn.commit()
    for conta, lista in por_conta.items():
        c = _na_conta(conn, conta)
        cli = ml_api.Cliente(c, cfg)
        for n in lista[:limite]:
            chave = (n["topico"], n["recurso"])
            try:
                if chave not in vistos:
                    vistos.add(chave)
                    _tratar(c, cfg, cli, n["topico"] or "", n["recurso"] or "")
                c.execute("UPDATE ml_notificacoes SET processado_em=?, erro=NULL WHERE id=?", (ep.agora(), n["id"]))
                feitos += 1
            except Exception as e:  # noqa: BLE001 - um aviso com problema não trava a fila
                try:
                    c.con.rollback()
                except Exception:
                    pass
                c.execute("UPDATE ml_notificacoes SET tentativas=tentativas+1, erro=? WHERE id=?", (str(e)[:300], n["id"]))
            c.commit()
        depois(c, cfg)
    # com envio a caminho do Full, confere o recebimento no ML de tempos em tempos (cobre aviso perdido)
    for conta in set(contas.values()):
        if so_conta is not None and conta != int(so_conta):
            continue
        c = _na_conta(conn, conta)
        ult = ep.config(c, "ep_full_conferido_em")
        if ult and ep.iso(ult) > ep.iso(datetime.now(timezone.utc) - timedelta(minutes=CONFERIR_FULL_MIN)):
            continue
        if not ep._uma(c, "SELECT id FROM ep_envios_full WHERE conta_id=? AND status IN ('prep','transito')", (c.conta,)):
            continue
        try:
            conferir_full(c, cfg)
        except Exception:  # noqa: BLE001 - a conferência do Full não pode travar a fila
            try:
                c.con.rollback()
            except Exception:
                pass
    # limpeza: avisos já processados há mais de 7 dias
    conn.execute("DELETE FROM ml_notificacoes WHERE processado_em IS NOT NULL AND processado_em < ?",
                 (ep.iso(datetime.now(timezone.utc) - timedelta(days=7)),))
    conn.commit()
    return {"processados": feitos}


def _tratar(conn, cfg, cli, topico, recurso):
    rid = recurso.rstrip("/").split("/")[-1].split("?")[0]
    if topico in ("orders_v2", "orders"):
        processar_pedido(conn, cfg, rid, "webhook ML", cli)
    elif topico == "questions":
        processar_pergunta(conn, cfg, rid, "webhook ML", cli)
    elif topico == "items":
        atualizar_item(conn, cfg, rid, "webhook ML", cli)
    elif topico.startswith("fbm"):
        conferir_full(conn, cfg, cli)
    elif topico == "shipments":
        pedidos = ep._linhas(conn, "SELECT DISTINCT id FROM ep_pedidos WHERE conta_id=? AND envio_id=?", (conn.conta, rid))
        if pedidos:
            for p in pedidos:
                processar_pedido(conn, cfg, p["id"], "webhook ML", cli)
        else:
            s = _get_ou_none(cli, f"/shipments/{rid}")
            if s and s.get("order_id"):
                processar_pedido(conn, cfg, s["order_id"], "webhook ML", cli)


def _operacoes_recebimento(cli, seller, inv, desde):
    """Recebimentos (INBOUND_RECEPTION) de um inventory_id desde 'desde' (o ML guarda 60 dias)."""
    lim = datetime.now(timezone.utc) - timedelta(days=59)
    ini = max(datetime.fromisoformat(desde.replace("Z", "+00:00")) - timedelta(days=1), lim)
    p = {"seller_id": seller, "inventory_id": inv, "type": "INBOUND_RECEPTION",
         "date_from": ini.strftime("%Y-%m-%d"),
         "date_to": (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")}
    ops = []
    for _ in range(10):
        r = _get_ou_none(cli, "/stock/fulfillment/operations/search", p) or {}
        res = r.get("results") or []
        ops += [o for o in res if str(o.get("type", "")).upper() == "INBOUND_RECEPTION"]
        scroll = (r.get("paging") or {}).get("scroll") or r.get("scroll")
        if not res or not scroll:
            break
        p = {**p, "scroll": scroll}
    return ops


def _inbound(op):
    for ref in op.get("external_references") or []:
        if ref.get("type") == "inbound_id":
            return str(ref.get("value"))
    return None


def conferir_full(conn, cfg, cli=None):
    """Atualiza o saldo do Full de cada anúncio Full pelo ML e marca como recebidos os envios que o ML já
    registrou no centro dele (com a quantidade que o ML contou)."""
    cli = cli or ml_api.Cliente(conn, cfg)
    seller = _seller(conn, cfg)
    anuncs = {a["chave"]: a for a in ep.anuncios(conn) if ep.no_full(a)}
    for a in anuncs.values():
        q = _saldo_inventario(cli, a.get("inventory_id"))
        if q is not None and q != a.get("qtd_ml"):
            ep.atualizar_qtd_full(conn, a["chave"], q)
    recebidos = 0
    transito = ep._linhas(conn, "SELECT id, chave, qtd, criado_em, inbound_id FROM ep_envios_full WHERE conta_id=? "
                                "AND status IN ('prep','transito') ORDER BY id", (conn.conta,))
    usados = {r["inbound_id"] for r in ep._linhas(conn, "SELECT inbound_id FROM ep_envios_full WHERE conta_id=? "
                                                        "AND inbound_id IS NOT NULL", (conn.conta,))}
    por_chave = {}
    for e in transito:
        por_chave.setdefault(e["chave"], []).append(e)
    for chave, envios in por_chave.items():
        inv = (anuncs.get(chave) or {}).get("inventory_id")
        if not inv:
            continue
        grupos = {}
        for op in _operacoes_recebimento(cli, seller, inv, envios[0]["criado_em"]):
            k = _inbound(op) or f"op-{op.get('id')}"
            g = grupos.setdefault(k, {"q": 0, "quando": op.get("date_created") or ""})
            det = op.get("detail") or {}
            g["q"] += int(det.get("available_quantity") or 0) + int(det.get("not_available_quantity") or 0)
            g["quando"] = min(g["quando"], op.get("date_created") or g["quando"])
        livres = sorted(((k, g) for k, g in grupos.items() if k not in usados), key=lambda x: x[1]["quando"])
        for e in envios:
            par = next(((k, g) for k, g in livres if (ep.iso(g["quando"]) or "") >= e["criado_em"][:10]), None)
            if not par:
                break
            livres.remove(par)
            usados.add(par[0])
            ep.receber_envio_full(conn, e["id"], par[1]["q"], par[0])
            recebidos += 1
    core.gravar_config(conn, "ep_full_conferido_em", ep.agora())
    return {"recebidos": recebidos}


def gravar_aviso(conn, corpo):
    """Grava um aviso do ML na fila (usado quando o aviso chega direto neste servidor)."""
    ep.garantir(conn)
    if (corpo.get("topic") or "") not in TOPICOS:
        return False
    conn.execute("INSERT INTO ml_notificacoes(recebido_em, ml_user_id, topico, recurso) VALUES (?,?,?,?)",
                 (ep.agora(), str(corpo.get("user_id") or ""), corpo.get("topic"), str(corpo.get("resource") or "")[:300]))
    conn.commit()
    return True


def novidades(conn, cfg, dias=2):
    """Botão 'Buscar novidades no ML': confere pedidos e perguntas recentes direto na API (cobre avisos perdidos)."""
    ep.garantir(conn)
    cli = ml_api.Cliente(conn, cfg)
    if not ep.config(conn, "ep_inicio"):
        core.gravar_config(conn, "ep_inicio", ep.agora())
    n = pedidos_recentes(conn, cfg, dias, cli=cli)
    q = perguntas_abertas(conn, cfg, cli)
    revisar_abertos(conn, cfg, cli)
    f = conferir_full(conn, cfg, cli)
    return {"pedidos_novos": n, "perguntas_abertas": q, "full_recebidos": f["recebidos"]}
