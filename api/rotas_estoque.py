"""Rotas do Estoque Pixel (/api/estoque/...). Montadas pelo main.py com as mesmas regras de login e conta.

Todas exigem login, menos:
- POST /api/estoque/fila: o site na Vercel chama para processar os avisos do ML (cabeçalho X-Fila-Segredo
  igual à variável FILA_SEGREDO);
- POST /api/ml/notificacoes: recebe avisos do ML direto neste servidor (alternativa ao site na Vercel).
"""
import hmac
import json
import os
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

import core
import estoque as ep
import ml_api
import ml_estoque as mle


class NovoDeposito(BaseModel):
    nome: str = Field(max_length=80)
    endereco: str = Field(max_length=200)


class Layout(BaseModel):
    layout: dict


class NovoProduto(BaseModel):
    sku: str = Field(max_length=30)
    nome: str = Field(max_length=120)
    deposito_id: int
    qtd: int = Field(0, ge=0, le=1_000_000)


class EdicaoProduto(BaseModel):
    sku: str
    novo_sku: Optional[str] = Field(None, max_length=30)
    nome: str = Field(max_length=120)


class ApagarProduto(BaseModel):
    sku: str


class Entrada(BaseModel):
    sku: str
    deposito_id: int
    qtd: int = Field(gt=0, le=1_000_000)


class Ajuste(BaseModel):
    sku: str
    deposito_id: int
    saldo: int = Field(ge=0, le=1_000_000)


class Transferencia(BaseModel):
    sku: str
    de: int
    para: int
    qtd: int = Field(gt=0, le=1_000_000)


class ItemComp(BaseModel):
    sku: str
    u: int = Field(gt=0, le=1000)


class Vinculo(BaseModel):
    chave: str
    comp: List[ItemComp]
    origem: Optional[str] = None


class Chave(BaseModel):
    chave: str


class Etapa(BaseModel):
    id: str
    etapa: str


class EnvioFull(BaseModel):
    chave: str
    qtd: int = Field(gt=0, le=100_000)


class StatusEnvio(BaseModel):
    status: str


class Resposta(BaseModel):
    texto: str = Field(max_length=2000)


class Config(BaseModel):
    corte_ml: Optional[str] = Field(None, pattern=r"^(\d{2}:\d{2})?$")
    sync_ativo: Optional[bool] = None
    avatares: Optional[Dict[str, int]] = None


class Caixa(BaseModel):
    deposito_id: int
    sku: str
    un: Optional[int] = None


class Mover(BaseModel):
    deposito_id: int
    sku: str
    codigo: str = Field(max_length=8)


