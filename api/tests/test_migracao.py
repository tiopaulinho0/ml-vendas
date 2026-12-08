"""Teste da migração para várias contas (api/migracao_contas.sql) num Postgres de verdade.
Roda no GitHub Actions, que sobe um Postgres vazio e define TEST_PG_URL. Sem ela, é pulado."""
import os
import sys

import pytest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(os.path.dirname(AQUI)))

URL = os.environ.get("TEST_PG_URL")
pytestmark = pytest.mark.skipif(not URL, reason="sem Postgres de teste (TEST_PG_URL)")
SQL = os.path.join(os.path.dirname(AQUI), "migracao_contas.sql")


def _contar(cur):
    out = {}
    for t in ("vendas", "custos", "publicidade", "impostos", "config"):
        cur.execute(f"SELECT COUNT(*) FROM {t}")
        out[t] = cur.fetchone()[0]
    return out


def test_migracao_preserva_dados_e_separa_contas():
    import psycopg2
    import core
    import dados_teste

    # banco no formato ATUAL (antes da migração), com dados
    con = psycopg2.connect(URL)
    con.autocommit = True
    cur = con.cursor()
    cur.execute("DROP TABLE IF EXISTS usuarios, vendas, custos, publicidade, impostos, config, contas CASCADE")
    conn = core.conectar(url=URL)
    dados_teste.criar(conn=conn)
    core.gravar_config(conn, "ml_conta", '{"apelido": "TESTE"}')
    antes = _contar(cur)
    assert antes["vendas"] > 0 and antes["custos"] == 2

    sql = open(SQL).read()
    cur.execute(sql)
    cur.execute(sql)  # rodar de novo não estraga nada
    depois = _contar(cur)
    assert depois == antes, "a migração não pode perder nem duplicar dados"

    for t in ("vendas", "custos", "publicidade", "impostos", "config"):
        cur.execute(f"SELECT COUNT(*) FROM {t} WHERE conta_id <> 1")
        assert cur.fetchone()[0] == 0, t

    # uma segunda conta pode ter a mesma venda/SKU, a mesma chave de config etc.
    cur.execute("INSERT INTO contas (nome) VALUES ('Outra loja') RETURNING id")
    outra = cur.fetchone()[0]
    assert outra == 2
    cur.execute("SELECT venda, sku, data, unidades FROM vendas LIMIT 1")
    venda, sku, data, un = cur.fetchone()
    cur.execute("INSERT INTO vendas (conta_id, venda, sku, data, unidades) VALUES (%s,%s,%s,%s,%s)",
                (outra, venda, sku, data, un))
    cur.execute("INSERT INTO config (conta_id, chave, valor) VALUES (%s, 'ml_conta', 'x')", (outra,))
    cur.execute("INSERT INTO custos (conta_id, sku, custo, vigencia_inicio, criado_em) "
                "SELECT %s, sku, custo, vigencia_inicio, criado_em FROM custos WHERE conta_id = 1", (outra,))

    # ...mas dentro da mesma conta continua sem duplicar
    with pytest.raises(psycopg2.errors.UniqueViolation):
        cur.execute("INSERT INTO vendas (conta_id, venda, sku, data, unidades) VALUES (1,%s,%s,%s,%s)",
                    (venda, sku, data, un))

    cur.execute("SELECT COUNT(*) FROM vendas WHERE conta_id = 1")
    assert cur.fetchone()[0] == antes["vendas"]
    con.close()
