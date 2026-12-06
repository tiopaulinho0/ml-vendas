"""Painel de vendas do Mercado Livre. Rodar com:  streamlit run app.py"""
import html
import io
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st

import importlib
import os

import auth
import core
import ml_api
import ui

# O Streamlit Cloud recarrega o app.py a cada atualização do GitHub, mas pode manter na memória a versão
# antiga dos outros arquivos. Aqui cada módulo é recarregado quando o arquivo dele mudou no disco
# (core antes de ml_api, que usa o core).
for _m in (core, ml_api, ui, auth):
    try:
        _t = os.path.getmtime(_m.__file__)
        if getattr(_m, "_versao_arquivo", None) != _t:
            importlib.reload(_m)
            _m._versao_arquivo = _t
    except Exception:
        pass

st.set_page_config(page_title="Vendas Mercado Livre", page_icon="📦", layout="wide")

# ------------------------------------------------------------------ visual (ui.py)
ui.estilo()
brl, num, pct, cartoes = ui.brl, ui.num, ui.pct, ui.cartoes
AZUL, VERDE, TEXTO, TEXTO2 = ui.AZUL, ui.VERDE, ui.TEXTO, ui.TEXTO2


auth.exigir_login()  # nada abaixo roda sem login


@st.cache_resource
def _banco():
    """Uma conexão reaproveitada entre as interações. Postgres se houver DATABASE_URL nos secrets."""
    try:
        url = st.secrets["DATABASE_URL"]
    except Exception:
        url = None
    return core.conectar(url=url)


conn = core.garantir_tabelas(_banco())  # cria tabelas novas mesmo com a conexão antiga reaproveitada


def _cfg_ml():
    """Dados da aplicação do Mercado Livre nos secrets; None se não configurado."""
    try:
        c = st.secrets["mercadolivre"]
        cfg = {k: str(c[k]).strip() for k in ("app_id", "client_secret", "redirect_uri")}
        return cfg if all(cfg.values()) else None
    except Exception:
        return None


CFG_ML = _cfg_ml()

# volta da autorização do Mercado Livre: https://painel/?code=...&state=...
if "code" in st.query_params or "error" in st.query_params:
    qp = dict(st.query_params)
    st.query_params.clear()
    if "error" in qp:
        st.session_state["aviso_erro"] = f"O Mercado Livre não autorizou: {qp.get('error_description') or qp['error']}"
    elif not CFG_ML:
        st.session_state["aviso_erro"] = "Falta configurar [mercadolivre] nos Secrets."
    else:
        try:
            ml_api.concluir_autorizacao(conn, CFG_ML, qp["code"], qp.get("state", ""))
            st.session_state["aviso"] = "Painel conectado ao Mercado Livre!"
        except Exception as e:
            st.session_state["aviso_erro"] = str(e)
    st.session_state["menu"] = "Mercado Livre"
    st.rerun()

v = core.carregar(conn)
nomes = core.nomes_produtos(v)
sem = core.skus_sem_custo(v)

LABELS = {"periodo": "Período", "sku": "SKU", "produto": "Produto", "vendas": "Vendas", "unidades": "Unidades",
          "preco_medio": "Preço médio (un.)", "receita": "Receita", "tarifa_venda": "Tarifa de venda",
          "frete": "Frete (líq.)", "ajustes": "Bônus/ajustes", "liquido": "Líquido recebido",
          "custo": "Custo dos produtos", "imposto": "Imposto", "perdas_canceladas": "Perdas em canceladas",
          "lucro": "Lucro antes da publicidade", "publicidade": "Publicidade", "lucro_final": "Lucro",
          "margem": "Margem %", "tacos": "TACoS %", "canceladas": "Canceladas", "sem_custo": "Sem custo ⚠️"}

def fotos_por_sku(skus=None):
    """{sku: url da miniatura}. Consulta o Mercado Livre no máximo uma vez por sessão; depois usa o banco."""
    anuncios = core.anuncio_por_sku(v)  # busca as fotos de todos os produtos de uma vez
    buscar = bool(CFG_ML) and not st.session_state.get("fotos_buscadas")
    try:
        f = ml_api.fotos_anuncios(conn, CFG_ML, anuncios.values(), buscar=buscar)
    except Exception:
        f = ml_api.fotos_salvas(conn)
    if buscar:
        st.session_state["fotos_buscadas"] = True
    escolhidos = None if skus is None else set(skus)
    return {s: f[a] for s, a in anuncios.items() if f.get(a) and (escolhidos is None or s in escolhidos)}


def avisar(msg):
    st.session_state["aviso"] = msg
    st.rerun()


# ------------------------------------------------------------------ menu e avisos
PAGINAS = ["Relatórios", "Ranking de produtos", "Calculadora de preço", "Custos", "Importar vendas", "Mercado Livre",
           "Vendas"]
ICONES = {"Relatórios": "📊", "Ranking de produtos": "🏆", "Calculadora de preço": "🧮", "Custos": "💲",
          "Importar vendas": "📥", "Mercado Livre": "🔗", "Vendas": "🧾"}
if st.session_state.get("menu") not in PAGINAS:
    st.session_state["menu"] = "Relatórios"


def _ir(p):
    st.session_state["menu"] = p


st.sidebar.markdown('<div class="marca"><div class="ico">📦</div><div><div class="n">DUO Utilidades</div>'
                    '<div class="d">Painel de vendas</div></div></div>', unsafe_allow_html=True)
pagina = st.session_state["menu"]
for i, p in enumerate(PAGINAS):
    rotulo = f"{ICONES[p]}  {p}" + (f"  ⚠️ {len(sem)}" if p == "Custos" and not sem.empty else "")
    # cada botão recebe a classe CSS "st-key-nav_N", usada no estilo do menu
    kw = dict(key=f"nav_{i}", on_click=_ir, args=(p,), type="primary" if p == pagina else "tertiary",
              help=f"{len(sem)} SKU(s) sem custo cadastrado" if p == "Custos" and not sem.empty else None)
    try:
        st.sidebar.button(rotulo, width="stretch", **kw)
    except TypeError:  # Streamlit antigo
        st.sidebar.button(rotulo, use_container_width=True, **kw)
