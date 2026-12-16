"""Lógica do sistema: banco SQLite, importação da planilha do ML, custos com histórico e relatórios."""
import io
import json
import os
import re
import sqlite3
from datetime import date, datetime

import numpy as np
import pandas as pd

DB_PATH = "vendas.db"

MESES = {"janeiro": 1, "fevereiro": 2, "março": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7,
         "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}

_COLS_VENDAS = """
    conta_id {C},
    venda TEXT NOT NULL,            -- nº da venda (pedido)
    pacote TEXT,                    -- nº do pacote, quando o pedido veio agrupado
    data TEXT NOT NULL,             -- ISO: 2026-10-05T12:12:00
    estado TEXT,
    sku TEXT NOT NULL,
    anuncio TEXT, titulo TEXT, variacao TEXT,
    unidades INTEGER NOT NULL,
    receita {R}, tarifa_venda {R}, frete_recebido {R}, tarifa_envio {R},
    ajustes {R},                    -- bônus, reembolsos parciais, acréscimos e outros descontos do ML
    total {R},                      -- valor líquido que o ML informa (já com tudo)
    cancelada INTEGER NOT NULL DEFAULT 0,
    reembolso {R},                  -- "Cancelamentos e reembolsos" do ML (negativo = devolvido ao comprador)
    motivo TEXT,                    -- motivo do cancelamento/devolução, como o ML descreve
    origem TEXT DEFAULT 'excel',    -- 'excel' (relatório do ML, valores exatos) ou 'api' (estimativa)
    CONSTRAINT vendas_conta_venda_sku_key UNIQUE(conta_id, venda, sku)
"""
_COLS_CUSTOS = """
    conta_id {C},
    sku TEXT NOT NULL,
    custo {R} NOT NULL,             -- custo unitário
    vigencia_inicio TEXT NOT NULL,  -- vale a partir deste dia (AAAA-MM-DD)
    criado_em TEXT NOT NULL,
    CONSTRAINT custos_conta_sku_vigencia_key UNIQUE(conta_id, sku, vigencia_inicio)
"""


def _schema(pg):
    """Tabelas já separadas por conta (conta_id). Cada empresa que usa o painel é uma conta;
    a DUO Utilidades é a conta 1."""
    real, pk = ("DOUBLE PRECISION", "BIGSERIAL PRIMARY KEY") if pg else ("REAL", "INTEGER PRIMARY KEY AUTOINCREMENT")
    c = "BIGINT NOT NULL DEFAULT 1 REFERENCES contas(id)" if pg else "INTEGER NOT NULL DEFAULT 1 REFERENCES contas(id)"
    agora = "TIMESTAMPTZ NOT NULL DEFAULT now()" if pg else "TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP"
    return (f"CREATE TABLE IF NOT EXISTS contas(id {pk}, nome TEXT NOT NULL, criado_em {agora});\n"
            f"CREATE TABLE IF NOT EXISTS usuarios(id {pk}, conta_id {c}, email TEXT NOT NULL UNIQUE, nome TEXT, "
            f"senha_hash TEXT NOT NULL, papel TEXT NOT NULL DEFAULT 'dono', criado_em {agora});\n"
            f"CREATE TABLE IF NOT EXISTS vendas(id {pk}, {_COLS_VENDAS.format(R=real, C=c)});\n"
            f"CREATE TABLE IF NOT EXISTS custos(id {pk}, {_COLS_CUSTOS.format(R=real, C=c)});\n"
            f"CREATE TABLE IF NOT EXISTS config(conta_id {c}, chave TEXT NOT NULL, valor TEXT, "
            "CONSTRAINT config_pkey PRIMARY KEY(conta_id, chave));\n"
            f"CREATE TABLE IF NOT EXISTS publicidade(id {pk}, conta_id {c}, mes TEXT NOT NULL, "  # mes = AAAA-MM
            f"sku TEXT NOT NULL DEFAULT '', valor {real} NOT NULL, criado_em TEXT NOT NULL, "
            "CONSTRAINT publicidade_conta_mes_sku_key UNIQUE(conta_id, mes, sku));\n"
            f"CREATE TABLE IF NOT EXISTS impostos(id {pk}, conta_id {c}, vigencia_inicio TEXT NOT NULL, "  # AAAA-MM-DD
            f"aliquota {real} NOT NULL, criado_em TEXT NOT NULL, "
            "CONSTRAINT impostos_conta_vigencia_key UNIQUE(conta_id, vigencia_inicio));\n"
            # detalhes de cada venda cancelada/devolvida consultados no Mercado Livre (tabela nova, só acrescenta)
            f"CREATE TABLE IF NOT EXISTS motivos_ml(conta_id {c}, venda TEXT NOT NULL, categoria TEXT NOT NULL, "
            "detalhe TEXT, fatos TEXT, aberto INTEGER NOT NULL DEFAULT 0, atualizado_em TEXT NOT NULL, "
            "CONSTRAINT motivos_ml_pkey PRIMARY KEY(conta_id, venda));\n"
            # Product Ads (publicidade do ML): campanhas, anúncios e o gasto real de cada anúncio por dia
            f"CREATE TABLE IF NOT EXISTS ads_campanhas(conta_id {c}, campanha_id TEXT NOT NULL, nome TEXT, status TEXT, "
            f"orcamento {real}, acos_alvo {real}, estrategia TEXT, atualizado_em TEXT, "
            "CONSTRAINT ads_campanhas_pkey PRIMARY KEY(conta_id, campanha_id));\n"
            f"CREATE TABLE IF NOT EXISTS ads_anuncios(conta_id {c}, item_id TEXT NOT NULL, campanha_id TEXT, titulo TEXT, "
            f"status TEXT, foto TEXT, preco {real}, atualizado_em TEXT, "
            "CONSTRAINT ads_anuncios_pkey PRIMARY KEY(conta_id, item_id));\n"
            f"CREATE TABLE IF NOT EXISTS ads_diario(conta_id {c}, item_id TEXT NOT NULL, dia TEXT NOT NULL, "  # dia = AAAA-MM-DD
            f"campanha_id TEXT, custo {real} NOT NULL DEFAULT 0, cliques INTEGER NOT NULL DEFAULT 0, "
            f"impressoes INTEGER NOT NULL DEFAULT 0, unidades INTEGER NOT NULL DEFAULT 0, receita {real} NOT NULL DEFAULT 0, "
            "unidades_organicas INTEGER NOT NULL DEFAULT 0, "
            "CONSTRAINT ads_diario_pkey PRIMARY KEY(conta_id, item_id, dia));")


TABELAS_DA_CONTA = ("vendas", "custos", "publicidade", "impostos", "config")

# Bancos criados antes da separação por conta: acrescenta conta_id (tudo vai para a conta 1) e refaz as
# chaves únicas. Antes, copia cada tabela para backup_antes_contas_<tabela>. Pode rodar de novo sem estragar.
_MIGRACAO_PG = """
INSERT INTO contas (id, nome) VALUES (1, 'DUO Utilidades') ON CONFLICT (id) DO NOTHING;
SELECT setval(pg_get_serial_sequence('contas', 'id'), GREATEST((SELECT MAX(id) FROM contas), 1));
ALTER TABLE vendas      ADD COLUMN IF NOT EXISTS conta_id BIGINT NOT NULL DEFAULT 1 REFERENCES contas(id);
ALTER TABLE custos      ADD COLUMN IF NOT EXISTS conta_id BIGINT NOT NULL DEFAULT 1 REFERENCES contas(id);
ALTER TABLE publicidade ADD COLUMN IF NOT EXISTS conta_id BIGINT NOT NULL DEFAULT 1 REFERENCES contas(id);
ALTER TABLE impostos    ADD COLUMN IF NOT EXISTS conta_id BIGINT NOT NULL DEFAULT 1 REFERENCES contas(id);
ALTER TABLE config      ADD COLUMN IF NOT EXISTS conta_id BIGINT NOT NULL DEFAULT 1 REFERENCES contas(id);
DO $$
DECLARE r RECORD;
BEGIN
    -- chaves únicas antigas (sem conta_id), qualquer que seja o nome delas
    FOR r IN SELECT c.conname, t.relname FROM pg_constraint c
             JOIN pg_class t ON t.oid = c.conrelid JOIN pg_namespace n ON n.oid = t.relnamespace
             WHERE n.nspname = current_schema() AND c.contype = 'u'
               AND t.relname IN ('vendas', 'custos', 'publicidade', 'impostos', 'config')
               AND NOT EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = t.oid AND a.attname = 'conta_id'
                               AND a.attnum = ANY (c.conkey))
    LOOP
        EXECUTE format('ALTER TABLE %I DROP CONSTRAINT %I', r.relname, r.conname);
    END LOOP;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'vendas_conta_venda_sku_key') THEN
        ALTER TABLE vendas ADD CONSTRAINT vendas_conta_venda_sku_key UNIQUE (conta_id, venda, sku);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'custos_conta_sku_vigencia_key') THEN
        ALTER TABLE custos ADD CONSTRAINT custos_conta_sku_vigencia_key UNIQUE (conta_id, sku, vigencia_inicio);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'publicidade_conta_mes_sku_key') THEN
        ALTER TABLE publicidade ADD CONSTRAINT publicidade_conta_mes_sku_key UNIQUE (conta_id, mes, sku);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'impostos_conta_vigencia_key') THEN
        ALTER TABLE impostos ADD CONSTRAINT impostos_conta_vigencia_key UNIQUE (conta_id, vigencia_inicio);
    END IF;
    -- config: a chave primária passa a ser (conta, chave)
    IF NOT EXISTS (SELECT 1 FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid
                   JOIN pg_namespace n ON n.oid = t.relnamespace
                   WHERE n.nspname = current_schema() AND t.relname = 'config' AND c.contype = 'p'
                     AND array_length(c.conkey, 1) = 2) THEN
        FOR r IN SELECT c.conname FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid
                 JOIN pg_namespace n ON n.oid = t.relnamespace
                 WHERE n.nspname = current_schema() AND t.relname = 'config' AND c.contype = 'p'
        LOOP
            EXECUTE format('ALTER TABLE config DROP CONSTRAINT %I', r.conname);
        END LOOP;
        ALTER TABLE config ADD CONSTRAINT config_pkey PRIMARY KEY (conta_id, chave);
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS vendas_conta_data_idx ON vendas (conta_id, data);
CREATE INDEX IF NOT EXISTS custos_conta_sku_idx ON custos (conta_id, sku);
"""


class Banco:
    """Camada fina para o resto do código funcionar igual em SQLite (local) e Postgres (nuvem).

    O SQL é escrito com '?'; no Postgres ele é convertido para '%s'. Se a conexão cair
    (o banco gratuito "dorme" quando fica parado), reconecta sozinho uma vez.
    """

    def __init__(self, url=None, path=None, conta=1, con=None):
        self.url, self.path = url, path or DB_PATH
        self.pg = bool(url)
        self.conta = int(conta)  # todas as leituras e gravações ficam dentro desta conta
        if con is not None:  # conexão já aberta (reaproveitada pelo servidor)
            self.con = con
        else:
            self._abrir()

    def _abrir(self):
        if self.pg:
            import psycopg2
            self.con = psycopg2.connect(self.url, connect_timeout=20, keepalives=1, keepalives_idle=30,
                                        keepalives_interval=10, keepalives_count=3)
        else:
            self.con = sqlite3.connect(self.path, check_same_thread=False)

    def _erros_conexao(self):
        if not self.pg:
            return ()
        import psycopg2
        return (psycopg2.OperationalError, psycopg2.InterfaceError)

    def _com_retry(self, fn):
        try:
            return fn()
        except self._erros_conexao():
            try:
                self.con.close()
            except Exception:
                pass
            self._abrir()
            return fn()
        except Exception:
            if self.pg:
                self.con.rollback()  # não deixa a conexão presa numa transação com erro
            raise

    def _sql(self, sql):
        return sql.replace("?", "%s") if self.pg else sql

    def execute(self, sql, params=()):
        def run():
            cur = self.con.cursor()
            p = tuple(params)
            cur.execute(self._sql(sql), p if (p or not self.pg) else None)
            return cur
        return self._com_retry(run)

    def executemany(self, sql, linhas):
        def run():
            cur = self.con.cursor()
            if self.pg:
                from psycopg2.extras import execute_batch
                execute_batch(cur, self._sql(sql), linhas, page_size=200)
            else:
                cur.executemany(sql, linhas)
            return cur
        return self._com_retry(run)

    def commit(self):
        self._com_retry(self.con.commit)

    def df(self, sql, params=()):
        cur = self.execute(sql, params)
        cols = [d[0] for d in cur.description]
        out = pd.DataFrame(cur.fetchall(), columns=cols)
        if self.pg:
            self.con.commit()  # encerra a transação de leitura
        return out

    def _uma(self, sql, params):
        """Consulta que devolve se achou alguma linha, sem encerrar a transação (no Postgres, encerrar
        soltaria a trava da migração)."""
        if self.pg:
            cur = self.con.cursor()
            cur.execute(self._sql(sql), params)
            return cur.fetchone() is not None
        return self.con.execute(sql, params).fetchone() is not None

    def _tem_tabela(self, tabela):
        if self.pg:
            return self._uma("SELECT 1 FROM information_schema.tables WHERE table_schema = current_schema() "
                             "AND table_name = ?", (tabela,))
        return self._uma("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tabela,))

    def _tem_coluna(self, tabela, coluna):
        if self.pg:
            return self._uma("SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
                             "AND table_name = ? AND column_name = ?", (tabela, coluna))
        return coluna in [r[1] for r in self.con.execute(f"PRAGMA table_info({tabela})")]

    def _antigas(self):
        """Tabelas que existem mas ainda não têm conta_id (banco anterior à separação por conta)."""
        return [t for t in TABELAS_DA_CONTA if self._tem_tabela(t) and not self._tem_coluna(t, "conta_id")]

    def criar_tabelas(self):
        if self.pg:
            self._com_retry(self._criar_pg)
        else:
            self._migrar_sqlite(self._antigas())

    def _criar_pg(self):
        """Tudo numa transação só: se algo falhar, nada muda. A trava evita duas migrações ao mesmo
        tempo (servidor, busca automática e painel antigo podem abrir o banco juntos)."""
        cur = self.con.cursor()
        cur.execute("SELECT pg_advisory_xact_lock(424242)")
        antigas = self._antigas()
        cur.execute(_schema(True))
        for t in antigas:  # cópia de segurança antes de mexer
            cur.execute(f"CREATE TABLE IF NOT EXISTS backup_antes_contas_{t} AS SELECT * FROM {t}")
        cur.execute(_MIGRACAO_PG)
        cur.execute("ALTER TABLE vendas ADD COLUMN IF NOT EXISTS origem TEXT DEFAULT 'excel'")
        cur.execute("ALTER TABLE vendas ADD COLUMN IF NOT EXISTS reembolso DOUBLE PRECISION")
        cur.execute("ALTER TABLE vendas ADD COLUMN IF NOT EXISTS motivo TEXT")
        self.con.commit()

    def _migrar_sqlite(self, antigas):
        """SQLite não troca chave única de tabela existente: renomeia a antiga, cria a nova e copia."""
        cx = self.con
        if antigas:
            if "vendas" in antigas and "origem" not in [r[1] for r in cx.execute("PRAGMA table_info(vendas)")]:
                cx.execute("ALTER TABLE vendas ADD COLUMN origem TEXT DEFAULT 'excel'")
            for t in antigas:
                cx.execute(f"ALTER TABLE {t} RENAME TO backup_antes_contas_{t}")
        cx.executescript(_schema(False))
        for col, tipo in (("reembolso", "REAL"), ("motivo", "TEXT")):  # colunas novas em bancos já existentes
            if col not in [r[1] for r in cx.execute("PRAGMA table_info(vendas)")]:
                cx.execute(f"ALTER TABLE vendas ADD COLUMN {col} {tipo}")
        cx.execute("INSERT OR IGNORE INTO contas(id, nome) VALUES (1, 'DUO Utilidades')")
        for t in antigas:
            novas = {r[1] for r in cx.execute(f"PRAGMA table_info({t})")}
            cols = [r[1] for r in cx.execute(f"PRAGMA table_info(backup_antes_contas_{t})") if r[1] in novas]
            lista = ", ".join(cols)
            cx.execute(f"INSERT INTO {t}({lista}, conta_id) SELECT {lista}, 1 FROM backup_antes_contas_{t}")
        cx.commit()


VERSAO_TABELAS = 8  # aumente sempre que mudar _schema / criar_tabelas


def garantir_tabelas(conn):
    """Cria/atualiza as tabelas se esta conexão ainda não fez isso nesta versão do código.
    Necessário quando uma conexão é reaproveitada entre versões do código."""
    if getattr(conn, "versao_tabelas", None) != VERSAO_TABELAS:
        conn.criar_tabelas()
        conn.versao_tabelas = VERSAO_TABELAS
    return conn


def conectar(path=None, url=None, conta=1):
    """Postgres se houver URL (parâmetro ou variável DATABASE_URL); senão SQLite local."""
    url = url or os.environ.get("DATABASE_URL")
    return garantir_tabelas(Banco(url=url, path=path, conta=conta))


# --------------------------------------------------------------------------- importação
def _num(x):
    s = str(x).strip()
    if s in ("", "nan", "None"):
        return 0.0
    if "," in s and "." not in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def _data(s):
    m = re.search(r"(\d{1,2}) de (\w+) de (\d{4}) (\d{2}):(\d{2})", str(s), flags=re.I)
    if not m:
        raise ValueError(f"Data não reconhecida: {s!r}")
    d, mes, a, h, mi = m.groups()
    return datetime(int(a), MESES[mes.lower()], int(d), int(h), int(mi)).isoformat()


def _ratear(valor, pesos):
    """Divide 'valor' proporcionalmente aos pesos, fechando os centavos na última linha."""
    tot = sum(pesos)
    pesos = [1.0] * len(pesos) if tot == 0 else pesos
    tot = sum(pesos)
    partes = [round(valor * p / tot, 2) for p in pesos]
    partes[-1] = round(valor - sum(partes[:-1]), 2)
    return partes


COLUNAS = {  # nome na planilha -> chave interna (usa a 1ª ocorrência de cada nome)
    "N.º de venda": "venda", "Data de venda": "data", "Estado": "estado", "Unidades": "un",
    "Receita por produtos (BRL)": "receita", "Tarifa de venda e impostos (BRL)": "tarifa_venda",
    "Receita por envio (BRL)": "frete_recebido", "Tarifas de envio (BRL)": "tarifa_envio",
    "Cancelamentos e reembolsos (BRL)": "cancel", "Total (BRL)": "total", "SKU": "sku",
    "# de anúncio": "anuncio", "Título do anúncio": "titulo", "Variação": "variacao",
    "Preço unitário de venda do anúncio (BRL)": "preco_unit",
}
COLUNAS_OPCIONAIS = {  # usadas quando existem na planilha
    "Descrição do status": "descricao",
}


def ler_planilha(arquivo):
    """Lê o Excel de vendas do Mercado Livre e devolve um DataFrame com 1 linha por produto vendido.

    Pedidos em pacote vêm como uma linha-cabeçalho (com todo o dinheiro) seguida de linhas por
    produto (sem valores): o dinheiro do cabeçalho é rateado entre os produtos pelo preço.
    Dados pessoais dos compradores nunca são lidos.
    """
    raw = pd.read_excel(arquivo, header=None, dtype=str).fillna("")
    topo = raw.index[raw[0].str.strip() == "N.º de venda"]
    if len(topo) == 0:
        raise ValueError("Não encontrei o cabeçalho 'N.º de venda'. É o relatório de vendas do Mercado Livre?")
    h = topo[0]
    pos = {}
    for i, nome in enumerate(raw.iloc[h].tolist()):
        chave = COLUNAS.get(nome) or COLUNAS_OPCIONAIS.get(nome)
        if chave and chave not in pos:
            pos[chave] = i
    faltam = [n for n, k in COLUNAS.items() if k not in pos]
    if faltam:
        raise ValueError(f"Colunas não encontradas na planilha: {faltam}")
    corpo = [{k: str(r[i]).strip() for k, i in pos.items()} for r in raw.iloc[h + 1:].itertuples(index=False)]
    corpo = [{"descricao": "", **r} for r in corpo if r["venda"]]

    linhas, i, n = [], 0, len(corpo)
    while i < n:
        r = corpo[i]
        if r["un"] == "":  # cabeçalho de pacote: filhos = linhas seguintes sem dinheiro
            filhos, j = [], i + 1
            while j < n and corpo[j]["un"] != "" and corpo[j]["total"] == "" and _num(corpo[j]["receita"]) == 0:
                filhos.append(corpo[j])
                j += 1
            if filhos:
                linhas += _linhas_pacote(r, filhos)
            i = j
        else:
            linhas.append(_linha(r, r, None))
            i += 1
    df = pd.DataFrame(linhas)
    if df.empty:
        raise ValueError("Nenhuma venda encontrada na planilha.")
    return df


def _cancelada(cab):
    rec, canc = _num(cab["receita"]), _num(cab["cancel"])
    return int(canc < 0 and abs(canc) >= 0.5 * rec)


def _motivo(cab):
    """Motivo do cancelamento: a descrição do status do ML (ou o próprio estado, se não houver)."""
    desc = str(cab.get("descricao") or "").strip()
    est = str(cab.get("estado") or "").strip()
    return desc or est or None


def _linha(cab, r, pacote, partes=None):
    un = int(_num(r["un"]))
    canc = _cancelada(cab)
    base = {
        "venda": r["venda"], "pacote": pacote, "data": _data(r["data"]), "estado": r["estado"],
        "sku": r["sku"] or r["anuncio"] or "(sem SKU)", "anuncio": r["anuncio"], "titulo": r["titulo"],
        "variacao": r["variacao"], "unidades": un, "cancelada": canc,
        "motivo": _motivo(cab) if canc else None,
    }
    p = partes or {k: _num(cab[k]) for k in ("receita", "tarifa_venda", "frete_recebido", "tarifa_envio", "total", "cancel")}
    base.update(p)
    base["reembolso"] = base.pop("cancel")
    base["ajustes"] = round(base["total"] - base["receita"] - base["tarifa_venda"]
                            - base["frete_recebido"] - base["tarifa_envio"], 2)
    return base


def _linhas_pacote(cab, filhos):
    pesos = [_num(f["preco_unit"]) * _num(f["un"]) for f in filhos]
    campos = {k: _ratear(_num(cab[k]), pesos) for k in ("receita", "tarifa_venda", "frete_recebido", "tarifa_envio", "total", "cancel")}
    return [_linha(cab, f, cab["venda"], {k: campos[k][i] for k in campos}) for i, f in enumerate(filhos)]


COLS_GRAVAR = ["conta_id", "venda", "pacote", "data", "estado", "sku", "anuncio", "titulo", "variacao", "unidades", "receita",
               "tarifa_venda", "frete_recebido", "tarifa_envio", "ajustes", "total", "cancelada", "reembolso", "motivo", "origem"]


def _sem_nan(x):
    """NaN do pandas vira NULL no banco (no Postgres, NaN numa coluna de texto viraria o texto 'NaN')."""
    return None if isinstance(x, float) and x != x else x


def importar(conn, df):
    """Grava as vendas do relatório Excel. Reimportar o mesmo período não duplica: atualiza
    (status e valores mudam com o tempo). O Excel tem os valores exatos, então ele substitui
    as vendas que tinham vindo pela API (estimativas)."""
    df = df.copy()
    for c in ("reembolso", "motivo"):
        if c not in df.columns:
            df[c] = None
    df["origem"] = "excel"
    df["conta_id"] = conn.conta
    cols = COLS_GRAVAR
    upd = ", ".join(f"{c}=excluded.{c}" for c in cols if c not in ("conta_id", "venda", "sku"))
    sql = (f"INSERT INTO vendas({','.join(cols)}) VALUES({','.join('?' * len(cols))}) "
           f"ON CONFLICT(conta_id, venda, sku) DO UPDATE SET {upd}")
    ex = conn.df("SELECT venda, sku, origem FROM vendas WHERE conta_id=?", (conn.conta,))
    registros = df.to_dict("records")
    # a API e o Excel podem escrever o SKU de jeitos diferentes: apaga a versão da API antes
    vendas_excel = {str(r["venda"]) for r in registros}
    api_substituir = sorted({v for v, o in zip(ex["venda"], ex["origem"]) if o == "api" and v in vendas_excel})
    if api_substituir:
        conn.executemany("DELETE FROM vendas WHERE conta_id=? AND origem='api' AND venda=?",
                         [(conn.conta, v) for v in api_substituir])
        ex = ex[~((ex["origem"] == "api") & ex["venda"].isin(api_substituir))]
    existentes = set(zip(ex["venda"], ex["sku"]))
    atualizadas = sum((r["venda"], r["sku"]) in existentes for r in registros)
    conn.executemany(sql, [tuple(_sem_nan(r[c]) for c in cols) for r in registros])
    conn.commit()
    return len(registros) - atualizadas, atualizadas


def importar_api(conn, df):
    """Grava vendas vindas da API. Só acrescenta pedidos que ainda não estão no banco; os que já
    existem não têm os valores mexidos (o Excel é mais exato), só passam a 'cancelada' se o ML
    informar cancelamento. Devolve (novas, marcadas_canceladas)."""
    if df.empty:
        return 0, 0
    df = df.copy()
    for c in ("reembolso", "motivo"):
        if c not in df.columns:
            df[c] = None
    df["origem"] = "api"
    df["conta_id"] = conn.conta
    ex = conn.df("SELECT venda, cancelada FROM vendas WHERE conta_id=?", (conn.conta,))
    ja = set(ex["venda"])
    ja_cancel = set(ex.loc[ex["cancelada"].astype(int) == 1, "venda"])
    novos = df[~df["venda"].isin(ja)]
    cancelar = sorted(set(df.loc[df["venda"].isin(ja) & (df["cancelada"] == 1), "venda"]) - ja_cancel)
    if len(novos):
        cols = COLS_GRAVAR
        sql = (f"INSERT INTO vendas({','.join(cols)}) VALUES({','.join('?' * len(cols))}) "
               f"ON CONFLICT(conta_id, venda, sku) DO NOTHING")
        conn.executemany(sql, [tuple(_sem_nan(r[c]) for c in cols) for r in novos.to_dict("records")])
    if cancelar:
        # o Excel tem o reembolso exato; para as vendas da API, o ML devolve a receita ao comprador
        motivos = df[df["venda"].isin(cancelar)].groupby("venda")["motivo"].first().dropna().to_dict()
        conn.executemany("UPDATE vendas SET cancelada=1, motivo=COALESCE(motivo, ?), "
                         "reembolso=CASE WHEN origem='api' AND reembolso IS NULL THEN -receita ELSE reembolso END "
                         "WHERE conta_id=? AND venda=?",
                         [(motivos.get(v), conn.conta, v) for v in cancelar])
    conn.commit()
    return len(novos), len(cancelar)


# --------------------------------------------------------------------------- configurações (tokens da API)
def ler_config(conn, chave):
    d = conn.df("SELECT valor FROM config WHERE conta_id=? AND chave=?", (conn.conta, chave))
    return None if d.empty else d["valor"].iloc[0]


def gravar_config(conn, chave, valor):
    conn.execute("INSERT INTO config(conta_id, chave, valor) VALUES(?,?,?) "
                 "ON CONFLICT(conta_id, chave) DO UPDATE SET valor=excluded.valor", (conn.conta, chave, valor))
    conn.commit()


def apagar_config(conn, chave):
    conn.execute("DELETE FROM config WHERE conta_id=? AND chave=?", (conn.conta, chave))
    conn.commit()


# --------------------------------------------------------------------------- motivo dos cancelamentos
CATEGORIAS = ["Cancelada antes da entrega", "Devolvida pelo cliente", "Problema na entrega",
              "Defeito no produto", "Outros"]
ANTES, DEVOLVIDA, ENTREGA, DEFEITO, OUTROS = CATEGORIAS

_PALAVRAS = [  # (categoria, trechos) na ordem em que são testados
    (DEFEITO, ("defeito", "defeituos", "danificad", "quebrad", "avariad", "não funciona", "nao funciona",
               "diferente do anúncio", "incomplet", "produto trocado", "produto errado")),
    (ENTREGA, ("não entregue", "nao entregue", "não recebi", "nao recebi", "não recebeu", "não chegou",
               "nao chegou", "extravi", "perdid", "roubad", "atras", "endereço", "envio", "transport",
               "remetente", "não retirad")),
    (DEVOLVIDA, ("devolu", "devolv", "reclama", "mediaç", "mediac")),
    (ANTES, ("cancel", "arrepend", "desist")),
]
_ARREPENDIMENTO = ("arrepend", "desist", "não gost", "nao gost", "não quer", "nao quer", "mudou de ideia",
                   "não serve", "nao serve", "não precisa", "tamanho", "comprou por engano", "engano")


def classificar_texto(texto):
    """Categoria a partir só do texto do motivo/estado (planilha do ML), quando não há detalhes da API."""
    t = str(texto or "").lower()
    for cat, trechos in _PALAVRAS:
        if any(x in t for x in trechos):
            return cat
    return OUTROS


ENVIO_PROBLEMA = {"lost": "extraviado", "stolen": "roubado", "damaged": "danificado no transporte",
                  "returning_to_sender": "voltando para o vendedor", "returned_to_sender": "devolvido ao vendedor",
                  "returned": "devolvido ao vendedor", "refused_delivery": "recusado na entrega",
                  "unclaimed": "não retirado pelo comprador", "delayed": "atrasado", "bad_address": "endereço errado",
                  "receiver_absent": "comprador ausente", "not_visited": "não visitado", "claimed_me": "reclamação no envio"}
DEVOLUCAO_STATUS = {"opened": "aberta", "shipped": "a caminho de volta", "delivered": "produto voltou para você",
                    "closed": "finalizada", "not_delivered": "não chegou de volta", "cancelled": "cancelada",
                    "failed": "falhou", "expired": "expirada", "pending": "pendente", "label_generated": "etiqueta gerada"}


_DESC_ENTREGA = ("shipment was not delivered", "not delivered", "shipping", "lost", "returned to sender")
# o ML manda o motivo do cancelamento em inglês; as frases que aparecem, em português
_TRADUCOES = [
    ("cancel_purchase", "o comprador pediu o cancelamento"),
    ("splitted the pack", "o Mercado Livre dividiu o pacote"),
    ("split the pack", "o Mercado Livre dividiu o pacote"),
    ("fraud", "suspeita de fraude"),
    ("buyer_regrets", "o comprador se arrependeu"),
    ("out_of_stock", "sem estoque"),
    ("no_stock", "sem estoque"),
    ("buyer_didnt_pay", "o comprador não pagou"),
    ("payment", "pagamento não aprovado"),
    ("expired", "prazo expirou"),
    ("unpaid", "o comprador não pagou"),
]


def traduzir_cancelamento(desc):
    """Texto do cancel_detail do ML (em inglês) em português; o que não for conhecido fica como veio."""
    t = str(desc or "").strip()
    baixo = t.lower()
    for trecho, pt in _TRADUCOES:
        if trecho in baixo:
            return pt
    return t


def _nome_motivo(c):
    return (c.get("motivo_nome") or c.get("motivo_detalhe") or "").strip()


def classificar(fatos, texto=None):
    """(categoria, detalhe) de uma venda cancelada/devolvida, a partir dos dados do Mercado Livre.

    fatos (o que ml_api.detalhes_venda junta): pedido {status, cancel {group, description, requested_by}},
    envio {status, substatus}, reclamacoes [{tipo, motivo_id, motivo_nome, status}], devolucao {status}.
    Ordem: reclamação de não recebido (PNR) > reclamação de defeito/diferente (PDD) > devolução >
    problema no envio > cancelamento. Sem nada disso, usa o texto da planilha."""
    f = fatos or {}
    recl = f.get("reclamacoes") or []
    envio = f.get("envio") or {}
    ped = f.get("pedido") or {}
    canc = ped.get("cancel") or {}
    dev = f.get("devolucao")

    pnr = [c for c in recl if str(c.get("motivo_id") or "").upper().startswith("PNR")]
    if pnr:
        return ENTREGA, "Reclamação: " + (_nome_motivo(pnr[0]) or "o comprador não recebeu o produto")
    pdd = [c for c in recl if str(c.get("motivo_id") or "").upper().startswith("PDD")]
    if pdd:
        nome = _nome_motivo(pdd[0])
        if any(x in nome.lower() for x in _ARREPENDIMENTO):
            return DEVOLVIDA, "Devolução: " + nome
        return DEFEITO, "Reclamação: " + (nome or "produto com defeito ou diferente do anúncio")
    if dev or any(c.get("tipo") == "return" for c in recl):
        st = DEVOLUCAO_STATUS.get(str((dev or {}).get("status") or ""), "")
        return DEVOLVIDA, "Devolução" + (f" {st}" if st else " pelo comprador")
    sub = str(envio.get("substatus") or "")
    if sub in ENVIO_PROBLEMA:
        return ENTREGA, f"Envio {ENVIO_PROBLEMA[sub]}"
    if envio.get("status") == "not_delivered":
        return ENTREGA, "Envio não entregue"
    desc = str(canc.get("description") or "").strip()
    if str(canc.get("group") or "").lower() == "shipping" or any(x in desc.lower() for x in _DESC_ENTREGA):
        return ENTREGA, "Cancelada: envio não entregue"
    if ped.get("status") == "cancelled" or canc:
        if envio.get("status") == "delivered":
            return DEVOLVIDA, "Cancelada depois da entrega"
        quem = {"buyer": "pelo comprador", "seller": "por você", "fraud": "por prevenção a fraude",
                "mediator": "pela mediação do ML"}.get(str(canc.get("requested_by") or "").lower(), "")
        motivo = traduzir_cancelamento(desc)
        return ANTES, " ".join(x for x in ("Cancelada", quem) if x) + (f": {motivo}" if motivo else "")
    if any(c.get("tipo") == "cancel_purchase" for c in recl):
        return ANTES, "Cancelada pelo comprador"
    if recl:
        return OUTROS, "Mediação: " + (_nome_motivo(recl[0]) or "sem motivo informado")
    return classificar_texto(texto), None


def salvar_motivo_ml(conn, venda, categoria, detalhe, fatos, aberto=False):
    import json
    agora = datetime.now().isoformat(timespec="seconds")
    conn.execute("INSERT INTO motivos_ml(conta_id, venda, categoria, detalhe, fatos, aberto, atualizado_em) "
                 "VALUES(?,?,?,?,?,?,?) ON CONFLICT(conta_id, venda) DO UPDATE SET categoria=excluded.categoria, "
                 "detalhe=excluded.detalhe, fatos=excluded.fatos, aberto=excluded.aberto, "
                 "atualizado_em=excluded.atualizado_em",
                 (conn.conta, str(venda), categoria, detalhe, json.dumps(fatos, ensure_ascii=False), int(bool(aberto)), agora))
    conn.commit()


def motivos_ml(conn):
    """Detalhes já consultados no ML: DataFrame com venda, categoria, detalhe, fatos (JSON), aberto, atualizado_em."""
    return conn.df("SELECT venda, categoria, detalhe, fatos, aberto, atualizado_em FROM motivos_ml WHERE conta_id=?",
                   (conn.conta,))


def vendas_sem_detalhe(conn, inicio=None, fim=None, horas_reconsulta=12):
    """Vendas canceladas do período (mais recentes primeiro) que ainda não foram consultadas no ML,
    ou cuja reclamação/devolução estava em aberto na última consulta (há mais de 'horas_reconsulta')."""
    sql = "SELECT venda, MAX(data) AS data FROM vendas WHERE conta_id=? AND cancelada=1"
    p = [conn.conta]
    if inicio:
        sql += " AND data >= ?"
        p.append(f"{pd.Timestamp(inicio):%Y-%m-%d}")
    if fim:
        sql += " AND data < ?"
        p.append(f"{pd.Timestamp(fim) + pd.Timedelta(days=1):%Y-%m-%d}")
    v = conn.df(sql + " GROUP BY venda ORDER BY data DESC", tuple(p))
    if v.empty:
        return []
    m = motivos_ml(conn)
    limite = (datetime.now() - pd.Timedelta(hours=horas_reconsulta)).isoformat(timespec="seconds")
    feitas = set(m.loc[(m["aberto"] == 0) | (m["atualizado_em"] > limite), "venda"]) if not m.empty else set()
    return [x for x in v["venda"].astype(str) if x not in feitas]


# --------------------------------------------------------------------------- custos
def salvar_custo(conn, sku, custo, vigencia):
    """Grava custo unitário vigente a partir de 'vigencia'. Vendas anteriores a essa data não mudam."""
    conn.execute(
        "INSERT INTO custos(conta_id, sku, custo, vigencia_inicio, criado_em) VALUES(?,?,?,?,?) "
        "ON CONFLICT(conta_id, sku, vigencia_inicio) DO UPDATE SET custo=excluded.custo, criado_em=excluded.criado_em",
        (conn.conta, sku, float(custo), pd.Timestamp(vigencia).date().isoformat(), datetime.now().isoformat(timespec="seconds")))
    conn.commit()


def substituir_historico(conn, sku, custo, vigencia):
    """Apaga o histórico do SKU e deixa um único custo (corrige também as vendas antigas)."""
    conn.execute("DELETE FROM custos WHERE conta_id=? AND sku=?", (conn.conta, sku))
    salvar_custo(conn, sku, custo, vigencia)


def apagar_custo(conn, custo_id):
    conn.execute("DELETE FROM custos WHERE conta_id=? AND id=?", (conn.conta, int(custo_id)))
    conn.commit()


def historico_custos(conn, sku=None):
    q = "SELECT id, sku, custo, vigencia_inicio FROM custos WHERE conta_id=?"
    args = (conn.conta,)
    if sku:
        q, args = q + " AND sku=?", (conn.conta, sku)
    return conn.df(q + " ORDER BY sku, vigencia_inicio DESC", args)


# --------------------------------------------------------------------------- dados + custo
def carregar(conn):
    """Vendas com o custo vigente na data de cada venda (merge_asof) e o lucro calculado."""
    v = conn.df("SELECT * FROM vendas WHERE conta_id=?", (conn.conta,))
    if v.empty:
        return v
    v["data_dt"] = pd.to_datetime(v["data"])
    v["dia"] = v["data_dt"].dt.normalize()
    v["cancelada"] = v["cancelada"].astype(bool)
    c = conn.df("SELECT sku, custo, vigencia_inicio FROM custos WHERE conta_id=?", (conn.conta,))
    v = v.sort_values("dia")
    if c.empty:
        v["custo_unit"] = np.nan
    else:
        c["vig"] = pd.to_datetime(c["vigencia_inicio"])
        c = c.sort_values("vig")[["sku", "custo", "vig"]]
        v = pd.merge_asof(v, c, left_on="dia", right_on="vig", by="sku", direction="backward")
        v = v.rename(columns={"custo": "custo_unit"}).drop(columns="vig")
    v["sem_custo"] = v["custo_unit"].isna() & ~v["cancelada"]
    # cancelada/devolvida: o produto volta ao estoque, então não há custo de mercadoria
    v["custo_total"] = np.where(v["cancelada"], 0.0, v["custo_unit"] * v["unidades"])
    v = aplicar_imposto(v, listar_impostos(conn))
    v["lucro"] = np.where(v["sem_custo"], np.nan, v["total"] - v["custo_total"] - v["imposto"])
    return v.sort_values("data_dt", ascending=False).reset_index(drop=True)


# --------------------------------------------------------------------------- imposto sobre a venda
def salvar_imposto(conn, aliquota, vigencia):
    """Alíquota (%) sobre a receita das vendas a partir de 'vigencia'. Vendas anteriores não mudam."""
    conn.execute(
        "INSERT INTO impostos(conta_id, vigencia_inicio, aliquota, criado_em) VALUES(?,?,?,?) "
        "ON CONFLICT(conta_id, vigencia_inicio) DO UPDATE SET aliquota=excluded.aliquota, criado_em=excluded.criado_em",
        (conn.conta, pd.Timestamp(vigencia).date().isoformat(), float(aliquota), datetime.now().isoformat(timespec="seconds")))
    conn.commit()


def apagar_imposto(conn, imposto_id):
    conn.execute("DELETE FROM impostos WHERE conta_id=? AND id=?", (conn.conta, int(imposto_id)))
    conn.commit()


def listar_impostos(conn):
    return conn.df("SELECT id, vigencia_inicio, aliquota FROM impostos WHERE conta_id=? ORDER BY vigencia_inicio DESC",
                   (conn.conta,))


def aplicar_imposto(v, impostos):
    """Coloca em cada venda a alíquota vigente na data dela e o valor do imposto (receita × alíquota).
    Venda cancelada/devolvida não paga imposto; antes da primeira alíquota cadastrada, imposto = 0."""
    v = v.copy()
    if impostos is None or impostos.empty or v.empty:
        v["aliquota"] = 0.0
    else:
        i = impostos.copy()
        i["vig"] = pd.to_datetime(i["vigencia_inicio"]).astype(v["dia"].dtype)
        i = i.sort_values("vig")[["vig", "aliquota"]]
        ordem = v.index
        v = pd.merge_asof(v.sort_values("dia").reset_index(), i, left_on="dia", right_on="vig",
                          direction="backward").set_index("index").drop(columns="vig").loc[ordem]
        v.index.name = None
        v["aliquota"] = v["aliquota"].fillna(0.0)
    v["imposto"] = np.where(v["cancelada"], 0.0, v["receita"] * v["aliquota"] / 100)
    return v


def skus_sem_custo(v):
    """SKUs com vendas sem custo vigente na data da venda."""
    if v.empty:
        return pd.DataFrame(columns=["sku", "produto", "vendas", "desde"])
    s = v[v["sem_custo"]]
    g = s.groupby("sku").agg(vendas=("venda", "count"), desde=("dia", "min"), titulo=("titulo", "first")).reset_index()
    g["produto"] = g["titulo"].str.slice(0, 60)
    return g.drop(columns="titulo").sort_values("vendas", ascending=False).reset_index(drop=True)


def anuncio_por_sku(v):
    """{sku: número do anúncio (MLB...) da venda mais recente do SKU}."""
    if v.empty or "anuncio" not in v.columns:
        return {}
    d = v[v["anuncio"].fillna("").astype(str).str.startswith("MLB")].sort_values("data_dt")
    return d.groupby("sku")["anuncio"].last().to_dict()


def nomes_produtos(v):
    return v.sort_values("data_dt").groupby("sku")["titulo"].last().str.slice(0, 60).to_dict() if not v.empty else {}


# --------------------------------------------------------------------------- publicidade
SEM_VENDAS = "(sem vendas no período)"


def salvar_publicidade(conn, mes, valor, sku=""):
    """Gasto com publicidade de um mês (AAAA-MM). sku vazio = conta inteira (rateado pela receita)."""
    conn.execute(
        "INSERT INTO publicidade(conta_id, mes, sku, valor, criado_em) VALUES(?,?,?,?,?) "
        "ON CONFLICT(conta_id, mes, sku) DO UPDATE SET valor=excluded.valor, criado_em=excluded.criado_em",
        (conn.conta, str(mes)[:7], sku or "", float(valor), datetime.now().isoformat(timespec="seconds")))
    conn.commit()


def apagar_publicidade(conn, pub_id):
    conn.execute("DELETE FROM publicidade WHERE conta_id=? AND id=?", (conn.conta, int(pub_id)))
    conn.commit()


def arquivar_publicidade_manual(conn):
    """Tira do cálculo todos os lançamentos manuais de publicidade da conta, guardando antes uma cópia em
    publicidade_backup_manual (com a data em que foram arquivados). Devolve quantos foram arquivados."""
    real = "DOUBLE PRECISION" if conn.pg else "REAL"
    conn.execute(f"CREATE TABLE IF NOT EXISTS publicidade_backup_manual(id BIGINT, conta_id BIGINT, mes TEXT, sku TEXT, "
                 f"valor {real}, criado_em TEXT, arquivado_em TEXT)")
    n = int(conn.df("SELECT COUNT(*) AS n FROM publicidade WHERE conta_id=?", (conn.conta,))["n"].iloc[0])
    agora = datetime.now().isoformat(timespec="seconds")
    conn.execute("INSERT INTO publicidade_backup_manual(id, conta_id, mes, sku, valor, criado_em, arquivado_em) "
                 "SELECT id, conta_id, mes, sku, valor, criado_em, ? FROM publicidade WHERE conta_id=?", (agora, conn.conta))
    conn.execute("DELETE FROM publicidade WHERE conta_id=?", (conn.conta,))
    conn.commit()
    return n


def listar_publicidade(conn):
    return conn.df("SELECT id, mes, sku, valor FROM publicidade WHERE conta_id=? ORDER BY mes DESC, sku", (conn.conta,))


def publicidade_rateada(pub, v_todos, inicio, fim, freq, ads=None, v_ads=None):
    """Distribui a publicidade por período e por SKU dentro de [inicio, fim].

    Nos dias em que há gasto real do Product Ads (ads = ler_ads(), sincronizado do Mercado Livre), vale
    o gasto real de cada anúncio, levado ao SKU pelas vendas de cada variação (ads_por_sku); os lançamentos
    manuais desses dias são ignorados para não contar duas vezes. Nos outros dias vale o lançamento manual:
    o valor de cada mês é espalhado igualmente pelos dias do mês (assim relatórios diários, semanais e
    períodos quebrados recebem a parte certa) e o gasto da conta inteira é dividido entre os SKUs pela
    receita de cada um no período; se no período não houve venda, fica em SEM_VENDAS.
    v_ads = vendas usadas para levar o gasto do anúncio às variações (padrão: v_todos).
    Devolve colunas _p, sku, publicidade.
    """
    vazio = pd.DataFrame(columns=["_p", "sku", "publicidade"])
    inicio, fim = pd.Timestamp(inicio).normalize(), pd.Timestamp(fim).normalize()
    cob = ads["cobertura"] if ads else None
    reais = pd.DataFrame(columns=["dia", "sku", "valor"])
    if cob:
        a_dia = ads_por_sku(ads["diario"], v_todos if v_ads is None else v_ads, inicio, fim)
        if not a_dia.empty:
            reais = a_dia.groupby(["dia", "sku"], as_index=False)["custo"].sum().rename(columns={"custo": "valor"})
    coberto = (lambda d: cob["inicio"] <= d.strftime("%Y-%m-%d") <= cob["fim"]) if cob else (lambda d: False)
    if (pub is None or pub.empty) and reais.empty:
        return vazio
    dias = []
    for r in (pub.itertuples() if pub is not None else []):
        m0 = pd.Timestamp(f"{r.mes}-01")
        m1 = m0 + pd.offsets.MonthEnd(0)
        a, b = max(m0, inicio), min(m1, fim)
        if a > b:
            continue
        por_dia = float(r.valor) / m0.days_in_month
        for d in pd.date_range(a, b, freq="D"):
            if not coberto(d):
                dias.append((d, r.sku or "", por_dia))
    if not dias and reais.empty:
        return vazio
    dd = pd.DataFrame(dias, columns=["dia", "sku", "valor"])
    dd["dia"] = pd.to_datetime(dd["dia"])
    dd["mes"] = dd["dia"].dt.strftime("%Y-%m")
    conta = dd[dd["sku"] == ""].drop(columns="sku")
    dd = dd[dd["sku"] != ""]
    if not conta.empty:
        # a fatia de cada produto é a parte dele na receita DO MÊS (dentro do período escolhido), então
        # o total de um produto é o mesmo em qualquer agrupamento (diário, semanal, mensal)
        ef = v_todos[~v_todos["cancelada"]] if not v_todos.empty else v_todos
        if ef.empty:
            rec = pd.DataFrame(columns=["mes", "sku", "fatia"])
        else:
            rec = ef.assign(mes=ef["data_dt"].dt.strftime("%Y-%m")).groupby(["mes", "sku"], as_index=False)["receita"].sum()
            rec = rec[rec["receita"] > 0]
            rec["fatia"] = rec["receita"] / rec.groupby("mes")["receita"].transform("sum")
            rec = rec[["mes", "sku", "fatia"]]
        m = conta.merge(rec, on="mes", how="left")
        m["sku"] = m["sku"].fillna(SEM_VENDAS)
        m["valor"] = m["valor"] * m["fatia"].fillna(1.0)
        dd = pd.concat([dd, m[["dia", "sku", "valor", "mes"]]], ignore_index=True)
    if not reais.empty:
        dd = reais if dd.empty else pd.concat([dd[["dia", "sku", "valor"]], reais], ignore_index=True)
    if dd.empty:
        return vazio
    dd["_p"] = _periodo(dd["dia"], freq)
    return dd.groupby(["_p", "sku"], as_index=False)["valor"].sum().rename(columns={"valor": "publicidade"})


# --------------------------------------------------------------------------- Product Ads (gasto real)
# Dados sincronizados da API de Product Ads do Mercado Livre (ml_api.sincronizar_ads). A API dá métricas
# por anúncio (item) e por campanha, não por variação: o gasto de um anúncio com várias variações (SKUs) é
# dividido pela receita de cada variação no mês (ESTIMATIVA, avisada na tela).
COLS_ADS_DIARIO = ["item_id", "dia", "campanha_id", "custo", "cliques", "impressoes", "unidades", "receita",
                   "unidades_organicas"]
COBERTURA_ADS = "ads_cobertura"  # {"inicio": "AAAA-MM-DD", "fim": ...}: dias com dado real do Product Ads


def gravar_ads(conn, campanhas, anuncios, diario, inicio, fim):
    """Grava o que veio do Product Ads. campanhas/anuncios: listas de dicts (substituem os guardados);
    diario: lista de dicts com COLS_ADS_DIARIO. Os dias de [inicio, fim] são apagados e regravados
    (um dia que deixou de ter gasto some). A cobertura passa a incluir [inicio, fim]."""
    agora = datetime.now().isoformat(timespec="seconds")
    ini, fi = pd.Timestamp(inicio).strftime("%Y-%m-%d"), pd.Timestamp(fim).strftime("%Y-%m-%d")
    if campanhas:
        conn.executemany(
            "INSERT INTO ads_campanhas(conta_id, campanha_id, nome, status, orcamento, acos_alvo, estrategia, atualizado_em) "
            "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(conta_id, campanha_id) DO UPDATE SET nome=excluded.nome, "
            "status=excluded.status, orcamento=excluded.orcamento, acos_alvo=excluded.acos_alvo, "
            "estrategia=excluded.estrategia, atualizado_em=excluded.atualizado_em",
            [(conn.conta, str(c["campanha_id"]), c.get("nome"), c.get("status"), c.get("orcamento"),
              c.get("acos_alvo"), c.get("estrategia"), agora) for c in campanhas])
    if anuncios:
        conn.executemany(
            "INSERT INTO ads_anuncios(conta_id, item_id, campanha_id, titulo, status, foto, preco, atualizado_em) "
            "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(conta_id, item_id) DO UPDATE SET campanha_id=excluded.campanha_id, "
            "titulo=excluded.titulo, status=excluded.status, foto=excluded.foto, preco=excluded.preco, "
            "atualizado_em=excluded.atualizado_em",
            [(conn.conta, str(a["item_id"]), str(a["campanha_id"]) if a.get("campanha_id") else None, a.get("titulo"),
              a.get("status"), a.get("foto"), a.get("preco"), agora) for a in anuncios])
    conn.execute("DELETE FROM ads_diario WHERE conta_id=? AND dia>=? AND dia<=?", (conn.conta, ini, fi))
    linhas = [(conn.conta, str(d["item_id"]), str(d["dia"])[:10], str(d["campanha_id"]) if d.get("campanha_id") else None,
               float(d.get("custo") or 0), int(d.get("cliques") or 0), int(d.get("impressoes") or 0),
               int(d.get("unidades") or 0), float(d.get("receita") or 0), int(d.get("unidades_organicas") or 0))
              for d in diario if ini <= str(d["dia"])[:10] <= fi]
    if linhas:
        conn.executemany(
            "INSERT INTO ads_diario(conta_id, item_id, dia, campanha_id, custo, cliques, impressoes, unidades, receita, "
            "unidades_organicas) VALUES(?,?,?,?,?,?,?,?,?,?)", linhas)
    cob = cobertura_ads(conn)
    if cob:  # a busca é sempre dos últimos dias até hoje, então a cobertura fica contínua
        ini, fi = min(ini, cob["inicio"]), max(fi, cob["fim"])
    conn.commit()
    gravar_config(conn, COBERTURA_ADS, json.dumps({"inicio": ini, "fim": fi}))


def cobertura_ads(conn):
    c = ler_config(conn, COBERTURA_ADS)
    return json.loads(c) if c else None


def atualizar_campanha_local(conn, campanha_id, **campos):
    campos = {k: v for k, v in campos.items() if k in ("orcamento", "acos_alvo", "status") and v is not None}
    if campos:
        sets = ", ".join(f"{k}=?" for k in campos)
        conn.execute(f"UPDATE ads_campanhas SET {sets} WHERE conta_id=? AND campanha_id=?",
                     (*campos.values(), conn.conta, str(campanha_id)))
        conn.commit()


def atualizar_anuncio_local(conn, item_id, status):
    conn.execute("UPDATE ads_anuncios SET status=? WHERE conta_id=? AND item_id=?", (status, conn.conta, str(item_id)))
    conn.commit()


def ler_ads(conn):
    """{"campanhas", "anuncios", "diario" (DataFrames), "cobertura"}; cobertura None = nunca sincronizado."""
    d = conn.df("SELECT item_id, dia, campanha_id, custo, cliques, impressoes, unidades, receita, unidades_organicas "
                "FROM ads_diario WHERE conta_id=?", (conn.conta,))
    if not d.empty:
        d["dia"] = pd.to_datetime(d["dia"])
    return {"campanhas": conn.df("SELECT campanha_id, nome, status, orcamento, acos_alvo, estrategia, atualizado_em "
                                 "FROM ads_campanhas WHERE conta_id=?", (conn.conta,)),
            "anuncios": conn.df("SELECT item_id, campanha_id, titulo, status, foto, preco, atualizado_em "
                                "FROM ads_anuncios WHERE conta_id=?", (conn.conta,)),
            "diario": d if not d.empty else pd.DataFrame(columns=COLS_ADS_DIARIO),
            "cobertura": cobertura_ads(conn)}


def _pesos_variacoes(v):
    """Receita de cada SKU (variação) de cada anúncio, por mês e no histórico todo (vendas efetivas)."""
    if v is None or v.empty or "anuncio" not in v.columns:
        vazio = pd.DataFrame(columns=["item_id", "sku", "peso"])
        return vazio.assign(mes=pd.Series(dtype=str)), vazio
    ef = v[~v["cancelada"] & v["anuncio"].notna()].assign(item_id=lambda x: x["anuncio"].astype(str))
    mes = ef.assign(mes=ef["dia"].dt.strftime("%Y-%m")).groupby(["item_id", "mes", "sku"], as_index=False)["receita"].sum()
    tudo = ef.groupby(["item_id", "sku"], as_index=False)["receita"].sum()
    # anúncio que só teve venda de valor zero: todas as variações pesam igual
    for t in (mes, tudo):
        t["peso"] = t["receita"].clip(lower=0) + 1e-9
    return mes.drop(columns="receita"), tudo.drop(columns="receita")


def ads_por_sku(diario, v, inicio=None, fim=None):
    """Gasto real de cada anúncio por dia levado aos SKUs (variações). Colunas: dia, item_id, sku, custo,
    estimado (True quando o anúncio tem mais de uma variação e o gasto foi dividido pela receita de cada uma).
    Anúncio sem nenhuma venda registrada fica em SEM_VENDAS."""
    cols = ["dia", "item_id", "sku", "custo", "estimado"]
    if diario is None or diario.empty:
        return pd.DataFrame(columns=cols)
    d = diario
    if inicio is not None:
        d = d[(d["dia"] >= pd.Timestamp(inicio)) & (d["dia"] <= pd.Timestamp(fim))]
    d = d[d["custo"] > 0]
    if d.empty:
        return pd.DataFrame(columns=cols)
    d = d[["dia", "item_id", "custo"]].assign(mes=d["dia"].dt.strftime("%Y-%m"))
    p_mes, p_tudo = _pesos_variacoes(v)
    m = d.merge(p_mes, on=["item_id", "mes"], how="left")
    sem = m[m["sku"].isna()][["dia", "item_id", "custo", "mes"]]
    m = m[m["sku"].notna()]
    if not sem.empty:  # anúncio sem venda naquele mês: usa as variações do histórico todo
        s2 = sem.merge(p_tudo, on="item_id", how="left")
        s2["sku"] = s2["sku"].fillna(SEM_VENDAS)
        s2["peso"] = s2["peso"].fillna(1.0)
        m = pd.concat([m, s2], ignore_index=True)
    m["n"] = m.groupby(["dia", "item_id"])["sku"].transform("count")
    m["custo"] = m["custo"] * m["peso"] / m.groupby(["dia", "item_id"])["peso"].transform("sum")
    m["estimado"] = m["n"] > 1
    return m[cols].reset_index(drop=True)


def acos_equilibrio(v, fim=None, dias=90):
    """ACOS de equilíbrio por SKU: quanto da receita sobra depois de tarifa, frete, custo vigente e imposto
    (vendas efetivas com custo nos 'dias' até 'fim'). Acima dele, o anúncio dá prejuízo. Devolve
    DataFrame sku, receita, sobra, equilibrio (%)."""
    cols = ["sku", "receita", "sobra", "equilibrio"]
    if v is None or v.empty:
        return pd.DataFrame(columns=cols)
    fim = pd.Timestamp(fim) if fim is not None else v["dia"].max()
    s = v[~v["cancelada"] & ~v["sem_custo"] & (v["dia"] <= fim) & (v["dia"] > fim - pd.Timedelta(days=dias))]
    if s.empty:
        return pd.DataFrame(columns=cols)
    s = s.assign(sobra=s["total"] - s["custo_total"] - s["imposto"])
    g = s.groupby("sku", as_index=False).agg(receita=("receita", "sum"), sobra=("sobra", "sum"))
    g["equilibrio"] = np.where(g["receita"] > 0, g["sobra"] / g["receita"].where(g["receita"] > 0, 1) * 100, np.nan)
    return g[cols]


def acos_equilibrio_simples(preco, custo, comissao=0.0, frete=0.0, imposto=0.0, extra=0.0):
    """Calculadora: % do preço que sobra depois de tarifa (% do preço), frete (R$/un), custo, imposto (%) e
    embalagem/outros (R$/un). É o ACOS máximo antes do prejuízo. None se o preço for zero."""
    if not preco:
        return None
    sobra = preco - preco * comissao / 100 - frete - custo - extra - preco * imposto / 100
    return sobra / preco * 100


# --------------------------------------------------------------------------- relatórios
_TOTAL = pd.Timestamp("2000-01-01")  # chave única do período quando freq == "Total"


def _periodo(dt, freq):
    d = pd.to_datetime(dt).dt.normalize()
    if freq == "Total":
        return pd.Series(_TOTAL, index=d.index)
    if freq == "Semanal":  # semana começa na segunda
        return d - pd.to_timedelta(d.dt.weekday, unit="D")
    if freq == "Mensal":
        return d.dt.to_period("M").dt.to_timestamp()
    return d


def _rotulo(p, freq):
    if freq == "Total":
        return "Período filtrado"
    if freq == "Mensal":
        return p.strftime("%m/%Y")
    if freq == "Semanal":
        return f"{p:%d/%m} a {p + pd.Timedelta(days=6):%d/%m/%Y}"
    return p.strftime("%d/%m/%Y")


COLS_REL = ["vendas", "unidades", "preco_medio", "receita", "tarifa_venda", "frete", "ajustes", "liquido", "custo",
            "imposto", "perdas_canceladas", "lucro", "publicidade", "lucro_final", "margem", "tacos", "canceladas", "sem_custo"]
_SOMAVEIS = [c for c in COLS_REL if c not in ("preco_medio", "margem", "tacos")]


def relatorio(v, freq="Mensal", por_produto=False, pub=None, com_inicio=False):
    """Uma linha por período (e por SKU, se pedido). Ordem: período mais recente primeiro.

    receita..liquido = só vendas efetivas (liquido = o que o ML repassa);
    imposto = receita × alíquota vigente (vendas efetivas);
    lucro = liquido - custo - imposto + perdas_canceladas, somente das vendas com custo cadastrado;
    publicidade = saída de publicidade_rateada() (já filtrada pelos SKUs mostrados);
    lucro_final = lucro - publicidade; margem = lucro_final / receita das vendas com custo;
    preco_medio = receita / unidades; tacos = publicidade / receita.
    """
    chaves = ["_p"] + (["sku"] if por_produto else [])
    if v.empty and (pub is None or pub.empty):
        return pd.DataFrame()
    if v.empty:
        g = pd.DataFrame(columns=chaves)
    else:
        d = v.copy()
        d["_p"] = _periodo(d["data_dt"], freq)
        ef = ~d["cancelada"]
        ok = ef & ~d["sem_custo"]
        d["vendas"] = ef.astype(int)
        d["u"] = np.where(ef, d["unidades"], 0)
        for c in ("receita", "tarifa_venda", "ajustes"):
            d[f"_{c}"] = np.where(ef, d[c], 0.0)
        d["_frete"] = np.where(ef, d["frete_recebido"] + d["tarifa_envio"], 0.0)
        d["_liq"] = np.where(ef, d["total"], 0.0)
        d["_custo"] = np.where(ef, d["custo_total"].fillna(0), 0.0)
        imp = d["imposto"] if "imposto" in d.columns else 0.0
        d["_imposto"] = np.where(ef, imp, 0.0)
        d["_perdas"] = np.where(d["cancelada"], d["total"], 0.0)
        d["_lucro"] = (np.where(ok, d["total"] - d["custo_total"] - d["_imposto"], 0.0)
                       + np.where(d["cancelada"], d["total"], 0.0))
        d["_rec_ok"] = np.where(ok, d["receita"], 0.0)
        d["canceladas"] = d["cancelada"].astype(int)
        d["sem_custo"] = d["sem_custo"].astype(int)
        g = d.groupby(chaves).agg(
            vendas=("vendas", "sum"), unidades=("u", "sum"), receita=("_receita", "sum"),
            tarifa_venda=("_tarifa_venda", "sum"), frete=("_frete", "sum"), ajustes=("_ajustes", "sum"),
            liquido=("_liq", "sum"), custo=("_custo", "sum"), imposto=("_imposto", "sum"),
            perdas_canceladas=("_perdas", "sum"),
            lucro=("_lucro", "sum"), _rec_ok=("_rec_ok", "sum"), canceladas=("canceladas", "sum"),
            sem_custo=("sem_custo", "sum")).reset_index()
    if pub is not None and not pub.empty:
        p = pub.groupby(chaves, as_index=False)["publicidade"].sum()
        g = g.merge(p, on=chaves, how="outer")
    for c in _SOMAVEIS + ["_rec_ok"]:
        if c not in g.columns:
            g[c] = 0.0
        g[c] = pd.to_numeric(g[c], errors="coerce").fillna(0.0)
    for c in ("vendas", "unidades", "canceladas", "sem_custo"):
        g[c] = g[c].astype(int)
    g["lucro_final"] = g["lucro"] - g["publicidade"]
    g["preco_medio"] = np.where(g["unidades"] > 0, g["receita"] / g["unidades"].where(g["unidades"] > 0, 1), np.nan)
    g["margem"] = np.where(g["_rec_ok"] > 0, g["lucro_final"] / g["_rec_ok"].where(g["_rec_ok"] > 0, 1) * 100, np.nan)
    g["tacos"] = np.where(g["receita"] > 0, g["publicidade"] / g["receita"].where(g["receita"] > 0, 1) * 100, np.nan)
    g = g.sort_values(chaves, ascending=[False] + [True] * por_produto).drop(columns="_rec_ok")
    g.insert(0, "periodo", g["_p"].map(lambda p: _rotulo(p, freq)))
    extra = []
    if com_inicio:  # data de início do período (AAAA-MM-DD), para gráficos e para a API
        g["inicio"] = g["_p"].dt.strftime("%Y-%m-%d")
        extra = ["inicio"]
    g = g.drop(columns="_p")
    return g[["periodo"] + extra + (["sku"] if por_produto else []) + COLS_REL].round(2).reset_index(drop=True)


def linha_total(rel, por_produto=False):
    """Linha 'TOTAL' somando o relatório (preço médio e TACoS recalculados; a margem quem
    chama calcula, porque depende da receita das vendas com custo)."""
    if rel.empty:
        return rel
    s = rel[[c for c in _SOMAVEIS if c in rel.columns]].sum()
    out = {"periodo": "TOTAL", **s.to_dict()}
    if "publicidade" not in out:
        out["publicidade"] = 0.0
    if "lucro_final" not in out:
        out["lucro_final"] = out["lucro"] - out["publicidade"]
    out["preco_medio"] = out["receita"] / out["unidades"] if out.get("unidades") else float("nan")
    out["tacos"] = out["publicidade"] / out["receita"] * 100 if out.get("receita") else float("nan")
    if por_produto:
        out["sku"] = ""
    return out


# --------------------------------------------------------------------------- calculadora de preço
def simular_preco(preco, custo, extra=0.0, comissao=0.0, fixo=0.0, frete=0.0, imposto=0.0, publicidade=0.0):
    """Quanto sobra de uma unidade vendida a 'preco'. Percentuais em % do preço; valores em R$ por unidade."""
    linhas = {
        "Preço de venda": preco,
        "Tarifa de venda (comissão)": -preco * comissao / 100,
        "Custo fixo/operacional do ML": -fixo,
        "Frete pago por você": -frete,
        "Imposto": -preco * imposto / 100,
        "Publicidade": -preco * publicidade / 100,
        "Custo do produto": -custo,
        "Embalagem e outros": -extra,
    }
    lucro = sum(linhas.values())
    return {"linhas": linhas, "lucro": lucro, "margem": lucro / preco * 100 if preco else float("nan")}


def preco_minimo(custo, margem_desejada, extra=0.0, comissao=0.0, fixo=0.0, frete=0.0, imposto=0.0,
                 publicidade=0.0):
    """Menor preço que deixa 'margem_desejada' (% do preço) de lucro. None se for impossível
    (os percentuais somados chegam a 100% do preço)."""
    pct_total = (comissao + imposto + publicidade + margem_desejada) / 100
    if pct_total >= 1:
        return None
    return (custo + extra + fixo + frete) / (1 - pct_total)


def historico_sku(v, sku, dias=90):
    """Médias reais do SKU nas vendas efetivas dos últimos 'dias' (a partir da venda mais recente dele):
    preço médio, tarifa em % do preço, frete por unidade, publicidade não entra (vem do rateio)."""
    s = v[(v["sku"] == sku) & ~v["cancelada"]]
    if s.empty:
        return None
    s = s[s["dia"] >= s["dia"].max() - pd.Timedelta(days=dias)]
    un, rec = s["unidades"].sum(), s["receita"].sum()
    if not un or not rec:
        return None
    ult = s.sort_values("data_dt").iloc[-1]
    return {"vendas": len(s), "unidades": int(un), "preco_medio": rec / un,
            "comissao": -s["tarifa_venda"].sum() / rec * 100,
            "frete": -(s["frete_recebido"] + s["tarifa_envio"]).sum() / un,
            "custo": float(ult["custo_unit"]) if pd.notna(ult.get("custo_unit")) else None,
            "aliquota": float(ult["aliquota"]) if "aliquota" in s.columns else 0.0,
            "desde": s["dia"].min(), "ate": s["dia"].max()}


CRITERIOS_RANKING = {"lucro": "lucro_final", "margem": "margem", "unidades": "unidades", "receita": "receita"}


def curva_abc(valores, limite_a=0.80, limite_b=0.95):
    """Classe A/B/C de cada item pela participação acumulada (maiores primeiro).
    A = itens que formam os primeiros 80% do total; B = até 95%; C = o resto (e valores <= 0)."""
    s = pd.Series(valores, dtype=float).clip(lower=0)
    tot = s.sum()
    out = pd.Series("C", index=s.index)
    if tot <= 0:
        return out
    ordem = s.sort_values(ascending=False)
    antes = ordem.cumsum().shift(fill_value=0) / tot  # quanto já estava acumulado antes do item
    out[ordem.index[(antes < limite_a) & (ordem > 0)]] = "A"
    out[ordem.index[(antes >= limite_a) & (antes < limite_b) & (ordem > 0)]] = "B"
    return out


def ranking_produtos(vf, pub_rank, criterio="lucro"):
    """Produtos do período ordenados pelo critério, com posição, curva ABC e participação.

    A curva ABC usa o próprio critério; no ranking por margem (%) ela usa o lucro em R$, porque
    percentual não se soma. Produtos sem custo cadastrado ficam fora do ranking por margem.
    """
    col = CRITERIOS_RANKING[criterio]
    r = relatorio(vf, "Total", True, pub_rank)
    if r.empty:
        return r
    r = r.drop(columns="periodo")
    r = r[(r["sku"] != SEM_VENDAS) & ((r["vendas"] > 0) | (r["canceladas"] > 0))]
    if criterio == "margem":
        r = r[r["margem"].notna()]
    base = "lucro_final" if criterio == "margem" else col
    r = r.sort_values([col, "receita"], ascending=False).reset_index(drop=True)
    r["curva"] = curva_abc(r[base])
    tot = r[base].clip(lower=0).sum()
    r["participacao"] = r[base].clip(lower=0) / tot * 100 if tot > 0 else 0.0
    r.insert(0, "posicao", range(1, len(r) + 1))
    return r


def totais_conta(v, publicidade=0.0):
    """Totais para os cartões do topo. 'publicidade' = gasto já rateado para o que está sendo mostrado."""
    r = relatorio(v, "Total", False)
    if r.empty:
        return {}
    t = linha_total(r)
    t["publicidade"] = float(publicidade)
    t["lucro_final"] = t["lucro"] - t["publicidade"]
    rec_ok = float(v.loc[~v["cancelada"] & ~v["sem_custo"], "receita"].sum())
    t["margem"] = t["lucro_final"] / rec_ok * 100 if rec_ok else float("nan")
    t["tacos"] = t["publicidade"] / t["receita"] * 100 if t["receita"] else float("nan")
    return t


def excel_bytes(abas: dict):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for nome, df in abas.items():
            df.to_excel(w, sheet_name=nome[:31], index=False)
    return buf.getvalue()
