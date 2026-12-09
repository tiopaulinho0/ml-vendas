"""Testes do Estoque Pixel: regras de estoque, fluxo de pedidos, Full, perguntas, fila de avisos do ML e envio
do disponível. O Mercado Livre é simulado por _MLFalso (nenhum dado real). O de Postgres roda no GitHub Actions
(TEST_PG_URL); sem ela, é pulado."""
import copy
import json
import os
import sys
import tempfile

import pytest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, os.path.dirname(os.path.dirname(AQUI)))

import core  # noqa: E402
import estoque as ep  # noqa: E402
import ml_api  # noqa: E402
import ml_estoque as mle  # noqa: E402

CFG = {"app_id": "123", "client_secret": "s", "redirect_uri": "https://x/integracoes"}
SELLER = 999

ITENS = {
    "MLB1": {"id": "MLB1", "title": "Pote hermético 500 ml", "status": "active", "available_quantity": 3,
             "seller_custom_field": "POTE-500", "shipping": {"logistic_type": "cross_docking"}, "variations": []},
    "MLB2": {"id": "MLB2", "title": "Kit 2 potes herméticos 500 ml", "status": "active", "available_quantity": 1,
             "shipping": {"logistic_type": "cross_docking"}, "variations": []},
    "MLB3": {"id": "MLB3", "title": "Kit 2 potes (Full)", "status": "active", "available_quantity": 7,
             "shipping": {"logistic_type": "fulfillment"}, "variations": []},
    "MLB4": {"id": "MLB4", "title": "Tampa avulsa", "status": "active", "shipping": {"logistic_type": "cross_docking"},
             "variations": [{"id": 41, "available_quantity": 2, "attribute_combinations": [{"value_name": "Azul"}],
                             "attributes": [{"id": "SELLER_SKU", "value_name": "TAMPA-AZ"}]},
                            {"id": 42, "available_quantity": 5, "attribute_combinations": [{"value_name": "Rosa"}],
                             "attributes": [{"id": "SELLER_SKU", "value_name": "TAMPA-RS"}]}]},
}


class _MLFalso:
    """Simula a API do ML guardando o que foi alterado."""
    dados = {}
    puts = []
    posts = []

    def __init__(self, conn, cfg):
        pass

    @classmethod
    def reset(cls):
        cls.dados = {f"/items/{k}": copy.deepcopy(v) for k, v in ITENS.items()}
        cls.puts, cls.posts = [], []

    def get(self, caminho, params=None, headers=None):
        if caminho == f"/users/{SELLER}/items/search":
            ids = [k for k, v in ITENS.items() if v["status"] == params["status"]]
            return {"results": [] if params.get("scroll_id") else ids, "scroll_id": None if params.get("scroll_id") else "s1"}
        if caminho == "/items":
            return [{"code": 200, "body": self.dados[f"/items/{i}"]} for i in params["ids"].split(",")]
        if caminho == "/orders/search":
            return {"results": [v for k, v in self.dados.items() if k.startswith("/orders/")], "paging": {"total": 0}}
        if caminho == "/questions/search":
            qs = [v for k, v in self.dados.items() if k.startswith("/questions/") and v["status"] == "UNANSWERED"]
            return {"questions": qs, "total": len(qs)}
        if caminho not in self.dados:
            raise ml_api.ErroML(f"Erro 404 em {caminho}: not_found")
        return copy.deepcopy(self.dados[caminho])

    def get_versao(self, caminho):
        return self.get(caminho), "7"

    def put(self, caminho, corpo, headers=None):
        if caminho.startswith("/user-products/"):
            assert headers == {"x-version": "7"}
        type(self).puts.append((caminho, corpo))
        return {}

    def post(self, caminho, corpo, headers=None):
        type(self).posts.append((caminho, corpo))
        return {}


@pytest.fixture
def conn(monkeypatch, tmp_path):
    _MLFalso.reset()
    monkeypatch.setattr(ml_api, "Cliente", _MLFalso)
    c = core.conectar(path=str(tmp_path / "ep.db"))
    ep.garantir(c)
    core.gravar_config(c, ml_api.TOKENS, json.dumps({"access_token": "x", "user_id": SELLER, "expira": 9e12}))
    return c


def _pedido(oid, item, qtd=1, status="paid", ship=None, var=None, data="2030-01-01T10:00:00.000-03:00"):
    _MLFalso.dados[f"/orders/{oid}"] = {"id": oid, "status": status, "date_created": data,
                                        "shipping": {"id": 7000 + oid} if ship else {},
                                        "order_items": [{"item": {"id": item, "title": "x", "variation_id": var}, "quantity": qtd, "unit_price": 45.5}]}
    if ship:
        _MLFalso.dados[f"/shipments/{7000 + oid}"] = {"id": 7000 + oid, "order_id": oid, **ship}


def _base(conn):
    d1 = ep.criar_deposito(conn, "Depósito Centro", "Rua A, 1")
    d2 = ep.criar_deposito(conn, "Depósito Norte", "Rua B, 2")
    ep.criar_produto(conn, "POTE-500", "Pote hermético 500 ml", d1["id"], 10)
    mle.importar_anuncios(conn, CFG)
    core.gravar_config(conn, "ep_inicio", "2020-01-01T00:00:00Z")
    return d1, d2


def _anuncio(conn, chave):
    return next(a for a in ep.anuncios(conn) if a["chave"] == chave)


