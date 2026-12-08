"""Banco de DEMONSTRAÇÃO com vendas inventadas, para fotografar as telas no GitHub.

Produtos e números fictícios (nada da loja real). Vendas de 01/09 até hoje, com sazonalidade
leve, cancelamentos, um produto de margem baixa e um sem custo cadastrado.
Uso: python api/tests/dados_demo.py caminho/do/banco.db
"""
import os
import random
import sys
from datetime import date, timedelta

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import core  # noqa: E402

# sku, nome, preço, custo (None = sem custo), vendas por dia (média)
PRODUTOS = [
    ("BONE-PRETO", "Boné Esportivo Aba Curta · Preto (exemplo)", 59.9, 21.0, 3.2),
    ("BONE-BRANCO", "Boné Esportivo Aba Curta · Branco (exemplo)", 59.9, 21.0, 1.1),
    ("BONE-UV-PRETO", "Boné Corrida UV50+ · Preto (exemplo)", 49.9, 18.0, 1.0),
    ("BONE-BORDO", "Boné Esportivo Aba Curta · Bordô (exemplo)", 57.9, 21.0, 0.4),
    ("RELOGIO-DIG", "Relógio Digital Esportivo · Preto (exemplo)", 59.9, 34.0, 0.9),
    ("RELOGIO-PRATA", "Relógio Analógico Digital · Prata (exemplo)", 69.9, 28.0, 0.2),
    ("DIFUSOR-270", "Difusor de Varetas 270 ml (exemplo)", 39.9, 9.0, 0.3),
    ("GARRAFA-1L", "Garrafa Térmica 1 L (exemplo)", 89.9, 36.0, 0.5),
    ("MOCHILA-HIDRA", "Mochila de Hidratação 2 L (exemplo)", 119.9, 50.0, 0.25),
    ("MEIA-CORRIDA", "Kit Meias de Corrida (exemplo)", 34.9, None, 0.35),
]


MOTIVOS_DEMO = ["O comprador se arrependeu da compra", "O comprador se arrependeu da compra",
                "Produto chegou com defeito", "Atraso na entrega", "Você cancelou a venda (sem estoque)"]


def criar(path, hoje=None, semente=42):
    if os.path.exists(path):
        os.remove(path)
    conn = core.conectar(path=path)
    rnd = random.Random(semente)
    hoje = hoje or date.today()
    inicio = date(hoje.year, hoje.month, 1) - timedelta(days=95)
    linhas, n = [], 2000000000
    d = inicio
    while d <= hoje:
        fator = 1.25 if d.weekday() in (0, 1, 2) else 0.85  # começo da semana vende mais
        for sku, nome, preco, custo, media in PRODUTOS:
            qtd = sum(1 for _ in range(6) if rnd.random() < media * fator / 6)
            for _ in range(qtd):
                n += 1
                un = 2 if rnd.random() < 0.05 else 1
                receita = round(preco * un, 2)
                tarifa = -round(receita * (0.14 if preco < 79 else 0.16), 2) - (6.25 if preco < 79 else 0)
                frete = -round(rnd.uniform(7.5, 11.0) if preco < 79 else rnd.uniform(18, 24), 2)
                cancelada = rnd.random() < 0.06
                hora = f"{rnd.randint(7, 23):02d}:{rnd.randint(0, 59):02d}:00"
                linhas.append({
                    "venda": str(n), "pacote": None, "data": f"{d.isoformat()}T{hora}",
                    "estado": "Cancelada" if cancelada else "Entregue", "sku": sku, "anuncio": f"MLB{abs(hash(sku)) % 10**9}",
                    "titulo": nome, "variacao": "", "unidades": un,
                    "receita": receita, "tarifa_venda": 0.0 if cancelada else tarifa, "frete_recebido": 0.0,
                    "tarifa_envio": frete, "ajustes": 0.0,
                    "total": frete if cancelada else round(receita + tarifa + frete, 2), "cancelada": int(cancelada),
                    "reembolso": -receita if cancelada else 0.0,
                    "motivo": rnd.choice(MOTIVOS_DEMO) if cancelada else None,
                })
        d += timedelta(days=1)
    core.importar(conn, pd.DataFrame(linhas))
    for sku, _, _, custo, _ in PRODUTOS:
        if custo is not None:
            core.salvar_custo(conn, sku, custo, inicio.isoformat())
    m = date(inicio.year, inicio.month, 1)
    while m <= hoje:
        core.salvar_publicidade(conn, m.strftime("%Y-%m"), 180.0)
        m = (m + timedelta(days=32)).replace(day=1)
    core.salvar_imposto(conn, 6.0, inicio.isoformat())
    core.gravar_config(conn, "ml_ultima_sincronizacao", hoje.strftime("%d/%m/%Y") + " 06:17 (automática)")
    return conn, len(linhas)


if __name__ == "__main__":
    _, total = criar(sys.argv[1] if len(sys.argv) > 1 else "demo.db")
    print(f"{total} vendas inventadas criadas")
