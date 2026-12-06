"""Painel de vendas do Mercado Livre. Rodar com:  streamlit run app.py"""
import io
from datetime import date, timedelta

import pandas as pd
import streamlit as st

import auth
import core
import ml_api

st.set_page_config(page_title="Vendas Mercado Livre", page_icon="📦", layout="wide")

auth.exigir_login()  # nada abaixo roda sem login


@st.cache_resource
def _banco():
    """Uma conexão reaproveitada entre as interações. Postgres se houver DATABASE_URL nos secrets."""
    try:
        url = st.secrets["DATABASE_URL"]
    except Exception:
        url = None
    return core.conectar(url=url)


conn = _banco()
st.sidebar.caption("🗄️ Banco: nuvem (Postgres)" if conn.pg else "🗄️ Banco: arquivo local (SQLite)")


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
          "receita": "Receita", "tarifa_venda": "Tarifa de venda", "frete": "Frete (líq.)",
          "ajustes": "Bônus/ajustes", "liquido": "Líquido recebido", "custo": "Custo dos produtos",
          "perdas_canceladas": "Perdas em canceladas", "lucro": "Lucro", "margem": "Margem %",
          "canceladas": "Canceladas", "sem_custo": "Sem custo ⚠️"}
CONTAGENS = ("vendas", "unidades", "canceladas", "sem_custo")


def cfg(df):
    out = {}
    for c in df.columns:
        if c in CONTAGENS:
            out[c] = st.column_config.NumberColumn(LABELS[c], format="%d")
        elif c == "margem":
            out[c] = st.column_config.NumberColumn(LABELS[c], format="%.1f%%")
        elif c in LABELS and c not in ("periodo", "sku", "produto"):
            out[c] = st.column_config.NumberColumn(LABELS[c], format="R$ %.2f")
        elif c in LABELS:
            out[c] = st.column_config.TextColumn(LABELS[c])
    return out


def avisar(msg):
    st.session_state["aviso"] = msg
    st.rerun()


# ------------------------------------------------------------------ menu e avisos
rotulo_custos = f"Custos ⚠️ ({len(sem)} sem custo)" if not sem.empty else "Custos"
opcoes = ["Relatórios", rotulo_custos, "Importar vendas", "Mercado Livre", "Vendas"]
if st.session_state.get("menu") not in opcoes:  # o rótulo de Custos muda conforme os SKUs sem custo
    st.session_state.pop("menu", None)
pagina = st.sidebar.radio("Menu", opcoes, key="menu")
st.title("📦 Vendas Mercado Livre")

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
elif pagina.startswith("Custos"):
    if v.empty:
        st.info("Importe suas vendas primeiro.")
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
        st.dataframe(atual[["sku", "produto", "custo", "desde", "alteracoes"]], hide_index=True,
                     width="stretch",
                     column_config={"sku": "SKU", "produto": "Produto", "desde": "Vigente desde",
                                    "alteracoes": "Nº de registros",
                                    "custo": st.column_config.NumberColumn("Custo atual", format="R$ %.2f")})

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
        avisar(f"Custo de {sku} salvo: R$ {novo:.2f} a partir de {vig:%d/%m/%Y}.")

    if not h.empty:
        with st.expander("Histórico de custos deste SKU"):
            show = h.copy()
            show["vigencia_inicio"] = pd.to_datetime(show["vigencia_inicio"]).dt.strftime("%d/%m/%Y")
            st.dataframe(show[["vigencia_inicio", "custo"]].rename(columns={"vigencia_inicio": "Vale a partir de",
                                                                              "custo": "Custo (R$)"}),
                         hide_index=True)
            rid = st.selectbox("Remover um registro", h["id"], format_func=lambda i: (
                f"{pd.to_datetime(h.loc[h['id'] == i, 'vigencia_inicio'].iloc[0]):%d/%m/%Y} — "
                f"R$ {h.loc[h['id'] == i, 'custo'].iloc[0]:.2f}"))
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
        st.caption(f"Última busca: {ultima}")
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
    cols = ["data_dt", "venda", "sku", "unidades", "estado", "situacao", "receita", "tarifa_venda", "frete",
            "ajustes", "total", "custo_total", "lucro", "origem"]
    st.dataframe(d[cols], hide_index=True, width="stretch", column_config={
        "origem": "Origem",
        "data_dt": st.column_config.DatetimeColumn("Data", format="DD/MM/YYYY HH:mm"), "venda": "Nº da venda",
        "sku": "SKU", "unidades": "Un.", "estado": "Estado", "situacao": "Situação",
        "receita": st.column_config.NumberColumn("Receita", format="R$ %.2f"),
        "tarifa_venda": st.column_config.NumberColumn("Tarifa", format="R$ %.2f"),
        "frete": st.column_config.NumberColumn("Frete (líq.)", format="R$ %.2f"),
        "ajustes": st.column_config.NumberColumn("Bônus/ajustes", format="R$ %.2f"),
        "total": st.column_config.NumberColumn("Líquido ML", format="R$ %.2f"),
        "custo_total": st.column_config.NumberColumn("Custo", format="R$ %.2f"),
        "lucro": st.column_config.NumberColumn("Lucro", format="R$ %.2f")})
    st.caption(f"{len(d)} linhas")

