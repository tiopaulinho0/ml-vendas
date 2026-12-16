"""Testes da aba Publicidade (Product Ads). O Mercado Livre é simulado por _AdsFalso, com campanhas,
anúncios e gastos INVENTADOS (nada de dados reais).

Banco: o mesmo de dados_teste.py (novembro: 10 bonés a R$ 60 e 5 relógios a R$ 100, os dois no anúncio
MLB107, que tem duas variações; 1 venda sem custo no MLB108; R$ 60 de publicidade lançada à mão; lucro
de R$ 92). Gasto real inventado em novembro: MLB107 R$ 2/dia (R$ 60), MLB108 R$ 5, MLB999 (anúncio que
nunca vendeu) R$ 3 → R$ 68 no lugar dos R$ 60 manuais → lucro de R$ 84.
"""
import os
import sys
from datetime import date

import pytest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, os.path.dirname(os.path.dirname(AQUI)))

DB = os.path.join(AQUI, "_teste_ads.db")
NOV = {"inicio": "2026-11-01", "fim": "2026-11-30"}


def _diario():
    out = []
    for d in range(1, 31):
        dia = f"2026-11-{d:02d}"
        vendeu = d % 3 == 0  # 10 dias com 1 venda pela publicidade
        out.append({"item_id": "MLB107", "date": dia, "metrics": {
            "cost": 2.0, "clicks": 4, "prints": 100, "units_quantity": 1 if vendeu else 0,
            "total_amount": 60.0 if vendeu else 0.0, "organic_units_quantity": 0}})
    out.append({"item_id": "MLB108", "date": "2026-11-05", "metrics": {
        "cost": 5.0, "clicks": 3, "prints": 50, "units_quantity": 1, "total_amount": 20.0}})
    for d in (28, 29, 30):
        out.append({"item_id": "MLB999", "date": f"2026-11-{d}", "metrics": {"cost": 1.0, "clicks": 2, "prints": 30}})
    return out


class _AdsFalso:
    """Product Ads simulado. 'formato' = qual formato de endereço existe (os outros dão 404, como no ML)."""
    puts = []
    formato = "/advertising/MLB/advertisers/"
    escrita = "/advertising/MLB/product_ads/"

    def __init__(self, conn=None, cfg=None):
        pass

    def get(self, caminho, params=None, headers=None):
        import ml_api
        params = params or {}
        if caminho == "/advertising/advertisers":
            return {"advertisers": [{"advertiser_id": 555, "site_id": "MLB"}]}
        if not caminho.startswith(self.formato):
            raise ml_api.ErroML(f"Erro 404 em {caminho}: No static resource for request "
                                f"'https://api.mercadolibre.com{caminho}?access_token=APP_USR-123-456-abc'", 404)
        off = params.get("offset", 0)
        if caminho.endswith("/555/product_ads/campaigns/search") or caminho.endswith("/555/product_ads/campaigns"):
            res = [{"id": 11, "name": "Bonés e relógios", "status": "active", "budget": 10, "acos_target": 20,
                    "strategy": "profitability"},
                   {"id": 12, "name": "Teste", "status": "active", "budget": 1, "acos_target": 15}]
        elif caminho.endswith("/555/product_ads/ads/search") or caminho.endswith("/555/product_ads/items"):
            if params.get("aggregation_type") == "DAILY":  # como no ML: linhas diárias sem o item_id
                res = [{"date": x["date"], **x["metrics"]} for x in _diario() if x["item_id"] == params["filters[item_id]"]]
            else:
                tot = {}
                for x in _diario():
                    tot[x["item_id"]] = tot.get(x["item_id"], 0) + x["metrics"]["cost"]
                res = [{"item_id": "MLB107", "campaign_id": 11, "title": "Boné e relógio (exemplo)", "status": "active",
                        "metrics": {"cost": tot["MLB107"]}},
                       {"item_id": "MLB108", "campaign_id": 12, "title": "Produto sem custo (exemplo)", "status": "active",
                        "metrics": {"cost": tot["MLB108"]}},
                       {"item_id": "MLB999", "campaign_id": 12, "title": "Nunca vendeu (exemplo)", "status": "active",
                        "metrics": {"cost": tot["MLB999"]}},
                       {"item_id": "MLB555", "campaign_id": 12, "title": "Sem gasto (exemplo)", "status": "paused",
                        "metrics": {"cost": 0}}]
        else:
            raise AssertionError(caminho)
        lim = params.get("limit", 50)
        return {"paging": {"total": len(res), "offset": off, "limit": lim}, "results": res[off:off + lim]}

    def put(self, caminho, corpo, headers=None):
        import ml_api
        if not caminho.startswith(self.escrita):
            raise ml_api.ErroML(f"Erro 404 em {caminho}: not_found", 404)
        type(self).puts.append((caminho, corpo, headers))
        return {}


