"""Servidor do painel novo (FastAPI). As telas em Next.js pedem os números aqui.

Rodar no computador (na pasta do repositório):
    pip install -r api/requirements.txt
    uvicorn api.main:app --reload

Variáveis de ambiente:
    DATABASE_URL       banco Postgres (Neon). Sem ela, usa o SQLite local vendas.db (testes).
    SECRET_KEY         chave para assinar os logins. OBRIGATÓRIA em produção (string longa e aleatória).
    APP_USUARIOS       usuários, no formato  paulo:senha1,maria:senha2
    FRONTEND_ORIGINS   endereços do site que podem chamar a API, separados por vírgula
                       (ex.: https://painel.vercel.app,http://localhost:3000)
    ML_APP_ID, ML_CLIENT_SECRET, ML_REDIRECT_URI
                       aplicação do Mercado Livre (tela Integrações). ML_REDIRECT_URI é o endereço
                       da tela no site, ex.: https://painel.vercel.app/integracoes, e precisa estar
                       cadastrado nas URLs de redirecionamento da aplicação no DevCenter.

Separado por conta: o login devolve um token com a conta da pessoa (hoje todos os usuários de
APP_USUARIOS são da conta 1) e a conexão com o banco de cada requisição fica presa a essa conta.
"""
import base64
import hashlib
import hmac
import json
import os
import queue
import secrets
import sys
import time
from typing import Optional

from datetime import date, timedelta

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, Field
from typing import List

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core  # noqa: E402
import servicos as sv  # noqa: E402

VALIDADE_TOKEN = 7 * 24 * 3600  # login vale 7 dias
SECRET_KEY = os.environ.get("SECRET_KEY") or ""
if not SECRET_KEY:
    # sem chave fixa, cada reinício do servidor invalida os logins; serve só para testes
    SECRET_KEY = secrets.token_urlsafe(48)
    print("AVISO: SECRET_KEY não definida; usando uma chave temporária.", file=sys.stderr)

