"""Estoque Pixel: estoque por SKU base, prateleiras por depósito, anúncios com composição, pedidos e Full.

Regras do domínio
- O estoque é contado por SKU base (produto físico), nunca por anúncio.
- Cada prateleira guarda um produto só; um produto tem no máximo uma prateleira por depósito.
- Cada anúncio tem uma composição: lista de (SKU, unidades por venda). Ex.: kit de 2 potes = 2× POTE-500.
- Disponível do anúncio (depósito próprio) = menor valor de floor(livre do SKU ÷ unidades por venda),
  em que livre = soma das prateleiras de todos os depósitos − unidades reservadas por pedidos abertos.
- Origem do anúncio (vem do ML): 'dep' (só depósito), 'full' (só Full) ou 'misto' (Full + depósito ao mesmo tempo).
  No Full o saldo é o que o próprio Mercado Livre informa (contado por anúncio); a parte do depósito é calculada
  pela composição. Disponível do misto = Full (ML) + depósito (calculado); ao ML o app só envia a parte do depósito.
- Fluxo do pedido: venda → aguardando NF → em separação → enviado. O estoque é reservado na venda e
  baixado das prateleiras quando o pedido entra em separação.

Funciona em SQLite (testes) e Postgres (Neon) pela mesma camada core.Banco (SQL com '?').
Horários gravados em UTC, ISO 8601 (2026-12-09T10:30:00Z); o site mostra no fuso do navegador.
"""
import json
import math
import random
import re
import unicodedata
from datetime import datetime, timedelta, timezone

import core

VERSAO = 8
BRT = timezone(timedelta(hours=-3))
ETAPAS = ("venda", "nf", "sep", "env")
ABERTAS = ("venda", "nf")          # reservam estoque
CORES = ["#5aa9e6", "#f6c26b", "#e86ba7", "#7bd389", "#6be0c8", "#c08cf0", "#f08a5d", "#a0c4ff",
         "#ffd166", "#ef476f", "#06d6a0", "#b8f2e6"]


class ErroEstoque(Exception):
    pass


# --------------------------------------------------------------------------- tabelas
def _schema(pg):
    pk = "BIGSERIAL PRIMARY KEY" if pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    c = "BIGINT NOT NULL" if pg else "INTEGER NOT NULL"
    return [
        f"CREATE TABLE IF NOT EXISTS ep_depositos(id {pk}, conta_id {c}, nome TEXT NOT NULL, endereco TEXT, "
        "criado_em TEXT NOT NULL)",
        f"CREATE TABLE IF NOT EXISTS ep_produtos(conta_id {c}, sku TEXT NOT NULL, nome TEXT NOT NULL, cor TEXT, "
        "criado_em TEXT NOT NULL, PRIMARY KEY(conta_id, sku))",
        f"CREATE TABLE IF NOT EXISTS ep_prateleiras(id {pk}, conta_id {c}, deposito_id {c}, codigo TEXT NOT NULL, "
        "sku TEXT NOT NULL, saldo INTEGER NOT NULL DEFAULT 0, "
        "CONSTRAINT ep_prat_cod UNIQUE(conta_id, deposito_id, codigo), "
        "CONSTRAINT ep_prat_sku UNIQUE(conta_id, deposito_id, sku))",
        # chave = id do anúncio (MLB123) ou id + '-' + id da variação (MLB123-456)
        f"CREATE TABLE IF NOT EXISTS ep_anuncios(conta_id {c}, chave TEXT NOT NULL, item_id TEXT NOT NULL, "
        "variacao_id TEXT NOT NULL DEFAULT '', titulo TEXT, variacao_nome TEXT, sku_ml TEXT, "
        "origem TEXT NOT NULL DEFAULT 'dep', status TEXT, qtd_ml INTEGER, composicao TEXT NOT NULL DEFAULT '[]', "
        "sugestao TEXT, confianca TEXT, novo INTEGER NOT NULL DEFAULT 0, chegou_em TEXT, "
        "calculado INTEGER, enviado INTEGER, enviado_em TEXT, erro_envio TEXT, alerta TEXT NOT NULL DEFAULT '', "
        "thumbnail TEXT, permalink TEXT, atualizado_em TEXT, PRIMARY KEY(conta_id, chave))",
        f"CREATE TABLE IF NOT EXISTS ep_pedidos(conta_id {c}, id TEXT NOT NULL, chave TEXT NOT NULL, "
        "qtd INTEGER NOT NULL DEFAULT 1, titulo TEXT, etapa TEXT NOT NULL, full_ml INTEGER NOT NULL DEFAULT 0, "
        "criado_em TEXT NOT NULL, limite_em TEXT, nf_em TEXT, sep_em TEXT, enviado_em TEXT, picks TEXT, "
        "ml_status TEXT, envio_id TEXT, envio_status TEXT, envio_substatus TEXT, atrasado INTEGER NOT NULL DEFAULT 0, "
        "atualizado_em TEXT, PRIMARY KEY(conta_id, id, chave))",
        f"CREATE TABLE IF NOT EXISTS ep_movimentos(id {pk}, conta_id {c}, quando TEXT NOT NULL, tipo TEXT NOT NULL, "
        "sku TEXT NOT NULL, de TEXT, para TEXT, qtd INTEGER NOT NULL, ref TEXT)",
        f"CREATE TABLE IF NOT EXISTS ep_envios_full(id {pk}, conta_id {c}, chave TEXT NOT NULL, qtd INTEGER NOT NULL, "
        "status TEXT NOT NULL, criado_em TEXT NOT NULL, despachado_em TEXT, recebido_em TEXT, picks TEXT)",
        f"CREATE TABLE IF NOT EXISTS ep_perguntas(conta_id {c}, id TEXT NOT NULL, item_id TEXT, texto TEXT, "
        "criado_em TEXT, status TEXT, resposta TEXT, respondida_em TEXT, via TEXT, PRIMARY KEY(conta_id, id))",
        f"CREATE TABLE IF NOT EXISTS ep_eventos(id {pk}, conta_id {c}, quando TEXT NOT NULL, tipo TEXT NOT NULL, "
        "origem TEXT, texto TEXT, dados TEXT)",
        # fila de avisos (webhooks) do Mercado Livre: o site na Vercel grava, o servidor processa
        f"CREATE TABLE IF NOT EXISTS ml_notificacoes(id {pk}, recebido_em TEXT NOT NULL, ml_user_id TEXT, "
        "topico TEXT, recurso TEXT, processado_em TEXT, tentativas INTEGER NOT NULL DEFAULT 0, erro TEXT)",
        "CREATE INDEX IF NOT EXISTS ep_eventos_conta_idx ON ep_eventos(conta_id, id)",
        "CREATE INDEX IF NOT EXISTS ep_pedidos_etapa_idx ON ep_pedidos(conta_id, etapa)",
        "CREATE INDEX IF NOT EXISTS ml_notif_pend_idx ON ml_notificacoes(processado_em)",
    ]


# colunas que chegaram depois da primeira versão (tabela, coluna, tipo)
_COLUNAS_NOVAS = [("ep_anuncios", "inventory_id", "TEXT"), ("ep_envios_full", "recebido_qtd", "INTEGER"),
                  ("ep_envios_full", "inbound_id", "TEXT"), ("ep_anuncios", "up_id", "TEXT"),
                  ("ep_anuncios", "qtd_dep_ml", "INTEGER"), ("ep_anuncios", "vendidos", "INTEGER"),
                  ("ep_anuncios", "dep_local", "TEXT"), ("ep_depositos", "layout", "TEXT"), ("ep_pedidos", "valor", "REAL"),
                  ("ep_prateleiras", "un_caixa", "INTEGER")]