def test_importa_anuncios_com_variacoes_e_sugestao(conn):
    _base(conn)
    chaves = {a["chave"] for a in ep.anuncios(conn)}
    assert chaves == {"MLB1", "MLB2", "MLB3", "MLB4-41", "MLB4-42"}
    a1, a2, a3 = _anuncio(conn, "MLB1"), _anuncio(conn, "MLB2"), _anuncio(conn, "MLB3")
    assert a1["sug"] == [{"sku": "POTE-500", "u": 1}] and a1["confianca"] == "alta"  # pelo SKU do ML
    assert a2["sug"] == [{"sku": "POTE-500", "u": 2}] and a2["confianca"] == "alta"  # "Kit 2 potes"
    assert _anuncio(conn, "MLB3")["confianca"] == "media"  # poucas palavras do produto no título: confira
    assert a3["origem"] == "full" and a3["qtd_ml"] == 7
    assert _anuncio(conn, "MLB4-42")["variacao_nome"] == "Rosa"
    assert not a1["comp"]  # sugestão não vale até aceitar


def test_sugestao_escolhe_o_produto_certo():
    prods = [{"sku": "POTE-500", "nome": "Pote hermético 500 ml"}, {"sku": "POTE-1L", "nome": "Pote hermético 1 litro"},
             {"sku": "TAMPA-AZ", "nome": "Tampa azul"}, {"sku": "LAPIS-HB", "nome": "Lápis grafite HB"}]
    assert ep.sugerir("Kit 3 potes herméticos 500 ml", prods) == ([{"sku": "POTE-500", "u": 3}], "alta")
    assert ep.sugerir("Pote hermético 1 Litro", prods) == ([{"sku": "POTE-1L", "u": 1}], "alta")
    assert ep.sugerir("Lápis HB caixa com 12", prods) == ([{"sku": "LAPIS-HB", "u": 12}], "alta")
    assert ep.sugerir("Pote 1 litro com tampa", prods)[1] == "media"  # dois produtos: confira
    assert ep.sugerir("Mochila infantil", prods) == ([], "baixa")
    assert ep.sugerir("Qualquer coisa", prods, "tampa-az") == ([{"sku": "TAMPA-AZ", "u": 1}], "alta")


def test_disponivel_reserva_baixa_e_envio(conn):
    d1, d2 = _base(conn)
    assert ep.aceitar_sugestoes(conn) == 2  # MLB1 e MLB2 (alta); MLB3 "Kit 2 potes (Full)" fica para conferir
    ep.vincular(conn, "MLB3", [{"sku": "POTE-500", "u": 2}])
    mle.depois(conn, CFG)
    assert _anuncio(conn, "MLB1")["calculado"] == 10 and _anuncio(conn, "MLB2")["calculado"] == 5
    assert _anuncio(conn, "MLB3")["calculado"] == 7  # Full: o que o ML diz
    assert _MLFalso.puts == []  # envio desligado (modo ensaio)

    # venda de 1 kit (2 potes): reserva 2, os dois anúncios que usam o SKU recalculam
    _pedido(1, "MLB2", ship={"status": "handling", "logistic_type": "cross_docking",
                             "shipping_option": {"estimated_handling_limit": {"date": "2030-01-02T00:00:00.000-03:00"}}})
    assert mle.processar_pedido(conn, CFG, 1) == 1
    r = mle.depois(conn, CFG, {"tipo": "venda"})
    assert {m["chave"]: m["depois"] for m in r["mudancas"]} == {"MLB1": 8, "MLB2": 4}
    assert ep.estado(conn)["pedidos"][0]["valor"] == 45.5  # valor da venda (preço × unidades) para o resumo do armazém
    o = ep._uma(conn, "SELECT * FROM ep_pedidos WHERE id='1'")
    assert o["etapa"] == "venda" and o["limite_em"] == "2030-01-03T02:59:00Z"  # só a data conta: até 23:59
    assert ep.saldos(conn)["POTE-500"] == 10  # só reservado

    # ligar o envio manda tudo ao ML
    core.gravar_config(conn, "ep_sync_ativo", "1")
    r = mle.depois(conn, CFG)
    assert sorted(_MLFalso.puts) == [("/items/MLB1", {"available_quantity": 8}), ("/items/MLB2", {"available_quantity": 4})]

    # etiqueta pronta e NF pendente -> aguardando NF; depois pronta para imprimir -> separação (baixa)
    _MLFalso.dados["/shipments/7001"].update(status="ready_to_ship", substatus="invoice_pending")
    mle.processar_pedido(conn, CFG, 1)
    assert ep._uma(conn, "SELECT etapa FROM ep_pedidos WHERE id='1'")["etapa"] == "nf"
    _MLFalso.dados["/shipments/7001"].update(substatus="ready_to_print")
    mle.processar_pedido(conn, CFG, 1)
    o = ep._uma(conn, "SELECT * FROM ep_pedidos WHERE id='1'")
    assert o["etapa"] == "sep" and json.loads(o["picks"]) == [{"sku": "POTE-500", "a": f"{d1['id']}/A-01", "q": 2}]
    assert ep.saldos(conn)["POTE-500"] == 8
    _MLFalso.puts.clear()
    mle.depois(conn, CFG)
    assert _MLFalso.puts == []  # baixa sem mudar o disponível (já estava reservado)
    # enviado; não volta etapa nem baixa de novo
    _MLFalso.dados["/shipments/7001"].update(status="shipped", substatus=None)
    mle.processar_pedido(conn, CFG, 1)
    mle.processar_pedido(conn, CFG, 1)
    assert ep._uma(conn, "SELECT etapa FROM ep_pedidos WHERE id='1'")["etapa"] == "env"
    assert ep.saldos(conn)["POTE-500"] == 8
    tipos = [e["tipo"] for e in ep.eventos_desde(conn, 0, 200)]
    assert tipos.count("venda") == 1 and "aguardando_nf" in tipos and "nf_emitida" in tipos and "enviado" in tipos


