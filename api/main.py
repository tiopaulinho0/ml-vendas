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

Pronto para várias contas: o login devolve um token com a conta da pessoa (hoje sempre 1) e todas
as rotas recebem essa conta. Quando o banco tiver conta_id, o filtro entra em servicos.py.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import sys
import time
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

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
                   allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])


# ------------------------------------------------------------------ banco
def _url():
    return (os.environ.get("DATABASE_URL") or "").strip() or None


@app.on_event("startup")
def _preparar_banco():
    core.conectar(url=_url(), path=os.environ.get("SQLITE_PATH"))  # cria/atualiza as tabelas uma vez


def banco():
    """Uma conexão por requisição (o Neon aceita bem; evita dividir conexão entre threads)."""
    conn = core.Banco(url=_url(), path=os.environ.get("SQLITE_PATH"))
    conn.versao_tabelas = core.VERSAO_TABELAS
    try:
        yield conn
    finally:
        try:
            conn.con.close()
        except Exception:
            pass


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


# ------------------------------------------------------------------ período
def _intervalo(conn, inicio, fim, atalho):
    if inicio and fim:
        return inicio, fim
    v = None
    if atalho == "tudo":
        d = conn.df("SELECT MIN(data) AS a FROM vendas")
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