def garantir(conn):
    """Cria as tabelas do Estoque Pixel se esta conexão ainda não fez isso nesta versão."""
    if getattr(conn, "versao_estoque", None) == VERSAO:
        return conn
    if conn.pg:
        cur = conn.con.cursor()
        cur.execute("SELECT pg_advisory_xact_lock(434343)")
        for s in _schema(True):
            cur.execute(s)
        for t, col, tipo in _COLUNAS_NOVAS:
            cur.execute(f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS {col} {tipo}")
        conn.con.commit()
    else:
        for s in _schema(False):
            conn.con.execute(s)
        for t, col, tipo in _COLUNAS_NOVAS:
            if col not in {r[1] for r in conn.con.execute(f"PRAGMA table_info({t})").fetchall()}:
                conn.con.execute(f"ALTER TABLE {t} ADD COLUMN {col} {tipo}")
        conn.con.commit()
    conn.versao_estoque = VERSAO
    return conn


# --------------------------------------------------------------------------- utilidades
def agora():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def iso(dt):
    """datetime (com fuso) ou texto ISO do ML -> texto UTC padrão."""
    if dt is None or dt == "":
        return None
    if isinstance(dt, str):
        dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def _linhas(conn, sql, params=()):
    cur = conn.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _uma(conn, sql, params=()):
    r = _linhas(conn, sql, params)
    return r[0] if r else None


def _travar(conn):
    """Uma alteração de estoque por vez em cada conta (site e avisos do ML podem chegar juntos)."""
    if conn.pg:
        conn.execute("SELECT pg_advisory_xact_lock(?)", (880000 + int(conn.conta),))


def _j(s, padrao=None):
    if s in (None, ""):
        return padrao
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return padrao


def norm(s):
    return unicodedata.normalize("NFD", str(s or "").lower()).encode("ascii", "ignore").decode()


def endereco(dep_id, codigo):
    return f"{dep_id}/{codigo}"


def config(conn, chave, padrao=None):
    v = core.ler_config(conn, chave)
    return padrao if v is None else v


def sync_ativo(conn):
    return config(conn, "ep_sync_ativo") == "1"


def evento(conn, tipo, texto, dados=None, origem="app"):
    conn.execute("INSERT INTO ep_eventos(conta_id, quando, tipo, origem, texto, dados) VALUES (?,?,?,?,?,?)",
                 (conn.conta, agora(), tipo, origem, texto, json.dumps(dados or {}, ensure_ascii=False)))


def _mov(conn, tipo, sku, de, para, qtd, ref):
    conn.execute("INSERT INTO ep_movimentos(conta_id, quando, tipo, sku, de, para, qtd, ref) VALUES (?,?,?,?,?,?,?,?)",
                 (conn.conta, agora(), tipo, sku, de, para, int(qtd), ref))


# --------------------------------------------------------------------------- leitura do estoque
def depositos(conn):
    out = _linhas(conn, "SELECT id, nome, endereco, layout FROM ep_depositos WHERE conta_id=? ORDER BY id", (conn.conta,))
    for d in out:
        d["layout"] = _j(d["layout"], {}) or {}
    return out


def produtos(conn):
    return _linhas(conn, "SELECT sku, nome, cor FROM ep_produtos WHERE conta_id=? ORDER BY criado_em, sku", (conn.conta,))


def prateleiras(conn):
    return _linhas(conn, "SELECT id, deposito_id, codigo, sku, saldo, un_caixa FROM ep_prateleiras WHERE conta_id=? "
                         "ORDER BY deposito_id, codigo", (conn.conta,))


def anuncios(conn):
    out = _linhas(conn, "SELECT * FROM ep_anuncios WHERE conta_id=? ORDER BY item_id, variacao_id", (conn.conta,))
    for a in out:
        a["comp"] = _j(a.pop("composicao"), [])
        a["sug"] = _j(a.pop("sugestao"), [])
        a.pop("conta_id", None)
    return out


def _pedidos_abertos(conn):
    return _linhas(conn, "SELECT id, chave, qtd, full_ml FROM ep_pedidos WHERE conta_id=? AND etapa IN ('venda','nf')",
                   (conn.conta,))


def saldos(conn):
    """{sku: unidades somando todas as prateleiras}."""
    tot = {}
    for p in prateleiras(conn):
        tot[p["sku"]] = tot.get(p["sku"], 0) + int(p["saldo"])
    return tot


def reservas(conn, anuncs=None):
    """{sku: unidades reservadas por pedidos ainda não separados (fora do Full)}."""
    anuncs = anuncs if anuncs is not None else {a["chave"]: a for a in anuncios(conn)}
    r = {}
    for o in _pedidos_abertos(conn):
        a = anuncs.get(o["chave"])
        if not a or o["full_ml"]:
            continue
        for c in a["comp"]:
            r[c["sku"]] = r.get(c["sku"], 0) + int(c["u"]) * int(o["qtd"])
    return r


def no_full(a):
    return a["origem"] in ("full", "misto")


def no_deposito(a):
    return a["origem"] in ("dep", "misto")


def disponivel_dep(a, livre):
    """Parte do depósito: menor floor(livre do SKU ÷ unidades por venda). None sem composição ou se só Full."""
    if not a["comp"] or not no_deposito(a):
        return None
    return max(0, min(math.floor(max(0, livre.get(c["sku"], 0)) / int(c["u"])) for c in a["comp"]))


def disponivel(a, livre):
    """Disponível total do anúncio (Full informado pelo ML + depósito calculado). None se ainda não tem composição."""
    if not a["comp"]:
        return None
    full = max(0, int(a.get("qtd_ml") or 0)) if no_full(a) else 0
    return full + (disponivel_dep(a, livre) or 0)


def a_enviar(a, livre):
    """O que o app manda ao ML: a parte do depósito (no 'full' não manda nada; guarda o saldo do Full)."""
    if not a["comp"]:
        return None
    return disponivel_dep(a, livre) if no_deposito(a) else max(0, int(a.get("qtd_ml") or 0))


def livres(conn, anuncs=None):
    anuncs = anuncs if anuncs is not None else {a["chave"]: a for a in anuncios(conn)}
    s, r = saldos(conn), reservas(conn, anuncs)
    return {k: s.get(k, 0) - r.get(k, 0) for k in set(s) | set(r)}


# --------------------------------------------------------------------------- recálculo
def recalcular(conn, causa=None):
    """Recalcula o disponível de cada anúncio. Grava o novo valor em 'calculado', avisa ruptura/estoque baixo
    e devolve a lista de mudanças [{chave, antes, depois}]. 'causa' vira o quadro "Impacto da última
    movimentação" na aba Anúncios."""
    anuncs = {a["chave"]: a for a in anuncios(conn)}
    livre = livres(conn, anuncs)
    mudancas = []
    for a in anuncs.values():
        v, env = disponivel(a, livre), a_enviar(a, livre)
        if v is None or a["status"] == "closed":
            continue
        if env != a["calculado"]:
            mudancas.append({"chave": a["chave"], "antes": a["calculado"], "depois": env})
            conn.execute("UPDATE ep_anuncios SET calculado=? WHERE conta_id=? AND chave=?", (env, conn.conta, a["chave"]))
        alerta = "rupt" if v == 0 else "baixo" if v <= 2 else ""
        if alerta != a["alerta"]:
            conn.execute("UPDATE ep_anuncios SET alerta=? WHERE conta_id=? AND chave=?", (alerta, conn.conta, a["chave"]))
            if alerta == "rupt":
                evento(conn, "ruptura", f"Ruptura: {a['chave']} ficou sem disponível", {"chave": a["chave"]}, "app")
            elif alerta == "baixo" and a["alerta"] != "rupt":
                evento(conn, "baixo", f"{a['chave']} com só {v} disponível", {"chave": a["chave"], "v": v}, "app")
    if causa and [m for m in mudancas if m["antes"] is not None]:
        core.gravar_config(conn, "ep_impacto", json.dumps({**causa, "quando": agora(), "mudancas": [
            m for m in mudancas if m["antes"] is not None]}, ensure_ascii=False))
    return mudancas


def pendentes_envio(conn):
    """Anúncios com parte no depósito cujo disponível calculado ainda não foi enviado ao Mercado Livre."""
    return [a for a in anuncios(conn) if a["comp"] and no_deposito(a) and a["status"] != "closed"
            and a["calculado"] is not None and a["calculado"] != a["enviado"]]


# --------------------------------------------------------------------------- depósitos, produtos, prateleiras
def criar_deposito(conn, nome, end):
    nome, end = (nome or "").strip(), (end or "").strip()
    if not nome:
        raise ErroEstoque("Dê um nome ao depósito")
    if not end:
        raise ErroEstoque("Informe o endereço físico")
    if any(norm(d["nome"]) == norm(nome) for d in depositos(conn)):
        raise ErroEstoque("Já existe um depósito com esse nome")
    conn.execute("INSERT INTO ep_depositos(conta_id, nome, endereco, criado_em) VALUES (?,?,?,?)",
                 (conn.conta, nome, end, agora()))
    conn.commit()
    return [d for d in depositos(conn) if d["nome"] == nome][-1]


# Layout do armazém 2D (só visual: não mexe em estoque). Guardado por depósito como JSON.
# modo: como os corredores se arrumam sozinhos; corr: posição e nome de cada corredor (letra do endereço);
# est: posição das mesas. x e y em casas da grade do armazém.
MODOS_LAYOUT = ("grade", "fila", "pilha")
_EST_LAYOUT = ("nf", "exp")


def _casa(v, limite=200):
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        raise ErroEstoque("Posição inválida no layout")
    v = int(v)
    if not 0 <= v <= limite:
        raise ErroEstoque("Posição fora do armazém")
    return v


def salvar_layout(conn, dep_id, layout):
    """Valida e grava o layout do armazém 2D de um depósito. Devolve o layout limpo."""
    d = _deposito(conn, dep_id)
    if not isinstance(layout, dict):
        raise ErroEstoque("Layout inválido")
    modo = layout.get("modo") or "grade"
    if modo not in MODOS_LAYOUT:
        raise ErroEstoque("Arrumação desconhecida")
    corr, est = layout.get("corr") or {}, layout.get("est") or {}
    if not isinstance(corr, dict) or not isinstance(est, dict) or len(corr) > 120:
        raise ErroEstoque("Layout inválido")
    limpo = {"modo": modo, "corr": {}, "est": {}}
    for letra, c in corr.items():
        letra = str(letra).strip().upper()[:8]
        if not letra or not isinstance(c, dict):
            raise ErroEstoque("Corredor inválido no layout")
        item = {}
        if "x" in c or "y" in c:
            item["x"], item["y"] = _casa(c.get("x")), _casa(c.get("y"))
        nome = str(c.get("nome") or "").strip()[:24]
        if nome:
            item["nome"] = nome
        if item:
            limpo["corr"][letra] = item
    for k, c in est.items():
        if k not in _EST_LAYOUT or not isinstance(c, dict):
            raise ErroEstoque("Mesa desconhecida no layout")
        limpo["est"][k] = {"x": _casa(c.get("x")), "y": _casa(c.get("y"))}
    conn.execute("UPDATE ep_depositos SET layout=? WHERE conta_id=? AND id=?",
                 (json.dumps(limpo, ensure_ascii=False), conn.conta, int(d["id"])))
    conn.commit()
    return limpo


def unidades_por_caixa(conn, dep_id, sku, un):
    """Quantas unidades vale cada caixa desenhada na prateleira (só visual). None volta ao padrão (10)."""
    if un is not None and not 1 <= int(un) <= 100_000:
        raise ErroEstoque("Cada caixa vale de 1 a 100.000 unidades")
    p = _prateleira_de(conn, _deposito(conn, dep_id)["id"], sku)
    if not p:
        raise ErroEstoque("Esse produto não tem prateleira nesse depósito")
    conn.execute("UPDATE ep_prateleiras SET un_caixa=? WHERE id=?", (None if un is None else int(un), p["id"]))
    conn.commit()
    return {"sku": sku, "un_caixa": None if un is None else int(un)}


_COD_RE = re.compile(r"^[A-Z]{1,3}-\d{2,3}$")


def mover_prateleira(conn, dep_id, sku, codigo):
    """Muda o endereço da prateleira do produto dentro do depósito (ex.: A-02 -> C-01). Se o endereço já
    for de outro produto, os dois trocam de lugar. O saldo não muda; só o endereço."""
    codigo = (codigo or "").strip().upper()
    if not _COD_RE.match(codigo):
        raise ErroEstoque("Endereço inválido: use letra, traço e número (ex.: C-01)")
    _travar(conn)
    dep = _deposito(conn, dep_id)
    p = _prateleira_de(conn, dep["id"], sku)
    if not p:
        raise ErroEstoque("Esse produto não tem prateleira nesse depósito")
    if p["codigo"] == codigo:
        return {"de": codigo, "para": codigo, "troca": None}
    outro = _uma(conn, "SELECT id, sku FROM ep_prateleiras WHERE conta_id=? AND deposito_id=? AND codigo=?",
                 (conn.conta, dep["id"], codigo))
    if outro:  # troca: passa por um código temporário por causa da regra de endereço único
        conn.execute("UPDATE ep_prateleiras SET codigo=? WHERE id=?", ("~" + p["codigo"], outro["id"]))
    conn.execute("UPDATE ep_prateleiras SET codigo=? WHERE id=?", (codigo, p["id"]))
    if outro:
        conn.execute("UPDATE ep_prateleiras SET codigo=? WHERE id=?", (p["codigo"], outro["id"]))
    txt = f"{sku}: {dep['nome']} · {p['codigo']} → {codigo}" + (f" (trocou com {outro['sku']})" if outro else "")
    evento(conn, "endereco", "Prateleira mudou de lugar: " + txt, {"sku": sku, "de": p["codigo"], "para": codigo})
    conn.commit()
    return {"de": p["codigo"], "para": codigo, "troca": outro["sku"] if outro else None}


def _deposito(conn, dep_id):
    d = _uma(conn, "SELECT id, nome FROM ep_depositos WHERE conta_id=? AND id=?", (conn.conta, int(dep_id)))
    if not d:
        raise ErroEstoque("Depósito não encontrado")
    return d


def _prateleira_de(conn, dep_id, sku):
    return _uma(conn, "SELECT id, deposito_id, codigo, sku, saldo FROM ep_prateleiras WHERE conta_id=? "
                      "AND deposito_id=? AND sku=?", (conn.conta, int(dep_id), sku))


def _prateleira_para(conn, dep_id, sku):
    """A prateleira do produto no depósito; cria a próxima livre (A-01, A-02... B-01) se ainda não houver."""
    p = _prateleira_de(conn, dep_id, sku)
    if p:
        return p
    usados = {r["codigo"] for r in _linhas(conn, "SELECT codigo FROM ep_prateleiras WHERE conta_id=? AND deposito_id=?",
                                            (conn.conta, int(dep_id)))}
    n = 0
    while True:
        cod = f"{chr(65 + (n // 4) % 26)}-0{n % 4 + 1}" if n < 104 else f"Z-{n}"
        if cod not in usados:
            break
        n += 1
    conn.execute("INSERT INTO ep_prateleiras(conta_id, deposito_id, codigo, sku, saldo) VALUES (?,?,?,?,0)",
                 (conn.conta, int(dep_id), cod, sku))
    return _prateleira_de(conn, dep_id, sku)


def _produto(conn, sku):
    p = _uma(conn, "SELECT sku, nome, cor FROM ep_produtos WHERE conta_id=? AND sku=?", (conn.conta, sku))
    if not p:
        raise ErroEstoque(f"Produto {sku} não cadastrado")
    return p


def criar_produto(conn, sku, nome, dep_id, qtd=0):
    sku, nome = (sku or "").strip().upper(), (nome or "").strip()
    if not re.fullmatch(r"[A-Z0-9-]{3,30}", sku):
        raise ErroEstoque("SKU: use de 3 a 30 letras, números ou hífen")
    if not nome:
        raise ErroEstoque("Dê um nome ao produto")
    qtd = max(0, int(qtd or 0))
    _travar(conn)
    if _uma(conn, "SELECT sku FROM ep_produtos WHERE conta_id=? AND sku=?", (conn.conta, sku)):
        raise ErroEstoque("Esse SKU já existe")
    dep = _deposito(conn, dep_id)
    usadas = {p["cor"] for p in produtos(conn)}
    cor = next((c for c in CORES if c not in usadas), random.choice(CORES))
    conn.execute("INSERT INTO ep_produtos(conta_id, sku, nome, cor, criado_em) VALUES (?,?,?,?,?)",
                 (conn.conta, sku, nome, cor, agora()))
    p = _prateleira_para(conn, dep["id"], sku)
    a = endereco(dep["id"], p["codigo"])
    if qtd:
        conn.execute("UPDATE ep_prateleiras SET saldo=? WHERE id=?", (qtd, p["id"]))
        _mov(conn, "Entrada", sku, "Cadastro", a, qtd, "Saldo inicial")
    evento(conn, "produto", f"Produto {sku} ganhou a prateleira {dep['nome']} · {p['codigo']}",
           {"sku": sku, "cor": cor, "a": a})
    conn.commit()
    return {"sku": sku, "nome": nome, "cor": cor, "a": a, "deposito": dep["nome"], "codigo": p["codigo"]}


def _anuncios_com(conn, sku):
    """Anúncios cuja composição usa o SKU."""
    return [a for a in anuncios(conn) if any(c["sku"] == sku for c in a["comp"])]


def _trocar_sku_json(txt, de, para):
    lst = _j(txt, None)
    if not isinstance(lst, list):
        return txt, False
    mudou = False
    for c in lst:
        if isinstance(c, dict) and c.get("sku") == de:
            c["sku"], mudou = para, True
    return json.dumps(lst), mudou


def editar_produto(conn, sku, novo_sku, nome):
    """Muda o nome e, se pedido, o SKU base. O SKU novo vale em prateleiras, composições, sugestões e histórico."""
    sku = (sku or "").strip().upper()
    novo_sku, nome = (novo_sku or sku).strip().upper(), (nome or "").strip()
    if not re.fullmatch(r"[A-Z0-9-]{3,30}", novo_sku):
        raise ErroEstoque("SKU: use de 3 a 30 letras, números ou hífen")
    if not nome:
        raise ErroEstoque("Dê um nome ao produto")
    _travar(conn)
    _produto(conn, sku)
    if novo_sku != sku:
        if _uma(conn, "SELECT sku FROM ep_produtos WHERE conta_id=? AND sku=?", (conn.conta, novo_sku)):
            raise ErroEstoque("Esse SKU já existe")
        conn.execute("UPDATE ep_produtos SET sku=?, nome=? WHERE conta_id=? AND sku=?", (novo_sku, nome, conn.conta, sku))
        for t in ("ep_prateleiras", "ep_movimentos"):
            conn.execute(f"UPDATE {t} SET sku=? WHERE conta_id=? AND sku=?", (novo_sku, conn.conta, sku))
        for r in _linhas(conn, "SELECT chave, composicao, sugestao FROM ep_anuncios WHERE conta_id=?", (conn.conta,)):
            comp, m1 = _trocar_sku_json(r["composicao"], sku, novo_sku)
            sug, m2 = _trocar_sku_json(r["sugestao"], sku, novo_sku)
            if m1 or m2:
                conn.execute("UPDATE ep_anuncios SET composicao=?, sugestao=? WHERE conta_id=? AND chave=?",
                             (comp if m1 else r["composicao"], sug if m2 else r["sugestao"], conn.conta, r["chave"]))
        for t, k in (("ep_pedidos", "id"), ("ep_envios_full", "id")):
            for r in _linhas(conn, f"SELECT {k}, picks FROM {t} WHERE conta_id=? AND picks IS NOT NULL", (conn.conta,)):
                picks, m = _trocar_sku_json(r["picks"], sku, novo_sku)
                if m:
                    conn.execute(f"UPDATE {t} SET picks=? WHERE conta_id=? AND {k}=?", (picks, conn.conta, r[k]))
        evento(conn, "produto", f"Produto {sku} agora é {novo_sku} · {nome}", {"sku": novo_sku, "antes": sku})
    else:
        conn.execute("UPDATE ep_produtos SET nome=? WHERE conta_id=? AND sku=?", (nome, conn.conta, sku))
        evento(conn, "produto", f"Produto {sku} renomeado: {nome}", {"sku": sku})
    conn.commit()
    return {"sku": novo_sku, "nome": nome}


def apagar_produto(conn, sku):
    """Apaga o produto e as prateleiras dele. Só se nenhum anúncio importado usar o SKU na composição."""
    sku = (sku or "").strip().upper()
    _travar(conn)
    _produto(conn, sku)
    usam = _anuncios_com(conn, sku)
    if usam:
        nomes = ", ".join(a["chave"] for a in usam[:3]) + ("…" if len(usam) > 3 else "")
        raise ErroEstoque(f"{sku} está em {len(usam)} anúncio(s) ({nomes}). Tire ele da composição antes de apagar")
    for p in _linhas(conn, "SELECT deposito_id, codigo, saldo FROM ep_prateleiras WHERE conta_id=? AND sku=?",
                     (conn.conta, sku)):
        if int(p["saldo"]) > 0:
            _mov(conn, "Exclusão", sku, endereco(p["deposito_id"], p["codigo"]), "Produto apagado", p["saldo"],
                 "Produto apagado no app")
    conn.execute("DELETE FROM ep_prateleiras WHERE conta_id=? AND sku=?", (conn.conta, sku))
    conn.execute("DELETE FROM ep_produtos WHERE conta_id=? AND sku=?", (conn.conta, sku))
    for r in _linhas(conn, "SELECT chave, sugestao FROM ep_anuncios WHERE conta_id=? AND sugestao IS NOT NULL", (conn.conta,)):
        lst = _j(r["sugestao"], [])
        if isinstance(lst, list) and any(isinstance(c, dict) and c.get("sku") == sku for c in lst):
            resto = [c for c in lst if c.get("sku") != sku]
            conn.execute("UPDATE ep_anuncios SET sugestao=?, confianca=? WHERE conta_id=? AND chave=?",
                         (json.dumps(resto) if resto else None, "media" if resto else "baixa", conn.conta, r["chave"]))
    evento(conn, "produto", f"Produto {sku} apagado", {"sku": sku})
    conn.commit()
    return {"sku": sku}


def entrada(conn, sku, dep_id, qtd, ref="Lançada no app"):
    qtd = int(qtd or 0)
    if qtd <= 0:
        raise ErroEstoque("Informe uma quantidade maior que zero")
    _travar(conn)
    _produto(conn, sku)
    dep = _deposito(conn, dep_id)
    p = _prateleira_para(conn, dep["id"], sku)
    conn.execute("UPDATE ep_prateleiras SET saldo=saldo+? WHERE id=?", (qtd, p["id"]))
    a = endereco(dep["id"], p["codigo"])
    _mov(conn, "Entrada", sku, "Fornecedor", a, qtd, ref)
    evento(conn, "entrada", f"Entrada de {qtd}× {sku} em {dep['nome']} · {p['codigo']}", {"sku": sku, "a": a, "q": qtd})
    conn.commit()
    return {"a": a, "deposito": dep["nome"], "codigo": p["codigo"]}


def ajustar(conn, sku, dep_id, saldo_novo, motivo="Contagem"):
    """Acerta o saldo de uma prateleira para o que foi contado fisicamente (inventário)."""
    saldo_novo = int(saldo_novo)
    if saldo_novo < 0:
        raise ErroEstoque("O saldo não pode ser negativo")
    _travar(conn)
    _produto(conn, sku)
    dep = _deposito(conn, dep_id)
    p = _prateleira_para(conn, dep["id"], sku)
    dif = saldo_novo - int(p["saldo"])
    if dif == 0:
        conn.commit()
        return {"dif": 0}
    conn.execute("UPDATE ep_prateleiras SET saldo=? WHERE id=?", (saldo_novo, p["id"]))
    a = endereco(dep["id"], p["codigo"])
    _mov(conn, "Ajuste", sku, a if dif < 0 else motivo, motivo if dif < 0 else a, abs(dif), f"{motivo}: {p['saldo']} → {saldo_novo}")
    evento(conn, "ajuste", f"Ajuste de {sku} em {dep['nome']} · {p['codigo']}: {p['saldo']} → {saldo_novo}",
           {"sku": sku, "a": a, "q": dif})
    conn.commit()
    return {"dif": dif}


def transferir(conn, sku, de_dep, para_dep, qtd):
    qtd = int(qtd or 0)
    if qtd <= 0:
        raise ErroEstoque("Informe uma quantidade maior que zero")
    if int(de_dep) == int(para_dep):
        raise ErroEstoque("Escolha depósitos diferentes")
    _travar(conn)
    _produto(conn, sku)
    d1, d2 = _deposito(conn, de_dep), _deposito(conn, para_dep)
    p1 = _prateleira_de(conn, d1["id"], sku)
    if not p1 or int(p1["saldo"]) < qtd:
        raise ErroEstoque(f"Só há {p1['saldo'] if p1 else 0} de {sku} no {d1['nome']}")
    p2 = _prateleira_para(conn, d2["id"], sku)
    conn.execute("UPDATE ep_prateleiras SET saldo=saldo-? WHERE id=?", (qtd, p1["id"]))
    conn.execute("UPDATE ep_prateleiras SET saldo=saldo+? WHERE id=?", (qtd, p2["id"]))
    a1, a2 = endereco(d1["id"], p1["codigo"]), endereco(d2["id"], p2["codigo"])
    _mov(conn, "Transferência", sku, a1, a2, qtd, "Entre depósitos")
    evento(conn, "transferencia", f"{qtd}× {sku}: {d1['nome']} → {d2['nome']}", {"sku": sku, "de": a1, "para": a2, "q": qtd})
    conn.commit()
    return {"de": a1, "para": a2}


def _separar(conn, comp, mult, para, tipo, ref, parcial=False):
    """Tira das prateleiras (a mais cheia primeiro, em qualquer depósito) as unidades da composição × mult.
    Sem 'parcial', falta de estoque cancela tudo. Com 'parcial', tira o que houver e devolve o que faltou."""
    plano, faltas = [], []
    for c in comp:
        need = int(c["u"]) * int(mult)
        prats = _linhas(conn, "SELECT id, deposito_id, codigo, saldo FROM ep_prateleiras WHERE conta_id=? AND sku=? "
                              "AND saldo>0 ORDER BY saldo DESC, id", (conn.conta, c["sku"]))
        for p in prats:
            q = min(int(p["saldo"]), need)
            if q > 0:
                plano.append({"sku": c["sku"], "id": p["id"], "a": endereco(p["deposito_id"], p["codigo"]), "q": q})
                need -= q
            if not need:
                break
        if need:
            faltas.append({"sku": c["sku"], "q": need})
    if faltas and not parcial:
        f = faltas[0]
        raise ErroEstoque(f"Falta {f['q']}× {f['sku']} no depósito")
    for p in plano:
        conn.execute("UPDATE ep_prateleiras SET saldo=saldo-? WHERE id=?", (p["q"], p["id"]))
        _mov(conn, tipo, p["sku"], p["a"], para, p["q"], ref)
    return [{"sku": p["sku"], "a": p["a"], "q": p["q"]} for p in plano], faltas


# --------------------------------------------------------------------------- anúncios
PALAVRAS_VAZIAS = {"de", "da", "do", "com", "para", "kit", "e", "o", "a", "un", "und", "unid", "unidade", "cor", "em", "c"}
SINONIMOS = {"litro": "l", "litros": "l", "lt": "l", "mililitro": "ml", "mililitros": "ml", "pc": "peca", "pcs": "peca"}


def _tokens(s):
    out = set()
    for w in re.findall(r"\d+|[a-z]+", norm(s)):
        w = SINONIMOS.get(w, w)
        if len(w) > 3 and w.endswith("s") and not w.isdigit():
            w = w[:-1]
        if w not in PALAVRAS_VAZIAS:
            out.add(w)
    return out


def sugerir(titulo, prods, sku_ml=None):
    """Sugere a composição pelo SKU do anúncio no ML ou pelo título. Devolve (comp, confiança).

    Pelo título: o produto entra quando a primeira palavra do nome dele aparece no título. Se vários produtos
    começam com a mesma palavra (POTE-500 e POTE-1L), fica o que tem mais palavras em comum com o título.
    A quantidade vem de números como "Kit 3 potes" ou "caixa com 12". Confiança alta só quando sobra um
    produto, sem empate e com pelo menos metade das palavras dele no título; o resto é "confira"."""
    if sku_ml:
        s = str(sku_ml).strip().upper()
        if any(p["sku"] == s for p in prods):
            return [{"sku": s, "u": 1}], "alta"
    t, tt = norm(titulo), _tokens(titulo)
    grupos = {}
    for p in prods:
        nome = [w for w in re.findall(r"[a-z]+", norm(p["nome"])) if len(w) > 2 and w not in PALAVRAS_VAZIAS]
        cabeca = SINONIMOS.get(nome[0], nome[0]) if nome else norm(p["sku"].split("-")[0])
        cab = cabeca[:-1] if len(cabeca) > 3 and cabeca.endswith("s") else cabeca
        if cab not in tt:
            continue
        pt = _tokens(p["nome"]) | _tokens(p["sku"].replace("-", " "))
        nota = len(pt & tt) / max(1, len(pt))
        grupos.setdefault(cab, []).append((nota, p, cabeca))
    comp, seguro = [], True
    for cab, cands in grupos.items():
        cands.sort(key=lambda x: -x[0])
        nota, p, cabeca = cands[0]
        if len(cands) > 1 and cands[1][0] == nota:
            seguro = False  # empate: não dá para saber qual é
        if nota < 0.5:
            seguro = False
        ke = re.escape(cab) + r"s?"
        m = (re.search(r"(\d+)\s+(?:\w+\s+)?" + ke + r"\b", t)
             or re.search(ke + r"\b.*?(?:caixa|cx|pacote)\s*(?:com|c/)?\s*(\d+)", t)
             or re.search(r"(?:caixa|cx|pacote)\s*(?:com|c/)?\s*(\d+)\s+(?:\w+\s+)?" + ke + r"\b", t))
        u = max(1, int(m.group(1))) if m else 1
        if u > 500:  # é medida (ex.: 500 ml), não quantidade
            u = 1
        comp.append({"sku": p["sku"], "u": u})
    if not comp:
        return [], "baixa"
    return comp, "alta" if (seguro and len(comp) == 1) else "media"


def _comp_valida(conn, comp):
    skus = {p["sku"] for p in produtos(conn)}
    m = {}
    for c in comp or []:
        sku, u = str(c.get("sku", "")).strip().upper(), int(c.get("u") or 0)
        if u <= 0:
            continue
        if sku not in skus:
            raise ErroEstoque(f"Produto {sku} não cadastrado")
        m[sku] = m.get(sku, 0) + u
    if not m:
        raise ErroEstoque("A composição precisa de ao menos um produto")
    return [{"sku": k, "u": v} for k, v in m.items()]


def vincular(conn, chave, comp, origem=None):
    """Grava a composição do anúncio (lista de SKU × unidades por venda)."""
    _travar(conn)
    a = _uma(conn, "SELECT chave, origem FROM ep_anuncios WHERE conta_id=? AND chave=?", (conn.conta, chave))
    if not a:
        raise ErroEstoque("Anúncio não encontrado")
    comp = _comp_valida(conn, comp)
    origem = a["origem"]  # Full ou depósito vem do Mercado Livre; não se escolhe no app
    conn.execute("UPDATE ep_anuncios SET composicao=?, sugestao=NULL, novo=0, origem=? WHERE conta_id=? AND chave=?",
                 (json.dumps(comp), origem, conn.conta, chave))
    evento(conn, "anuncio", f"Anúncio {chave} vinculado: " + " + ".join(f"{c['u']}× {c['sku']}" for c in comp),
           {"chave": chave})
    conn.commit()
    return comp


def descartar(conn, chave):
    """Tira do app um anúncio ainda sem composição. Ele volta na próxima importação (ou se o ML avisar mudança nele)."""
    a = _uma(conn, "SELECT chave, composicao FROM ep_anuncios WHERE conta_id=? AND chave=?", (conn.conta, chave))
    if not a:
        raise ErroEstoque("Anúncio não encontrado")
    if _j(a["composicao"], []):
        raise ErroEstoque("Esse anúncio já tem composição; edite em vez de descartar")
    conn.execute("DELETE FROM ep_anuncios WHERE conta_id=? AND chave=?", (conn.conta, chave))
    conn.commit()


def descartar_pendentes(conn):
    """Descarta de uma vez todos os anúncios ainda sem composição. Eles voltam na próxima importação."""
    n = 0
    for a in anuncios(conn):
        if not a["comp"]:
            conn.execute("DELETE FROM ep_anuncios WHERE conta_id=? AND chave=?", (conn.conta, a["chave"]))
            n += 1
    conn.commit()
    return n


def aceitar_sugestoes(conn, so_alta=True):
    n = 0
    for a in anuncios(conn):
        if not a["comp"] and a["sug"] and (a["confianca"] == "alta" or not so_alta):
            try:
                vincular(conn, a["chave"], a["sug"])
                n += 1
            except ErroEstoque:
                pass
    return n


def gravar_anuncio_ml(conn, d, origem_evento=None):
    """Insere ou atualiza um anúncio vindo do ML (d = dict com chave, item_id, variacao_id, titulo, variacao_nome,
    sku_ml, origem, status, qtd_ml, thumbnail, permalink). Se for novo, já sugere a composição.
    Devolve True se o anúncio é novo."""
    atual = _uma(conn, "SELECT chave, composicao, origem FROM ep_anuncios WHERE conta_id=? AND chave=?",
                 (conn.conta, d["chave"]))
    if atual:
        # a origem (depósito, Full ou os dois) segue o ML
        conn.execute("UPDATE ep_anuncios SET titulo=?, variacao_nome=?, sku_ml=?, origem=?, status=?, qtd_ml=?, "
                     "thumbnail=?, permalink=?, inventory_id=?, up_id=?, qtd_dep_ml=?, vendidos=?, dep_local=?, atualizado_em=? "
                     "WHERE conta_id=? AND chave=?",
                     (d["titulo"], d.get("variacao_nome"), d.get("sku_ml"), d["origem"], d.get("status"), d.get("qtd_ml"),
                      d.get("thumbnail"), d.get("permalink"), d.get("inventory_id"), d.get("up_id"), d.get("qtd_dep_ml"),
                      d.get("vendidos"), d.get("dep_local"), agora(), conn.conta, d["chave"]))
        return False
    comp, conf = sugerir(f"{d['titulo']} {d.get('variacao_nome') or ''}", produtos(conn), d.get("sku_ml"))
    conn.execute("INSERT INTO ep_anuncios(conta_id, chave, item_id, variacao_id, titulo, variacao_nome, sku_ml, origem, "
                 "status, qtd_ml, sugestao, confianca, novo, chegou_em, thumbnail, permalink, atualizado_em, inventory_id, "
                 "up_id, qtd_dep_ml, vendidos, dep_local) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (conn.conta, d["chave"], d["item_id"], d.get("variacao_id") or "", d["titulo"], d.get("variacao_nome"),
                  d.get("sku_ml"), d["origem"], d.get("status"), d.get("qtd_ml"), json.dumps(comp), conf,
                  1 if origem_evento else 0, agora(), d.get("thumbnail"), d.get("permalink"), agora(), d.get("inventory_id"),
                  d.get("up_id"), d.get("qtd_dep_ml"), d.get("vendidos"), d.get("dep_local")))
    if origem_evento:
        evento(conn, "anuncio_novo", f"Anúncio novo no Mercado Livre: {d['chave']} “{d['titulo']}”. Cadastre os itens que compõem",
               {"chave": d["chave"]}, origem_evento)
    return True


