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


def test_atalho_hoje_usa_o_dia_de_brasilia(token, monkeypatch):
    from datetime import datetime
    # 01:30 do dia 11 em UTC ainda é dia 10 em Brasília
    monkeypatch.setattr(sv, "agora_brt", lambda: datetime(2026, 11, 10, 22, 30))
    assert sv.atalho("hoje") == (datetime(2026, 11, 10).date(), datetime(2026, 11, 10).date())
    r = cli.get("/api/resumo", params={"atalho": "hoje"}, headers=h(token)).json()
    assert r["periodo"]["inicio"] == r["periodo"]["fim"] == "2026-11-10"
    assert r["periodo"]["anterior_inicio"] == r["periodo"]["anterior_fim"] == "2026-11-09"
    um_dia = cli.get("/api/resumo", params={"inicio": "2026-11-10", "fim": "2026-11-10"}, headers=h(token)).json()
    assert um_dia["vazio"] is False and um_dia["indicadores"]["vendas"]["valor"] >= 1


def test_tempo_sem_vendas_novas(token, monkeypatch):
    from datetime import datetime
    assert cli.get("/api/ultima-venda").status_code == 401
    monkeypatch.setattr(sv, "agora_brt", lambda: datetime(2026, 11, 10, 15, 20))
    r = cli.get("/api/ultima-venda", headers=h(token))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["ultima_venda"] == "2026-11-10T10:00"  # a venda mais recente dos dados de teste
    assert j["minutos"] == 5 * 60 + 20
    # relógio "atrasado" em relação à venda não dá tempo negativo
    monkeypatch.setattr(sv, "agora_brt", lambda: datetime(2026, 11, 10, 9, 0))
    assert cli.get("/api/ultima-venda", headers=h(token)).json()["minutos"] == 0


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


# ------------------------------------------------------------------ vendas canceladas
def test_canceladas(token):
    r = cli.get("/api/canceladas", params=NOV, headers=h(token)).json()
    assert r["vazio"] is False and len(r["linhas"]) == 1
    x = r["linhas"][0]
    assert x["motivo"] == "O comprador se arrependeu da compra" and x["data"].startswith("2026-11-06")
    assert x["valor_venda"] == 60.0 and x["reembolsado"] == 60.0 and x["perdido"] == 8.0 and x["resultado"] == -8.0
    s = r["resumo"]
    assert s["pedidos"] == 1 and s["reembolsado"] == 60.0 and s["perdido"] == 8.0
    assert s["taxa"] == pytest.approx(100 / 17, abs=0.01)
    assert r["motivos"] == [{"categoria": "Cancelada antes da entrega", "motivo": "O comprador se arrependeu da compra",
                             "quantidade": 1, "reembolsado": 60.0, "perdido": 8.0}]
    assert x["categoria"] == "Cancelada antes da entrega" and x["detalhado_ml"] is False
    cats = {c["categoria"]: c["quantidade"] for c in r["categorias"]}
    assert cats["Cancelada antes da entrega"] == 1 and cats["Defeito no produto"] == 0 and r["pendentes_ml"] == 1
    assert len(cli.get("/api/canceladas", params={**NOV, "busca": "arrepend"}, headers=h(token)).json()["linhas"]) == 1
    assert cli.get("/api/canceladas", params={**NOV, "busca": "xyz"}, headers=h(token)).json()["linhas"] == []
    assert cli.get("/api/canceladas", params=NOV).status_code == 401
    json.dumps(r, allow_nan=False)