@pytest.fixture(scope="module")
def amb():
    """Banco próprio deste arquivo (o servidor lê SQLITE_PATH a cada requisição)."""
    antes = {k: os.environ.get(k) for k in ("SQLITE_PATH", "SECRET_KEY", "APP_USUARIOS", "DATABASE_URL")}
    os.environ.update(SQLITE_PATH=DB, SECRET_KEY=antes["SECRET_KEY"] or "chave-de-teste",
                      APP_USUARIOS=antes["APP_USUARIOS"] or "paulo:senha-certa")
    os.environ.pop("DATABASE_URL", None)
    import dados_teste
    dados_teste.criar(DB)
    from fastapi.testclient import TestClient
    import main
    cli = TestClient(main.app)
    tok = cli.post("/api/login", json={"usuario": "paulo", "senha": "senha-certa"}).json()["token"]
    yield cli, {"Authorization": f"Bearer {tok}"}
    for k, v in antes.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _conectar_falso(monkeypatch):
    import ml_api
    monkeypatch.setenv("ML_APP_ID", "123")
    monkeypatch.setenv("ML_CLIENT_SECRET", "segredo")
    monkeypatch.setenv("ML_REDIRECT_URI", "https://painel.exemplo.com/integracoes")
    monkeypatch.setattr(ml_api, "Cliente", _AdsFalso)
    monkeypatch.setattr(ml_api, "tokens", lambda conn: {"access_token": "x", "expira": 9e12})


# ------------------------------------------------------------------ sem dados do Product Ads
def test_sem_product_ads_usa_lancamento_manual(amb):
    cli, h = amb
    r = cli.get("/api/publicidade/ads", params=NOV, headers=h).json()
    assert r["tem_dados"] is False and r["integracao"]["conectado"] is False
    assert r["cartoes"]["gasto"] == pytest.approx(60.0) and r["cartoes"]["acos"] is None
    assert r["cartoes"]["tacos"] == pytest.approx(60 / 1180 * 100)
    assert cli.get("/api/resumo", params=NOV, headers=h).json()["indicadores"]["lucro"]["valor"] == pytest.approx(92.0)


def test_acoes_exigem_integracao_ativa(amb):
    cli, h = amb
    assert cli.post("/api/publicidade/ads/buscar", headers=h).status_code == 409
    assert cli.post("/api/publicidade/ads/campanhas/11", json={"status": "paused"}, headers=h).status_code == 409
    assert cli.post("/api/publicidade/ads/anuncios/MLB107", json={"status": "paused"}, headers=h).status_code == 409


