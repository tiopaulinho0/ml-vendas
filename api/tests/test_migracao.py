"""Separação por conta: o banco antigo (sem conta_id) é migrado sozinho ao conectar, sem perder dados,
e cada conta só enxerga e mexe nos próprios dados.

O teste de SQLite roda sempre. O de Postgres roda no GitHub Actions, que sobe um Postgres vazio e
define TEST_PG_URL (sem ela, é pulado). Todos os dados são os inventados de dados_teste.py.
"""
import os
import sys
import tempfile

import pytest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, os.path.dirname(os.path.dirname(AQUI)))

import core  # noqa: E402
import dados_teste  # noqa: E402
import servicos as sv  # noqa: E402

TABELAS = ("vendas", "custos", "publicidade", "impostos", "config")
NOV = ("2026-11-01", "2026-11-30")

# formato do banco ANTES da separação por conta (versão 4 das tabelas)
_V4 = """
CREATE TABLE vendas(id {PK}, venda TEXT NOT NULL, pacote TEXT, data TEXT NOT NULL, estado TEXT, sku TEXT NOT NULL,
    anuncio TEXT, titulo TEXT, variacao TEXT, unidades INTEGER NOT NULL, receita {R}, tarifa_venda {R},
    frete_recebido {R}, tarifa_envio {R}, ajustes {R}, total {R}, cancelada INTEGER NOT NULL DEFAULT 0,
    origem TEXT DEFAULT 'excel', UNIQUE(venda, sku));
CREATE TABLE custos(id {PK}, sku TEXT NOT NULL, custo {R} NOT NULL, vigencia_inicio TEXT NOT NULL,
    criado_em TEXT NOT NULL, UNIQUE(sku, vigencia_inicio));
CREATE TABLE config(chave TEXT PRIMARY KEY, valor TEXT);
CREATE TABLE publicidade(id {PK}, mes TEXT NOT NULL, sku TEXT NOT NULL DEFAULT '', valor {R} NOT NULL,
    criado_em TEXT NOT NULL, UNIQUE(mes, sku));
CREATE TABLE impostos(id {PK}, vigencia_inicio TEXT NOT NULL UNIQUE, aliquota {R} NOT NULL, criado_em TEXT NOT NULL);
"""
V4_SQLITE = _V4.format(PK="INTEGER PRIMARY KEY AUTOINCREMENT", R="REAL")
V4_PG = _V4.format(PK="BIGSERIAL PRIMARY KEY", R="DOUBLE PRECISION")


def _linhas_de_exemplo():
    """As linhas de dados_teste, como estariam num banco antigo (sem conta_id)."""
    tmp = os.path.join(tempfile.mkdtemp(), "novo.db")
    c = dados_teste.criar(tmp)
    c.execute("INSERT INTO config(conta_id, chave, valor) VALUES (1, 'ml_conta', '{\"apelido\": \"TESTE\"}')")
    c.commit()
    out = {}
    for t in TABELAS:
        d = c.df(f"SELECT * FROM {t}").drop(columns="conta_id")
        if t == "vendas":  # colunas que surgiram depois da versão 4
            d = d.drop(columns=["reembolso", "motivo"])
        out[t] = d
    return out