def test_venda_antiga_e_cancelamento(conn):
    _base(conn)
    ep.aceitar_sugestoes(conn)
    core.gravar_config(conn, "ep_inicio", "2030-06-01T00:00:00Z")
    _pedido(2, "MLB1", data="2030-01-01T10:00:00.000-03:00")
    assert mle.processar_pedido(conn, CFG, 2) == 0  # antes do app começar: ignorada
    _pedido(3, "MLB1", qtd=3, data="2030-07-01T10:00:00.000-03:00")
    assert mle.processar_pedido(conn, CFG, 3) == 1
    assert ep.livres(conn)["POTE-500"] == 7
    _MLFalso.dados["/orders/3"]["status"] = "cancelled"
    mle.processar_pedido(conn, CFG, 3)
    assert ep.livres(conn)["POTE-500"] == 10


def test_transferencia_entrada_ajuste_e_produto(conn):
    d1, d2 = _base(conn)
    with pytest.raises(ep.ErroEstoque):
        ep.transferir(conn, "POTE-500", d1["id"], d2["id"], 11)
    ep.transferir(conn, "POTE-500", d1["id"], d2["id"], 4)
    prats = {(p["deposito_id"], p["codigo"]): p["saldo"] for p in ep.prateleiras(conn)}
    assert prats == {(d1["id"], "A-01"): 6, (d2["id"], "A-01"): 4}
    p = ep.criar_produto(conn, "tampa-az", "Tampa azul", d1["id"], 0)
    assert p["sku"] == "TAMPA-AZ" and p["codigo"] == "A-02"
    with pytest.raises(ep.ErroEstoque):
        ep.criar_produto(conn, "TAMPA-AZ", "x", d1["id"])
    ep.entrada(conn, "TAMPA-AZ", d2["id"], 12)
    ep.ajustar(conn, "TAMPA-AZ", d2["id"], 10)
    assert ep.saldos(conn)["TAMPA-AZ"] == 10
    tipos = [m["tipo"] for m in ep._linhas(conn, "SELECT tipo FROM ep_movimentos ORDER BY id")]
    assert tipos == ["Entrada", "Transferência", "Entrada", "Ajuste"]


def test_importa_um_por_um_quando_lote_bloqueado(conn, monkeypatch):
    def bloqueado(self, caminho, params=None, headers=None):
        if caminho == "/items":
            raise ml_api.ErroML('Erro 403 em /items: {"error":"ResourceDeprecated"}')
        return _MLFalso.get_original(self, caminho, params, headers)
    monkeypatch.setattr(_MLFalso, "get_original", _MLFalso.get, raising=False)
    monkeypatch.setattr(_MLFalso, "get", bloqueado)
    r = mle.importar_anuncios(conn, CFG)
    assert r["novos"] == 5 and {a["chave"] for a in ep.anuncios(conn)} >= {"MLB1", "MLB4-41"}


def test_descartar_volta_na_importacao(conn):
    _base(conn)
    ep.descartar(conn, "MLB4-41")
    assert "MLB4-41" not in {a["chave"] for a in ep.anuncios(conn)}
    ep.vincular(conn, "MLB1", [{"sku": "POTE-500", "u": 1}])
    with pytest.raises(ep.ErroEstoque):
        ep.descartar(conn, "MLB1")  # com composição não descarta
    mle.importar_anuncios(conn, CFG)
    assert "MLB4-41" in {a["chave"] for a in ep.anuncios(conn)}


def test_descartar_restante(conn):
    _base(conn)
    ep.vincular(conn, "MLB1", [{"sku": "POTE-500", "u": 1}])
    assert ep.descartar_pendentes(conn) == 4  # MLB2, MLB3, MLB4-41, MLB4-42
    assert {a["chave"] for a in ep.anuncios(conn)} == {"MLB1"}
    mle.importar_anuncios(conn, CFG)
    assert len(ep.anuncios(conn)) == 5


def test_origem_vem_dos_locais_do_ml(conn):
    # MLB1: locais do user_product com Full e depósito = misto; MLB2: só inventory_id antigo, logística normal = depósito;
    # MLB3: logística fulfillment sem locais = Full
    _MLFalso.dados["/items/MLB1"]["user_product_id"] = "UP1"
    _MLFalso.dados["/items/MLB1"]["inventory_id"] = "INV1"
    _MLFalso.dados["/user-products/UP1/stock"] = {"locations": [{"type": "selling_address", "quantity": 3},
                                                                {"type": "meli_facility", "quantity": 11}]}
    _MLFalso.dados["/inventories/INV1/stock/fulfillment"] = {"available_quantity": 10}
    _MLFalso.dados["/items/MLB2"]["inventory_id"] = "INV2"
    _base(conn)
    a1, a2, a3 = _anuncio(conn, "MLB1"), _anuncio(conn, "MLB2"), _anuncio(conn, "MLB3")
    assert (a1["origem"], a1["qtd_ml"], a1["qtd_dep_ml"], a1["up_id"]) == ("misto", 10, 3, "UP1")
    assert a2["origem"] == "dep"
    assert (a3["origem"], a3["qtd_ml"]) == ("full", 7)
    # a origem não se escolhe no app
    ep.vincular(conn, "MLB1", [{"sku": "POTE-500", "u": 1}], "dep")
    a1 = _anuncio(conn, "MLB1")
    assert a1["origem"] == "misto"
    livre = ep.livres(conn)
    assert ep.disponivel(a1, livre) == 20 and ep.a_enviar(a1, livre) == 10  # 10 no Full + 10 do depósito


