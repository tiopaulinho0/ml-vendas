"""Busca automática das vendas do Mercado Livre (roda a cada 12 horas pelo GitHub Actions: 06:17 e 18:17).

Usa o mesmo banco e a mesma conexão com o Mercado Livre do painel. Antes de funcionar, conecte
o painel ao Mercado Livre uma vez (tela Integrações). Busca todas as contas conectadas.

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


NOMES = ("DATABASE_URL", "ML_APP_ID", "ML_CLIENT_SECRET", "ML_REDIRECT_URI")
APELIDOS = {"ML_APP_ID": "app_id", "ML_CLIENT_SECRET": "client_secret", "ML_REDIRECT_URI": "redirect_uri"}


def valor(nome):
    """Lê o Secret aceitando também a linha copiada do secrets.toml (ex.: DATABASE_URL = "postgresql://...")."""
    v = (os.environ.get(nome) or "").strip()
    for chave in (nome, APELIDOS.get(nome)):
        if chave and v.lower().startswith(chave.lower()):
            resto = v[len(chave):].lstrip()
            if resto.startswith("="):
                v = resto[1:].strip()
            break
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        v = v[1:-1].strip()
    return v


def main():
    vals = {n: valor(n) for n in NOMES}
    faltam = [n for n, v in vals.items() if not v]
    if faltam:
        sys.exit(f"Faltam os Secrets do GitHub: {', '.join(faltam)}. Veja o LEIA-ME.")
    if not vals["DATABASE_URL"].startswith(("postgresql://", "postgres://")):
        sys.exit("O Secret DATABASE_URL deve conter só o endereço do banco, começando com postgresql:// "
                 "(sem o nome DATABASE_URL, sem = e sem aspas).")
    if not vals["ML_REDIRECT_URI"].startswith("https://"):
        sys.exit("O Secret ML_REDIRECT_URI deve conter só o endereço do painel, começando com https://.")
    cfg = {"app_id": vals["ML_APP_ID"], "client_secret": vals["ML_CLIENT_SECRET"],
           "redirect_uri": vals["ML_REDIRECT_URI"]}
    base = core.conectar(url=vals["DATABASE_URL"])  # cria/atualiza as tabelas (separação por conta)
    # cada conta conectada ao Mercado Livre tem os próprios tokens; busca uma por uma
    contas = sorted(int(c) for c in base.df("SELECT conta_id FROM config WHERE chave = ?", (ml_api.TOKENS,))["conta_id"])
    if not contas:
        sys.exit("Nenhuma conta conectada ao Mercado Livre. Abra o painel, tela Integrações, e conecte.")
    dias = int(os.environ.get("DIAS") or 7)
    fim = datetime.now(ml_api.BRT).date()
    ini = fim - timedelta(days=dias)
    falhas = 0
    for conta in contas:
        conn = core.Banco(url=vals["DATABASE_URL"], conta=conta)
        conn.versao_tabelas = core.VERSAO_TABELAS
        print(f"Conta {conta}: buscando pedidos de {ini:%d/%m/%Y} a {fim:%d/%m/%Y}...")
        try:
            r = ml_api.sincronizar(conn, cfg, ini, fim, progresso=print, rotulo="(automática)")
        except ml_api.ErroML as e:
            print(f"Conta {conta}: a busca falhou: {e}")
            falhas += 1
            continue
        print(f"Conta {conta}: {r['pedidos']} pedidos encontrados, {r['novas']} venda(s) nova(s), "
              f"{r['canceladas']} marcada(s) como cancelada(s).")
        try:  # motivo detalhado das canceladas/devolvidas recentes (reclamação, devolução, envio)
            m = ml_api.detalhar_canceladas(conn, cfg, ini - timedelta(days=60), fim, limite=150, progresso=print)
            print(f"Conta {conta}: motivo consultado em {m['detalhadas']} cancelamento(s); faltam {m['faltam']}.")
        except ml_api.ErroML as e:
            print(f"Conta {conta}: não consegui consultar os motivos: {e}")
        try:  # Product Ads: gasto real de cada anúncio (o ML ajusta as vendas atribuídas por alguns dias)
            a = ml_api.sincronizar_ads(conn, cfg, fim - timedelta(days=max(dias, 14)), fim, progresso=print)
            print(f"Conta {conta}: Product Ads de {a['inicio']} a {a['fim']}: {a['anuncios']} anúncio(s), "
                  f"R$ {a['gasto']:.2f} de gasto.")
        except ml_api.ErroML as e:  # Product Ads desativado ou sem permissão não derruba a busca de vendas
            print(f"Conta {conta}: Product Ads não atualizado: {e}")
    if falhas:
        sys.exit(f"A busca falhou em {falhas} de {len(contas)} conta(s).")

if __name__ == "__main__":
    main()