st.sidebar.divider()
st.sidebar.caption("🗄️ Banco: nuvem (Postgres)" if conn.pg else "🗄️ Banco: arquivo local (SQLite)")
auth.botao_sair(st.sidebar)

contas = []
# consulta a API no máximo uma vez por sessão (depois o nome fica guardado no banco)
_ml = ml_api.conta_salva(conn, None if st.session_state.get("ml_conta_tentou") else CFG_ML)
st.session_state["ml_conta_tentou"] = True
if _ml and _ml.get("apelido"):
    contas.append(("Mercado Livre", _ml["apelido"]))
ui.topo(contas, pagina, ui.texto_atualizado(core.ler_config(conn, "ml_ultima_sincronizacao"),
                                             v["dia"].max() if not v.empty else None))

if "aviso" in st.session_state:
    st.success(st.session_state.pop("aviso"))
if "aviso_erro" in st.session_state:
    st.error(st.session_state.pop("aviso_erro"))
if not sem.empty:
    st.error(f"⚠️ **{len(sem)} SKU(s) sem custo cadastrado** — {int(sem['vendas'].sum())} vendas estão fora do "
             f"cálculo de lucro. Abra o menu **Custos** para cadastrar.")

# ------------------------------------------------------------------ importar
if pagina == "Importar vendas":
    st.subheader("Importar planilha de vendas")
    st.caption("Mercado Livre → Vendas → Baixar relatório (Excel). Pode reenviar períodos já importados: "
               "as vendas são atualizadas (status, cancelamentos) sem duplicar.")
    arq = st.file_uploader("Planilha .xlsx", type=["xlsx"])
    if arq:
        try:
            novo = core.ler_planilha(io.BytesIO(arq.getvalue()))
        except Exception as e:
            st.error(f"Não consegui ler a planilha: {e}")
            st.stop()
        c = st.columns(4)
        c[0].metric("Produtos vendidos", len(novo))
        c[1].metric("Em pacotes", int(novo["pacote"].notna().sum()))
        c[2].metric("Canceladas/devolvidas", int(novo["cancelada"].sum()))
        c[3].metric("Período", f"{novo['data'].min()[:10][8:]}/{novo['data'].min()[5:7]} a "
                                f"{novo['data'].max()[:10][8:]}/{novo['data'].max()[5:7]}")
        if st.button("Importar", type="primary"):
            n, a = core.importar(conn, novo)
            avisar(f"Importação concluída: {n} vendas novas e {a} atualizadas.")

