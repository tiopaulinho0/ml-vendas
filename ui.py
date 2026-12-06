"""Elementos visuais do painel: estilo (CSS), formatação brasileira, cartões, tabelas, topo e filtro de período.

As cores e a fonte do tema ficam em .streamlit/config.toml; aqui ficam os detalhes de layout.
"""
import html
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import streamlit as st

AMARELO, AZUL, VERDE, TEXTO, TEXTO2 = "#FFE600", "#3483FA", "#00A650", "#333333", "#666666"
VERDE_FUNDO, AZUL_FUNDO = "#00873F", "#2968C8"  # versões escuras para fundo com texto branco (contraste >= 4.5)
VERDE_TXT, VERMELHO_TXT = "#00873F", "#C62828"  # texto colorido sobre branco (contraste >= 4.5)
BRT = timezone(timedelta(hours=-3))

CSS = f"""
<style>
/* ---- estrutura */
[data-testid="stHeader"] {{background: transparent;}}
.block-container {{padding-top: 2.6rem; padding-bottom: 3rem; max-width: 1400px;}}
h1, h2, h3 {{letter-spacing: -0.01em;}}
[data-testid="stSidebar"] {{background: #FFFFFF; border-right: 1px solid #E0E0E0;}}

/* ---- topo: uma faixa só */
.topo {{background: {AMARELO}; color: {TEXTO}; border-radius: 10px; padding: 10px 18px; margin: 0 0 16px 0;
        display: flex; justify-content: space-between; align-items: center; gap: 10px 16px; flex-wrap: wrap;}}
.topo .contas {{display: flex; gap: 8px 18px; flex-wrap: wrap; align-items: center;}}
.topo .conta {{display: flex; align-items: center; gap: 8px;}}
.topo .nome {{font-size: 1.3rem; font-weight: 800; letter-spacing: -0.01em;}}
.topo .chip {{font-size: 0.70rem; font-weight: 700; background: {TEXTO}; color: {AMARELO}; border-radius: 999px;
              padding: 3px 9px; white-space: nowrap;}}
.topo .chip.off {{background: rgba(0,0,0,0.12); color: {TEXTO};}}
.topo .dir {{display: flex; align-items: center; gap: 10px; flex-wrap: wrap;}}
.topo .pag {{font-size: 0.95rem; font-weight: 700;}}
.topo .atual {{font-size: 0.78rem; background: rgba(255,255,255,0.65); border-radius: 999px; padding: 3px 10px;
               white-space: nowrap;}}

/* ---- marca e menu da barra lateral */
.marca {{display: flex; align-items: center; gap: 10px; padding: 4px 4px 14px 4px; margin-bottom: 6px;
          border-bottom: 1px solid #EEEEEE;}}
.marca .ico {{width: 38px; height: 38px; border-radius: 10px; background: {AMARELO}; display: flex;
              align-items: center; justify-content: center; font-size: 1.25rem;}}
.marca .n {{font-weight: 800; font-size: 1.05rem; color: {TEXTO}; line-height: 1.1;}}
.marca .d {{font-size: 0.75rem; color: {TEXTO2};}}
[class*="st-key-nav_"] {{margin-bottom: -10px;}}
[class*="st-key-nav_"] button {{width: 100%; justify-content: flex-start; text-align: left; padding: 8px 12px;
    min-height: 40px; border-radius: 8px; border: none; background: transparent; color: {TEXTO};
    box-shadow: none; transition: background 0.12s ease;}}
[class*="st-key-nav_"] button > div, [class*="st-key-nav_"] button p {{justify-content: flex-start; text-align: left;
    width: 100%; font-size: 0.98rem; color: {TEXTO};}}
[class*="st-key-nav_"] button:hover {{background: #F5F5F5; color: {TEXTO};}}
[class*="st-key-nav_"] button:focus:not(:active) {{color: {TEXTO}; border: none;}}
[class*="st-key-nav_"] button[kind="primary"],
[class*="st-key-nav_"] button[data-testid="stBaseButton-primary"] {{background: #FFF6B8;
    box-shadow: inset 3px 0 0 {AZUL};}}
[class*="st-key-nav_"] button[kind="primary"] p,
[class*="st-key-nav_"] button[data-testid="stBaseButton-primary"] p {{font-weight: 700;}}

/* ---- indicadores: 4 grandes + linha de menores */
.kpis {{display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 6px 0 12px 0;}}
.kpi {{background: #FFFFFF; color: {TEXTO}; border-radius: 12px; padding: 16px 18px;
       box-shadow: 0 1px 2px rgba(0,0,0,0.12);}}
.kpi.destaque {{box-shadow: 0 1px 2px rgba(0,0,0,0.12), inset 0 4px 0 {AZUL};}}
.kpi .rot {{font-size: 0.85rem; color: {TEXTO2}; font-weight: 600;}}
.kpi .val {{font-size: 2rem; font-weight: 800; line-height: 1.2; margin: 4px 0 6px 0;
            font-variant-numeric: tabular-nums; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;}}
.kpi .delta {{font-size: 0.82rem; font-weight: 700;}}
.kpi .delta.bom {{color: {VERDE_TXT};}}
.kpi .delta.ruim {{color: {VERMELHO_TXT};}}
.kpi .delta.neutro {{color: {TEXTO2}; font-weight: 600;}}
.kpi .delta span {{font-weight: 400; color: {TEXTO2};}}
.kpi .sub {{font-size: 0.78rem; color: {TEXTO2}; margin-top: 2px;}}
.minis {{display: grid; grid-template-columns: repeat(8, minmax(0, 1fr)); gap: 8px; margin: 0 0 18px 0;}}
.mini {{background: #FFFFFF; border-radius: 10px; padding: 9px 12px; color: {TEXTO};
        box-shadow: 0 1px 1px rgba(0,0,0,0.08);}}
.mini .rot {{font-size: 0.72rem; color: {TEXTO2}; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;}}
.mini .val {{font-size: 1rem; font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap;
             overflow: hidden; text-overflow: ellipsis;}}
.mini .sub {{font-size: 0.70rem; color: {TEXTO2}; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;}}

/* cartões simples (calculadora) */
.cards {{display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin: 6px 0 18px 0;}}
.card {{background: #FFFFFF; color: {TEXTO}; border-radius: 10px; padding: 14px 16px;
        box-shadow: 0 1px 2px rgba(0,0,0,0.12);}}
.card.destaque {{box-shadow: 0 1px 2px rgba(0,0,0,0.12), inset 0 4px 0 {AZUL};}}
.card .rot {{font-size: 0.80rem; color: {TEXTO2}; margin-bottom: 4px;}}
.card .val {{font-size: 1.5rem; font-weight: 700; line-height: 1.2; font-variant-numeric: tabular-nums;}}
.card .sub {{font-size: 0.78rem; color: {TEXTO2}; margin-top: 4px;}}

.mostrando {{font-size: 0.92rem; color: {TEXTO}; margin: 2px 0 8px 0;}}
.mostrando b {{background: #FFF7B3; padding: 1px 6px; border-radius: 4px;}}
.titulo-sec {{font-weight: 700; font-size: 1.02rem; margin: 14px 0 6px 0; color: {TEXTO};}}

/* ---- gráfico */
[data-testid="stVegaLiteChart"] {{background: #FFFFFF; border-radius: 10px; padding: 8px 6px 2px 6px;
                                 box-shadow: 0 1px 2px rgba(0,0,0,0.12);}}

/* ---- destaque verde (ranking) */
.hero {{background: {VERDE_FUNDO}; color: #FFFFFF; border-radius: 10px; padding: 16px 20px; margin: 4px 0 14px 0;
         text-align: center; box-shadow: 0 1px 2px rgba(0,0,0,0.12);}}
.hero .v {{font-size: 2.2rem; font-weight: 800; line-height: 1.15; font-variant-numeric: tabular-nums;}}
.hero .r {{font-size: 0.95rem; font-weight: 600;}}
.hero .x {{font-size: 0.82rem; opacity: 0.92; margin-top: 2px;}}

/* ---- tabelas no estilo do painel */
.tb {{background: #FFFFFF; border-radius: 10px; box-shadow: 0 1px 2px rgba(0,0,0,0.12); overflow: auto;
       margin-bottom: 10px;}}
.tb table {{width: 100%; border-collapse: collapse; font-size: 0.88rem; color: {TEXTO};}}
.tb th {{position: sticky; top: 0; background: #FAFAFA; text-align: left; font-weight: 700; color: {TEXTO2};
         padding: 9px 10px; border-bottom: 1px solid #E6E6E6; white-space: nowrap; z-index: 1;}}
.tb td {{padding: 7px 10px; border-bottom: 1px solid #F0F0F0; white-space: nowrap;}}
.tb td.n, .tb th.n {{text-align: right; font-variant-numeric: tabular-nums;}}
.tb td.t {{white-space: normal; min-width: 200px; max-width: 380px;}}
.tb td.neg {{color: {VERMELHO_TXT};}}
.tb tr.total td {{font-weight: 800; background: #FFFBD6; border-bottom: 2px solid #EEE3A0;}}
.tb tbody tr:hover td {{background: #FFFBD6;}}
.tb td.b {{font-weight: 700;}}
.foto {{width: 34px; height: 34px; border-radius: 6px; object-fit: cover; vertical-align: middle; margin-right: 8px;
        background: #F2F2F2; border: 1px solid #EEEEEE;}}
.foto.vazia {{display: inline-block;}}
.sku {{display: inline-flex; align-items: center;}}
.pos {{display: inline-block; min-width: 30px; text-align: center; border-radius: 6px; padding: 2px 6px;
       font-weight: 800; font-size: 0.8rem;}}
.pos.A {{background: {VERDE_FUNDO}; color: #FFFFFF;}}
.pos.B {{background: {AZUL_FUNDO}; color: #FFFFFF;}}
.pos.C {{background: #E3E3E3; color: {TEXTO};}}
.barra {{background: #EFEFEF; border-radius: 4px; height: 8px; width: 90px; display: inline-block;
         vertical-align: middle; margin-right: 6px;}}
.barra i {{display: block; height: 8px; border-radius: 4px; background: {AZUL};}}
.legenda-abc {{font-size: 0.82rem; color: {TEXTO2}; margin: 2px 0 10px 0;}}
.legenda-abc .pos {{margin: 0 3px 0 10px;}}

/* ---- atalhos de período */
[class*="st-key-atalho"] button {{font-size: 0.85rem;}}

/* ---- telas médias e celular */
@media (max-width: 1100px) {{
  .kpis {{grid-template-columns: repeat(2, minmax(0, 1fr));}}
  .minis {{grid-template-columns: repeat(4, minmax(0, 1fr));}}
}}
@media (max-width: 640px) {{
  .block-container {{padding-left: 0.8rem; padding-right: 0.8rem; padding-top: 3.2rem;}}
  .topo {{padding: 10px 12px;}}
  .topo .nome {{font-size: 1.1rem;}}
  .kpis {{gap: 8px;}}
  .kpi {{padding: 12px 12px;}}
  .kpi .val {{font-size: 1.35rem;}}
  .minis {{grid-template-columns: repeat(2, minmax(0, 1fr));}}
  .cards {{grid-template-columns: 1fr;}}
  .hero .v {{font-size: 1.7rem;}}
  .tb table {{font-size: 0.82rem;}}
  .tb td.t {{min-width: 160px;}}
  .legenda-abc .pos {{margin-left: 4px;}}
}}
</style>
"""