def test_misto_envia_so_o_deposito(conn):
    _MLFalso.dados["/items/MLB1"]["user_product_id"] = "UP1"
    _MLFalso.dados["/user-products/UP1/stock"] = {"locations": [{"type": "selling_address", "quantity": 3},
                                                                {"type": "meli_facility", "quantity": 11}]}
    _base(conn)
    ep.vincular(conn, "MLB1", [{"sku": "POTE-500", "u": 1}])
    core.gravar_config(conn, "ep_sync_ativo", "1")
    # venda pelo depósito reserva; venda pelo Full não mexe no depósito
    _pedido(11, "MLB1", ship={"status": "handling", "logistic_type": "cross_docking"})
    _pedido(12, "MLB1", ship={"status": "ready_to_ship", "logistic_type": "fulfillment"})
    mle.processar_pedido(conn, CFG, 11)
    mle.processar_pedido(conn, CFG, 12)
    assert ep._uma(conn, "SELECT full_ml FROM ep_pedidos WHERE id='12'")["full_ml"] == 1
    r = mle.depois(conn, CFG)
    assert r["erros"] == []
    assert ("/user-products/UP1/stock/type/selling_address", {"quantity": 9}) in _MLFalso.puts
    assert not any(c == "/items/MLB1" for c, _ in _MLFalso.puts)
    assert _anuncio(conn, "MLB1")["qtd_dep_ml"] == 9


def test_multi_origem_seller_warehouse(conn):
    # conta multi-origem: o depósito aparece como seller_warehouse; centro do Full listado com 0 e sem logística
    # Full não faz o anúncio virar Full
    _MLFalso.dados["/items/MLB1"]["user_product_id"] = "UP1"
    _MLFalso.dados["/user-products/UP1/stock"] = {"locations": [
        {"type": "seller_warehouse", "store_id": "82", "network_node_id": "N1", "quantity": 4},
        {"type": "meli_facility", "quantity": 0}]}
    _base(conn)
    a = _anuncio(conn, "MLB1")
    assert (a["origem"], a["qtd_dep_ml"]) == ("dep", 4)
    ep.vincular(conn, "MLB1", [{"sku": "POTE-500", "u": 1}])
    core.gravar_config(conn, "ep_sync_ativo", "1")
    r = mle.depois(conn, CFG)
    assert r["erros"] == []
    assert _MLFalso.puts == [("/user-products/UP1/stock/type/seller_warehouse",
                              {"locations": [{"store_id": "82", "network_node_id": "N1", "quantity": 10}]})]


def test_variacoes_enviam_todas(conn):
    d1, _ = _base(conn)
    ep.criar_produto(conn, "TAMPA-AZ", "Tampa azul", d1["id"], 9)
    ep.vincular(conn, "MLB4-41", [{"sku": "TAMPA-AZ", "u": 1}])
    core.gravar_config(conn, "ep_sync_ativo", "1")
    mle.depois(conn, CFG)
    # a variação rosa (sem composição) mantém o que o ML tinha; nenhuma variação fica de fora
    assert _MLFalso.puts == [("/items/MLB4", {"variations": [{"id": 41, "available_quantity": 9},
                                                              {"id": 42, "available_quantity": 5}]})]


def test_full_envio(conn):
    d1, _ = _base(conn)
    ep.vincular(conn, "MLB3", [{"sku": "POTE-500", "u": 2}])
    with pytest.raises(ep.ErroEstoque):
        ep.criar_envio_full(conn, "MLB3", 6)  # precisa de 12 potes
    e = ep.criar_envio_full(conn, "MLB3", 4)
    assert e["picks"] == [{"sku": "POTE-500", "a": f"{d1['id']}/A-01", "q": 8}]
    assert ep.saldos(conn)["POTE-500"] == 2
    assert ep._uma(conn, "SELECT status FROM ep_envios_full")["status"] == "transito"  # saída registrada
    ep.mudar_envio_full(conn, e["id"], "recebido")  # plano B manual
    assert ep._uma(conn, "SELECT status FROM ep_envios_full")["status"] == "recebido"
    # venda Full não reserva nem baixa o depósito
    _pedido(5, "MLB3", ship={"status": "shipped", "logistic_type": "fulfillment"})
    mle.processar_pedido(conn, CFG, 5)
    assert ep._uma(conn, "SELECT etapa, full_ml FROM ep_pedidos WHERE id='5'") == {"etapa": "env", "full_ml": 1}
    assert ep.saldos(conn)["POTE-500"] == 2