def test_canceladas_da_planilha(token):
    xlsx = dados_teste.planilha_ml(dados_teste.PLANILHA_CANCELAMENTOS, dados_teste.CABECALHO_COM_DESCRICAO)
    bin_ = {**h(token), "Content-Type": "application/octet-stream"}
    r = cli.post("/api/vendas/importar", params={"confirmar": "true"}, content=xlsx, headers=bin_).json()
    assert r["gravado"] is True and r["novas"] == 3
    jan = {"inicio": "2027-01-01", "fim": "2027-01-31"}
    c = cli.get("/api/canceladas", params=jan, headers=h(token)).json()
    por_venda = {x["venda"]: x for x in c["linhas"]}
    assert set(por_venda) == {"9102", "9103"}
    assert por_venda["9102"]["motivo"] == "O comprador desistiu da compra"  # Descrição do status
    assert por_venda["9103"]["motivo"] == "Devolução finalizada"            # sem descrição: usa o Estado
    assert por_venda["9102"]["reembolsado"] == 80.0 and por_venda["9102"]["perdido"] == 9.0
    assert por_venda["9103"]["reembolsado"] == 160.0 and por_venda["9103"]["perdido"] == 18.0
    assert c["resumo"]["reembolsado"] == 240.0 and c["resumo"]["perdido"] == 27.0
    assert c["resumo"]["taxa"] == pytest.approx(200 / 3, abs=0.01)
    assert por_venda["9102"]["categoria"] == "Cancelada antes da entrega"
    assert por_venda["9103"]["categoria"] == "Devolvida pelo cliente"
    # filtro por categoria e por motivo
    so_dev = cli.get("/api/canceladas", params={**jan, "categoria": "Devolvida pelo cliente"}, headers=h(token)).json()
    assert [x["venda"] for x in so_dev["linhas"]] == ["9103"] and so_dev["resumo"]["reembolsado"] == 160.0
    assert {c["categoria"]: c["quantidade"] for c in so_dev["categorias"]}["Cancelada antes da entrega"] == 1  # contagem de todas
    so_mot = cli.get("/api/canceladas", params={**jan, "motivo": "O comprador desistiu da compra"}, headers=h(token)).json()
    assert [x["venda"] for x in so_mot["linhas"]] == ["9102"]
    nada = cli.get("/api/canceladas", params={**jan, "categoria": "Defeito no produto"}, headers=h(token)).json()
    assert nada["linhas"] == [] and nada["resumo"]["pedidos"] == 0


# ------------------------------------------------------------------ motivo detalhado pelo Mercado Livre
def test_classificar_texto_da_planilha():
    import core
    assert core.classificar_texto("Cancelada pelo comprador") == "Cancelada antes da entrega"
    assert core.classificar_texto("Devolução finalizada") == "Devolvida pelo cliente"
    assert core.classificar_texto("Pacote extraviado") == "Problema na entrega"
    assert core.classificar_texto("Produto com defeito") == "Defeito no produto"
    assert core.classificar_texto("") == "Outros"


def test_classificar_com_dados_do_ml():
    import core
    cancelada = {"pedido": {"status": "cancelled", "cancel": {"group": "buyer", "requested_by": "buyer",
                                                              "description": "Desistiu"}},
                 "envio": {"status": "cancelled", "substatus": None}, "reclamacoes": [], "devolucao": None}
    assert core.classificar(cancelada) == ("Cancelada antes da entrega", "Cancelada pelo comprador: Desistiu")
    pnr = {"pedido": {"status": "paid"}, "envio": {"status": "shipped"},
           "reclamacoes": [{"tipo": "mediations", "motivo_id": "PNR3430", "motivo_nome": "Não recebi o produto"}]}
    assert core.classificar(pnr) == ("Problema na entrega", "Reclamação: Não recebi o produto")
    defeito = {"pedido": {"status": "paid"}, "envio": {"status": "delivered"},
               "reclamacoes": [{"tipo": "mediations", "motivo_id": "PDD9939", "motivo_nome": "O produto tem defeito"}],
               "devolucao": {"status": "delivered"}}
    assert core.classificar(defeito) == ("Defeito no produto", "Reclamação: O produto tem defeito")
    arrep = {"reclamacoes": [{"tipo": "return", "motivo_id": "PDD1", "motivo_nome": "Não gostei do produto"}]}
    assert core.classificar(arrep)[0] == "Devolvida pelo cliente"
    devolucao = {"pedido": {"status": "paid"}, "envio": {"status": "delivered"},
                 "reclamacoes": [{"tipo": "return", "motivo_id": None}], "devolucao": {"status": "shipped"}}
    assert core.classificar(devolucao) == ("Devolvida pelo cliente", "Devolução a caminho de volta")
    extraviado = {"pedido": {"status": "cancelled", "cancel": {"group": "shipping"}},
                  "envio": {"status": "not_delivered", "substatus": "lost"}, "reclamacoes": []}
    assert core.classificar(extraviado) == ("Problema na entrega", "Envio extraviado")
    depois = {"pedido": {"status": "cancelled", "cancel": {"requested_by": "buyer"}}, "envio": {"status": "delivered"}}
    assert core.classificar(depois)[0] == "Devolvida pelo cliente"
    assert core.classificar({"erro": "não encontrada"}, "Devolução finalizada") == ("Devolvida pelo cliente", None)
    # textos em inglês do ML
    def canc(desc, quem="buyer"):
        return {"pedido": {"status": "cancelled", "cancel": {"requested_by": quem, "description": desc}},
                "envio": {"status": "cancelled"}}
    assert core.classificar(canc("There is a mediation with status cancel_purchase")) == \
        ("Cancelada antes da entrega", "Cancelada pelo comprador: o comprador pediu o cancelamento")
    assert core.classificar(canc("There is a feedback from seller with the reason buyer_regrets", "seller")) == \
        ("Cancelada antes da entrega", "Cancelada por você: o comprador se arrependeu")
    assert core.classificar(canc("Purchases has splitted the pack", None))[1] == "Cancelada: o Mercado Livre dividiu o pacote"
    assert core.classificar(canc("A fraud tag cancel the order", None))[1] == "Cancelada: suspeita de fraude"
    assert core.classificar(canc("The shipment was not delivered", None)) == ("Problema na entrega", "Cancelada: envio não entregue")