def estilo():
    st.markdown(CSS, unsafe_allow_html=True)


# ------------------------------------------------------------------ formatação brasileira
def brl(x, casas=2):
    """R$ 1.234,56"""
    if x is None or pd.isna(x):
        return "—"
    s = f"{abs(float(x)):,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{'-' if round(float(x), casas) < 0 else ''}R$ {s}"


def num(x):
    if x is None or pd.isna(x):
        return "—"
    return f"{int(round(float(x))):,}".replace(",", ".")


def pct(x, casas=1):
    return "—" if x is None or pd.isna(x) else f"{float(x):.{casas}f}%".replace(".", ",")


def data_br(d):
    return "—" if d is None or pd.isna(d) else pd.Timestamp(d).strftime("%d/%m/%Y")


# ------------------------------------------------------------------ topo
def topo(contas, pagina_atual="", atualizado=None):
    """Faixa amarela única: contas conectadas à esquerda; página e 'Atualizado...' à direita.
    contas = [(marketplace, nome_da_conta)]."""
    if contas:
        itens = "".join(f'<span class="conta"><span class="nome">{html.escape(str(n))}</span>'
                        f'<span class="chip">{html.escape(m)}</span></span>' for m, n in contas)
    else:
        itens = ('<span class="conta"><span class="nome">DUO Utilidades</span>'
                 '<span class="chip off">nenhum marketplace conectado</span></span>')
    at = f'<span class="atual">🔄 {html.escape(atualizado)}</span>' if atualizado else ""
    st.markdown(f'<div class="topo"><div class="contas">{itens}</div>'
                f'<div class="dir"><span class="pag">{html.escape(pagina_atual)}</span>{at}</div></div>',
                unsafe_allow_html=True)