def test_full_recebimento_pelo_ml(conn):
    _MLFalso.dados["/items/MLB3"]["inventory_id"] = "INV3"
    _MLFalso.dados["/inventories/INV3/stock/fulfillment"] = {"inventory_id": "INV3", "available_quantity": 7}
    d1, _ = _base(conn)
    a = _anuncio(conn, "MLB3")
    assert (a["origem"], a["inventory_id"], a["qtd_ml"]) == ("full", "INV3", 7)
    ep.vincular(conn, "MLB3", [{"sku": "POTE-500", "u": 2}])
    e1 = ep.criar_envio_full(conn, "MLB3", 3)
    e2 = ep.criar_envio_full(conn, "MLB3", 2)
    assert ep.saldos(conn)["POTE-500"] == 0
    # nada recebido ainda: continua a caminho
    _MLFalso.dados["/stock/fulfillment/operations/search"] = {"results": [], "paging": {"scroll": None}}
    assert mle.conferir_full(conn, CFG)["recebidos"] == 0
    # o ML recebeu o primeiro envio em duas partes (mesmo inbound) e contou 2 em vez de 3; o saldo vem do ML
    hoje = ep.agora()
    _MLFalso.dados["/stock/fulfillment/operations/search"] = {"results": [
        {"id": 1, "type": "INBOUND_RECEPTION", "date_created": hoje, "detail": {"available_quantity": 1},
         "external_references": [{"type": "inbound_id", "value": "IN-9"}]},
        {"id": 2, "type": "INBOUND_RECEPTION", "date_created": hoje, "detail": {"available_quantity": 1},
         "external_references": [{"type": "inbound_id", "value": "IN-9"}]},
        {"id": 3, "type": "SALE_CONFIRMATION", "date_created": hoje, "detail": {"available_quantity": -1}}],
        "paging": {"scroll": None}}
    _MLFalso.dados["/inventories/INV3/stock/fulfillment"]["available_quantity"] = 8
    assert mle.conferir_full(conn, CFG)["recebidos"] == 1
    r1 = ep._uma(conn, "SELECT status, recebido_qtd, inbound_id FROM ep_envios_full WHERE id=?", (e1["id"],))
    assert r1 == {"status": "recebido", "recebido_qtd": 2, "inbound_id": "IN-9"}
    assert ep._uma(conn, "SELECT status FROM ep_envios_full WHERE id=?", (e2["id"],))["status"] == "transito"
    assert _anuncio(conn, "MLB3")["qtd_ml"] == 8
    assert any(ev["tipo"] == "falta" for ev in ep._linhas(conn, "SELECT tipo FROM ep_eventos"))
    # o mesmo recebimento não é usado de novo para o segundo envio
    assert mle.conferir_full(conn, CFG)["recebidos"] == 0


def test_prazo_de_envio_vem_do_lead_time(conn):
    _base(conn)
    core.gravar_config(conn, "ep_corte_ml", "13:00")
    # formato novo do /shipments: o prazo só vem em /shipments/{id}/lead_time
    _pedido(8, "MLB1", ship={"status": "ready_to_ship", "substatus": "invoice_pending", "logistic": {"type": "drop_off"}})
    _MLFalso.dados["/shipments/7008/lead_time"] = {"estimated_handling_limit": {"date": "2030-01-03T00:00:00.000-03:00"}}
    mle.processar_pedido(conn, CFG, 8)
    o = ep._uma(conn, "SELECT etapa, limite_em FROM ep_pedidos WHERE id='8'")
    assert o == {"etapa": "nf", "limite_em": "2030-01-03T16:00:00Z"}  # meia-noite vira o horário de coleta
    # prazo com horário: usa como veio, e corrige pedido já gravado
    _MLFalso.dados["/shipments/7008/lead_time"] = {"estimated_handling_limit": {"date": "2030-01-04T15:30:00.000-03:00"}}
    assert mle.revisar_abertos(conn, CFG) == 1
    assert ep._uma(conn, "SELECT limite_em FROM ep_pedidos WHERE id='8'")["limite_em"] == "2030-01-04T18:30:00Z"


def test_prazo_vem_do_sla_e_in_hub_e_enviado(conn):
    _base(conn)
    _pedido(21, "MLB1", ship={"status": "pending", "substatus": "buffered", "logistic": {"type": "xd_drop_off"}})
    _MLFalso.dados["/shipments/7021/sla"] = {"status": "on_time", "expected_date": "2030-01-11T23:59:59-03:00"}
    mle.processar_pedido(conn, CFG, 21)
    assert ep._uma(conn, "SELECT etapa, limite_em FROM ep_pedidos WHERE id='21'") == {
        "etapa": "venda", "limite_em": "2030-01-12T02:59:59Z"}
    # entregue na agência (in_hub): para o vendedor já foi despachado
    _MLFalso.dados["/shipments/7021"].update({"status": "ready_to_ship", "substatus": "in_hub"})
    mle.processar_pedido(conn, CFG, 21)
    assert ep._uma(conn, "SELECT etapa FROM ep_pedidos WHERE id='21'")["etapa"] == "env"


def test_data_real_de_despacho_corrige_atraso(conn):
    _base(conn)
    # o app marcou atraso com um prazo errado; o ML diz que saiu antes do prazo certo
    _pedido(22, "MLB1", ship={"status": "ready_to_ship", "substatus": "in_hub", "logistic": {"type": "xd_drop_off"},
                              "substatus_history": [{"date": "2030-01-08T10:00:00.000-03:00", "substatus": "in_hub",
                                                     "status": "ready_to_ship"}]})
    _MLFalso.dados["/shipments/7022/sla"] = {"status": "on_time", "expected_date": "2030-01-08T13:00:00-03:00"}
    mle.processar_pedido(conn, CFG, 22)
    o = ep._uma(conn, "SELECT etapa, enviado_em, limite_em, atrasado FROM ep_pedidos WHERE id='22'")
    assert o == {"etapa": "env", "enviado_em": "2030-01-08T13:00:00Z", "limite_em": "2030-01-08T16:00:00Z", "atrasado": 0}
    conn.execute("UPDATE ep_pedidos SET atrasado=1, enviado_em='2030-01-09T10:00:00Z' WHERE id='22'")
    conn.commit()
    assert mle.revisar_abertos(conn, CFG) == 1
    assert ep._uma(conn, "SELECT atrasado, enviado_em FROM ep_pedidos WHERE id='22'") == {
        "atrasado": 0, "enviado_em": "2030-01-08T13:00:00Z"}