def _encher_antigo(execute, linhas):
    for t, d in linhas.items():
        cols = list(d.columns)
        for r in d.itertuples(index=False):
            execute(f"INSERT INTO {t}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                    tuple(None if (isinstance(x, float) and x != x) else x for x in r))


def _contar(conn, sufixo=""):
    return {t: int(conn.df(f"SELECT COUNT(*) AS n FROM {t}{sufixo}")["n"].iloc[0]) for t in TABELAS}


def _confere_migrado(conn, antes):
    assert _contar(conn) == antes, "a migração não pode perder nem duplicar dados"
    assert _contar(conn, " WHERE conta_id <> 1") == {t: 0 for t in TABELAS}
    for t in TABELAS:  # cópia de segurança guardada
        assert int(conn.df(f"SELECT COUNT(*) AS n FROM backup_antes_contas_{t}")["n"].iloc[0]) == antes[t]
    # os números continuam iguais
    lucro = sv.resumo(conn, *NOV)["indicadores"]["lucro"]["valor"]
    assert lucro == pytest.approx(92.0)
    assert core.ler_config(conn, "ml_conta") == '{"apelido": "TESTE"}'


def _confere_contas_separadas(abrir):
    """abrir(conta) -> conexão daquela conta."""
    um = abrir(1)
    um.execute("INSERT INTO contas(id, nome) VALUES (2, 'Outra loja (exemplo)')")
    um.commit()
    dois = abrir(2)
    # a conta 2 pode ter as mesmas vendas, SKUs, meses e chaves de config da conta 1
    dados_teste.criar(conn=dois)
    core.salvar_custo(dois, "BONE-PT", 99.0, "2026-09-01")
    core.gravar_config(dois, "ml_conta", '{"apelido": "OUTRA"}')
    assert sv.resumo(um, *NOV)["indicadores"]["lucro"]["valor"] == pytest.approx(92.0)
    assert sv.resumo(dois, *NOV)["indicadores"]["lucro"]["valor"] != pytest.approx(92.0)
    assert core.ler_config(um, "ml_conta") == '{"apelido": "TESTE"}'
    assert core.ler_config(dois, "ml_conta") == '{"apelido": "OUTRA"}'
    # apagar pelo id de outra conta não apaga nada
    id_um = int(core.historico_custos(um, "BONE-PT")["id"].iloc[0])
    core.apagar_custo(dois, id_um)
    assert len(core.historico_custos(um, "BONE-PT")) == 1
    pub_um = int(core.listar_publicidade(um)["id"].iloc[0])
    core.apagar_publicidade(dois, pub_um)
    assert len(core.listar_publicidade(um)) == 2
    imp_um = int(core.listar_impostos(um)["id"].iloc[0])
    core.apagar_imposto(dois, imp_um)
    assert len(core.listar_impostos(um)) == 1
    # reimportar na conta 1 não mexe na conta 2
    n_dois = len(core.carregar(dois))
    core.importar(um, um.df("SELECT * FROM vendas WHERE conta_id = 1").drop(columns=["id", "conta_id"]))
    assert len(core.carregar(dois)) == n_dois


def test_sqlite_antigo_e_migrado_ao_conectar():
    path = os.path.join(tempfile.mkdtemp(), "antigo.db")
    import sqlite3
    cx = sqlite3.connect(path)
    cx.executescript(V4_SQLITE)
    linhas = _linhas_de_exemplo()
    _encher_antigo(cx.execute, linhas)
    cx.commit()
    cx.close()
    antes = {t: len(d) for t, d in linhas.items()}

    conn = core.conectar(path=path)
    _confere_migrado(conn, antes)
    core.conectar(path=path)  # conectar de novo não refaz nada
    _confere_migrado(core.conectar(path=path), antes)
    _confere_contas_separadas(lambda c: core.Banco(path=path, conta=c))


def test_banco_novo_ja_nasce_separado():
    path = os.path.join(tempfile.mkdtemp(), "novo.db")
    conn = dados_teste.criar(path)
    assert sv.resumo(conn, *NOV)["indicadores"]["lucro"]["valor"] == pytest.approx(92.0)
    conn.execute("INSERT INTO config(conta_id, chave, valor) VALUES (1, 'ml_conta', '{\"apelido\": \"TESTE\"}')")
    conn.commit()
    _confere_contas_separadas(lambda c: core.Banco(path=path, conta=c))


URL = os.environ.get("TEST_PG_URL")


@pytest.mark.skipif(not URL, reason="sem Postgres de teste (TEST_PG_URL)")
def test_postgres_antigo_e_migrado_ao_conectar():
    import psycopg2
    con = psycopg2.connect(URL)
    con.autocommit = True
    cur = con.cursor()
    cur.execute("DROP TABLE IF EXISTS usuarios, vendas, custos, publicidade, impostos, config, contas, "
                + ", ".join(f"backup_antes_contas_{t}" for t in TABELAS) + " CASCADE")
    cur.execute(V4_PG)
    linhas = _linhas_de_exemplo()
    _encher_antigo(lambda sql, p: cur.execute(sql.replace("?", "%s"), p), linhas)
    for t in ("vendas", "custos", "publicidade", "impostos"):  # os ids continuam depois dos copiados
        cur.execute(f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), (SELECT MAX(id) FROM {t}))")
    antes = {t: len(d) for t, d in linhas.items()}

    conn = core.conectar(url=URL)
    _confere_migrado(conn, antes)
    _confere_migrado(core.conectar(url=URL), antes)  # de novo: nada muda
    cur.execute("SELECT conname FROM pg_constraint WHERE conname IN ('vendas_venda_sku_key', 'impostos_vigencia_inicio_key')")
    assert cur.fetchall() == []  # chaves antigas removidas
    _confere_contas_separadas(lambda c: core.Banco(url=URL, conta=c))

    # mesma venda duas vezes na mesma conta continua proibido
    with pytest.raises(psycopg2.errors.UniqueViolation):
        cur.execute("INSERT INTO vendas (conta_id, venda, sku, data, unidades) "
                    "SELECT conta_id, venda, sku, data, unidades FROM vendas WHERE conta_id = 1 LIMIT 1")
    con.close()