def texto_atualizado(ultima_sinc, ultima_venda):
    """'Atualizado hoje às 06:17' a partir de '06/12/2026 06:17 (automática)'; senão a data da última venda."""
    if ultima_sinc:
        try:
            dt = datetime.strptime(ultima_sinc[:16], "%d/%m/%Y %H:%M")
            hoje = datetime.now(BRT).date()
            if dt.date() == hoje:
                return f"Atualizado hoje às {dt:%H:%M}"
            if dt.date() == hoje - timedelta(days=1):
                return f"Atualizado ontem às {dt:%H:%M}"
            return f"Atualizado em {dt:%d/%m} às {dt:%H:%M}"
        except ValueError:
            pass
    if ultima_venda is not None and not pd.isna(ultima_venda):
        return f"Última venda em {pd.Timestamp(ultima_venda):%d/%m/%Y}"
    return None


# ------------------------------------------------------------------ indicadores
def variacao(atual, anterior, pontos=False):
    """(texto, classe) da variação vs. período anterior. pontos=True para percentuais (p.p.)."""
    if atual is None or anterior is None or pd.isna(atual) or pd.isna(anterior):
        return "— sem dados do período anterior", "neutro"
    if pontos:
        d = float(atual) - float(anterior)
        if abs(d) < 0.05:
            return "= igual <span>ao período anterior</span>", "neutro"
        return (f"{'▲' if d > 0 else '▼'} {abs(d):.1f} p.p. <span>vs. período anterior</span>".replace(".", ",", 1),
                "bom" if d > 0 else "ruim")
    if float(anterior) == 0:
        return "— sem base no período anterior", "neutro"
    d = (float(atual) - float(anterior)) / abs(float(anterior)) * 100
    if abs(d) < 0.05:
        return "= igual <span>ao período anterior</span>", "neutro"
    return (f"{'▲' if d > 0 else '▼'} {pct(abs(d))} <span>vs. período anterior</span>", "bom" if d > 0 else "ruim")