class _ClienteFalso:
    """Respostas inventadas do Mercado Livre para 3 vendas (nenhum dado real)."""
    RESPOSTAS = {
        "/orders/9102": {"id": 9102, "status": "cancelled", "shipping": {"id": 5001},
                         "cancel_detail": {"group": "buyer", "requested_by": "buyer", "description": "Comprou por engano"}},
        "/shipments/5001": {"status": "cancelled", "substatus": None},
        "/orders/9103": {"id": 9103, "status": "paid", "shipping": {"id": 5002}},
        "/shipments/5002": {"status": "delivered", "substatus": None},
        "/post-purchase/v1/claims/search?9103": {"data": [{"id": 77, "type": "mediations", "status": "closed",
                                                           "reason_id": "PDD9939", "related_entities": ["return"],
                                                           "resolution": {"reason": "item_returned"}}]},
        "/post-purchase/v1/claims/reasons/PDD9939": {"id": "PDD9939", "name": "O produto chegou com defeito"},
        "/post-purchase/v2/claims/77/returns": {"status": "delivered", "subtype": "return_total", "status_money": "refunded"},
    }
    chamadas = 0

    def __init__(self, conn, cfg):
        pass

    def get(self, caminho, params=None, headers=None):
        import ml_api
        type(self).chamadas += 1
        chave = f"{caminho}?{params['resource_id']}" if caminho.endswith("/claims/search") else caminho
        if caminho.endswith("/claims/search") and chave not in self.RESPOSTAS:
            return {"data": []}
        if chave not in self.RESPOSTAS:
            raise ml_api.ErroML(f"Erro 404 em {caminho}: not_found")
        return self.RESPOSTAS[chave]


def test_detalhar_canceladas_pelo_ml(token, monkeypatch):
    import core
    import ml_api
    monkeypatch.setenv("ML_APP_ID", "123")
    monkeypatch.setenv("ML_CLIENT_SECRET", "segredo")
    monkeypatch.setenv("ML_REDIRECT_URI", "https://painel.exemplo.com/integracoes")
    monkeypatch.setattr(ml_api, "Cliente", _ClienteFalso)
    jan = {"inicio": "2027-01-01", "fim": "2027-01-31"}
    assert cli.post("/api/canceladas/detalhar", json=jan, headers=h(token)).status_code == 409  # não conectado
    monkeypatch.setattr(ml_api, "tokens", lambda conn: {"access_token": "x", "expira": 9e12})
    r = cli.post("/api/canceladas/detalhar", json=jan, headers=h(token)).json()
    assert r == {"detalhadas": 2, "faltam": 0, "erros": 0}
    c = cli.get("/api/canceladas", params=jan, headers=h(token)).json()
    por_venda = {x["venda"]: x for x in c["linhas"]}
    assert por_venda["9102"]["categoria"] == "Cancelada antes da entrega"
    assert por_venda["9102"]["motivo"] == "Cancelada pelo comprador: Comprou por engano"
    assert por_venda["9102"]["motivo_planilha"] == "O comprador desistiu da compra"
    assert por_venda["9103"]["categoria"] == "Defeito no produto"  # a planilha só dizia "Devolução finalizada"
    assert por_venda["9103"]["motivo"] == "Reclamação: O produto chegou com defeito" and por_venda["9103"]["detalhado_ml"]
    assert c["pendentes_ml"] == 0
    # já consultadas e encerradas: não chama o ML de novo
    antes = _ClienteFalso.chamadas
    assert cli.post("/api/canceladas/detalhar", json=jan, headers=h(token)).json()["detalhadas"] == 0
    assert _ClienteFalso.chamadas == antes
    # a busca também encontra pelo texto novo
    assert len(cli.get("/api/canceladas", params={**jan, "busca": "defeito"}, headers=h(token)).json()["linhas"]) == 1
    conn = core.conectar(path=DB)
    assert set(core.motivos_ml(conn)["venda"]) == {"9102", "9103"}


