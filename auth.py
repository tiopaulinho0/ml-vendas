"""Tela de login simples (usuário e senha) para o painel.

Credenciais ficam em .streamlit/secrets.toml (local) ou em "Secrets" no Streamlit Cloud:

    [login]
    usuario = "seu_usuario"
    senha = "uma senha longa"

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
    try:
        return str(st.secrets["login"]["usuario"]), str(st.secrets["login"]["senha"])
    except Exception:
        return os.environ.get("APP_USER", ""), os.environ.get("APP_PASSWORD", "")


def _bloqueado():
    agora = time.time()
    f = _falhas()
    f[:] = [t for t in f if agora - t < JANELA_SEG]
    if len(f) >= MAX_FALHAS:
        return int((f[0] + JANELA_SEG - agora) // 60) + 1
    return 0


def exigir_login():
    """Chame no começo do app.py. Só retorna se o usuário estiver autenticado; senão para a execução."""
    usuario, senha = _credenciais()
    if not usuario or not senha:
        st.error("🔒 Login não configurado, então o painel está bloqueado por segurança.")
        st.markdown("Defina `usuario` e `senha` na seção `[login]` do arquivo `.streamlit/secrets.toml` "
                    "(ou em **Secrets** no Streamlit Cloud). Veja o LEIA-ME.")
        st.stop()

    if st.session_state.get("autenticado"):
        if st.sidebar.button("Sair"):
            st.session_state["autenticado"] = False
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
        # as duas comparações sempre rodam (tempo constante), para não revelar qual campo errou
        ok_u = hmac.compare_digest(u.encode(), usuario.encode())
        ok_p = hmac.compare_digest(p.encode(), senha.encode())
        if ok_u and ok_p:
            _falhas().clear()
            st.session_state["autenticado"] = True
            st.rerun()
        _falhas().append(time.time())
        time.sleep(1)
        st.error("Usuário ou senha incorretos.")
    st.stop()