def kpis(itens):
    """itens = [(rótulo, valor, (texto_delta, classe), subtítulo, destaque?)] → 4 cartões grandes."""
    h = ""
    for rot, val, delta, sub, dest in itens:
        dt, cl = delta if delta else ("", "neutro")
        h += (f'<div class="kpi{" destaque" if dest else ""}"><div class="rot">{rot}</div><div class="val">{val}</div>'
              f'<div class="delta {cl}">{dt or "&nbsp;"}</div><div class="sub">{sub or "&nbsp;"}</div></div>')
    st.markdown(f'<div class="kpis">{h}</div>', unsafe_allow_html=True)


def minis(itens):
    """itens = [(rótulo, valor, subtítulo)] → linha de indicadores menores."""
    h = "".join(f'<div class="mini"><div class="rot">{r}</div><div class="val">{v}</div>'
                f'<div class="sub">{s or "&nbsp;"}</div></div>' for r, v, s in itens)
    st.markdown(f'<div class="minis">{h}</div>', unsafe_allow_html=True)


def cartoes(itens):
    """itens = [(rótulo, valor, subtítulo, destaque?)] → cartões simples."""
    h = "".join(f'<div class="card{" destaque" if d else ""}"><div class="rot">{r}</div>'
                f'<div class="val">{v}</div><div class="sub">{s or "&nbsp;"}</div></div>' for r, v, s, d in itens)
    st.markdown(f'<div class="cards">{h}</div>', unsafe_allow_html=True)