# ------------------------------------------------------------------ custos
elif pagina == "Custos":
    if v.empty:
        st.info("Importe suas vendas primeiro.")
        st.stop()

    aba = st.radio("Cadastro", ["📦 Custo dos produtos", "📣 Publicidade", "🧾 Imposto"], horizontal=True,
                   label_visibility="collapsed", key="aba_custos")
    if aba.startswith("🧾"):
        st.subheader("Imposto sobre as vendas")
        st.caption("A alíquota que você paga sobre o faturamento (no Simples Nacional, a alíquota efetiva do DAS; "
                   "seu contador informa). O painel desconta **receita × alíquota** de cada venda efetiva. Se a "
                   "alíquota mudar, cadastre a nova com a data em que passou a valer: as vendas anteriores não mudam.")
        imps = core.listar_impostos(conn)
        c1, c2 = st.columns(2)
        aliq = c1.number_input("Alíquota (%)", min_value=0.0, max_value=50.0, step=0.01, format="%.2f",
                               value=float(imps["aliquota"].iloc[0]) if not imps.empty else 6.0)
        primeira_venda = v["dia"].min().date()
        vig = c2.date_input("Vale para vendas a partir de", format="DD/MM/YYYY",
                            value=primeira_venda if imps.empty else date.today().replace(day=1))
        if imps.empty:
            st.caption(f"Sugestão: use a data da primeira venda ({primeira_venda:%d/%m/%Y}) para o imposto valer "
                       "para todo o histórico.")
        if st.button("Salvar alíquota", type="primary"):
            core.salvar_imposto(conn, aliq, vig)
            avisar(f"Alíquota de {pct(aliq)} salva, valendo a partir de {vig:%d/%m/%Y}.")
        st.divider()
        st.subheader("Histórico de alíquotas")
        if imps.empty:
            st.info("Nenhuma alíquota cadastrada: hoje o lucro não desconta imposto.")
        else:
            show = imps.copy()
            show["Vale a partir de"] = pd.to_datetime(show["vigencia_inicio"]).dt.strftime("%d/%m/%Y")
            show["Alíquota"] = show["aliquota"].map(pct)
            ui.tabela(show, ["Vale a partir de", "Alíquota"], {}, {}, altura=300)
            rid = st.selectbox("Remover uma alíquota", imps["id"], format_func=lambda i: (
                f"{show.loc[show['id'] == i, 'Vale a partir de'].iloc[0]} — {show.loc[show['id'] == i, 'Alíquota'].iloc[0]}"))
            if st.button("Remover alíquota"):
                core.apagar_imposto(conn, rid)
                avisar("Alíquota removida.")
        st.stop()
    if aba.startswith("📣"):
        st.subheader("Gasto com publicidade")
        st.caption("Onde encontrar: Mercado Livre → **Publicidade** → **Product Ads** → escolha o mês e veja o "
                   "**investimento** (ou o valor da fatura de publicidade). Lance o total do mês para a conta inteira: "
                   "o painel divide entre os produtos pela receita de cada um. Se uma campanha for de um produto só, "
                   "lance esse valor no SKU e deixe na conta inteira apenas o restante, para não contar duas vezes.")
        pub = core.listar_publicidade(conn)
        hoje = pd.Timestamp(date.today())
        meses = sorted(set(v["dia"].dt.strftime("%Y-%m")) |
                       {(hoje - pd.DateOffset(months=i)).strftime("%Y-%m") for i in range(3)}, reverse=True)
        c1, c2, c3 = st.columns([1, 3, 1.3])
        mes = c1.selectbox("Mês", meses, format_func=lambda m: f"{m[5:]}/{m[:4]}")
        alvo = c2.selectbox("Aplicar a", [""] + sorted(v["sku"].unique()),
                            format_func=lambda s: "Conta inteira (dividido pela receita de cada produto)" if s == ""
                            else f"{s} — {nomes.get(s, '')[:45]}")
        ja = pub[(pub["mes"] == mes) & (pub["sku"] == alvo)]
        valor = c3.number_input("Valor do mês (R$)", min_value=0.0, step=10.0, format="%.2f",
                                value=float(ja["valor"].iloc[0]) if not ja.empty else 0.0, key=f"pub_{mes}_{alvo}")
        if not ja.empty:
            st.caption(f"Já existe um valor lançado para esse mês e destino ({brl(ja['valor'].iloc[0])}). "
                       "Salvar vai substituir.")
        if st.button("Salvar publicidade", type="primary", disabled=valor <= 0):
            core.salvar_publicidade(conn, mes, valor, alvo)
            avisar(f"Publicidade de {mes[5:]}/{mes[:4]} salva: {brl(valor)}.")

        st.divider()
        st.subheader("Lançamentos")
        if pub.empty:
            st.info("Nenhum gasto com publicidade lançado ainda.")
        else:
            show = pub.copy()
            show["Mês"] = show["mes"].str[5:] + "/" + show["mes"].str[:4]
            show["Aplicado a"] = show["sku"].map(lambda s: "Conta inteira" if s == "" else f"{s} — {nomes.get(s, '')[:40]}")
            ui.tabela(show, ["Mês", "Aplicado a", "valor"], {"valor": "Valor"},
                      {"Mês": "txt", "Aplicado a": "longo", "valor": "brl"}, altura=360)
            por_mes = pub.groupby("mes")["valor"].sum().sort_index(ascending=False)
            st.caption("Total por mês: " + " · ".join(f"{m[5:]}/{m[:4]}: {brl(x)}" for m, x in por_mes.items()))
            rid = st.selectbox("Remover um lançamento", pub["id"], format_func=lambda i: (
                f"{show.loc[show['id'] == i, 'Mês'].iloc[0]} — {show.loc[show['id'] == i, 'Aplicado a'].iloc[0]} — "
                f"{brl(show.loc[show['id'] == i, 'valor'].iloc[0])}"))
            if st.button("Remover lançamento"):
                core.apagar_publicidade(conn, rid)
                avisar("Lançamento removido.")
        st.stop()

    if not sem.empty:
        st.subheader("🔴 SKUs sem custo")
        ed = sem[["sku", "produto", "vendas", "desde"]].copy()
        ed["desde"] = ed["desde"].dt.date
        ed["custo"] = float("nan")
        res = st.data_editor(
            ed, key="ed_sem", hide_index=True, width="stretch",
            disabled=["sku", "produto", "vendas", "desde"],
            column_config={"sku": "SKU", "produto": "Produto", "vendas": "Vendas sem custo",
                           "desde": "1ª venda sem custo",
                           "custo": st.column_config.NumberColumn("Custo unitário (R$) ✏️", min_value=0.0,
                                                                   step=0.01, format="%.2f")})
        modo = st.radio("Esse custo vale…", ["desde a 1ª venda (cobre todo o histórico)", "a partir de outra data"],
                        key="modo_sem", horizontal=True)
        data_in = st.date_input("A partir de", value=date.today(), key="dt_sem", format="DD/MM/YYYY") \
            if modo.startswith("a partir") else None
        if st.button("Salvar custos", type="primary"):
            n = 0
            for r in res.itertuples():
                if pd.notna(r.custo) and r.custo > 0:
                    core.salvar_custo(conn, r.sku, r.custo, data_in or r.desde)
                    n += 1
            if n:
                avisar(f"{n} custo(s) salvo(s).")
            else:
                st.warning("Preencha o custo de pelo menos um SKU.")
        st.divider()

    st.subheader("Custos cadastrados")
    hist = core.historico_custos(conn)
    if hist.empty:
        st.info("Nenhum custo cadastrado ainda.")
    else:
        atual = hist.groupby("sku").agg(custo=("custo", "first"), desde=("vigencia_inicio", "first"),
                                        alteracoes=("id", "count")).reset_index()
        atual["produto"] = atual["sku"].map(nomes)
        atual["desde"] = pd.to_datetime(atual["desde"]).dt.date
        atual["desde"] = atual["desde"].map(ui.data_br)
        ui.tabela(atual, ["sku", "produto", "custo", "desde", "alteracoes"],
                  {"sku": "SKU", "produto": "Produto", "custo": "Custo atual", "desde": "Vigente desde",
                   "alteracoes": "Nº de registros"},
                  {"sku": "sku", "produto": "longo", "custo": "brl", "desde": "txt", "alteracoes": "num"},
                  fotos=fotos_por_sku(), altura=420)

    st.subheader("Alterar custo de um SKU")
    sku = st.selectbox("SKU", sorted(v["sku"].unique()), format_func=lambda s: f"{s} — {nomes.get(s, '')[:45]}")
    h = core.historico_custos(conn, sku)
    custo_atual = float(h["custo"].iloc[0]) if not h.empty else 0.0
    novo = st.number_input("Novo custo unitário (R$)", min_value=0.0, value=custo_atual, step=0.01, format="%.2f")
    modo = st.radio("A partir de quando?", ["Hoje", "Uma data específica",
                                             "Todo o histórico (corrige também as vendas antigas)"])
    primeira = v.loc[v["sku"] == sku, "dia"].min().date()
    if modo == "Hoje":
        vig = date.today()
    elif modo == "Uma data específica":
        vig = st.date_input("A partir de", value=date.today(), format="DD/MM/YYYY", key="dt_edit")
    else:
        vig = primeira
        st.warning("Isso apaga o histórico de custos deste SKU e usa um único custo desde a 1ª venda.")
    vs = v[(v["sku"] == sku) & ~v["cancelada"]]
    depois = vs[vs["dia"] >= pd.Timestamp(vig)]
    antes = len(vs) - len(depois)
    st.info(f"O novo custo valerá para **{len(depois)} venda(s)** a partir de {vig:%d/%m/%Y}. "
            f"As **{antes} venda(s) anteriores** a essa data não mudam.")
    confirma = True
    if modo.startswith("Todo"):
        confirma = st.checkbox("Entendo que o histórico deste SKU será substituído")
    if st.button("Salvar custo", type="primary", disabled=not confirma or novo <= 0):
        if modo.startswith("Todo"):
            core.substituir_historico(conn, sku, novo, vig)
        else:
            core.salvar_custo(conn, sku, novo, vig)
        avisar(f"Custo de {sku} salvo: {brl(novo)} a partir de {vig:%d/%m/%Y}.")

    if not h.empty:
        with st.expander("Histórico de custos deste SKU"):
            show = h.copy()
            show["vigencia_inicio"] = pd.to_datetime(show["vigencia_inicio"]).dt.strftime("%d/%m/%Y")
            ui.tabela(show, ["vigencia_inicio", "custo"], {"vigencia_inicio": "Vale a partir de", "custo": "Custo"},
                      {"vigencia_inicio": "txt", "custo": "brl"}, altura=300)
            rid = st.selectbox("Remover um registro", h["id"], format_func=lambda i: (
                f"{pd.to_datetime(h.loc[h['id'] == i, 'vigencia_inicio'].iloc[0]):%d/%m/%Y} — "
                f"{brl(h.loc[h['id'] == i, 'custo'].iloc[0])}"))
            if st.button("Remover registro"):
                core.apagar_custo(conn, rid)
                avisar("Registro removido.")

