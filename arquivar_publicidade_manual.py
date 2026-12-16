"""Tira do painel os lançamentos manuais de publicidade (pedido do Paulo em 16/12/2026: ficar só com o gasto
importado do Product Ads do Mercado Livre). Antes de apagar, copia tudo para a tabela publicidade_backup_manual.

Roda uma vez pelo GitHub Actions (workflow "Arquivar publicidade manual", botão Run workflow), com o Secret
DATABASE_URL. Mostra só quantidades, nunca valores.
"""
import sys

import buscar_vendas
import core


def main():
    url = buscar_vendas.valor("DATABASE_URL")
    if not url.startswith(("postgresql://", "postgres://")):
        sys.exit("Falta o Secret DATABASE_URL.")
    base = core.conectar(url=url)
    contas = sorted(int(c) for c in base.df("SELECT DISTINCT conta_id FROM publicidade")["conta_id"])
    if not contas:
        print("Nenhum lançamento manual de publicidade: nada a fazer.")
    for conta in contas:
        conn = core.Banco(url=url, conta=conta)
        conn.versao_tabelas = core.VERSAO_TABELAS
        n = core.arquivar_publicidade_manual(conn)
        copia = int(conn.df("SELECT COUNT(*) AS n FROM publicidade_backup_manual WHERE conta_id=?", (conta,))["n"].iloc[0])
        print(f"Conta {conta}: {n} lançamento(s) manual(is) arquivado(s); cópia de segurança com {copia} linha(s).")


if __name__ == "__main__":
    main()