# --------------------------------------------------------------------------- pedidos
def limite_padrao(conn, criado):
    """Limite de envio pelo horário de coleta das Configurações: venda antes do horário vence no mesmo dia,
    depois dele vence no dia seguinte (horário de Brasília)."""
    corte = config(conn, "ep_corte_ml", "")
    if not re.fullmatch(r"\d{2}:\d{2}", corte or ""):
        return None
    h, m = map(int, corte.split(":"))
    local = dt(criado).astimezone(BRT)
    lim = local.replace(hour=h, minute=m, second=0, microsecond=0)
    if local >= lim:
        lim += timedelta(days=1)
    return iso(lim)


def _txt_picks(picks, deps):
    return ", ".join(f"{p['q']}× {p['sku']} em {deps.get(int(p['a'].split('/')[0]), '?')} · {p['a'].split('/')[1]}"
                     for p in picks)


def mudar_etapa(conn, pid, etapa, origem="app"):
    """Avança um pedido (todas as linhas dele). Ao entrar em separação, baixa o estoque das prateleiras.
    Nunca volta etapa. Devolve a etapa final."""
    if etapa not in ETAPAS and etapa != "cancelada":
        raise ErroEstoque("Etapa inválida")
    _travar(conn)
    linhas = _linhas(conn, "SELECT * FROM ep_pedidos WHERE conta_id=? AND id=?", (conn.conta, str(pid)))
    if not linhas:
        raise ErroEstoque("Pedido não encontrado")
    deps = {d["id"]: d["nome"] for d in depositos(conn)}
    anuncs = {a["chave"]: a for a in anuncios(conn)}
    t = agora()
    for o in linhas:
        atual = o["etapa"]
        if atual == "cancelada" or atual == etapa:
            continue
        if etapa == "cancelada":
            conn.execute("UPDATE ep_pedidos SET etapa='cancelada', atualizado_em=? WHERE conta_id=? AND id=? AND chave=?",
                         (t, conn.conta, o["id"], o["chave"]))
            if atual in ("sep", "env") and not o["full_ml"] and o["picks"]:
                evento(conn, "cancelada", f"Pedido {o['id']} cancelado depois da separação. Se o produto voltar, "
                                          "lance a entrada na aba Estoque", {"o": o["id"]}, origem)
            else:
                evento(conn, "cancelada", f"Pedido {o['id']} cancelado: reserva liberada", {"o": o["id"]}, origem)
            continue
        if ETAPAS.index(etapa) <= ETAPAS.index(atual):
            continue
        sets = {"etapa": etapa, "atualizado_em": t}
        if etapa == "nf" or (ETAPAS.index(etapa) >= 1 and not o["nf_em"]):
            sets["nf_em"] = o["nf_em"] or t
        a = anuncs.get(o["chave"])
        if ETAPAS.index(etapa) >= 2 and not o["sep_em"]:
            sets["sep_em"] = t
            if not o["full_ml"] and a and a["comp"]:
                picks, faltas = _separar(conn, a["comp"], o["qtd"], f"Pedido {o['id']}", "Saída", "Separação",
                                         parcial=True)
                sets["picks"] = json.dumps(picks)
                evento(conn, "nf_emitida", f"NF de {o['id']} emitida. Baixa: {_txt_picks(picks, deps) or 'nada'}",
                       {"o": o["id"], "picks": picks}, origem)
                for f in faltas:
                    evento(conn, "falta", f"Pedido {o['id']}: faltou {f['q']}× {f['sku']} nas prateleiras. Confira o "
                                          "estoque físico", {"o": o["id"], **f}, origem)
        if etapa == "nf" and atual == "venda":
            evento(conn, "aguardando_nf", f"{o['id']} foi para aguardando NF", {"o": o["id"]}, origem)
        if etapa == "env":
            sets["enviado_em"] = t
            if o["full_ml"]:
                evento(conn, "full_enviado", f"{o['id']} saiu do Full ({o['chave']})", {"o": o["id"]}, origem)
            else:
                no_prazo = not o["limite_em"] or t <= o["limite_em"]
                evento(conn, "enviado", f"{o['id']} enviado {'no prazo' if no_prazo else 'com atraso'}",
                       {"o": o["id"], "late": not no_prazo}, origem)
        cols = ", ".join(f"{k}=?" for k in sets)
        conn.execute(f"UPDATE ep_pedidos SET {cols} WHERE conta_id=? AND id=? AND chave=?",
                     (*sets.values(), conn.conta, o["id"], o["chave"]))
    conn.commit()
    return etapa