# ------------------------------------------------------------------ sincronização (ML simulado)
def test_sincronizar(amb, monkeypatch):
    import core
    import ml_api
    _conectar_falso(monkeypatch)
    conn = core.conectar(path=DB)
    r = ml_api.sincronizar_ads(conn, {}, date(2026, 11, 1), date(2026, 11, 30), hoje=date(2026, 12, 10))
    assert r["campanhas"] == 2 and r["anuncios"] == 4 and r["gasto"] == pytest.approx(68.0)
    assert core.cobertura_ads(conn) == {"inicio": "2026-11-01", "fim": "2026-11-30"}
    # só os últimos 90 dias existem no Product Ads
    with pytest.raises(ml_api.ErroML):
        ml_api.sincronizar_ads(conn, {}, date(2026, 1, 1), date(2026, 2, 1), hoje=date(2026, 12, 10))
    # rodar de novo não duplica
    ml_api.sincronizar_ads(conn, {}, date(2026, 11, 1), date(2026, 11, 30), hoje=date(2026, 12, 10))
    assert conn.df("SELECT SUM(custo) AS s FROM ads_diario")["s"].iloc[0] == pytest.approx(68.0)


def test_lucro_usa_gasto_real_por_anuncio(amb):
    cli, h = amb
    res = cli.get("/api/resumo", params=NOV, headers=h).json()
    assert res["totais"]["publicidade"] == pytest.approx(68.0)
    assert res["indicadores"]["lucro"]["valor"] == pytest.approx(84.0)
    itens = {x["sku"]: x for x in cli.get("/api/ranking", params=NOV, headers=h).json()["itens"]}
    # MLB107 (R$ 60) dividido pela receita de cada variação: boné R$ 600, relógio R$ 500
    assert itens["BONE-PT"]["publicidade"] == pytest.approx(60 * 600 / 1100, abs=0.01)
    assert itens["RELOGIO"]["publicidade"] == pytest.approx(60 * 500 / 1100, abs=0.01)
    assert itens["SEMCUSTO"]["publicidade"] == pytest.approx(5.0)
    # outubro não tem dado do Product Ads: continua o lançamento manual de R$ 100
    out = cli.get("/api/resumo", params={"inicio": "2026-10-01", "fim": "2026-10-31"}, headers=h).json()
    assert out["totais"]["publicidade"] == pytest.approx(100.0)


def test_painel_publicidade(amb):
    cli, h = amb
    r = cli.get("/api/publicidade/ads", params=NOV, headers=h).json()
    assert r["tem_dados"] is True
    c = r["cartoes"]
    assert c["gasto"] == pytest.approx(68.0) and c["receita_ads"] == pytest.approx(620.0)
    assert c["acos"] == pytest.approx(68 / 620 * 100) and c["roas"] == pytest.approx(620 / 68)
    assert c["tacos"] == pytest.approx(68 / 1180 * 100)
    assert r["origem"]["unidades_ads"] == 11 and r["origem"]["unidades_total"] == 17
    assert r["origem"]["unidades_organicas"] == 6

    an = {a["item_id"]: a for a in r["anuncios"]}
    # MLB107: sobra (R$ 150 dos bonés + R$ 10 dos relógios) ÷ R$ 1.100 = 14,5%; ACOS 10% → saudável
    assert an["MLB107"]["acos"] == pytest.approx(10.0)
    assert an["MLB107"]["acos_equilibrio"] == pytest.approx(160 / 1100 * 100)
    assert an["MLB107"]["situacao"] == "saudavel"
    # MLB108 sem custo: compara com o ACOS alvo da campanha (15%); ACOS 25% → alto
    assert an["MLB108"]["acos_equilibrio"] is None and an["MLB108"]["situacao"] == "acos_alto"
    assert an["MLB999"]["situacao"] == "sem_vendas" and an["MLB999"]["gasto"] == pytest.approx(3.0)

    camp = {x["campanha_id"]: x for x in r["campanhas"]}
    assert camp["11"]["gasto"] == pytest.approx(60.0) and camp["11"]["estourando"] is False
    assert camp["12"]["gasto"] == pytest.approx(8.0) and camp["12"]["estourando"] is True  # R$ 1 de R$ 1 no dia 30

    var = {x["sku"]: x for x in r["variacoes"]}
    assert var["BONE-PT"]["estimado"] is True and var["SEMCUSTO"]["estimado"] is False
    assert var["BONE-PT"]["gasto"] + var["RELOGIO"]["gasto"] == pytest.approx(60.0)
    assert var["BONE-PT"]["acos_equilibrio"] == pytest.approx(25.0)
    assert r["variacoes_estimadas"] is True

    prod = {x["sku"]: x for x in r["produtos"]}
    assert set(prod) == {"BONE-PT", "RELOGIO", "SEMCUSTO", "(sem vendas no período)"}
    assert sum(x["gasto"] for x in r["produtos"]) == pytest.approx(68.0)
    # boné: R$ 150 de lucro nas 10 vendas, menos R$ 8 do cancelamento, menos a parte dele no MLB107
    assert prod["BONE-PT"]["lucro"] == pytest.approx(142 - 60 * 600 / 1100, abs=0.01)
    assert prod["SEMCUSTO"]["lucro"] is None and prod["BONE-PT"]["estimado"] is True

    tipos = {a["tipo"] for a in r["alertas"]}
    assert {"orcamento", "acos_alto", "sem_vendas"} <= tipos