def test_perguntas(conn):
    _base(conn)
    _MLFalso.dados["/questions/11"] = {"id": 11, "item_id": "MLB1", "text": "Vai no micro-ondas?", "status": "UNANSWERED",
                                        "date_created": "2030-01-01T10:00:00.000-03:00"}
    _MLFalso.dados["/questions/12"] = {"id": 12, "item_id": "MLB2", "text": "Tem tampa?", "status": "UNANSWERED",
                                        "date_created": "2030-01-01T10:00:00.000-03:00"}
    assert mle.perguntas_abertas(conn, CFG) == 2
    mle.responder(conn, CFG, "11", "Sim!")
    assert _MLFalso.posts == [("/answers", {"question_id": 11, "text": "Sim!"})]
    # respondida direto no site do ML: some das abertas e ganha 'fora'
    _MLFalso.dados["/questions/12"].update(status="ANSWERED", answer={"text": "Tem", "date_created": "2030-01-01T11:00:00.000-03:00"})
    mle.perguntas_abertas(conn, CFG)
    qs = {q["id"]: q for q in ep._linhas(conn, "SELECT * FROM ep_perguntas")}
    assert qs["11"]["via"] == "app" and qs["12"]["via"] == "fora" and qs["12"]["status"] == "ANSWERED"


def test_fila_de_avisos(conn):
    _base(conn)
    ep.aceitar_sugestoes(conn)
    _pedido(6, "MLB1", qtd=2, ship={"status": "handling", "logistic_type": "cross_docking"})
    _MLFalso.dados["/items/MLB9"] = {"id": "MLB9", "title": "Pote 1 litro", "status": "active", "available_quantity": 0,
                                     "shipping": {}, "variations": []}
    for t, r in (("orders_v2", "/orders/6"), ("orders_v2", "/orders/6"), ("items", "/items/MLB9"), ("payments", "/x")):
        mle.gravar_aviso(conn, {"topic": t, "resource": r, "user_id": SELLER, "application_id": 123})
    mle.gravar_aviso(conn, {"topic": "items", "resource": "/items/MLB1", "user_id": 555})  # usuário desconhecido
    r = mle.processar_fila(conn, CFG)
    assert r["processados"] == 3  # 'payments' nem entra na fila
    assert ep._uma(conn, "SELECT etapa FROM ep_pedidos WHERE id='6'")["etapa"] == "venda"
    novo = _anuncio(conn, "MLB9")
    assert novo["novo"] == 1
    tipos = [e["tipo"] for e in ep.eventos_desde(conn, 0, 200)]
    assert tipos.count("venda") == 1 and "anuncio_novo" in tipos
    assert ep._uma(conn, "SELECT COUNT(*) AS n FROM ml_notificacoes WHERE processado_em IS NULL")["n"] == 0


def test_estado_e_metricas(conn):
    _base(conn)
    s = ep.estado(conn)
    assert {"depositos", "produtos", "prateleiras", "anuncios", "pedidos", "metricas", "config"} <= set(s)
    assert s["config"]["sync_ativo"] is False
    assert 0 <= s["metricas"]["saude"] <= 100