# ------------------------------------------------------------------ mercado livre (API)
elif pagina == "Mercado Livre":
    st.subheader("Buscar vendas direto do Mercado Livre")
    if not CFG_ML:
        st.warning("Falta configurar a aplicação do Mercado Livre nos **Secrets** do Streamlit:")
        st.code('[mercadolivre]\napp_id = "número da aplicação"\nclient_secret = "client secret da aplicação"\n'
                'redirect_uri = "https://seu-painel.streamlit.app"', language="toml")
        st.stop()

    tk = ml_api.tokens(conn)
    if not tk:
        st.info("O painel ainda não está conectado à sua conta. Ao clicar no botão abaixo você vai para o "
                "Mercado Livre, autoriza o acesso e volta para cá (pode pedir o login do painel de novo).")
        st.link_button("🔗 Conectar com o Mercado Livre", ml_api.link_autorizacao(conn, CFG_ML), type="primary")
        st.stop()

    try:
        c = ml_api.conta(conn, CFG_ML)
        st.success(f"Conectado à conta **{c['apelido']}** (id {c['id']}).")
    except Exception as e:
        st.error(f"Não consegui falar com o Mercado Livre: {e}")
        if st.button("Desconectar e conectar de novo"):
            ml_api.desconectar(conn)
            st.rerun()
        st.stop()

    ultima = core.ler_config(conn, "ml_ultima_sincronizacao")
    if ultima:
        res = core.ler_config(conn, "ml_ultimo_resultado")
        st.caption(f"Última busca: {ultima}" + (f" — {res}" if res else "") +
                   ". A busca automática roda todo dia às 06:17 (horário de Brasília) e traz os últimos 7 dias.")
    padrao_ini = min(v["dia"].max().date() - timedelta(days=3), date.today()) if not v.empty \
        else date.today() - timedelta(days=30)
    periodo = st.date_input("Buscar pedidos criados entre", value=(padrao_ini, date.today()), format="DD/MM/YYYY",
                            max_value=date.today())
    st.caption("Só entram pedidos que ainda não estão no painel. Pedidos já importados não têm os valores "
               "alterados; apenas são marcados como cancelados se o Mercado Livre cancelar.")
    if st.button("Buscar vendas", type="primary"):
        if not isinstance(periodo, (tuple, list)) or len(periodo) != 2:
            st.warning("Escolha a data final do período.")
            st.stop()
        status = st.empty()
        try:
            r = ml_api.sincronizar(conn, CFG_ML, periodo[0], periodo[1], progresso=status.info)
        except Exception as e:
            status.empty()
            st.error(f"A busca parou: {e}")
            st.stop()
        status.empty()
        avisar(f"{r['pedidos']} pedidos encontrados no Mercado Livre: {r['novas']} venda(s) nova(s) gravada(s), "
               f"{r['canceladas']} marcada(s) como cancelada(s).")

    with st.expander("Como os valores da API são calculados"):
        st.markdown(
            "- **Receita** = preço × unidades. **Tarifa** = comissão do ML por unidade × unidades.\n"
            "- **Frete** = custo do envio cobrado de você (dividido entre os produtos do mesmo envio).\n"
            "- Impostos, bônus e reembolsos parciais **não vêm** pela API, então o lucro dessas vendas é "
            "uma **estimativa**. Elas aparecem com origem **API** no menu Vendas.\n"
            "- Para fechar o mês com os valores exatos, importe o relatório Excel em **Importar vendas**: "
            "ele substitui as vendas que vieram pela API, sem duplicar.")
    if st.button("Desconectar do Mercado Livre"):
        ml_api.desconectar(conn)
        avisar("Painel desconectado do Mercado Livre.")