def test_periodo_filtra_as_tabelas(amb):
    cli, h = amb
    r = cli.get("/api/publicidade/ads", params={"inicio": "2026-11-28", "fim": "2026-11-30"}, headers=h).json()
    an = {a["item_id"]: a for a in r["anuncios"]}
    assert an["MLB107"]["gasto"] == pytest.approx(6.0) and an["MLB108"]["gasto"] == 0
    assert an["MLB108"]["situacao"] == "parado"
    assert r["cartoes"]["gasto"] == pytest.approx(9.0)


def test_anuncio_que_parou_de_vender(amb):
    cli, h = amb
    r = cli.get("/api/publicidade/ads", params={"inicio": "2026-12-01", "fim": "2026-12-15"}, headers=h).json()
    assert any(a["tipo"] == "parou_de_vender" and any(i["item_id"] == "MLB107" for i in a["itens"]) for a in r["alertas"])


# ------------------------------------------------------------------ ações (só com integração ativa)
def test_mudar_campanha_e_anuncio(amb, monkeypatch):
    cli, h = amb
    _conectar_falso(monkeypatch)
    _AdsFalso.puts.clear()
    r = cli.post("/api/publicidade/ads/campanhas/11", json={"orcamento": 15, "acos_alvo": 18}, headers=h)
    assert r.status_code == 200, r.text
    assert _AdsFalso.puts[-1] == ("/advertising/MLB/product_ads/campaigns/11",
                                  {"budget": 15, "acos_target": 18}, {"api-version": "2"})
    camp = {x["campanha_id"]: x for x in cli.get("/api/publicidade/ads", params=NOV, headers=h).json()["campanhas"]}
    assert camp["11"]["orcamento"] == 15 and camp["11"]["acos_alvo"] == 18

    assert cli.post("/api/publicidade/ads/campanhas/11", json={"status": "paused"}, headers=h).status_code == 200
    assert cli.post("/api/publicidade/ads/anuncios/MLB999", json={"status": "paused"}, headers=h).status_code == 200
    assert _AdsFalso.puts[-1][0] == "/advertising/MLB/product_ads/ads/MLB999"
    r = cli.get("/api/publicidade/ads", params=NOV, headers=h).json()
    assert {a["item_id"]: a["status"] for a in r["anuncios"]}["MLB999"] == "paused"
    assert {c["campanha_id"]: c["status"] for c in r["campanhas"]}["11"] == "paused"

    # validações: regra do ML para ACOS alvo, situação, campanha e anúncio inexistentes
    assert cli.post("/api/publicidade/ads/campanhas/11", json={"acos_alvo": 2}, headers=h).status_code == 422
    assert cli.post("/api/publicidade/ads/campanhas/11", json={"status": "deleted"}, headers=h).status_code == 422
    assert cli.post("/api/publicidade/ads/campanhas/11", json={}, headers=h).status_code == 422
    assert cli.post("/api/publicidade/ads/campanhas/99", json={"status": "active"}, headers=h).status_code == 404
    assert cli.post("/api/publicidade/ads/anuncios/MLB1", json={"status": "active"}, headers=h).status_code == 404
    assert cli.post("/api/publicidade/ads/anuncios/XYZ", json={"status": "active"}, headers=h).status_code == 404