def test_rotas_http(monkeypatch, tmp_path):
    """As rotas exigem login e ficam presas à conta de quem entrou."""
    db = str(tmp_path / "rotas.db")
    monkeypatch.setenv("SQLITE_PATH", db)
    monkeypatch.setenv("SECRET_KEY", "chave")
    monkeypatch.setenv("APP_USUARIOS", "paulo:senha-certa,maria:outra")
    monkeypatch.setenv("FILA_SEGREDO", "segredo-fila")
    for k in ("ML_APP_ID", "ML_CLIENT_SECRET", "ML_REDIRECT_URI", "DATABASE_URL"):
        monkeypatch.delenv(k, raising=False)
    core.conectar(path=db)
    from fastapi.testclient import TestClient
    import main
    cli = TestClient(main.app)
    assert cli.get("/api/estoque/estado").status_code == 401
    tok = cli.post("/api/login", json={"usuario": "paulo", "senha": "senha-certa"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    s = cli.get("/api/estoque/estado", headers=h)
    assert s.status_code == 200, s.text
    assert s.json()["ml"]["conectado"] is False
    d = cli.post("/api/estoque/depositos", json={"nome": "Centro", "endereco": "Rua 1"}, headers=h).json()
    r = cli.post("/api/estoque/produtos", json={"sku": "POTE-500", "nome": "Pote", "deposito_id": d["id"], "qtd": 5}, headers=h)
    assert r.status_code == 200 and r.json()["a"] == f"{d['id']}/A-01"
    assert cli.post("/api/estoque/entrada", json={"sku": "NAO-EXISTE", "deposito_id": d["id"], "qtd": 1}, headers=h).status_code == 400
    assert cli.post("/api/estoque/anuncios/importar", headers=h).status_code == 409  # ML não conectado
    ev = cli.get("/api/estoque/novidades", params={"desde": 0}, headers=h).json()
    assert [e["tipo"] for e in ev["eventos"]] == ["produto"]
    assert cli.post("/api/estoque/config", json={"corte_ml": "13:00"}, headers=h).status_code == 200
    assert cli.get("/api/estoque/estado", headers=h).json()["config"]["corte_ml"] == "13:00"
    lay = cli.post(f"/api/estoque/depositos/{d['id']}/layout", json={"layout": {"corr": {"A": {"x": 3, "y": 2}}}}, headers=h)
    assert lay.status_code == 200 and lay.json()["layout"]["corr"]["A"] == {"x": 3, "y": 2}
    assert cli.get("/api/estoque/estado", headers=h).json()["depositos"][0]["layout"]["corr"]["A"] == {"x": 3, "y": 2}
    assert cli.post(f"/api/estoque/depositos/{d['id']}/layout", json={"layout": {"modo": "x"}}, headers=h).status_code == 400
    assert cli.post("/api/estoque/prateleiras/mover", json={"deposito_id": d["id"], "sku": "pote-500", "codigo": "B-01"},
                    headers=h).json()["para"] == "B-01"
    assert cli.post("/api/estoque/prateleiras/caixa", json={"deposito_id": d["id"], "sku": "POTE-500", "un": 4},
                    headers=h).json()["un_caixa"] == 4
    assert cli.post("/api/estoque/config", json={"avatares": {"nf": 2, "sep": 5}}, headers=h).status_code == 200
    assert cli.get("/api/estoque/estado", headers=h).json()["config"]["avatares"] == {"nf": 2, "sep": 5}
    assert cli.post("/api/estoque/config", json={"avatares": {"nf": 9}}, headers=h).status_code == 400
    assert cli.post("/api/estoque/fila", headers={"X-Fila-Segredo": "errado"}).status_code == 403
    assert cli.post("/api/estoque/fila", headers={"X-Fila-Segredo": "segredo-fila"}).status_code == 200


@pytest.mark.skipif(not os.environ.get("TEST_PG_URL"), reason="sem Postgres de teste (TEST_PG_URL)")
def test_postgres(monkeypatch):
    _MLFalso.reset()
    monkeypatch.setattr(ml_api, "Cliente", _MLFalso)
    c = core.conectar(url=os.environ["TEST_PG_URL"])
    c.execute("DROP TABLE IF EXISTS ep_depositos, ep_produtos, ep_prateleiras, ep_anuncios, ep_pedidos, ep_movimentos, "
              "ep_envios_full, ep_perguntas, ep_eventos, ml_notificacoes")
    c.commit()
    ep.garantir(c)
    core.gravar_config(c, ml_api.TOKENS, json.dumps({"access_token": "x", "user_id": SELLER, "expira": 9e12}))
    d1, d2 = _base(c)
    ep.aceitar_sugestoes(c)
    _pedido(1, "MLB2", ship={"status": "ready_to_ship", "substatus": "ready_to_print", "logistic_type": "cross_docking"})
    mle.gravar_aviso(c, {"topic": "orders_v2", "resource": "/orders/1", "user_id": SELLER})
    assert mle.processar_fila(c, CFG)["processados"] == 1
    assert ep.saldos(c)["POTE-500"] == 8
    e = ep.criar_envio_full(c, "MLB3", 1) if ep.vincular(c, "MLB3", [{"sku": "POTE-500", "u": 2}]) else None
    assert e["picks"][0]["q"] == 2
    assert ep.estado(c)["metricas"]["saude"] >= 0


def test_editar_e_apagar_produto(conn):
    d1, _ = _base(conn)
    ep.vincular(conn, "MLB1", [{"sku": "POTE-500", "u": 1}])
    ep.criar_produto(conn, "TAMPA-X", "Tampa", d1["id"], 3)
    # apagar bloqueado enquanto um anúncio usa o SKU
    with pytest.raises(ep.ErroEstoque, match="MLB1"):
        ep.apagar_produto(conn, "POTE-500")
    # editar nome e SKU leva a troca para prateleira, composição e histórico
    ep.editar_produto(conn, "POTE-500", "pote-500ml", "Pote 500 ml")
    assert {p["sku"]: p["nome"] for p in ep.produtos(conn)}["POTE-500ML"] == "Pote 500 ml"
    assert _anuncio(conn, "MLB1")["comp"] == [{"sku": "POTE-500ML", "u": 1}]
    assert ep.saldos(conn)["POTE-500ML"] == 10
    assert not ep._linhas(conn, "SELECT id FROM ep_movimentos WHERE sku='POTE-500'")
    with pytest.raises(ep.ErroEstoque, match="já existe"):
        ep.editar_produto(conn, "POTE-500ML", "TAMPA-X", "x")
    ep.editar_produto(conn, "TAMPA-X", None, "Tampa azul")
    assert {p["sku"]: p["nome"] for p in ep.produtos(conn)}["TAMPA-X"] == "Tampa azul"
    # sem anúncio: apaga produto e prateleiras, registra a saída do saldo
    ep.apagar_produto(conn, "TAMPA-X")
    assert "TAMPA-X" not in {p["sku"] for p in ep.produtos(conn)}
    assert not [p for p in ep.prateleiras(conn) if p["sku"] == "TAMPA-X"]
    assert ep._linhas(conn, "SELECT tipo, qtd FROM ep_movimentos WHERE sku='TAMPA-X' ORDER BY id")[-1] == {"tipo": "Exclusão", "qtd": 3}
    with pytest.raises(ep.ErroEstoque):
        ep.apagar_produto(conn, "TAMPA-X")


def test_devolucao_e_cancelamento_depois_da_separacao_nao_voltam_estoque(conn):
    """Regra do Paulo: devolução não mexe no estoque. A volta do produto é lançada à mão (Entrada)."""
    _base(conn)
    ep.aceitar_sugestoes(conn)
    _pedido(5, "MLB1", qtd=2, ship={"status": "ready_to_ship", "substatus": "ready_to_print",
                                    "logistic_type": "cross_docking"})
    mle.processar_pedido(conn, CFG, 5)
    ep.mudar_etapa(conn, 5, "sep")
    assert ep.saldos(conn)["POTE-500"] == 8
    # despachado, entregue e depois devolvido/cancelado no ML: o saldo fica como está
    for st in ("shipped", "delivered", "not_delivered"):
        _MLFalso.dados["/shipments/7005"]["status"] = st
        mle.processar_pedido(conn, CFG, 5)
    _MLFalso.dados["/orders/5"]["status"] = "cancelled"
    _MLFalso.dados["/shipments/7005"]["status"] = "cancelled"
    mle.processar_pedido(conn, CFG, 5)
    assert ep.saldos(conn)["POTE-500"] == 8
    assert ep.livres(conn)["POTE-500"] == 8
    assert "lance a entrada" in ep.eventos_desde(conn, 0)[-1]["texto"]


def test_estado_manda_disponivel_e_livre_prontos(conn):
    """A tela não refaz contas: o estado traz livre, reservado e disponível calculados aqui."""
    _base(conn)
    ep.aceitar_sugestoes(conn)
    _pedido(8, "MLB1", qtd=3)
    mle.processar_pedido(conn, CFG, 8)
    e = ep.estado(conn)
    assert e["reservas"]["POTE-500"] == 3 and e["livres"]["POTE-500"] == 7
    a = next(x for x in e["anuncios"] if x["chave"] == "MLB1")
    assert a["disponivel"] == a["disponivel_dep"] == 7
    sem = [x for x in e["anuncios"] if not x["comp"]]
    assert sem and all(x["disponivel"] is None for x in sem)


def test_layout_do_armazem_salva_por_deposito_e_nao_mexe_no_estoque(conn):
    d1, d2 = _base(conn)
    antes = ep.prateleiras(conn)
    lay = ep.salvar_layout(conn, d1["id"], {"modo": "fila", "corr": {"a": {"x": 12, "y": 4, "nome": " Potes "}},
                                            "est": {"nf": {"x": 2, "y": 3}}})
    assert lay == {"modo": "fila", "corr": {"A": {"x": 12, "y": 4, "nome": "Potes"}}, "est": {"nf": {"x": 2, "y": 3}}}
    deps = {d["id"]: d for d in ep.depositos(conn)}
    assert deps[d1["id"]]["layout"] == lay
    assert deps[d2["id"]]["layout"] == {}  # o outro depósito segue com a arrumação automática
    assert ep.prateleiras(conn) == antes
    # só o nome, sem posição, também vale
    assert ep.salvar_layout(conn, d1["id"], {"corr": {"B": {"nome": "Tampas"}}})["corr"] == {"B": {"nome": "Tampas"}}


@pytest.mark.parametrize("ruim", [
    {"modo": "espiral"},
    {"corr": {"A": {"x": -1, "y": 0}}},
    {"corr": {"A": {"x": 5, "y": 999}}},
    {"corr": {"A": {"x": "5", "y": 1}}},
    {"est": {"cofre": {"x": 1, "y": 1}}},
    {"corr": ["A"]},
    {"corr": {f"C{i}": {"x": 1, "y": 1} for i in range(121)}},
])
def test_layout_invalido_e_recusado(conn, ruim):
    d1, _ = _base(conn)
    with pytest.raises(ep.ErroEstoque):
        ep.salvar_layout(conn, d1["id"], ruim)


def test_layout_de_deposito_que_nao_existe(conn):
    with pytest.raises(ep.ErroEstoque):
        ep.salvar_layout(conn, 999, {})


def test_mover_prateleira_troca_endereco_sem_mexer_no_saldo(conn):
    d1, _ = _base(conn)
    ep.criar_produto(conn, "TAMPA-X", "Tampa", d1["id"], 3)  # A-02
    r = ep.mover_prateleira(conn, d1["id"], "POTE-500", "c-01")
    assert r == {"de": "A-01", "para": "C-01", "troca": None}
    pr = {p["sku"]: (p["codigo"], p["saldo"]) for p in ep.prateleiras(conn)}
    assert pr == {"POTE-500": ("C-01", 10), "TAMPA-X": ("A-02", 3)}
    # endereço ocupado: os dois trocam de lugar
    assert ep.mover_prateleira(conn, d1["id"], "POTE-500", "A-02")["troca"] == "TAMPA-X"
    pr = {p["sku"]: (p["codigo"], p["saldo"]) for p in ep.prateleiras(conn)}
    assert pr == {"POTE-500": ("A-02", 10), "TAMPA-X": ("C-01", 3)}
    assert ep.saldos(conn)["POTE-500"] == 10
    with pytest.raises(ep.ErroEstoque):
        ep.mover_prateleira(conn, d1["id"], "POTE-500", "corredor 1")
    with pytest.raises(ep.ErroEstoque):
        ep.mover_prateleira(conn, d1["id"], "NAO-EXISTE", "B-01")


def test_unidades_por_caixa(conn):
    d1, _ = _base(conn)
    assert ep.unidades_por_caixa(conn, d1["id"], "POTE-500", 6)["un_caixa"] == 6
    assert ep.prateleiras(conn)[0]["un_caixa"] == 6
    assert ep.unidades_por_caixa(conn, d1["id"], "POTE-500", None)["un_caixa"] is None
    with pytest.raises(ep.ErroEstoque):
        ep.unidades_por_caixa(conn, d1["id"], "POTE-500", 0)