app = FastAPI(title="DUO Painel API", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
origens = [o.strip() for o in os.environ.get("FRONTEND_ORIGINS", "http://localhost:3000").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origens, allow_credentials=False,
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=["Authorization", "Content-Type"])
app.add_middleware(GZipMiddleware, minimum_size=1000)  # respostas grandes (lista de vendas) vão comprimidas


@app.middleware("http")
async def _limpar_cache_apos_gravar(request: Request, call_next):
    """Qualquer gravação (POST/DELETE) pode mudar os números: o cache das vendas é refeito."""
    resposta = await call_next(request)
    if request.method in ("POST", "DELETE"):
        sv.limpar_cache()
    return resposta


# ------------------------------------------------------------------ banco
def _url():
    return (os.environ.get("DATABASE_URL") or "").strip() or None


@app.on_event("startup")
def _preparar_banco():
    conn = core.conectar(url=_url(), path=os.environ.get("SQLITE_PATH"))  # cria/atualiza as tabelas uma vez
    import estoque
    estoque.garantir(conn)


# ------------------------------------------------------------------ login
def _usuarios():
    """{usuario: (senha, conta)} a partir de APP_USUARIOS ('paulo:senha,maria:outra')."""
    out = {}
    for par in (os.environ.get("APP_USUARIOS") or "").split(","):
        if ":" in par:
            u, s = par.split(":", 1)
            if u.strip() and s:
                out[u.strip()] = (s, 1)
    return out


def _b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _assinar(dados):
    corpo = _b64(json.dumps(dados, separators=(",", ":")).encode())
    sig = _b64(hmac.new(SECRET_KEY.encode(), corpo.encode(), hashlib.sha256).digest())
    return f"{corpo}.{sig}"


def _ler_token(token):
    try:
        corpo, sig = token.split(".", 1)
        certo = _b64(hmac.new(SECRET_KEY.encode(), corpo.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, certo):
            return None
        dados = json.loads(base64.urlsafe_b64decode(corpo + "=" * (-len(corpo) % 4)))
        if dados.get("exp", 0) < time.time():
            return None
        if dados.get("u") not in _usuarios():  # removido do APP_USUARIOS: perde o acesso
            return None
        return dados
    except Exception:
        return None


_falhas = []


class Login(BaseModel):
    usuario: str
    senha: str


@app.post("/api/login")
def login(d: Login):
    agora = time.time()
    _falhas[:] = [t for t in _falhas if agora - t < 900]
    if len(_falhas) >= 10:
        raise HTTPException(429, "Muitas tentativas. Tente de novo em alguns minutos.")
    contas = _usuarios()
    achou = None
    for nome, (senha, conta) in contas.items():  # compara com todos, em tempo constante
        if hmac.compare_digest(d.usuario.strip().encode(), nome.encode()) & hmac.compare_digest(d.senha.encode(), senha.encode()):
            achou = (nome, conta)
    if not achou:
        _falhas.append(agora)
        time.sleep(0.5)
        raise HTTPException(401, "Usuário ou senha incorretos.")
    token = _assinar({"u": achou[0], "c": achou[1], "exp": int(agora + VALIDADE_TOKEN)})
    return {"token": token, "usuario": achou[0], "conta": achou[1], "expira_em": int(agora + VALIDADE_TOKEN)}


def usuario(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Faça login.")
    dados = _ler_token(authorization.split(" ", 1)[1].strip())
    if not dados:
        raise HTTPException(401, "Sessão expirada. Faça login de novo.")
    return {"usuario": dados["u"], "conta": dados["c"]}


# Conexões com o Postgres guardadas para reaproveitar: abrir uma nova no Neon (com SSL) custa várias
# idas e voltas pela rede. Cada requisição pega uma só para ela e devolve no fim. Conexões paradas há
# mais de 4 minutos são descartadas (o Neon gratuito desliga após 5 minutos sem uso).
_conexoes = queue.LifoQueue()
MAX_CONEXOES_GUARDADAS = 4
MAX_OCIOSA = 240


def _pegar_conexao():
    while True:
        try:
            con, quando = _conexoes.get_nowait()
        except queue.Empty:
            return None
        if not con.closed and time.monotonic() - quando < MAX_OCIOSA:
            return con
        try:
            con.close()
        except Exception:
            pass


def _devolver_conexao(con):
    try:
        if con.closed:
            return
        con.rollback()  # nada de transação aberta para a próxima requisição
        if _conexoes.qsize() < MAX_CONEXOES_GUARDADAS:
            _conexoes.put((con, time.monotonic()))
            return
    except Exception:
        pass
    try:
        con.close()
    except Exception:
        pass


def banco(u=Depends(usuario)):
    """Uma conexão por requisição (nunca dividida entre threads), presa à conta de quem fez login:
    todas as leituras e gravações ficam dentro dela. No Postgres, a conexão é reaproveitada."""
    url = _url()
    conn = core.Banco(url=url, path=os.environ.get("SQLITE_PATH"), conta=u["conta"],
                      con=_pegar_conexao() if url else None)
    conn.versao_tabelas = core.VERSAO_TABELAS
    try:
        yield conn
    finally:
        if conn.pg:
            _devolver_conexao(conn.con)
        else:
            try:
                conn.con.close()
            except Exception:
                pass


# ------------------------------------------------------------------ período
def _intervalo(conn, inicio, fim, atalho):
    if inicio and fim:
        return inicio, fim
    v = None
    if atalho == "tudo":
        d = conn.df("SELECT MIN(data) AS a FROM vendas WHERE conta_id=?", (conn.conta,))
        a = d["a"].iloc[0] if not d.empty else None
        if a:
            import pandas as pd
            return pd.Timestamp(a).date(), max(pd.Timestamp(a).date(), sv.hoje())
    return sv.atalho(atalho or "30d", v)


def _skus(skus):
    return [s for s in (skus or "").split(",") if s.strip()] or None


# ------------------------------------------------------------------ rotas
@app.get("/api/saude")
def saude():
    return {"ok": True, "versao": app.version}


@app.get("/api/eu")
def eu(u=Depends(usuario), conn=Depends(banco)):
    conta_ml = None
    try:
        import ml_api
        conta_ml = ml_api.conta_salva(conn)
    except Exception:
        pass
    return sv.limpo({**u, "mercado_livre": conta_ml,
                     "atualizado": core.ler_config(conn, "ml_ultima_sincronizacao")})


@app.get("/api/ultima-venda")
def rota_ultima_venda(u=Depends(usuario), conn=Depends(banco)):
    return sv.limpo(sv.ultima_venda(conn))


@app.get("/api/resumo")
def rota_resumo(inicio: Optional[str] = None, fim: Optional[str] = None, atalho: Optional[str] = None,
                skus: Optional[str] = None, agrupar: str = Query("dia", pattern="^(dia|semana|mes)$"),
                u=Depends(usuario), conn=Depends(banco)):
    a, b = _intervalo(conn, inicio, fim, atalho)
    return sv.resumo(conn, a, b, _skus(skus), agrupar, conta=u["conta"])


@app.get("/api/alertas")
def rota_alertas(inicio: Optional[str] = None, fim: Optional[str] = None, atalho: Optional[str] = None,
                 u=Depends(usuario), conn=Depends(banco)):
    a, b = _intervalo(conn, inicio, fim, atalho)
    return sv.alertas(conn, a, b, conta=u["conta"])


@app.get("/api/ranking")
def rota_ranking(inicio: Optional[str] = None, fim: Optional[str] = None, atalho: Optional[str] = None,
                 criterio: str = Query("lucro", pattern="^(lucro|margem|unidades|receita)$"),
                 u=Depends(usuario), conn=Depends(banco)):
    a, b = _intervalo(conn, inicio, fim, atalho)
    return sv.ranking(conn, a, b, criterio, conta=u["conta"])


@app.get("/api/produtos")
def rota_produtos(u=Depends(usuario), conn=Depends(banco)):
    return sv.produtos(conn, conta=u["conta"])


@app.get("/api/calculadora/base")
def rota_calc_base(sku: Optional[str] = None, u=Depends(usuario), conn=Depends(banco)):
    return sv.calculadora_base(conn, sku, conta=u["conta"])


class Simulacao(BaseModel):
    custo: float = Field(ge=0)
    margem: float = Field(ge=0, lt=100)
    preco: Optional[float] = Field(None, gt=0)
    extra: float = Field(0, ge=0)
    comissao: float = Field(0, ge=0, lt=100)
    fixo: float = Field(0, ge=0)
    frete: float = Field(0, ge=0)
    imposto: float = Field(0, ge=0, lt=100)
    publicidade: float = Field(0, ge=0, lt=100)


@app.post("/api/calculadora/simular")
def rota_simular(d: Simulacao, u=Depends(usuario)):
    a = d.model_dump() if hasattr(d, "model_dump") else d.dict()
    custo, margem, preco = a.pop("custo"), a.pop("margem"), a.pop("preco")
    return sv.simular(custo, margem, preco, **a)


# ------------------------------------------------------------------ custos dos produtos
def _sku_valido(conn, sku):
    if sku not in sv.skus_conhecidos(conn):
        raise HTTPException(404, f"Produto {sku} não encontrado nas vendas.")


@app.get("/api/custos")
def rota_custos(u=Depends(usuario), conn=Depends(banco)):
    return sv.custos(conn, conta=u["conta"])


@app.get("/api/custos/sku")
def rota_custo_sku(sku: str, u=Depends(usuario), conn=Depends(banco)):
    _sku_valido(conn, sku)
    return sv.custo_sku(conn, sku, conta=u["conta"])


class NovoCusto(BaseModel):
    sku: str = Field(min_length=1, max_length=120)
    custo: float = Field(gt=0, lt=1_000_000)
    vigencia: date
    substituir: bool = False  # True: apaga o histórico do SKU e deixa só este custo


@app.post("/api/custos")
def rota_salvar_custo(d: NovoCusto, u=Depends(usuario), conn=Depends(banco)):
    _sku_valido(conn, d.sku)
    if d.substituir:
        core.substituir_historico(conn, d.sku, d.custo, d.vigencia)
    else:
        core.salvar_custo(conn, d.sku, d.custo, d.vigencia)
    return {"ok": True}


class LoteCustos(BaseModel):
    itens: List[NovoCusto] = Field(min_length=1, max_length=500)


@app.post("/api/custos/lote")
def rota_salvar_custos(d: LoteCustos, u=Depends(usuario), conn=Depends(banco)):
    conhecidos = sv.skus_conhecidos(conn)
    faltam = [x.sku for x in d.itens if x.sku not in conhecidos]
    if faltam:
        raise HTTPException(404, f"Produtos não encontrados: {', '.join(faltam[:5])}")
    for x in d.itens:
        core.salvar_custo(conn, x.sku, x.custo, x.vigencia)
    return {"ok": True, "salvos": len(d.itens)}


@app.delete("/api/custos/{custo_id}")
def rota_apagar_custo(custo_id: int, u=Depends(usuario), conn=Depends(banco)):
    core.apagar_custo(conn, custo_id)
    return {"ok": True}


# ------------------------------------------------------------------ imposto
@app.get("/api/impostos")
def rota_impostos(u=Depends(usuario), conn=Depends(banco)):
    return sv.impostos(conn, conta=u["conta"])


class NovoImposto(BaseModel):
    aliquota: float = Field(ge=0, le=50)
    vigencia: date


@app.post("/api/impostos")
def rota_salvar_imposto(d: NovoImposto, u=Depends(usuario), conn=Depends(banco)):
    core.salvar_imposto(conn, d.aliquota, d.vigencia)
    return {"ok": True}


@app.delete("/api/impostos/{imposto_id}")
def rota_apagar_imposto(imposto_id: int, u=Depends(usuario), conn=Depends(banco)):
    core.apagar_imposto(conn, imposto_id)
    return {"ok": True}


# ------------------------------------------------------------------ publicidade
@app.get("/api/publicidade")
def rota_publicidade(u=Depends(usuario), conn=Depends(banco)):
    return sv.publicidade(conn, conta=u["conta"])


class NovaPublicidade(BaseModel):
    mes: str = Field(pattern=r"^20\d\d-(0[1-9]|1[0-2])$")
    sku: str = Field("", max_length=120)  # vazio = conta inteira
    valor: float = Field(gt=0, lt=10_000_000)


@app.post("/api/publicidade")
def rota_salvar_publicidade(d: NovaPublicidade, u=Depends(usuario), conn=Depends(banco)):
    if d.sku:
        _sku_valido(conn, d.sku)
    core.salvar_publicidade(conn, d.mes, d.valor, d.sku)
    return {"ok": True}


@app.delete("/api/publicidade/{pub_id}")
def rota_apagar_publicidade(pub_id: int, u=Depends(usuario), conn=Depends(banco)):
    core.apagar_publicidade(conn, pub_id)
    return {"ok": True}


# ------------------------------------------------------------------ Product Ads (aba Publicidade)
def _ads_ativo(conn):
    """A integração com o ML está pronta para o Product Ads? (cfg, conectado)"""
    import ml_api
    cfg = _cfg_ml()
    return cfg, bool(cfg) and bool(ml_api.tokens(conn))


def _exigir_ads(conn):
    cfg, ativo = _ads_ativo(conn)
    if not ativo:
        raise HTTPException(409, "A integração com o Mercado Livre ainda não está ativa. Conecte em Integrações "
                                 "para mexer nas campanhas por aqui.")
    return cfg


@app.get("/api/publicidade/ads")
def rota_publicidade_ads(inicio: Optional[str] = None, fim: Optional[str] = None, atalho: Optional[str] = None,
                         u=Depends(usuario), conn=Depends(banco)):
    import ml_api
    a, b = _intervalo(conn, inicio, fim, atalho)
    r = sv.painel_ads(conn, a, b, conta=u["conta"])
    cfg, ativo = _ads_ativo(conn)
    r["integracao"] = {"configurado": bool(cfg), "conectado": ativo,
                       "ultima_busca": core.ler_config(conn, ml_api.ADS_ULTIMA)}
    return r


@app.post("/api/publicidade/ads/buscar")
def rota_ads_buscar(u=Depends(usuario), conn=Depends(banco)):
    """Busca no ML os últimos 90 dias do Product Ads (campanhas, anúncios e gasto por dia)."""
    import ml_api
    cfg = _exigir_ads(conn)
    try:
        return sv.limpo(ml_api.sincronizar_ads(conn, cfg, sv.hoje() - timedelta(days=ml_api.MAX_DIAS_ADS - 1), sv.hoje()))
    except ml_api.ErroML as e:
        raise HTTPException(502, str(e))


class MudarCampanha(BaseModel):
    orcamento: Optional[float] = Field(None, gt=0, lt=1_000_000)  # orçamento médio diário (R$)
    acos_alvo: Optional[float] = Field(None, gt=3, lt=500)        # regra do ML: acima de 3 e abaixo de 500
    status: Optional[str] = Field(None, pattern="^(active|paused)$")


@app.post("/api/publicidade/ads/campanhas/{campanha_id}")
def rota_ads_campanha(campanha_id: str, d: MudarCampanha, u=Depends(usuario), conn=Depends(banco)):
    import ml_api
    if not campanha_id.isdigit():
        raise HTTPException(404, "Campanha não encontrada.")
    if d.orcamento is None and d.acos_alvo is None and d.status is None:
        raise HTTPException(422, "Nada para alterar.")
    cfg = _exigir_ads(conn)
    if conn.df("SELECT 1 FROM ads_campanhas WHERE conta_id=? AND campanha_id=?", (conn.conta, campanha_id)).empty:
        raise HTTPException(404, "Campanha não encontrada. Atualize os dados do Product Ads.")
    try:
        return {"ok": True, "alterado": ml_api.alterar_campanha(conn, cfg, campanha_id, d.orcamento, d.acos_alvo, d.status)}
    except ml_api.ErroML as e:
        raise HTTPException(502, str(e))


class MudarAnuncio(BaseModel):
    status: str = Field(pattern="^(active|paused)$")


@app.post("/api/publicidade/ads/anuncios/{item_id}")
def rota_ads_anuncio(item_id: str, d: MudarAnuncio, u=Depends(usuario), conn=Depends(banco)):
    import ml_api
    if not (item_id.startswith("MLB") and item_id[3:].isdigit()):
        raise HTTPException(404, "Anúncio não encontrado.")
    cfg = _exigir_ads(conn)
    if conn.df("SELECT 1 FROM ads_anuncios WHERE conta_id=? AND item_id=?", (conn.conta, item_id)).empty:
        raise HTTPException(404, "Anúncio não encontrado no Product Ads. Atualize os dados.")
    try:
        return {"ok": True, "alterado": ml_api.alterar_anuncio(conn, cfg, item_id, d.status)}
    except ml_api.ErroML as e:
        raise HTTPException(502, str(e))


# ------------------------------------------------------------------ vendas
@app.get("/api/vendas")
def rota_vendas(inicio: Optional[str] = None, fim: Optional[str] = None, atalho: Optional[str] = None,
                filtro: str = Query("todas", pattern="^(todas|efetivas|canceladas|sem_custo)$"),
                skus: Optional[str] = None, busca: Optional[str] = Query(None, max_length=80),
                u=Depends(usuario), conn=Depends(banco)):
    a, b = _intervalo(conn, inicio, fim, atalho)
    return sv.vendas(conn, a, b, filtro, _skus(skus), busca, conta=u["conta"])


@app.get("/api/canceladas")
def rota_canceladas(inicio: Optional[str] = None, fim: Optional[str] = None, atalho: Optional[str] = None,
                    busca: Optional[str] = Query(None, max_length=80), categoria: Optional[str] = Query(None, max_length=60),
                    motivo: Optional[str] = Query(None, max_length=300), u=Depends(usuario), conn=Depends(banco)):
    a, b = _intervalo(conn, inicio, fim, atalho)
    return sv.canceladas(conn, a, b, busca, conta=u["conta"], categoria=categoria or None, motivo=motivo or None)


TAMANHO_MAX_PLANILHA = 20 * 1024 * 1024


@app.post("/api/vendas/importar")
async def rota_importar(request: Request, confirmar: bool = False, u=Depends(usuario), conn=Depends(banco)):
    """Recebe a planilha de vendas do Mercado Livre (.xlsx) no corpo da requisição.
    Sem 'confirmar', só mostra o que vai acontecer; com confirmar=true, grava."""
    import io
    corpo = await request.body()
    if not corpo:
        raise HTTPException(400, "Envie a planilha .xlsx.")
    if len(corpo) > TAMANHO_MAX_PLANILHA:
        raise HTTPException(413, "Planilha grande demais (máximo de 20 MB).")
    if not corpo.startswith(b"PK"):
        raise HTTPException(400, "O arquivo não é uma planilha .xlsx. Baixe o relatório de vendas em Excel no Mercado Livre.")
    try:
        df = core.ler_planilha(io.BytesIO(corpo))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(400, "Não consegui ler a planilha. Confira se é o relatório de vendas do Mercado Livre em Excel.")
    previa = sv.previa_importacao(conn, df)
    if not confirmar:
        return {"gravado": False, **previa}
    novas, atualizadas = core.importar(conn, df)
    return {"gravado": True, **previa, "novas": novas, "atualizadas": atualizadas}


# ------------------------------------------------------------------ integração com o Mercado Livre
def _cfg_ml():
    cfg = {"app_id": os.environ.get("ML_APP_ID", "").strip(),
           "client_secret": os.environ.get("ML_CLIENT_SECRET", "").strip(),
           "redirect_uri": os.environ.get("ML_REDIRECT_URI", "").strip()}
    return cfg if all(cfg.values()) else None


def _exigir_cfg():
    cfg = _cfg_ml()
    if not cfg:
        raise HTTPException(503, "O servidor ainda não tem os dados da aplicação do Mercado Livre "
                                 "(ML_APP_ID, ML_CLIENT_SECRET e ML_REDIRECT_URI).")
    return cfg


@app.get("/api/integracoes")
def rota_integracoes(u=Depends(usuario), conn=Depends(banco)):
    import ml_api
    cfg = _cfg_ml()
    conectado = bool(ml_api.tokens(conn))
    conta_ml = ml_api.conta_salva(conn, cfg) if conectado else None
    return sv.limpo({"mercado_livre": {
        "configurado": bool(cfg), "conectado": conectado, "conta": conta_ml,
        "redirect_uri": cfg["redirect_uri"] if cfg else None,
        "ultima_busca": core.ler_config(conn, "ml_ultima_sincronizacao"),
        "ultimo_resultado": core.ler_config(conn, "ml_ultimo_resultado")}})


@app.post("/api/integracoes/ml/link")
def rota_ml_link(u=Depends(usuario), conn=Depends(banco)):
    import ml_api
    return {"url": ml_api.link_autorizacao(conn, _exigir_cfg())}


class RetornoML(BaseModel):
    code: str = Field(min_length=1, max_length=500)
    state: str = Field(min_length=1, max_length=200)


@app.post("/api/integracoes/ml/concluir")
def rota_ml_concluir(d: RetornoML, u=Depends(usuario), conn=Depends(banco)):
    import ml_api
    cfg = _exigir_cfg()
    try:
        ml_api.concluir_autorizacao(conn, cfg, d.code, d.state)
    except ml_api.ErroML as e:
        raise HTTPException(400, str(e))
    return sv.limpo({"ok": True, "conta": ml_api.conta_salva(conn)})


class Busca(BaseModel):
    inicio: date
    fim: date


MAX_DIAS_BUSCA = 92


@app.post("/api/integracoes/ml/buscar")
def rota_ml_buscar(d: Busca, u=Depends(usuario), conn=Depends(banco)):
    import ml_api
    cfg = _exigir_cfg()
    if d.fim < d.inicio:
        raise HTTPException(400, "A data final é antes da inicial.")
    if d.fim > sv.hoje() + timedelta(days=1):
        raise HTTPException(400, "A data final não pode ser no futuro.")
    if (d.fim - d.inicio).days > MAX_DIAS_BUSCA:
        raise HTTPException(400, f"Busque no máximo {MAX_DIAS_BUSCA} dias de cada vez.")
    if not ml_api.tokens(conn):
        raise HTTPException(409, "O painel não está conectado ao Mercado Livre.")
    try:
        r = ml_api.sincronizar(conn, cfg, d.inicio, d.fim, rotulo="(pelo site)")
    except ml_api.ErroML as e:
        raise HTTPException(502, str(e))
    return sv.limpo(r)


@app.post("/api/canceladas/detalhar")
def rota_detalhar_canceladas(d: Busca, u=Depends(usuario), conn=Depends(banco)):
    """Consulta no ML o motivo detalhado de até 15 vendas canceladas do período por chamada
    (o site chama de novo enquanto 'faltam' > 0)."""
    import ml_api
    cfg = _exigir_cfg()
    if d.fim < d.inicio:
        raise HTTPException(400, "A data final é antes da inicial.")
    if not ml_api.tokens(conn):
        raise HTTPException(409, "O painel não está conectado ao Mercado Livre. Conecte em Integrações.")
    try:
        return sv.limpo(ml_api.detalhar_canceladas(conn, cfg, d.inicio, d.fim, limite=15))
    except ml_api.ErroML as e:
        raise HTTPException(502, str(e))


@app.post("/api/integracoes/ml/desconectar")
def rota_ml_desconectar(u=Depends(usuario), conn=Depends(banco)):
    import ml_api
    ml_api.desconectar(conn)
    return {"ok": True}


# ------------------------------------------------------------------ Estoque Pixel (/api/estoque/...)
import rotas_estoque  # noqa: E402

rotas_estoque.montar(app, usuario, banco, _cfg_ml)