# ------------------------------------------------------------------ calculadora de preço
elif pagina == "Calculadora de preço":
    st.caption("Descubra o preço mínimo para ter a margem que você quer, e quanto sobra em cada preço. "
               "Escolha um produto para preencher com os números reais das suas vendas, ou digite tudo.")
    skus = sorted(v["sku"].unique()) if not v.empty else []
    sku = st.selectbox("Produto", [""] + skus, key="calc_sku",
                       format_func=lambda s: "Produto novo (digitar os valores)" if s == ""
                       else f"{s} — {nomes.get(s, '')[:50]}")
    h = core.historico_sku(v, sku) if sku else None
    imps = core.listar_impostos(conn)
    aliq_atual = float(imps["aliquota"].iloc[0]) if not imps.empty else 0.0
    pub = core.listar_publicidade(conn)
    rec_total = float(v.loc[~v["cancelada"], "receita"].sum()) if not v.empty else 0.0
    tacos_conta = float(pub["valor"].sum()) / rec_total * 100 if rec_total and not pub.empty else 0.0

    if h:
        st.info(f"Preenchido com as **{h['vendas']} vendas** de {sku} entre {h['desde']:%d/%m} e {h['ate']:%d/%m/%Y}: "
                f"preço médio **{brl(h['preco_medio'])}**, tarifa média **{pct(h['comissao'])}** do preço "
                f"(já inclui o custo fixo, quando houve) e frete médio **{brl(h['frete'])}** por unidade.")
        padrao = {"custo": h["custo"] or 0.0, "comissao": h["comissao"], "fixo": 0.0, "frete": max(h["frete"], 0.0),
                  "preco": h["preco_medio"]}
    else:
        tipo = st.radio("Tipo de anúncio", ["Clássico", "Premium"], horizontal=True, key="calc_tipo",
                        help="Clássico: 10% a 14% de tarifa, conforme a categoria. Premium: 15% a 19%, com "
                             "parcelamento sem juros.")
        padrao = {"custo": 0.0, "comissao": 12.0 if tipo == "Clássico" else 17.0, "fixo": 0.0, "frete": 0.0,
                  "preco": 0.0}
    k = f"_{sku or 'novo'}"  # chaves por produto: trocar de produto recarrega os valores dele

    st.markdown("**Custos por unidade**")
    c = st.columns(4)
    custo = c[0].number_input("Custo do produto (R$)", min_value=0.0, step=0.5, format="%.2f",
                              value=float(padrao["custo"]), key="calc_custo" + k)
    extra = c[1].number_input("Embalagem e outros (R$)", min_value=0.0, step=0.1, format="%.2f", value=0.0,
                              key="calc_extra" + k, help="Caixa, etiqueta, fita, brinde…")
    frete = c[2].number_input("Frete pago por você (R$)", min_value=0.0, step=0.5, format="%.2f",
                              value=float(padrao["frete"]), key="calc_frete" + k,
                              help="O custo de envio que o Mercado Livre cobra de você por unidade.")
    fixo = c[3].number_input("Custo fixo do ML (R$)", min_value=0.0, step=0.25, format="%.2f",
                             value=float(padrao["fixo"]), key="calc_fixo" + k,
                             help="Custo por unidade em itens abaixo de R$ 79 (varia com peso e preço). "
                                  "Confira no simulador do Mercado Livre.")
    st.markdown("**Percentuais sobre o preço**")
    c = st.columns(4)
    comissao = c[0].number_input("Tarifa de venda (%)", min_value=0.0, max_value=60.0, step=0.5, format="%.2f",
                                 value=float(round(padrao["comissao"], 2)), key="calc_com" + k)
    imposto = c[1].number_input("Imposto (%)", min_value=0.0, max_value=50.0, step=0.5, format="%.2f",
                                value=aliq_atual, key="calc_imp" + k)
    publi = c[2].number_input("Publicidade (% da receita)", min_value=0.0, max_value=60.0, step=0.5, format="%.2f",
                              value=float(round(tacos_conta, 2)), key="calc_pub" + k,
                              help="TACoS: quanto você gasta em anúncios para cada R$ 100 vendidos.")
    margem = c[3].number_input("Margem desejada (%)", min_value=0.0, max_value=90.0, step=1.0, format="%.1f",
                               value=20.0, key="calc_margem" + k)
    args = dict(extra=extra, comissao=comissao, fixo=fixo, frete=frete, imposto=imposto, publicidade=publi)

    p_min = core.preco_minimo(custo, margem, **args)
    p_zero = core.preco_minimo(custo, 0.0, **args)
    if not custo:
        st.warning("Informe o custo do produto para calcular o preço.")
        st.stop()
    if p_min is None:
        st.error("Com esses percentuais não existe preço que dê essa margem: tarifa + imposto + publicidade + "
                 "margem chegam a 100% do preço. Diminua a margem desejada.")
        st.stop()
    cartoes([
        (f"Preço mínimo para {pct(margem)} de margem", brl(p_min), f"lucro de {brl(p_min * margem / 100)} por unidade", True),
        ("Preço de equilíbrio", brl(p_zero), "abaixo disso você perde dinheiro", False),
        ("Preço médio atual", brl(h["preco_medio"]) if h else "—",
         (f"margem atual: {pct(core.simular_preco(h['preco_medio'], custo, **args)['margem'])}" if h else "produto novo"),
         False),
    ])
    if (p_min >= 79) != (p_zero >= 79) or (fixo == 0 and p_min < 79 and not h):
        st.caption("⚠️ Os custos do Mercado Livre mudam na faixa de R$ 79: abaixo dela há custo por unidade, acima o "
                   "frete grátis passa a ser obrigatório. Confira os dois valores no simulador do Mercado Livre.")

    st.markdown("**Simular um preço**")
    preco = st.number_input("Se eu vender por (R$)", min_value=0.01, step=1.0, format="%.2f", key="calc_preco" + k,
                            value=float(round(padrao["preco"] or p_min, 2)))
    sim = core.simular_preco(preco, custo, **args)
    tab = pd.DataFrame({"Item": list(sim["linhas"]), "Valor": list(sim["linhas"].values())})
    tab["% do preço"] = tab["Valor"] / preco * 100
    tab = pd.concat([tab, pd.DataFrame([{"Item": "Lucro por unidade", "Valor": sim["lucro"],
                                         "% do preço": sim["margem"]}])], ignore_index=True)
    tab = tab[(tab["Valor"].round(2) != 0) | tab["Item"].isin(["Preço de venda", "Lucro por unidade"])]
    tab = pd.concat([tab.iloc[[-1]], tab.iloc[:-1]], ignore_index=True)  # lucro em destaque no topo
    ui.tabela(tab, ["Item", "Valor", "% do preço"], {}, {"Item": "txt", "Valor": "res", "% do preço": "pctres"},
              total=True, altura=420)
    (st.success if sim["lucro"] > 0 else st.error)(
        f"Vendendo a **{brl(preco)}** sobra **{brl(sim['lucro'])}** por unidade (margem de **{pct(sim['margem'])}**).")

