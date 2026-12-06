"""Tela de login (usuário e senha) para o painel, com um ou vários usuários.

Credenciais ficam em .streamlit/secrets.toml (local) ou em "Secrets" no Streamlit Cloud.
Para vários usuários, uma linha por pessoa (nome = "senha"):

    [usuarios]
    paulo = "uma senha longa"
    maria = "outra senha longa"

O formato antigo, de um usuário só, continua valendo (e pode ficar junto com o novo):

    [login]
    usuario = "seu_usuario"
    senha = "uma senha longa"

Para tirar o acesso de alguém, apague a linha dele e salve os Secrets.
Sem credenciais configuradas o painel NÃO abre (falha fechada), para nunca ficar público por engano.
"""
import hmac
import os
import time

import streamlit as st

MAX_FALHAS = 5          # tentativas erradas permitidas...
JANELA_SEG = 15 * 60    # ...dentro desta janela; depois disso, bloqueia por JANELA_SEG


@st.cache_resource
def _falhas():
    """Lista global (compartilhada entre sessões) de horários de tentativas erradas."""
    return []


def _credenciais():
    """{usuário: senha} juntando [usuarios], [login] e as variáveis APP_USER/APP_PASSWORD."""
    contas = {}
    try:
        for u, s in dict(st.secrets.get("usuarios", {})).items():
            if str(u).strip() and str(s):
                contas[str(u).strip()] = str(s)
    except Exception:
        pass
    try:
        u, s = str(st.secrets["login"]["usuario"]).strip(), str(st.secrets["login"]["senha"])
        if u and s:
            contas.setdefault(u, s)
    except Exception:
        pass
    u, s = os.environ.get("APP_USER", "").strip(), os.environ.get("APP_PASSWORD", "")
    if u and s:
        contas.setdefault(u, s)
    return contas


def _bloqueado():
    agora = time.time()
    f = _falhas()
    f[:] = [t for t in f if agora - t < JANELA_SEG]
    if len(f) >= MAX_FALHAS:
        return int((f[0] + JANELA_SEG - agora) // 60) + 1
    return 0


def _confere(contas, u, p):
    """Compara com todas as contas sempre (tempo constante), para não revelar se o usuário existe."""
    achou = None
    for nome, senha in contas.items():
        ok_u = hmac.compare_digest(u.encode(), nome.encode())
        ok_p = hmac.compare_digest(p.encode(), senha.encode())
        if ok_u and ok_p:
            achou = nome
    return achou


def usuario_atual():
    return st.session_state.get("usuario")


def botao_sair(onde):
    """Desenha o usuário logado e o botão Sair em 'onde' (ex.: st.sidebar)."""
    if not st.session_state.get("autenticado"):
        return
    onde.caption(f"👤 {st.session_state.get('usuario', '')}")
    if onde.button("Sair", key="sair"):
        st.session_state["autenticado"] = False
        st.session_state.pop("usuario", None)
        st.rerun()


def exigir_login():
    """Chame no começo do app.py. Só retorna se o usuário estiver autenticado; senão para a execução."""
    contas = _credenciais()
    if not contas:
        st.error("🔒 Login não configurado, então o painel está bloqueado por segurança.")
        st.markdown("Cadastre usuários na seção `[usuarios]` do arquivo `.streamlit/secrets.toml` "
                    "(ou em **Secrets** no Streamlit Cloud). Veja o LEIA-ME.")
        st.stop()

    if st.session_state.get("autenticado"):
        # se a pessoa foi removida dos Secrets (ou trocou a senha do jeito antigo), derruba a sessão
        if st.session_state.get("usuario") not in contas:
            st.session_state["autenticado"] = False
            st.session_state.pop("usuario", None)
            st.rerun()
        return

    st.title("🔒 Vendas Mercado Livre")
    espera = _bloqueado()
    if espera:
        st.error(f"Muitas tentativas erradas. Tente novamente em cerca de {espera} minuto(s).")
        st.stop()

    with st.form("login"):
        u = st.text_input("Usuário")
        p = st.text_input("Senha", type="password")
        entrar = st.form_submit_button("Entrar", type="primary")
    if entrar:
        nome = _confere(contas, u.strip(), p)
        if nome:
            _falhas().clear()
            st.session_state["autenticado"] = True
            st.session_state["usuario"] = nome
            st.rerun()
        _falhas().append(time.time())
        time.sleep(1)
        st.error("Usuário ou senha incorretos.")
    st.stop()