def test_calculadora_acos_equilibrio():
    import core
    # boné: R$ 60, tarifa 14%, frete R$ 8, custo R$ 25, imposto 6% → sobra R$ 15 = 25%
    assert core.acos_equilibrio_simples(60, 25, comissao=14, frete=8, imposto=6) == pytest.approx(25.0)
    assert core.acos_equilibrio_simples(0, 25) is None


def test_outro_formato_de_endereco_e_erro_sem_token(amb, monkeypatch):
    """Se o ML só responde num formato antigo, o painel acha sozinho e guarda; e nenhuma mensagem de erro
    mostra o token de acesso."""
    import core
    import ml_api
    _conectar_falso(monkeypatch)
    conn = core.conectar(path=DB)
    core.apagar_config(conn, ml_api.ROTA_ADS)
    monkeypatch.setattr(_AdsFalso, "formato", "/advertising/advertisers/")
    r = ml_api.sincronizar_ads(conn, {}, date(2026, 11, 1), date(2026, 11, 30), hoje=date(2026, 12, 10))
    assert r["gasto"] == pytest.approx(68.0)
    assert '"campanhas": 1' in core.ler_config(conn, ml_api.ROTA_ADS)  # 2º formato da lista
    monkeypatch.setattr(_AdsFalso, "formato", "/nenhum/")
    with pytest.raises(ml_api.ErroML) as e:
        ml_api.sincronizar_ads(conn, {}, date(2026, 11, 1), date(2026, 11, 30), hoje=date(2026, 12, 10))
    assert "APP_USR" not in str(e.value) and "/advertising/MLB/advertisers/555/product_ads/campaigns/search" in str(e.value)
    core.apagar_config(conn, ml_api.ROTA_ADS)
    assert "APP_USR" not in str(ml_api.ErroML("x?access_token=APP_USR-1-2-abc&y=1 Bearer APP_USR-9"))


def test_arquivar_lancamentos_manuais_guarda_copia(amb):
    import core
    cli, h = amb
    conn = core.conectar(path=DB)
    assert core.arquivar_publicidade_manual(conn) == 2
    assert conn.df("SELECT COUNT(*) AS n FROM publicidade")["n"].iloc[0] == 0
    copia = conn.df("SELECT mes, valor FROM publicidade_backup_manual ORDER BY mes")
    assert list(zip(copia["mes"], copia["valor"])) == [("2026-10", 100.0), ("2026-11", 60.0)]
    # sem lançamento manual: outubro (sem dado do Product Ads) fica sem publicidade
    out = cli.get("/api/resumo", params={"inicio": "2026-10-01", "fim": "2026-10-31"}, headers=h).json()
    assert out["totais"]["publicidade"] == 0
    assert cli.get("/api/resumo", params=NOV, headers=h).json()["totais"]["publicidade"] == pytest.approx(68.0)


def test_paginacao_respeita_limite_do_ml():
    """O ML recusa limit + offset > 10.000 e às vezes ignora o offset: a paginação para nos dois casos."""
    import ml_api

    class Sempre50:
        chamadas = []

        def get(self, caminho, params=None, headers=None):
            self.chamadas.append(params["offset"])
            assert params["offset"] + params["limit"] <= 10000
            base = params["offset"] if caminho == "/muda" else 0  # "/igual" ignora o offset
            return {"paging": {"total": 999999}, "results": [{"item_id": f"MLB{base + i}"} for i in range(50)]}

    c = Sempre50()
    assert len(ml_api._paginas(c, "/igual", {})) == 50 and c.chamadas == [0, 50]
    c.chamadas.clear()
    assert len(ml_api._paginas(c, "/muda", {})) == 10000
