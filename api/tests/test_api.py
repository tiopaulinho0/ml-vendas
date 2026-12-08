"""Testes do servidor do painel novo. Rodam no GitHub Actions a cada envio.

Os números esperados foram conferidos à mão com os dados inventados de dados_teste.py:
novembro = 10 bonés a R$ 60 (R$ 15 de lucro cada, já com tarifa 14%, frete R$ 8, custo R$ 25 e
imposto 6%), 5 relógios a R$ 100 (R$ 2 cada), 1 venda sem custo, 1 cancelamento (-R$ 8) e
R$ 60 de publicidade → lucro de R$ 92,00.
"""
import json
import os
import sys
import time

import pytest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, os.path.dirname(os.path.dirname(AQUI)))

DB = os.path.join(AQUI, "_teste.db")
os.environ.update(SQLITE_PATH=DB, SECRET_KEY="chave-de-teste", APP_USUARIOS="paulo:senha-certa,maria:outra",
                  FRONTEND_ORIGINS="https://painel.exemplo.com")
os.environ.pop("DATABASE_URL", None)

import dados_teste  # noqa: E402
import servicos as sv  # noqa: E402

dados_teste.criar(DB)

from fastapi.testclient import TestClient  # noqa: E402
import main  # noqa: E402

cli = TestClient(main.app)
NOV = {"inicio": "2026-11-01", "fim": "2026-11-30"}


@pytest.fixture(scope="module")
def token():
    r = cli.post("/api/login", json={"usuario": "paulo", "senha": "senha-certa"})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def h(token):
    return {"Authorization": f"Bearer {token}"}


# ------------------------------------------------------------------ login
def test_saude_sem_login():
    assert cli.get("/api/saude").json()["ok"] is True


def test_rotas_exigem_login():
    for rota in ["/api/resumo", "/api/ranking", "/api/produtos", "/api/alertas", "/api/eu", "/api/calculadora/base"]:
        assert cli.get(rota).status_code == 401, rota


def test_senha_errada():
    r = cli.post("/api/login", json={"usuario": "paulo", "senha": "errada"})
    assert r.status_code == 401
    assert "incorretos" in r.json()["detail"]


def test_usuario_de_outro_nao_entra_com_senha_trocada():
    assert cli.post("/api/login", json={"usuario": "maria", "senha": "senha-certa"}).status_code == 401


def test_token_adulterado_e_recusado(token):
    corpo, sig = token.split(".")
    falso = corpo[:-2] + ("AA" if corpo[-2:] != "AA" else "BB") + "." + sig
    assert cli.get("/api/eu", headers=h(falso)).status_code == 401


def test_token_expirado_e_recusado():
    velho = main._assinar({"u": "paulo", "c": 1, "exp": int(time.time()) - 10})
    assert cli.get("/api/eu", headers=h(velho)).status_code == 401


def test_usuario_removido_perde_acesso(token):
    antes = os.environ["APP_USUARIOS"]
    os.environ["APP_USUARIOS"] = "maria:outra"
    try:
        assert cli.get("/api/eu", headers=h(token)).status_code == 401
    finally:
        os.environ["APP_USUARIOS"] = antes


def test_eu(token):
    r = cli.get("/api/eu", headers=h(token)).json()
    assert r["usuario"] == "paulo" and r["conta"] == 1