# ------------------------------------------------------------------ ranking de produtos
elif pagina == "Ranking de produtos":
    if v.empty:
        st.info("Nenhuma venda ainda. Vá em **Importar vendas** e envie a planilha do Mercado Livre.")
        st.stop()
    per = ui.filtro_periodo(v)
    if per is None:
        st.info("Escolha a data final do período.")
        st.stop()
    ini, fim = per
    v_per = v[(v["dia"] >= ini) & (v["dia"] <= fim)]
    if v_per.empty:
        st.warning("Sem vendas nesse período.")
        st.stop()
    pr = core.publicidade_rateada(core.listar_publicidade(conn), v_per, ini, fim, "Mensal")
    pr_rank = pr.groupby("sku", as_index=False)["publicidade"].sum().assign(_p=core._TOTAL)

    CRIT = {"💰 Maior lucro (R$)": "lucro", "📈 Maior margem (%)": "margem",
            "📦 Mais unidades vendidas": "unidades", "🧾 Maior receita": "receita"}
    escolha = st.radio("Ordenar por", list(CRIT), horizontal=True, label_visibility="collapsed", key="rk_criterio")
    crit = CRIT[escolha]
    r = core.ranking_produtos(v_per, pr_rank, crit)
    if r.empty:
        st.info("Nenhum produto com custo cadastrado no período para calcular a margem." if crit == "margem"
                else "Nenhum produto vendido no período.")
        st.stop()

    t = core.totais_conta(v_per, float(pr["publicidade"].sum()))
    periodo_txt = f"{ui.data_br(ini)} a {ui.data_br(fim)}"
    hero = {"lucro": (brl(t["lucro_final"]), "Lucro total do período", f"depois de custos, tarifas, frete, imposto e publicidade"),
            "margem": (pct(t["margem"]), "Margem média da conta", "lucro ÷ receita das vendas com custo"),
            "unidades": (num(t["unidades"]), "Unidades vendidas", f"{num(t['vendas'])} vendas efetivas"),
            "receita": (brl(t["receita"]), "Receita total do período", f"preço médio {brl(t['preco_medio'])} por unidade")}[crit]
    st.markdown(f'<div class="hero"><div class="v">{hero[0]}</div><div class="r">{hero[1]}</div>'
                f'<div class="x">{periodo_txt} · {hero[2]}</div></div>', unsafe_allow_html=True)

    base_abc = "lucro" if crit == "margem" else {"lucro": "lucro", "unidades": "unidades", "receita": "receita"}[crit]
    cont = r["curva"].value_counts()
    st.markdown(
        f'<div class="legenda-abc">Curva ABC por {base_abc}:'
        f'<span class="pos A">A</span>{cont.get("A", 0)} produtos que somam 80%'
        f'<span class="pos B">B</span>{cont.get("B", 0)} produtos dos próximos 15%'
        f'<span class="pos C">C</span>{cont.get("C", 0)} produtos dos últimos 5%'
        f'{" (ou sem lucro)" if base_abc == "lucro" else ""}</div>',
        unsafe_allow_html=True)

    destaque = {"lucro": "lucro_final", "margem": "margem", "unidades": "unidades", "receita": "receita"}[crit]
    fotos = fotos_por_sku()
    linhas = []
    for x in r.itertuples():
        sem = " ⚠️" if x.sem_custo else ""
        cel = {
            "unidades": num(x.unidades), "preco_medio": brl(x.preco_medio), "receita": brl(x.receita),
            "lucro_final": brl(x.lucro_final) + sem, "margem": pct(x.margem), "publicidade": brl(x.publicidade),
        }
        neg = {"lucro_final": x.lucro_final < 0, "margem": (x.margem or 0) < 0}
        tds = "".join(f'<td class="n{" neg" if neg.get(c) else ""}{" b" if c == destaque else ""}">{cel[c]}</td>'
                      for c in ("unidades", "preco_medio", "receita", "publicidade", "lucro_final", "margem"))
        foto = fotos.get(x.sku)
        img = (f'<img class="foto" src="{html.escape(foto, quote=True)}" alt="" loading="lazy">' if foto
               else '<span class="foto vazia"></span>')
        linhas.append(
            f'<tr><td><span class="pos {x.curva}">{x.posicao}º</span></td>'
            f'<td><span class="sku">{img}{html.escape(str(x.sku))}</span></td>'
            f'<td class="t">{html.escape(nomes.get(x.sku, ""))}</td>{tds}'
            f'<td class="n"><span class="barra"><i style="width:{min(max(x.participacao, 0), 100):.1f}%"></i></span>'
            f'{pct(x.participacao)}</td></tr>')
    st.markdown(
        '<div class="tb" style="max-height:640px"><table><thead><tr><th>Posição</th><th>SKU</th><th>Produto</th><th class="n">Unidades</th>'
        '<th class="n">Preço médio</th><th class="n">Receita</th><th class="n">Publicidade</th><th class="n">Lucro</th>'
        f'<th class="n">Margem</th><th class="n">Participação</th></tr></thead><tbody>{"".join(linhas)}</tbody>'
        '</table></div>', unsafe_allow_html=True)
    if r["sem_custo"].any():
        st.caption("⚠️ Produto com vendas sem custo cadastrado: essas vendas não entram no lucro. "
                   "Cadastre em **Custos** para o ranking ficar completo.")
    if crit == "margem":
        st.caption("No ranking por margem entram só os produtos com custo cadastrado.")

    exp = r.copy()
    exp.insert(2, "produto", exp["sku"].map(nomes))
    exp = exp.rename(columns={**LABELS, "posicao": "Posição", "curva": "Curva ABC", "participacao": "Participação %"})
    st.download_button("⬇️ Baixar ranking em Excel", core.excel_bytes({"Ranking": exp}),
                       file_name=f"ranking_produtos_{crit}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ------------------------------------------------------------------ vendas (detalhe)
elif pagina == "Vendas":
    if v.empty:
        st.info("Importe suas vendas primeiro.")
        st.stop()
    c1, c2 = st.columns([1, 2])
    filtro = c1.selectbox("Mostrar", ["Todas", "Efetivas", "Canceladas/devolvidas", "Sem custo"])
    skus = c2.multiselect("SKU", sorted(v["sku"].unique()))
    d = v.copy()
    d["situacao"] = "OK"
    d.loc[d["cancelada"], "situacao"] = "Cancelada/devolvida"
    d.loc[d["sem_custo"], "situacao"] = "⚠️ Sem custo"
    if filtro == "Efetivas":
        d = d[~d["cancelada"]]
    elif filtro.startswith("Cancel"):
        d = d[d["cancelada"]]
    elif filtro == "Sem custo":
        d = d[d["sem_custo"]]
    if skus:
        d = d[d["sku"].isin(skus)]
    d["frete"] = d["frete_recebido"] + d["tarifa_envio"]
    d["origem"] = d["origem"].fillna("excel").map({"excel": "Excel", "api": "API (estimativa)"}).fillna("Excel")
    d = d.sort_values("data_dt", ascending=False)
    moeda = {"receita": "Receita", "tarifa_venda": "Tarifa", "frete": "Frete (líq.)", "ajustes": "Bônus/ajustes",
             "total": "Líquido ML", "custo_total": "Custo", "lucro": "Lucro"}
    tab = pd.DataFrame({"Data": d["data_dt"].dt.strftime("%d/%m/%Y %H:%M"), "Nº da venda": d["venda"],
                        "SKU": d["sku"], "Un.": d["unidades"], "Estado": d["estado"], "Situação": d["situacao"]})
    for c, rot in moeda.items():
        tab[rot] = d[c].map(brl)
    tab["Origem"] = d["origem"]
    st.dataframe(tab, hide_index=True, width="stretch", height=560)
    c1, c2, c3 = st.columns(3)
    ef = d[~d["cancelada"]]
    c1.markdown(f"**{num(len(d))}** linhas")
    c2.markdown(f"Receita efetiva: **{brl(ef['receita'].sum())}**")
    c3.markdown(f"Lucro (com custo): **{brl(d['lucro'].sum())}**")

# ------------------------------------------------------------------ relatórios
else:
    if v.empty:
        st.info("Nenhuma venda ainda. Vá em **Importar vendas** e envie a planilha do Mercado Livre.")
        st.stop()
    per = ui.filtro_periodo(v)
    c1, c2 = st.columns([1.3, 3])
    freq = c1.radio("Agrupar por", ["Diário", "Semanal", "Mensal"], index=2, horizontal=True, key="rel_freq")
    skus_sel = c2.multiselect("Produtos", sorted(v["sku"].unique()), placeholder="Todos os produtos (conta inteira)",
                              format_func=lambda s: f"{s} — {nomes.get(s, '')[:40]}", key="rel_skus")
    if per is None:
        st.info("Escolha a data final do período.")
        st.stop()
    ini, fim = per
    pub = core.listar_publicidade(conn)

    def recorte(a, b, frequencia):
        """Vendas, publicidade rateada e totais do intervalo [a, b] para os produtos escolhidos.
        A publicidade da conta é dividida pela receita de TODOS os produtos, mesmo com filtro."""
        vp = v[(v["dia"] >= a) & (v["dia"] <= b)]
        p = core.publicidade_rateada(pub, vp, a, b, frequencia)
        if skus_sel:
            vp, p = vp[vp["sku"].isin(skus_sel)], p[p["sku"].isin(skus_sel)]
        tot = core.totais_conta(vp, float(p["publicidade"].sum())) if not vp.empty else None
        return vp, p, tot

    vf, pr, t = recorte(ini, fim, freq)
    if vf.empty:
        st.warning("Sem vendas nesse período" + (" para os produtos escolhidos." if skus_sel else "."))
        st.stop()
    ini_a, fim_a = ui.periodo_anterior(ini, fim)
    _, _, ta = recorte(ini_a, fim_a, "Mensal")
    ta = ta or {}

    if not skus_sel:
        alvo = "<b>conta inteira</b>"
    elif len(skus_sel) == 1:
        alvo = f"<b>{html.escape(skus_sel[0])}</b> — {html.escape(nomes.get(skus_sel[0], ''))}"
    else:
        alvo = f"<b>{len(skus_sel)} produtos</b> — {html.escape(', '.join(skus_sel))}"
    st.markdown(f'<div class="mostrando">Mostrando: {alvo} · {ui.data_br(ini)} a {ui.data_br(fim)} '
                f'<span style="opacity:.7">(comparando com {ui.data_br(ini_a)} a {ui.data_br(fim_a)})</span></div>',
                unsafe_allow_html=True)

    rec = t["receita"]
    ui.kpis([
        ("Receita", brl(rec), ui.variacao(rec, ta.get("receita")), f"{num(t['unidades'])} unidades vendidas", False),
        ("Lucro", brl(t["lucro_final"]), ui.variacao(t["lucro_final"], ta.get("lucro_final")),
         f"antes da publicidade: {brl(t['lucro'])}", True),
        ("Margem", pct(t["margem"]), ui.variacao(t["margem"], ta.get("margem"), pontos=True),
         "lucro ÷ receita das vendas com custo", True),
        ("Vendas efetivas", num(t["vendas"]), ui.variacao(t["vendas"], ta.get("vendas")),
         f"{num(t['canceladas'])} canceladas/devolvidas", False),
    ])
    ui.minis([
        ("Preço médio", brl(t["preco_medio"]), "por unidade"),
        ("Líquido recebido", brl(t["liquido"]), f"{pct(t['liquido'] / rec * 100 if rec else None)} da receita"),
        ("Tarifas de venda", brl(t["tarifa_venda"]), f"{pct(-t['tarifa_venda'] / rec * 100 if rec else None)} da receita"),
        ("Frete (líq.)", brl(t["frete"]), f"{pct(-t['frete'] / rec * 100 if rec else None)} da receita"),
        ("Custo dos produtos", brl(t["custo"]), f"{pct(t['custo'] / rec * 100 if rec else None)} da receita"),
        ("Imposto", brl(-t["imposto"]) if t["imposto"] else brl(0),
         f"{pct(t['imposto'] / rec * 100 if rec else None)} da receita" if t["imposto"] else "cadastre em Custos"),
        ("Publicidade", brl(-t["publicidade"]) if t["publicidade"] else brl(0),
         f"TACoS {pct(t['tacos'])}" if t["publicidade"] else "lance em Custos"),
        ("Lucro por venda", brl(t["lucro_final"] / t["vendas"] if t["vendas"] else None), "média por venda"),
    ])
    if t["sem_custo"]:
        st.warning(f"{int(t['sem_custo'])} venda(s) sem custo cadastrado não entram no lucro nem na margem.")

    total_conta = core.relatorio(vf, freq, False, pr)
    linha = {**core.linha_total(total_conta), "margem": t["margem"]}
    total_conta = pd.concat([pd.DataFrame([linha]), total_conta], ignore_index=True)[total_conta.columns]

    pr_rank = pr.groupby("sku", as_index=False)["publicidade"].sum().assign(_p=core._TOTAL)
    por_prod = core.relatorio(vf, freq, True, pr)
    por_prod.insert(2, "produto", por_prod["sku"].map(nomes))
    ranking = core.relatorio(vf, "Total", True, pr_rank).drop(columns="periodo")
    ranking.insert(1, "produto", ranking["sku"].map(nomes))
    ranking = ranking.sort_values("lucro_final", ascending=False)

    # ---- gráfico: receita e lucro por período (mesma escala em R$, um eixo só)
    serie = total_conta[total_conta["periodo"] != "TOTAL"].iloc[::-1]
    if len(serie) > 1:
        cores = [AZUL, VERDE]  # validadas no fundo branco (contraste e daltonismo)
        longo = serie.melt(id_vars="periodo", value_vars=["receita", "lucro_final"], var_name="serie",
                           value_name="valor")
        longo["serie"] = longo["serie"].map({"receita": "Receita", "lucro_final": "Lucro"})
        longo["texto"] = longo["valor"].map(brl)
        ordem = serie["periodo"].tolist()
        graf = alt.Chart(longo).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
            x=alt.X("periodo:N", sort=ordem, title=None,
                    axis=alt.Axis(labelAngle=0 if len(ordem) <= 8 else -45, labelOverlap=True)),
            xOffset=alt.XOffset("serie:N", sort=["Receita", "Lucro"]),
            y=alt.Y("valor:Q", title=None, axis=alt.Axis(labelExpr=ui.eixo_brl(), gridOpacity=0.25, domain=False)),
            color=alt.Color("serie:N", scale=alt.Scale(domain=["Receita", "Lucro"], range=cores),
                            legend=alt.Legend(orient="top", title=None)),
            tooltip=[alt.Tooltip("periodo:N", title="Período"), alt.Tooltip("serie:N", title=" "),
                     alt.Tooltip("texto:N", title="Valor")],
        ).properties(height=280).configure_view(stroke=None).configure(
            background="#FFFFFF", font="Nunito Sans").configure_axis(
            labelColor=TEXTO2, titleColor=TEXTO2, gridColor="#E6E6E6", domainColor="#CCCCCC", tickColor="#CCCCCC",
            labelFontSize=12).configure_legend(labelColor=TEXTO, labelFontSize=13, symbolType="square")
        ui.titulo(f"Receita e lucro — {freq.lower()} (R$)")
        try:
            st.altair_chart(graf, width="stretch", theme=None)
        except TypeError:
            st.altair_chart(graf, use_container_width=True, theme=None)

    # ---- tabelas
    TIPOS = {"periodo": "txt", "sku": "sku", "produto": "longo", "vendas": "num", "unidades": "num",
             "canceladas": "num", "sem_custo": "num", "preco_medio": "brl", "receita": "brl", "tarifa_venda": "brl",
             "frete": "brl", "ajustes": "brl", "liquido": "brl", "custo": "brl", "imposto": "brl",
             "perdas_canceladas": "brl", "lucro": "res", "publicidade": "brl", "lucro_final": "res",
             "margem": "pctres", "tacos": "pct"}
    PRINCIPAIS = ["periodo", "sku", "produto", "vendas", "unidades", "preco_medio", "receita", "liquido", "custo",
                  "imposto", "publicidade", "lucro_final", "margem", "tacos"]
    todas = st.toggle("Mostrar todas as colunas (tarifas, frete, ajustes, canceladas…)", value=False)
    fotos = fotos_por_sku()

    def tabela(df, total=False, altura=560):
        cols = [c for c in (list(df.columns) if todas else PRINCIPAIS) if c in df.columns]
        ui.tabela(df, cols, LABELS, TIPOS, fotos=fotos, total=total, altura=altura, negrito="lucro_final")

    aba1, aba2 = st.tabs(["📅 Por período", "🏷️ Por produto"])
    with aba1:
        tabela(total_conta, total=True)
    with aba2:
        ui.titulo("Ranking dos produtos no período (ordenado pelo lucro)")
        tabela(ranking, altura=480)
        ui.titulo(f"Detalhe {freq.lower()} por produto")
        tabela(por_prod)

    xl = core.excel_bytes({
        "Por período": total_conta.rename(columns=LABELS),
        "Por produto": por_prod.rename(columns=LABELS),
        "Ranking produtos": ranking.rename(columns=LABELS)})
    st.download_button("⬇️ Baixar Excel", xl, file_name=f"relatorio_vendas_{freq.lower()}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
