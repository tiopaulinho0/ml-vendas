"""Banco de teste com vendas INVENTADAS (nada de dados reais no repositório).

Outubro e novembro de 2026, dois produtos com custo e um sem custo, uma venda cancelada,
publicidade da conta inteira e imposto de 6% a partir de 01/10.
"""
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import core  # noqa: E402


def _venda(n, dia, sku, un, preco, cancelada=False):
    receita = preco * un
    tarifa = -round(receita * 0.14, 2)
    frete = -8.0
    total = 0.0 if cancelada else round(receita + tarifa + frete, 2)
    return {"venda": str(n), "pacote": None, "data": f"{dia}T10:00:00", "estado": "Entregue",
            "sku": sku, "anuncio": f"MLB{100 + len(sku)}", "titulo": f"Produto {sku}", "variacao": "",
            "unidades": un, "receita": 0.0 if cancelada else receita, "tarifa_venda": 0.0 if cancelada else tarifa,
            "frete_recebido": 0.0, "tarifa_envio": frete if not cancelada else -8.0, "ajustes": 0.0,
            "total": -8.0 if cancelada else total, "cancelada": int(cancelada),
            "reembolso": -receita if cancelada else 0.0,
            "motivo": "O comprador se arrependeu da compra" if cancelada else None}


def criar(path=None, conn=None):
    """Cria o banco de teste num arquivo SQLite (path) ou numa conexão já aberta (conn, ex.: Postgres)."""
    if conn is None:
        if os.path.exists(path):
            os.remove(path)
        conn = core.conectar(path=path)
    linhas = []
    n = 1000
    for mes, qtd in (("2026-10", 20), ("2026-11", 10)):
        for i in range(qtd):
            dia = f"{mes}-{(i % 28) + 1:02d}"
            linhas.append(_venda(n, dia, "BONE-PT", 1, 60.0)); n += 1
            if i % 2 == 0:
                linhas.append(_venda(n, dia, "RELOGIO", 1, 100.0)); n += 1
    linhas.append(_venda(n, "2026-11-05", "SEMCUSTO", 2, 40.0)); n += 1
    linhas.append(_venda(n, "2026-11-06", "BONE-PT", 1, 60.0, cancelada=True)); n += 1
    core.importar(conn, pd.DataFrame(linhas))
    core.salvar_custo(conn, "BONE-PT", 25.0, "2026-09-01")
    core.salvar_custo(conn, "RELOGIO", 70.0, "2026-09-01")
    core.salvar_publicidade(conn, "2026-10", 100.0)
    core.salvar_publicidade(conn, "2026-11", 60.0)
    core.salvar_imposto(conn, 6.0, "2026-10-01")
    return conn


CABECALHO_ML = ["N.º de venda", "Data de venda", "Estado", "Unidades", "Receita por produtos (BRL)",
                "Tarifa de venda e impostos (BRL)", "Receita por envio (BRL)", "Tarifas de envio (BRL)",
                "Cancelamentos e reembolsos (BRL)", "Total (BRL)", "SKU", "# de anúncio", "Título do anúncio",
                "Variação", "Preço unitário de venda do anúncio (BRL)"]


def planilha_ml(linhas, cabecalho=None):
    """Bytes de um .xlsx no formato do relatório de vendas do Mercado Livre (com vendas inventadas).
    linhas: listas na ordem de CABECALHO_ML (ou do cabeçalho informado)."""
    import io
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["Relatório de vendas (exemplo)"])
    ws.append([])
    ws.append(cabecalho or CABECALHO_ML)
    for r in linhas:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


PLANILHA_DEZEMBRO = [
    ["9001", "2 de dezembro de 2026 10:30 hs.", "Entregue", "1", "50", "-7", "0", "-8", "", "35", "CANECA",
     "MLB900", "Caneca (exemplo)", "", "50"],
    ["9002", "3 de dezembro de 2026 15:05 hs.", "Entregue", "2", "100", "-14", "0", "-8", "", "78", "CANECA",
     "MLB900", "Caneca (exemplo)", "", "50"],
]


# janeiro de 2027: uma venda boa e duas canceladas (uma com "Descrição do status", outra sem)
CABECALHO_COM_DESCRICAO = CABECALHO_ML + ["Descrição do status"]
PLANILHA_CANCELAMENTOS = [
    ["9101", "4 de janeiro de 2027 11:00 hs.", "Entregue", "1", "80", "-11,2", "0", "-9", "", "59,8", "CANECA",
     "MLB900", "Caneca (exemplo)", "", "80", ""],
    ["9102", "5 de janeiro de 2027 09:00 hs.", "Cancelada", "1", "80", "-11,2", "0", "-9", "-80", "-9", "CANECA",
     "MLB900", "Caneca (exemplo)", "", "80", "O comprador desistiu da compra"],
    ["9103", "6 de janeiro de 2027 14:20 hs.", "Devolução finalizada", "2", "160", "-22,4", "0", "-18", "-160", "-18",
     "CANECA", "MLB900", "Caneca (exemplo)", "", "80", ""],
]