def gravar_pedido(conn, d, origem="webhook ML"):
    """Insere ou atualiza uma linha de pedido vinda do ML.
    d = {id, chave, qtd, titulo, criado_em, full_ml, ml_status, envio_id, envio_status, envio_substatus,
         limite_em, etapa}. A etapa só avança (ou vira cancelada). Devolve True se o pedido é novo."""
    _travar(conn)
    atual = _uma(conn, "SELECT etapa FROM ep_pedidos WHERE conta_id=? AND id=? AND chave=?",
                 (conn.conta, str(d["id"]), d["chave"]))
    novo = atual is None
    if novo:
        if d["etapa"] == "cancelada":
            return False  # cancelado antes de chegar aqui: nada a fazer
        lim = d.get("limite_em") or (None if d.get("full_ml") else limite_padrao(conn, d["criado_em"]))
        conn.execute("INSERT INTO ep_pedidos(conta_id, id, chave, qtd, titulo, etapa, full_ml, criado_em, limite_em, "
                     "ml_status, envio_id, envio_status, envio_substatus, atualizado_em, valor) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (conn.conta, str(d["id"]), d["chave"], int(d["qtd"]), d.get("titulo"), "venda", int(bool(d.get("full_ml"))),
                      d["criado_em"], lim, d.get("ml_status"), d.get("envio_id"), d.get("envio_status"),
                      d.get("envio_substatus"), agora(), d.get("valor")))
        a = _uma(conn, "SELECT titulo FROM ep_anuncios WHERE conta_id=? AND chave=?", (conn.conta, d["chave"]))
        evento(conn, "venda", f"Venda {d['id']}: {d['qtd']}× {(a or {}).get('titulo') or d.get('titulo') or d['chave']}",
               {"o": str(d["id"]), "full": bool(d.get("full_ml"))}, origem)
    else:
        sets = {"ml_status": d.get("ml_status"), "envio_id": d.get("envio_id"), "envio_status": d.get("envio_status"),
                "envio_substatus": d.get("envio_substatus"), "atualizado_em": agora()}
        if d.get("valor") is not None:
            sets["valor"] = d["valor"]
        if d.get("limite_em"):
            sets["limite_em"] = d["limite_em"]
            if d["limite_em"] > agora():
                sets["atrasado"] = 0  # o prazo certo veio do ML e ainda não venceu
        cols = ", ".join(f"{k}=?" for k in sets)
        conn.execute(f"UPDATE ep_pedidos SET {cols} WHERE conta_id=? AND id=? AND chave=?",
                     (*sets.values(), conn.conta, str(d["id"]), d["chave"]))
    conn.commit()
    if d["etapa"] != "venda":
        mudar_etapa(conn, d["id"], d["etapa"], origem)
    return novo