def test_cors_libera_so_o_site():
    ok = cli.options("/api/saude", headers={"Origin": "https://painel.exemplo.com", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "https://painel.exemplo.com"
    nao = cli.options("/api/saude", headers={"Origin": "https://site-estranho.com", "Access-Control-Request-Method": "GET"})
    assert nao.headers.get("access-control-allow-origin") is None


# ------------------------------------------------------------------ números
def test_resumo_novembro(token):
    r = cli.get("/api/resumo", params=NOV, headers=h(token)).json()
    ind = r["indicadores"]
    assert ind["receita"]["valor"] == pytest.approx(1180.0)
    assert ind["lucro"]["valor"] == pytest.approx(92.0)
    assert ind["vendas"]["valor"] == 16
    assert ind["receita"]["anterior"] == pytest.approx(2200.0)  # outubro inteiro
    assert ind["receita"]["variacao"] == pytest.approx(-46.36, abs=0.01)
    assert ind["margem"]["variacao"] == pytest.approx(ind["margem"]["valor"] - ind["margem"]["anterior"], abs=0.01)
    assert r["periodo"]["anterior_inicio"] == "2026-10-01" and r["periodo"]["anterior_fim"] == "2026-10-31"


def test_cascata_fecha_no_lucro(token):
    c = cli.get("/api/resumo", params=NOV, headers=h(token)).json()["cascata"]
    assert c[0]["chave"] == "receita" and c[-1]["chave"] == "lucro"
    assert sum(x["valor"] for x in c[:-1]) == pytest.approx(c[-1]["valor"], abs=0.01)
    imposto = next(x for x in c if x["chave"] == "imposto")
    assert imposto["valor"] == pytest.approx(-70.8)  # 6% de R$ 1.180


def test_serie_por_dia_e_mes(token):
    dia = cli.get("/api/resumo", params={**NOV, "agrupar": "dia"}, headers=h(token)).json()["serie"]
    assert dia[0]["inicio"] <= dia[-1]["inicio"]  # em ordem cronológica
    assert sum(x["receita"] for x in dia) == pytest.approx(1180.0)
    mes = cli.get("/api/resumo", params={**NOV, "agrupar": "mes"}, headers=h(token)).json()["serie"]
    assert len(mes) == 1 and mes[0]["lucro"] == pytest.approx(92.0)


def test_filtro_de_produto(token):
    r = cli.get("/api/resumo", params={**NOV, "skus": "BONE-PT"}, headers=h(token)).json()
    assert r["indicadores"]["receita"]["valor"] == pytest.approx(600.0)


def test_periodo_sem_vendas(token):
    r = cli.get("/api/resumo", params={"inicio": "2030-01-01", "fim": "2030-01-31"}, headers=h(token)).json()
    assert r["vazio"] is True


def test_agrupar_invalido(token):
    assert cli.get("/api/resumo", params={**NOV, "agrupar": "ano"}, headers=h(token)).status_code == 422


def test_ranking(token):
    r = cli.get("/api/ranking", params={**NOV, "criterio": "lucro"}, headers=h(token)).json()
    assert [i["sku"] for i in r["itens"]][0] == "BONE-PT"
    assert r["itens"][0]["curva"] == "A"
    assert sum(r["curva_abc"].values()) == len(r["itens"])
    rec = cli.get("/api/ranking", params={**NOV, "criterio": "receita"}, headers=h(token)).json()
    assert rec["itens"][0]["sku"] == "BONE-PT" and rec["itens"][1]["sku"] == "RELOGIO"
    # a cor (curva ABC) não muda ao trocar o critério
    assert {i["sku"]: i["curva"] for i in r["itens"]} == {i["sku"]: i["curva"] for i in rec["itens"]}
    mar = cli.get("/api/ranking", params={**NOV, "criterio": "margem"}, headers=h(token)).json()
    assert "SEMCUSTO" not in [i["sku"] for i in mar["itens"]]


def test_alertas(token):
    a = cli.get("/api/alertas", params=NOV, headers=h(token)).json()
    tipos = {x["tipo"]: x for x in a}
    assert tipos["margem_baixa"]["sku"] == "RELOGIO"
    assert tipos["sem_custo"]["skus"] == ["SEMCUSTO"]
    assert tipos["cancelamentos"]["quantidade"] == 1


def test_produtos(token):
    p = cli.get("/api/produtos", headers=h(token)).json()
    skus = {x["sku"]: x for x in p}
    assert set(skus) == {"BONE-PT", "RELOGIO", "SEMCUSTO"}
    assert skus["BONE-PT"]["custo"] == 25.0 and skus["SEMCUSTO"]["custo"] is None


def test_calculadora(token):
    b = cli.get("/api/calculadora/base", params={"sku": "BONE-PT"}, headers=h(token)).json()
    assert b["aliquota"] == 6.0
    assert b["historico"]["custo"] == 25.0
    assert b["historico"]["comissao"] == pytest.approx(14.0, abs=0.01)
    s = cli.post("/api/calculadora/simular", json={"custo": 30, "margem": 20, "comissao": 12, "imposto": 6,
                                                    "publicidade": 2}, headers=h(token)).json()
    assert s["preco_minimo"] == pytest.approx(50.0)
    assert s["margem"] == pytest.approx(20.0)
    assert cli.post("/api/calculadora/simular", json={"custo": -1, "margem": 20}, headers=h(token)).status_code == 422


def test_respostas_sao_json_sem_nan(token):
    for rota, params in [("/api/resumo", NOV), ("/api/ranking", NOV), ("/api/alertas", NOV), ("/api/produtos", {})]:
        texto = cli.get(rota, params=params, headers=h(token)).text
        assert "NaN" not in texto and "Infinity" not in texto, rota
        json.loads(texto)


def test_atalhos(token):
    for at in ["7d", "30d", "mes", "mes_passado", "tudo"]:
        r = cli.get("/api/resumo", params={"atalho": at}, headers=h(token))
        assert r.status_code == 200, (at, r.text)
    tudo = cli.get("/api/resumo", params={"atalho": "tudo"}, headers=h(token)).json()
    assert tudo["periodo"]["inicio"] == "2026-10-01"


# ------------------------------------------------------------------ custos, imposto e publicidade
# (estes testes mudam o banco; cada um desfaz o que fez, e ficam no fim do arquivo)
def test_cors_libera_delete():
    r = cli.options("/api/custos/1", headers={"Origin": "https://painel.exemplo.com",
                                              "Access-Control-Request-Method": "DELETE"})
    assert r.status_code == 200 and "DELETE" in r.headers.get("access-control-allow-methods", "")


def test_custos_lista(token):
    r = cli.get("/api/custos", headers=h(token)).json()
    skus = {p["sku"]: p for p in r["produtos"]}
    assert skus["BONE-PT"]["custo"] == 25.0 and skus["BONE-PT"]["desde"] == "2026-09-01"
    assert [p["sku"] for p in r["sem_custo"]] == ["SEMCUSTO"]
    assert skus["SEMCUSTO"]["vendas_sem_custo"] == 1 and skus["SEMCUSTO"]["sem_custo_desde"] == "2026-11-05"


def test_custo_de_um_sku(token):
    r = cli.get("/api/custos/sku", params={"sku": "BONE-PT"}, headers=h(token)).json()
    assert [x["custo"] for x in r["historico"]] == [25.0]
    assert sum(x["vendas"] for x in r["vendas_por_dia"]) == 30  # a cancelada não conta
    assert cli.get("/api/custos/sku", params={"sku": "NAOEXISTE"}, headers=h(token)).status_code == 404


def test_cadastrar_custo_muda_o_lucro(token):
    r = cli.post("/api/custos/lote", headers=h(token),
                 json={"itens": [{"sku": "SEMCUSTO", "custo": 20, "vigencia": "2026-11-01"}]})
    assert r.status_code == 200, r.text
    # venda sem custo: R$ 80 - 11,20 tarifa - 8 frete - 40 custo - 4,80 imposto = R$ 16
    lucro = cli.get("/api/resumo", params=NOV, headers=h(token)).json()["indicadores"]["lucro"]["valor"]
    assert lucro == pytest.approx(108.0)
    assert cli.get("/api/custos", headers=h(token)).json()["sem_custo"] == []
    hist = cli.get("/api/custos/sku", params={"sku": "SEMCUSTO"}, headers=h(token)).json()["historico"]
    assert cli.delete(f"/api/custos/{hist[0]['id']}", headers=h(token)).status_code == 200
    lucro = cli.get("/api/resumo", params=NOV, headers=h(token)).json()["indicadores"]["lucro"]["valor"]
    assert lucro == pytest.approx(92.0)


def test_novo_custo_com_data_e_substituir_historico(token):
    cli.post("/api/custos", headers=h(token), json={"sku": "BONE-PT", "custo": 30, "vigencia": "2026-11-01"})
    hist = cli.get("/api/custos/sku", params={"sku": "BONE-PT"}, headers=h(token)).json()["historico"]
    assert [(x["vigencia_inicio"], x["custo"]) for x in hist] == [("2026-11-01", 30.0), ("2026-09-01", 25.0)]
    cli.post("/api/custos", headers=h(token),
             json={"sku": "BONE-PT", "custo": 25, "vigencia": "2026-09-01", "substituir": True})
    hist = cli.get("/api/custos/sku", params={"sku": "BONE-PT"}, headers=h(token)).json()["historico"]
    assert [(x["vigencia_inicio"], x["custo"]) for x in hist] == [("2026-09-01", 25.0)]


def test_custo_invalido(token):
    assert cli.post("/api/custos", headers=h(token), json={"sku": "BONE-PT", "custo": 0, "vigencia": "2026-11-01"}).status_code == 422
    assert cli.post("/api/custos", headers=h(token), json={"sku": "XYZ", "custo": 5, "vigencia": "2026-11-01"}).status_code == 404
    assert cli.post("/api/custos/lote", headers=h(token), json={"itens": []}).status_code == 422


def test_imposto(token):
    r = cli.get("/api/impostos", headers=h(token)).json()
    assert [(x["vigencia_inicio"], x["aliquota"]) for x in r["itens"]] == [("2026-10-01", 6.0)]
    assert r["primeira_venda"] == "2026-10-01"
    assert cli.post("/api/impostos", headers=h(token), json={"aliquota": 8, "vigencia": "2026-11-01"}).status_code == 200
    novo = cli.get("/api/impostos", headers=h(token)).json()["itens"][0]
    assert novo["aliquota"] == 8.0
    # 2 pontos a mais sobre os R$ 1.100 das vendas com custo = R$ 22 a menos de lucro
    lucro = cli.get("/api/resumo", params=NOV, headers=h(token)).json()["indicadores"]["lucro"]["valor"]
    assert lucro == pytest.approx(92.0 - 22.0)
    cli.delete(f"/api/impostos/{novo['id']}", headers=h(token))
    assert len(cli.get("/api/impostos", headers=h(token)).json()["itens"]) == 1
    assert cli.post("/api/impostos", headers=h(token), json={"aliquota": 60, "vigencia": "2026-11-01"}).status_code == 422


def test_publicidade(token):
    r = cli.get("/api/publicidade", headers=h(token)).json()
    assert {(x["mes"], x["valor"]) for x in r["itens"]} == {("2026-10", 100.0), ("2026-11", 60.0)}
    assert "2026-11" in r["meses"]
    nov = next(x for x in r["por_mes"] if x["mes"] == "2026-11")
    assert nov["tacos"] == pytest.approx(60 / 1180 * 100)
    assert cli.post("/api/publicidade", headers=h(token), json={"mes": "2026-11", "sku": "RELOGIO", "valor": 10}).status_code == 200
    itens = cli.get("/api/publicidade", headers=h(token)).json()["itens"]
    novo = next(x for x in itens if x["sku"] == "RELOGIO")
    assert novo["nome"] == "Produto RELOGIO"
    cli.delete(f"/api/publicidade/{novo['id']}", headers=h(token))
    assert len(cli.get("/api/publicidade", headers=h(token)).json()["itens"]) == 2
    assert cli.post("/api/publicidade", headers=h(token), json={"mes": "2026-13", "valor": 10}).status_code == 422
    assert cli.post("/api/publicidade", headers=h(token), json={"mes": "2026-11", "sku": "XYZ", "valor": 10}).status_code == 404


# ------------------------------------------------------------------ vendas
def test_lista_de_vendas(token):
    r = cli.get("/api/vendas", params=NOV, headers=h(token)).json()
    assert r["contagem"] == {"todas": 17, "efetivas": 16, "canceladas": 1, "sem_custo": 1}
    assert r["resumo"]["receita"] == pytest.approx(1180.0)
    assert r["linhas"][0]["data"] >= r["linhas"][-1]["data"]  # mais recentes primeiro
    c = cli.get("/api/vendas", params={**NOV, "filtro": "canceladas"}, headers=h(token)).json()["linhas"]
    assert len(c) == 1 and c[0]["situacao"] == "cancelada" and c[0]["lucro"] == -8.0
    s = cli.get("/api/vendas", params={**NOV, "busca": "relog"}, headers=h(token)).json()
    assert s["resumo"]["linhas"] == 5 and {x["sku"] for x in s["linhas"]} == {"RELOGIO"}
    assert cli.get("/api/vendas", params={**NOV, "filtro": "outra"}, headers=h(token)).status_code == 422
    json.dumps(r, allow_nan=False)


def test_importar_planilha(token):
    xlsx = dados_teste.planilha_ml(dados_teste.PLANILHA_DEZEMBRO)
    bin_ = {**h(token), "Content-Type": "application/octet-stream"}
    assert cli.post("/api/vendas/importar", content=b"isto nao e excel", headers=bin_).status_code == 400
    assert cli.post("/api/vendas/importar", content=b"", headers=bin_).status_code == 400
    r = cli.post("/api/vendas/importar", content=xlsx, headers=bin_).json()
    assert r["gravado"] is False and r["novas"] == 2 and r["skus_novos"] == ["CANECA"]
    dez = {"inicio": "2026-12-01", "fim": "2026-12-31"}
    assert cli.get("/api/vendas", params=dez, headers=h(token)).json()["resumo"]["linhas"] == 0  # prévia não grava
    r = cli.post("/api/vendas/importar", params={"confirmar": "true"}, content=xlsx, headers=bin_).json()
    assert r["gravado"] is True and r["novas"] == 2 and r["atualizadas"] == 0
    v = cli.get("/api/vendas", params=dez, headers=h(token)).json()
    assert v["resumo"]["receita"] == pytest.approx(150.0) and v["contagem"]["sem_custo"] == 2
    # reenviar a mesma planilha não duplica
    r = cli.post("/api/vendas/importar", params={"confirmar": "true"}, content=xlsx, headers=bin_).json()
    assert r["novas"] == 0 and r["atualizadas"] == 2
    assert cli.get("/api/vendas", params=dez, headers=h(token)).json()["resumo"]["linhas"] == 2


# ------------------------------------------------------------------ integrações
def test_integracoes_sem_configurar(token):
    r = cli.get("/api/integracoes", headers=h(token)).json()["mercado_livre"]
    assert r["configurado"] is False and r["conectado"] is False
    assert cli.post("/api/integracoes/ml/link", headers=h(token)).status_code == 503
    assert cli.post("/api/integracoes/ml/buscar", headers=h(token),
                    json={"inicio": "2026-11-01", "fim": "2026-11-30"}).status_code == 503


def test_integracoes_configurado(token, monkeypatch):
    monkeypatch.setenv("ML_APP_ID", "123")
    monkeypatch.setenv("ML_CLIENT_SECRET", "segredo")
    monkeypatch.setenv("ML_REDIRECT_URI", "https://painel.exemplo.com/integracoes")
    r = cli.get("/api/integracoes", headers=h(token)).json()["mercado_livre"]
    assert r["configurado"] is True and r["redirect_uri"].endswith("/integracoes")
    url = cli.post("/api/integracoes/ml/link", headers=h(token)).json()["url"]
    assert url.startswith("https://auth.mercadolivre.com.br/") and "code_challenge=" in url and "client_id=123" in url
    # state errado é recusado sem falar com o Mercado Livre
    r = cli.post("/api/integracoes/ml/concluir", headers=h(token), json={"code": "x", "state": "errado"})
    assert r.status_code == 400
    # sem conexão, a busca avisa
    r = cli.post("/api/integracoes/ml/buscar", headers=h(token), json={"inicio": "2026-11-01", "fim": "2026-11-30"})
    assert r.status_code == 409
    r = cli.post("/api/integracoes/ml/buscar", headers=h(token), json={"inicio": "2026-01-01", "fim": "2026-11-30"})
    assert r.status_code == 400