def titulo(txt):
    st.markdown(f'<div class="titulo-sec">{txt}</div>', unsafe_allow_html=True)


# ------------------------------------------------------------------ tabelas
def _foto(url):
    if url:
        return f'<img class="foto" src="{html.escape(url, quote=True)}" alt="" loading="lazy">'
    return '<span class="foto vazia"></span>'


def tabela(df, colunas, rotulos, tipos, fotos=None, total=False, altura=560, negrito=None):
    """Tabela HTML no estilo do painel.

    colunas: lista de colunas do df, na ordem; rotulos: {coluna: título}.
    tipos: {coluna: 'brl' | 'res' (R$ com negativo em vermelho) | 'num' | 'pct' | 'pctres' | 'txt' | 'longo' | 'sku'}.
    fotos: {sku: url} para mostrar a miniatura na coluna 'sku'. total: primeira linha é o TOTAL.
    negrito: coluna a destacar.
    """
    fotos = fotos or {}
    cab = "".join(f'<th class="{"n" if tipos.get(c, "txt") not in ("txt", "longo", "sku") else ""}">'
                  f'{html.escape(rotulos.get(c, c))}</th>' for c in colunas)
    linhas = []
    for i, r in enumerate(df[colunas].itertuples(index=False)):
        tds = []
        for c, x in zip(colunas, r):
            t = tipos.get(c, "txt")
            cls = []
            if t in ("brl", "res"):
                s = brl(x)
                cls.append("n")
                if t == "res" and x is not None and not pd.isna(x) and round(float(x), 2) < 0:
                    cls.append("neg")
            elif t in ("pct", "pctres"):
                s = pct(x)
                cls.append("n")
                if t == "pctres" and x is not None and not pd.isna(x) and float(x) < 0:
                    cls.append("neg")
            elif t == "num":
                s = num(x)
                cls.append("n")
            elif t == "sku":
                s = (f'<span class="sku">{_foto(fotos.get(x)) if fotos else ""}'
                     f'{html.escape("" if x is None or (not isinstance(x, str) and pd.isna(x)) else str(x))}</span>')
            else:
                s = html.escape("" if x is None or (not isinstance(x, str) and pd.isna(x)) else str(x))
                if t == "longo":
                    cls.append("t")
            if c == negrito:
                cls.append("b")
            tds.append(f'<td class="{" ".join(cls)}">{s}</td>')
        linhas.append(f'<tr{" class=total" if total and i == 0 else ""}>{"".join(tds)}</tr>')
    st.markdown(f'<div class="tb" style="max-height:{altura}px"><table><thead><tr>{cab}</tr></thead>'
                f'<tbody>{"".join(linhas)}</tbody></table></div>', unsafe_allow_html=True)