def checar_atrasos(conn):
    """Marca (uma vez) os pedidos que passaram do limite de envio sem sair."""
    t = agora()
    for o in _linhas(conn, "SELECT id, chave FROM ep_pedidos WHERE conta_id=? AND etapa IN ('venda','nf','sep') "
                           "AND full_ml=0 AND atrasado=0 AND limite_em IS NOT NULL AND limite_em < ?", (conn.conta, t)):
        conn.execute("UPDATE ep_pedidos SET atrasado=1 WHERE conta_id=? AND id=? AND chave=?", (conn.conta, o["id"], o["chave"]))
        evento(conn, "atraso", f"{o['id']} passou do limite de envio", {"o": o["id"]}, "app")
    conn.commit()


# --------------------------------------------------------------------------- Full
def criar_envio_full(conn, chave, qtd):
    qtd = int(qtd or 0)
    if qtd <= 0:
        raise ErroEstoque("Informe uma quantidade maior que zero")
    _travar(conn)
    anuncs = {a["chave"]: a for a in anuncios(conn)}
    a = anuncs.get(chave)
    if not a or not no_full(a):
        raise ErroEstoque("Escolha um anúncio que vende pelo Full")
    if not a["comp"]:
        raise ErroEstoque("Esse anúncio não tem produtos vinculados")
    livre = livres(conn, anuncs)
    for c in a["comp"]:
        if livre.get(c["sku"], 0) < int(c["u"]) * qtd:
            falta = int(c["u"]) * qtd - max(0, livre.get(c["sku"], 0))
            raise ErroEstoque(f"Faltam {falta}× {c['sku']} livres (há pedidos reservando unidades)")
    # o envio é criado no Seller Center do ML; aqui se registra a saída do depósito (já fica "a caminho")
    cur = conn.execute("INSERT INTO ep_envios_full(conta_id, chave, qtd, status, criado_em, despachado_em) "
                       "VALUES (?,?,?,?,?,?) RETURNING id", (conn.conta, chave, qtd, "transito", agora(), agora()))
    eid = cur.fetchone()[0]
    picks, _ = _separar(conn, a["comp"], qtd, f"ENV-{eid}", "Saída para Full", f"Envio Full {chave}")
    conn.execute("UPDATE ep_envios_full SET picks=? WHERE id=?", (json.dumps(picks), eid))
    evento(conn, "envio_criado", f"ENV-{eid}: {qtd}× {chave} saiu do depósito para o Full ("
           + ", ".join(f"{p['q']}× {p['sku']}" for p in picks) + ")", {"e": eid, "picks": picks})
    conn.commit()
    return {"id": eid, "picks": picks}