def montar(app, usuario, banco, cfg_ml):
    r = APIRouter(prefix="/api/estoque")

    def con(u=Depends(usuario), conn=Depends(banco)):
        return ep.garantir(conn)

    def _erro(fn):
        try:
            return fn()
        except ep.ErroEstoque as e:
            raise HTTPException(400, str(e))
        except ml_api.ErroML as e:
            raise HTTPException(502, str(e))

    def _depois(conn, causa=None):
        try:
            d = mle.depois(conn, cfg_ml(), causa)
        except ml_api.ErroML as e:
            return {"erro": str(e)}
        return {"mudancas": d["mudancas"], "enviados": len(d["enviados"]), "erros": d["erros"], "faltam": d["faltam"]}

    def _fila_da_conta(conn):
        cfg = cfg_ml()
        if cfg and ml_api.tokens(conn):
            try:
                mle.processar_fila(conn, cfg, so_conta=conn.conta, limite=30)
            except Exception:  # noqa: BLE001 - o painel abre mesmo se o ML estiver fora
                try:
                    conn.con.rollback()
                except Exception:
                    pass

    @r.get("/estado")
    def estado(conn=Depends(con)):
        _fila_da_conta(conn)
        cfg = cfg_ml()
        conectado = bool(ml_api.tokens(conn))
        return {**ep.estado(conn), "ml": {"configurado": bool(cfg), "conectado": conectado,
                                          "conta": ml_api.conta_salva(conn) if conectado else None}}

    @r.get("/novidades")
    def novidades(desde: int = 0, conn=Depends(con)):
        _fila_da_conta(conn)
        ep.checar_atrasos(conn)
        evs = ep.eventos_desde(conn, desde)
        return {"eventos": evs, "ultimo": evs[-1]["id"] if evs else desde}

    @r.post("/depositos")
    def novo_deposito(d: NovoDeposito, conn=Depends(con)):
        return _erro(lambda: ep.criar_deposito(conn, d.nome, d.endereco))

    @r.post("/depositos/{dep_id}/layout")
    def layout_deposito(dep_id: int, d: Layout, conn=Depends(con)):
        return _erro(lambda: {"layout": ep.salvar_layout(conn, dep_id, d.layout)})

    @r.post("/prateleiras/caixa")
    def caixa(d: Caixa, conn=Depends(con)):
        return _erro(lambda: ep.unidades_por_caixa(conn, d.deposito_id, d.sku.upper(), d.un))

    @r.post("/prateleiras/mover")
    def mover(d: Mover, conn=Depends(con)):
        return _erro(lambda: ep.mover_prateleira(conn, d.deposito_id, d.sku.upper(), d.codigo))

    @r.post("/produtos")
    def novo_produto(d: NovoProduto, conn=Depends(con)):
        res = _erro(lambda: ep.criar_produto(conn, d.sku, d.nome, d.deposito_id, d.qtd))
        return {**res, "sync": _depois(conn)}

    @r.post("/produtos/editar")
    def editar_produto(d: EdicaoProduto, conn=Depends(con)):
        res = _erro(lambda: ep.editar_produto(conn, d.sku, d.novo_sku, d.nome))
        return {**res, "sync": _depois(conn)}

    @r.post("/produtos/apagar")
    def apagar_produto(d: ApagarProduto, conn=Depends(con)):
        res = _erro(lambda: ep.apagar_produto(conn, d.sku))
        return {**res, "sync": _depois(conn)}

    @r.post("/entrada")
    def entrada(d: Entrada, conn=Depends(con)):
        res = _erro(lambda: ep.entrada(conn, d.sku.upper(), d.deposito_id, d.qtd))
        return {**res, "sync": _depois(conn, {"tipo": "entrada", "texto": f"Entrada de {d.qtd}× {d.sku.upper()}"})}

    @r.post("/ajuste")
    def ajuste(d: Ajuste, conn=Depends(con)):
        res = _erro(lambda: ep.ajustar(conn, d.sku.upper(), d.deposito_id, d.saldo))
        return {**res, "sync": _depois(conn, {"tipo": "ajuste", "texto": f"Ajuste de {d.sku.upper()}"})}

    @r.post("/transferencia")
    def transferencia(d: Transferencia, conn=Depends(con)):
        res = _erro(lambda: ep.transferir(conn, d.sku.upper(), d.de, d.para, d.qtd))
        return {**res, "sync": _depois(conn)}

    @r.post("/anuncios/vincular")
    def vincular(d: Vinculo, conn=Depends(con)):
        comp = _erro(lambda: ep.vincular(conn, d.chave, [c.model_dump() for c in d.comp], d.origem))
        return {"comp": comp, "sync": _depois(conn)}

    @r.post("/anuncios/descartar")
    def descartar(d: Chave, conn=Depends(con)):
        _erro(lambda: ep.descartar(conn, d.chave))
        return {"ok": True}

    @r.post("/anuncios/descartar-pendentes")
    def descartar_pendentes(conn=Depends(con)):
        return {"descartados": ep.descartar_pendentes(conn)}

    @r.post("/anuncios/aceitar-sugestoes")
    def aceitar(conn=Depends(con)):
        n = ep.aceitar_sugestoes(conn)
        return {"vinculados": n, "sync": _depois(conn)}

    @r.post("/anuncios/importar")
    def importar(conn=Depends(con)):
        cfg = cfg_ml()
        if not cfg or not ml_api.tokens(conn):
            raise HTTPException(409, "Conecte o Mercado Livre na tela Integrações do painel primeiro.")
        res = _erro(lambda: mle.importar_anuncios(conn, cfg))
        # pedidos ainda não enviados dos últimos 10 dias entram como reserva; perguntas abertas também
        ped = _erro(lambda: mle.pedidos_recentes(conn, cfg, dias=10, forcar=True))
        perg = _erro(lambda: mle.perguntas_abertas(conn, cfg))
        return {**res, "pedidos_abertos": ped, "perguntas": perg, "sync": _depois(conn)}

    @r.post("/buscar-novidades")
    def buscar(conn=Depends(con)):
        cfg = cfg_ml()
        if not cfg or not ml_api.tokens(conn):
            raise HTTPException(409, "Conecte o Mercado Livre na tela Integrações do painel primeiro.")
        res = _erro(lambda: mle.novidades(conn, cfg))
        return {**res, "sync": _depois(conn)}

    @r.get("/diagnostico/item/{item_id}")
    def diagnostico(item_id: str, conn=Depends(con)):
        """Mostra o que o ML informa de um anúncio (logística, locais de estoque, Full), para conferir a origem."""
        cfg = cfg_ml()
        if not cfg or not ml_api.tokens(conn):
            raise HTTPException(409, "Conecte o Mercado Livre na tela Integrações do painel primeiro.")
        return _erro(lambda: mle.diagnostico_item(conn, cfg, item_id))

    @r.get("/diagnostico/pedido/{order_id}")
    def diagnostico_pedido(order_id: str, conn=Depends(con)):
        """Mostra o que o ML informa do envio de um pedido (status, prazo), para conferir o prazo de envio."""
        cfg = cfg_ml()
        if not cfg or not ml_api.tokens(conn):
            raise HTTPException(409, "Conecte o Mercado Livre na tela Integrações do painel primeiro.")
        return _erro(lambda: mle.diagnostico_pedido(conn, cfg, order_id))

    @r.post("/pedidos/etapa")
    def etapa(d: Etapa, conn=Depends(con)):
        _erro(lambda: ep.mudar_etapa(conn, d.id, d.etapa))
        return {"ok": True, "sync": _depois(conn, {"tipo": "pedido", "texto": f"Pedido {d.id}"})}

    @r.post("/full/envios")
    def envio_full(d: EnvioFull, conn=Depends(con)):
        res = _erro(lambda: ep.criar_envio_full(conn, d.chave, d.qtd))
        return {**res, "sync": _depois(conn, {"tipo": "envio", "texto": f"Envio ENV-{res['id']} para o Full"})}

    @r.post("/full/envios/{eid}/status")
    def envio_status(eid: int, d: StatusEnvio, conn=Depends(con)):
        _erro(lambda: ep.mudar_envio_full(conn, eid, d.status))
        return {"ok": True}

    @r.post("/perguntas/{qid}/responder")
    def responder(qid: str, d: Resposta, conn=Depends(con)):
        cfg = cfg_ml()
        if not cfg or not ml_api.tokens(conn):
            raise HTTPException(409, "Conecte o Mercado Livre na tela Integrações do painel primeiro.")
        _erro(lambda: mle.responder(conn, cfg, qid, d.texto))
        return {"ok": True}

    @r.post("/config")
    def salvar_config(d: Config, conn=Depends(con)):
        if d.corte_ml is not None:
            core.gravar_config(conn, "ep_corte_ml", d.corte_ml)
        if d.avatares is not None:
            papeis = {"nf", "sep", "exp", "rec", "full"}
            if any(k not in papeis or not 1 <= v <= 7 for k, v in d.avatares.items()):
                raise HTTPException(400, "Avatar inválido")
            core.gravar_config(conn, "ep_avatares", json.dumps(d.avatares))
        if d.sync_ativo is not None:
            core.gravar_config(conn, "ep_sync_ativo", "1" if d.sync_ativo else "0")
            ep.evento(conn, "config", "Envio do disponível ao Mercado Livre " + ("ligado" if d.sync_ativo else "desligado"))
            conn.commit()
        return {"ok": True, "sync": _depois(conn) if d.sync_ativo else None}

    @r.get("/previa-envio")
    def previa(conn=Depends(con)):
        ep.recalcular(conn)
        conn.commit()
        return [{"chave": a["chave"], "titulo": a["titulo"] + (" (parte do depósito)" if a["origem"] == "misto" else ""),
                 "no_ml": a["qtd_dep_ml"] if a["origem"] == "misto" else a["qtd_ml"], "vai_enviar": a["calculado"]}
                for a in ep.pendentes_envio(conn)]

    @r.post("/enviar")
    def enviar(conn=Depends(con)):
        return _depois(conn)

    # ------------------------------------------------------------------ sem login
    @app.post("/api/estoque/fila")
    def fila(x_fila_segredo: Optional[str] = Header(None), conn=Depends(_conexao_sistema)):
        segredo = os.environ.get("FILA_SEGREDO", "")
        if not segredo or not x_fila_segredo or not hmac.compare_digest(segredo, x_fila_segredo):
            raise HTTPException(403, "Segredo inválido.")
        cfg = cfg_ml()
        if not cfg:
            return {"processados": 0}
        return mle.processar_fila(conn, cfg)

    @app.post("/api/ml/notificacoes")
    async def aviso_ml(req: Request, conn=Depends(_conexao_sistema)):
        """Aviso do ML direto aqui. Só confere a aplicação; o conteúdo é sempre consultado de novo no ML."""
        try:
            corpo = await req.json()
        except Exception:
            return {"ok": False}
        cfg = cfg_ml()
        if not cfg or str(corpo.get("application_id")) != cfg["app_id"]:
            return {"ok": False}
        mle.gravar_aviso(conn, corpo)
        return {"ok": True}

    app.include_router(r)


def _conexao_sistema():
    """Conexão sem conta específica (a fila descobre a conta pelo usuário do ML)."""
    url = (os.environ.get("DATABASE_URL") or "").strip() or None
    conn = core.Banco(url=url, path=os.environ.get("SQLITE_PATH"), conta=1)
    conn.versao_tabelas = core.VERSAO_TABELAS
    try:
        yield ep.garantir(conn)
    finally:
        try:
            conn.con.close()
        except Exception:
            pass
