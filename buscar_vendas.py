"""Busca automática das vendas do Mercado Livre (roda todo dia pelo GitHub Actions).

Usa o mesmo banco e a mesma conexão com o Mercado Livre do painel. Antes de funcionar, conecte
o painel ao Mercado Livre pelo menu "Mercado Livre" uma vez.

Variáveis necessárias (Secrets do repositório no GitHub):
    DATABASE_URL, ML_APP_ID, ML_CLIENT_SECRET, ML_REDIRECT_URI
Opcional: DIAS (quantos dias para trás buscar; padrão 7, para pegar cancelamentos recentes).

Para rodar à mão no computador:  python buscar_vendas.py   (com as variáveis definidas)
"""
import os
import sys
from datetime import datetime, timedelta

import core
import ml_api


def main():
    faltam = [n for n in ("DATABASE_URL", "ML_APP_ID", "ML_CLIENT_SECRET", "ML_REDIRECT_URI") if not os.environ.get(n)]
    if faltam:
        sys.exit(f"Faltam os Secrets do GitHub: {', '.join(faltam)}. Veja o LEIA-ME.")
    cfg = {"app_id": os.environ["ML_APP_ID"].strip(), "client_secret": os.environ["ML_CLIENT_SECRET"].strip(),
           "redirect_uri": os.environ["ML_REDIRECT_URI"].strip()}
    conn = core.conectar(url=os.environ["DATABASE_URL"].strip())
    if not ml_api.tokens(conn):
        sys.exit("O painel não está conectado ao Mercado Livre. Abra o painel, menu 'Mercado Livre', e conecte.")
    dias = int(os.environ.get("DIAS") or 7)
    fim = datetime.now(ml_api.BRT).date()
    ini = fim - timedelta(days=dias)
    print(f"Buscando pedidos de {ini:%d/%m/%Y} a {fim:%d/%m/%Y}...")
    try:
        r = ml_api.sincronizar(conn, cfg, ini, fim, progresso=print, rotulo="(automática)")
    except ml_api.ErroML as e:
        sys.exit(f"A busca falhou: {e}")
    print(f"Pronto: {r['pedidos']} pedidos encontrados, {r['novas']} venda(s) nova(s), "
          f"{r['canceladas']} marcada(s) como cancelada(s).")


if __name__ == "__main__":
    main()