def mudar_envio_full(conn, eid, status):
    if status not in ("transito", "recebido"):
        raise ErroEstoque("Status inválido")
    e = _uma(conn, "SELECT id, chave, qtd, status FROM ep_envios_full WHERE conta_id=? AND id=?", (conn.conta, int(eid)))
    if not e:
        raise ErroEstoque("Envio não encontrado")
    if status == "transito" and e["status"] == "prep":
        conn.execute("UPDATE ep_envios_full SET status='transito', despachado_em=? WHERE id=?", (agora(), e["id"]))
        evento(conn, "envio_despachado", f"ENV-{e['id']} saiu para o Full", {"e": e["id"]})
    elif status == "recebido" and e["status"] in ("prep", "transito"):
        conn.execute("UPDATE ep_envios_full SET status='recebido', recebido_em=? WHERE id=?", (agora(), e["id"]))
        evento(conn, "full_recebido", f"ENV-{e['id']} recebido no Full: +{e['qtd']} no {e['chave']}",
               {"e": e["id"], "chave": e["chave"], "q": e["qtd"]})
    conn.commit()


def receber_envio_full(conn, eid, recebido, inbound_id=None, origem="API ML"):
    """O ML registrou o recebimento no centro dele. Marca o envio como recebido com a quantidade que o ML contou
    e avisa se veio diferente do que saiu do depósito."""
    e = _uma(conn, "SELECT id, chave, qtd, status, recebido_qtd FROM ep_envios_full WHERE conta_id=? AND id=?",
             (conn.conta, int(eid)))
    if not e:
        return
    recebido = int(recebido)
    novo = e["status"] != "recebido"
    conn.execute("UPDATE ep_envios_full SET status='recebido', recebido_em=COALESCE(recebido_em, ?), recebido_qtd=?, "
                 "inbound_id=COALESCE(?, inbound_id) WHERE id=?", (agora(), recebido, inbound_id, e["id"]))
    if novo or (e["recebido_qtd"] or 0) != recebido:
        evento(conn, "full_recebido", f"ENV-{e['id']} recebido no Full pelo Mercado Livre: {recebido} de {e['qtd']} "
               f"no {e['chave']}", {"e": e["id"], "chave": e["chave"], "q": recebido}, origem)
        if recebido != e["qtd"]:
            evento(conn, "falta", f"ENV-{e['id']}: saíram {e['qtd']} do depósito e o Mercado Livre contou {recebido} "
                   f"no Full ({e['chave']}). Confira com o ML", {"e": e["id"], "chave": e["chave"]}, origem)
    conn.commit()