# ------------------------------------------------------------------ relatórios
else:
    if v.empty:
        st.info("Nenhuma venda ainda. Vá em **Importar vendas** e envie a planilha do Mercado Livre.")
        st.stop()
    c1, c2 = st.columns([2, 1])
    faixa = c1.date_input("Período", value=(v["dia"].min().date(), v["dia"].max().date()), format="DD/MM/YYYY")
    freq = c2.radio("Agrupar por", ["Diário", "Semanal", "Mensal"], index=2, horizontal=True)
    if not isinstance(faixa, (tuple, list)) or len(faixa) != 2:
        st.info("Escolha a data final do período.")
        st.stop()
    vf = v[(v["dia"] >= pd.Timestamp(faixa[0])) & (v["dia"] <= pd.Timestamp(faixa[1]))]
    if vf.empty:
        st.warning("Sem vendas nesse período.")
        st.stop()

    t = core.totais_conta(vf)
    m = st.columns(4)
    m[0].metric("Vendas efetivas", f"{int(t['vendas'])}", f"{int(t['canceladas'])} canceladas/devolvidas", delta_color="off")
    m[1].metric("Receita (produtos)", f"R$ {t['receita']:,.2f}")
    m[2].metric("Líquido recebido", f"R$ {t['liquido']:,.2f}")
    m[3].metric("Custo dos produtos", f"R$ {t['custo']:,.2f}")
    m = st.columns(4)
    m[0].metric("Tarifas de venda", f"R$ {t['tarifa_venda']:,.2f}")
    m[1].metric("Frete (líq.)", f"R$ {t['frete']:,.2f}")
    m[2].metric("Lucro", f"R$ {t['lucro']:,.2f}")
    m[3].metric("Margem", f"{t['margem']:.1f}%")
    if t["sem_custo"]:
        st.warning(f"{int(t['sem_custo'])} venda(s) sem custo cadastrado não entram no lucro nem na margem.")

    total_conta = core.relatorio(vf, freq)
    linha = {**core.linha_total(total_conta), "margem": t["margem"]}
    total_conta = pd.concat([pd.DataFrame([linha]), total_conta], ignore_index=True)

    por_prod = core.relatorio(vf, freq, True)
    por_prod.insert(2, "produto", por_prod["sku"].map(nomes))
    ranking = core.relatorio(vf, "Total", True).drop(columns="periodo")
    ranking.insert(1, "produto", ranking["sku"].map(nomes))
    ranking = ranking.sort_values("lucro", ascending=False)

    aba1, aba2 = st.tabs(["Total da conta", "Por produto"])
    with aba1:
        st.dataframe(total_conta, hide_index=True, width="stretch", column_config=cfg(total_conta))
    with aba2:
        st.markdown("**Ranking no período filtrado**")
        st.dataframe(ranking, hide_index=True, width="stretch", column_config=cfg(ranking))
        st.markdown(f"**Detalhe {freq.lower()} por produto**")
        escolha = st.multiselect("Filtrar SKUs", sorted(por_prod["sku"].unique()))
        pp = por_prod[por_prod["sku"].isin(escolha)] if escolha else por_prod
        st.dataframe(pp, hide_index=True, width="stretch", column_config=cfg(pp))

    xl = core.excel_bytes({
        "Total da conta": total_conta.rename(columns=LABELS),
        "Por produto": por_prod.rename(columns=LABELS),
        "Ranking produtos": ranking.rename(columns=LABELS)})
    st.download_button("⬇️ Baixar Excel", xl, file_name=f"relatorio_vendas_{freq.lower()}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