def eixo_brl():
    """Rótulo do eixo Y do Altair no formato 30.000 (troca a vírgula de milhar por ponto)."""
    return "join(split(format(datum.value, ',.0f'), ','), '.')"


# ------------------------------------------------------------------ período (o mesmo em todas as páginas)
ATALHOS = ["7 dias", "30 dias", "Este mês", "Mês passado", "Tudo", "Personalizado"]


def _intervalo(atalho, v):
    hoje = datetime.now(BRT).date()
    if atalho == "7 dias":
        return hoje - timedelta(days=6), hoje
    if atalho == "30 dias":
        return hoje - timedelta(days=29), hoje
    if atalho == "Este mês":
        return hoje.replace(day=1), hoje
    if atalho == "Mês passado":
        fim = hoje.replace(day=1) - timedelta(days=1)
        return fim.replace(day=1), fim
    if v is not None and not v.empty:
        return v["dia"].min().date(), max(v["dia"].max().date(), hoje)
    return hoje - timedelta(days=29), hoje


def filtro_periodo(v, onde=None):
    """Atalhos + calendário. O período fica guardado na sessão e vale para Relatórios e Ranking.
    Devolve (inicio, fim) como Timestamp, ou None se o calendário estiver pela metade."""
    ss = st.session_state
    onde = onde or st
    if "periodo" not in ss:
        ss["periodo"] = _intervalo("30 dias", v)
        ss["atalho_g"] = "30 dias"
    # chaves dos widgets: o Streamlit apaga quando a página não mostra o widget, então recria do valor guardado
    if "atalho" not in ss:
        ss["atalho"] = ss.get("atalho_g", "30 dias")
    if "periodo_w" not in ss:
        ss["periodo_w"] = ss["periodo"]

    def _no_atalho():
        a = ss.get("atalho")
        if a and a != "Personalizado":
            ss["periodo"] = _intervalo(a, v)
            ss["periodo_w"] = ss["periodo"]
        ss["atalho_g"] = a or "Personalizado"

    def _na_data():
        d = ss.get("periodo_w")
        if isinstance(d, (tuple, list)) and len(d) == 2:
            ss["periodo"] = (d[0], d[1])
            ss["atalho"] = "Personalizado"
            ss["atalho_g"] = "Personalizado"

    c1, c2 = onde.columns([3, 2])
    try:
        c1.segmented_control("Período", ATALHOS, key="atalho", on_change=_no_atalho)
    except AttributeError:  # Streamlit antigo, sem segmented_control
        c1.radio("Período", ATALHOS, key="atalho", on_change=_no_atalho, horizontal=True)
    c2.date_input("De – até", key="periodo_w", format="DD/MM/YYYY", on_change=_na_data)
    d = ss.get("periodo_w")
    if not isinstance(d, (tuple, list)) or len(d) != 2:
        return None
    return pd.Timestamp(d[0]), pd.Timestamp(d[1])


def periodo_anterior(ini, fim):
    """Período para comparar.
    Começando no dia 1 e dentro de um mês só (ex.: 'Este mês', 'Mês passado'): o mesmo trecho do mês anterior
    (01/11–30/11 → 01/10–31/10; 01/12–06/12 → 01/11–06/11). Nos outros casos: o mesmo número de dias, logo antes."""
    ini, fim = pd.Timestamp(ini), pd.Timestamp(fim)
    if ini.day == 1 and ini.year == fim.year and ini.month == fim.month:
        a = ini - pd.DateOffset(months=1)
        fim_mes_ant = a + pd.offsets.MonthEnd(0)
        if fim == ini + pd.offsets.MonthEnd(0):  # mês inteiro → mês anterior inteiro
            return a, fim_mes_ant
        return a, min(a + pd.Timedelta(days=fim.day - 1), fim_mes_ant)
    dias = (fim - ini).days + 1
    return ini - pd.Timedelta(days=dias), ini - pd.Timedelta(days=1)