def atualizar_qtd_full(conn, chave, qtd):
    """Saldo do Full informado pelo ML (nunca calculado pelo app)."""
    conn.execute("UPDATE ep_anuncios SET qtd_ml=?, atualizado_em=? WHERE conta_id=? AND chave=?",
                 (max(0, int(qtd)), agora(), conn.conta, chave))
    conn.commit()


# --------------------------------------------------------------------------- perguntas
def gravar_pergunta(conn, d, origem="webhook ML"):
    """d = {id, item_id, texto, criado_em, status, resposta, respondida_em}. Pergunta respondida fora do app
    sai da lista de abertas e ganha o aviso 'respondida fora do app'."""
    atual = _uma(conn, "SELECT id, status, via FROM ep_perguntas WHERE conta_id=? AND id=?", (conn.conta, str(d["id"])))
    respondida = d.get("status") == "ANSWERED"
    if atual is None:
        conn.execute("INSERT INTO ep_perguntas(conta_id, id, item_id, texto, criado_em, status, resposta, respondida_em, via) "
                     "VALUES (?,?,?,?,?,?,?,?,?)",
                     (conn.conta, str(d["id"]), d.get("item_id"), d.get("texto"), d.get("criado_em"), d.get("status"),
                      d.get("resposta"), d.get("respondida_em"), "fora" if respondida else None))
        if not respondida and d.get("status") == "UNANSWERED":
            evento(conn, "pergunta", f"Pergunta em {d.get('item_id')}: “{d.get('texto')}”",
                   {"item": d.get("item_id"), "q": str(d["id"])}, origem)
    else:
        via = atual["via"]
        if respondida and atual["status"] != "ANSWERED" and not via:
            via = "fora"
            evento(conn, "resposta_externa", f"Pergunta em {d.get('item_id')} respondida direto no Mercado Livre",
                   {"q": str(d["id"])}, origem)
        conn.execute("UPDATE ep_perguntas SET status=?, resposta=?, respondida_em=?, via=? WHERE conta_id=? AND id=?",
                     (d.get("status"), d.get("resposta"), d.get("respondida_em"), via, conn.conta, str(d["id"])))
    conn.commit()