def test_motivo_vindo_da_api():
    import ml_api
    pedidos = [{"id": 1, "status": "cancelled", "date_created": "2026-12-01T10:00:00.000-03:00",
                "cancel_detail": {"requested_by": "buyer", "description": "Mudou de ideia"},
                "order_items": [{"item": {"id": "MLB1", "title": "Caneca", "seller_sku": "CANECA"},
                                 "quantity": 2, "unit_price": 40, "sale_fee": 5}]},
               {"id": 2, "status": "cancelled", "date_created": "2026-12-02T10:00:00.000-03:00",
                "cancel_detail": {"requested_by": "seller"},
                "order_items": [{"item": {"id": "MLB1", "title": "Caneca", "seller_sku": "CANECA"},
                                 "quantity": 1, "unit_price": 40, "sale_fee": 5}]}]
    df = ml_api.pedidos_para_vendas(pedidos, {}).set_index("venda")
    assert df.loc["1", "motivo"] == "Mudou de ideia (comprador)" and df.loc["1", "reembolso"] == -80.0
    assert df.loc["2", "motivo"] == "Cancelada pelo vendedor"
    assert df.loc["1", "receita"] == 0.0 and df.loc["1", "cancelada"] == 1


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


# ------------------------------------------------------------------ cache (velocidade)
def test_cache_reaproveita_e_percebe_mudanca_feita_fora_do_servidor(token, monkeypatch):
    import core
    cli.post("/api/publicidade", headers=h(token), json={"mes": "2026-01", "valor": 1})  # gravação limpa o cache
    chamadas = []
    original = core.carregar
    monkeypatch.setattr(core, "carregar", lambda conn: chamadas.append(1) or original(conn))
    antes = cli.get("/api/resumo", params=NOV, headers=h(token)).json()
    assert cli.get("/api/resumo", params=NOV, headers=h(token)).json() == antes
    assert cli.get("/api/ranking", params=NOV, headers=h(token)).status_code == 200
    assert len(chamadas) == 1  # as vendas foram lidas do banco uma vez só

    # gravação feita por outro programa (ex.: a busca diária): a assinatura das tabelas muda
    fora = core.conectar(path=DB)
    core.salvar_publicidade(fora, "2026-11", 1000.0, sku="RELOGIO")
    try:
        depois = cli.get("/api/resumo", params=NOV, headers=h(token)).json()
        assert depois["totais"]["publicidade"] != antes["totais"]["publicidade"]
        assert len(chamadas) == 2
    finally:
        pid = int(fora.df("SELECT id FROM publicidade WHERE mes='2026-11' AND sku='RELOGIO'")["id"].iloc[0])
        core.apagar_publicidade(fora, pid)
        fora.con.close()
    assert cli.get("/api/resumo", params=NOV, headers=h(token)).json() == antes


def test_gravacao_pelo_site_limpa_o_cache(token):
    antes = cli.get("/api/resumo", params=NOV, headers=h(token)).json()["totais"]["imposto"]
    r = cli.post("/api/impostos", headers=h(token), json={"aliquota": 50, "vigencia": "2026-11-02"})
    assert r.status_code == 200, r.text
    novo = [i for i in cli.get("/api/impostos", headers=h(token)).json()["itens"] if i["vigencia_inicio"] == "2026-11-02"][0]
    try:
        assert cli.get("/api/resumo", params=NOV, headers=h(token)).json()["totais"]["imposto"] != antes
    finally:
        cli.delete(f"/api/impostos/{novo['id']}", headers=h(token))
    assert cli.get("/api/resumo", params=NOV, headers=h(token)).json()["totais"]["imposto"] == antes


def test_respostas_comprimidas(token):
    r = cli.get("/api/vendas", params=NOV, headers={**h(token), "Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers.get("content-encoding") == "gzip"