def apagar_pergunta(conn, qid):
    conn.execute("DELETE FROM ep_perguntas WHERE conta_id=? AND id=?", (conn.conta, str(qid)))
    conn.commit()


def marcar_respondida_app(conn, qid, texto):
    conn.execute("UPDATE ep_perguntas SET status='ANSWERED', resposta=?, respondida_em=?, via='app' WHERE conta_id=? AND id=?",
                 (texto, agora(), conn.conta, str(qid)))
    q = _uma(conn, "SELECT item_id FROM ep_perguntas WHERE conta_id=? AND id=?", (conn.conta, str(qid)))
    evento(conn, "resposta", f"Resposta enviada em {(q or {}).get('item_id')}", {"q": str(qid)})
    conn.commit()


# --------------------------------------------------------------------------- painel
def metricas(conn):
    """Números do armazém, todos vindos de pedidos e eventos reais."""
    t = datetime.now(timezone.utc)
    hoje_local = t.astimezone(BRT).replace(hour=0, minute=0, second=0, microsecond=0)
    hoje, sete = iso(hoje_local), iso(t - timedelta(days=7))
    ped7 = _linhas(conn, "SELECT id, etapa, full_ml, criado_em, sep_em, enviado_em, limite_em, atrasado FROM ep_pedidos "
                         "WHERE conta_id=? AND criado_em >= ?", (conn.conta, sete))
    env7 = [o for o in ped7 if o["etapa"] == "env" and not o["full_ml"] and o["enviado_em"]]
    no_prazo7 = sum(1 for o in env7 if not o["limite_em"] or o["enviado_em"] <= o["limite_em"])
    atrasos7 = sum(1 for o in ped7 if o["atrasado"]) + sum(1 for o in env7 if o["limite_em"] and o["enviado_em"] > o["limite_em"]
                                                           and not o["atrasado"])
    nf_rapida = [o for o in ped7 if o["sep_em"] and not o["full_ml"] and dt(o["sep_em"]) - dt(o["criado_em"]) <= timedelta(minutes=5)]
    rupt = _linhas(conn, "SELECT quando FROM ep_eventos WHERE conta_id=? AND tipo='ruptura' ORDER BY id DESC LIMIT 200",
                   (conn.conta,))
    rupt7 = sum(1 for r in rupt if r["quando"] >= sete)
    saude = max(0, min(100, 70 + min(30, no_prazo7 + len(nf_rapida)) - 4 * atrasos7 - 3 * rupt7))
    inicio = config(conn, "ep_inicio") or agora()
    ultima = rupt[0]["quando"] if rupt else None
    base = max(dt(ultima) if ultima else dt(inicio), dt(inicio))
    ofensiva = max(0, (hoje_local.date() - base.astimezone(BRT).date()).days)
    env_hoje = [o for o in env7 if o["enviado_em"] >= hoje]
    vend30 = {}
    trinta = iso(t - timedelta(days=30))
    anuncs = {a["chave"]: a for a in anuncios(conn)}
    for o in _linhas(conn, "SELECT chave, qtd FROM ep_pedidos WHERE conta_id=? AND criado_em >= ? AND etapa<>'cancelada'",
                     (conn.conta, trinta)):
        for c in (anuncs.get(o["chave"]) or {}).get("comp", []):
            vend30[c["sku"]] = vend30.get(c["sku"], 0) + int(c["u"]) * int(o["qtd"])
    dias_hist = max(1, min(30, (t - dt(inicio)).days or 1))
    return {"saude": saude, "ofensiva": ofensiva, "ruptura_hoje": bool(ultima and ultima >= hoje),
            "enviados_hoje": len(env_hoje), "atrasados_hoje": sum(1 for o in env_hoje if o["limite_em"] and o["enviado_em"] > o["limite_em"]),
            "nf_rapida": bool(nf_rapida), "no_prazo_7d": no_prazo7, "atrasos_7d": atrasos7, "rupturas_7d": rupt7,
            "vendas_dia_sku": {k: round(v / dias_hist, 2) for k, v in vend30.items()}, "inicio": inicio}


def estado(conn):
    """Tudo o que o site precisa para desenhar as abas."""
    garantir(conn)
    checar_atrasos(conn)
    corte = iso(datetime.now(timezone.utc) - timedelta(days=3))
    pedidos = _linhas(conn, "SELECT id, chave, qtd, titulo, etapa, full_ml, criado_em, limite_em, nf_em, sep_em, enviado_em, "
                            "picks, atrasado, valor FROM ep_pedidos WHERE conta_id=? AND (etapa IN ('venda','nf','sep') OR "
                            "criado_em >= ? OR enviado_em >= ?) ORDER BY criado_em", (conn.conta, corte, corte))
    for o in pedidos:
        o["picks"] = _j(o["picks"], [])
    envios = _linhas(conn, "SELECT id, chave, qtd, status, criado_em, despachado_em, recebido_em, recebido_qtd, picks FROM ep_envios_full "
                           "WHERE conta_id=? ORDER BY id DESC LIMIT 60", (conn.conta,))
    for e in envios:
        e["picks"] = _j(e["picks"], [])
    perguntas = _linhas(conn, "SELECT id, item_id, texto, criado_em, status, resposta, respondida_em, via FROM ep_perguntas "
                              "WHERE conta_id=? AND (status='UNANSWERED' OR criado_em >= ?) ORDER BY criado_em DESC LIMIT 200",
                        (conn.conta, iso(datetime.now(timezone.utc) - timedelta(days=15))))
    movs = _linhas(conn, "SELECT quando, tipo, sku, de, para, qtd, ref FROM ep_movimentos WHERE conta_id=? "
                         "ORDER BY id DESC LIMIT 200", (conn.conta,))
    evs = eventos_desde(conn, 0, limite=40)
    ultimo = _uma(conn, "SELECT MAX(id) AS m FROM ep_eventos WHERE conta_id=?", (conn.conta,))
    vendas7 = {}
    for r in _linhas(conn, "SELECT chave, SUM(qtd) AS n FROM ep_pedidos WHERE conta_id=? AND criado_em >= ? AND "
                           "etapa<>'cancelada' GROUP BY chave", (conn.conta, iso(datetime.now(timezone.utc) - timedelta(days=7)))):
        vendas7[r["chave"]] = int(r["n"] or 0)
    # o disponível e o livre vão prontos: a tela só mostra, não refaz as contas
    anuncs = anuncios(conn)
    por_chave = {a["chave"]: a for a in anuncs}
    livre, reserv = livres(conn, por_chave), reservas(conn, por_chave)
    for a in anuncs:
        a["disponivel"], a["disponivel_dep"] = disponivel(a, livre), disponivel_dep(a, livre)
    return {
        "agora": agora(),
        "depositos": depositos(conn), "produtos": produtos(conn), "prateleiras": prateleiras(conn),
        "livres": livre, "reservas": reserv,
        "anuncios": anuncs, "pedidos": pedidos, "envios_full": envios, "perguntas": perguntas,
        "movimentos": movs, "eventos": evs, "ultimo_evento": (ultimo or {}).get("m") or 0,
        "impacto": _j(config(conn, "ep_impacto"), None),
        "config": {"corte_ml": config(conn, "ep_corte_ml", ""), "sync_ativo": sync_ativo(conn),
                   "avatares": _j(config(conn, "ep_avatares"), {}) or {}},
        "metricas": metricas(conn), "vendas_7d": vendas7,
    }


def eventos_desde(conn, desde, limite=50):
    evs = _linhas(conn, "SELECT id, quando, tipo, origem, texto, dados FROM ep_eventos WHERE conta_id=? AND id>? "
                        "ORDER BY id DESC LIMIT ?", (conn.conta, int(desde), int(limite)))
    for e in evs:
        e["dados"] = _j(e["dados"], {})
    return list(reversed(evs))
