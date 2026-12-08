# Servidor do painel novo (API)

As telas novas (Next.js, próxima etapa) pedem os números a este servidor. Ele reaproveita
o `core.py` e o `ml_api.py`, os mesmos do painel atual, então os cálculos são idênticos.

## Rotas

Todas, menos `/api/saude` e `/api/login`, exigem o cabeçalho `Authorization: Bearer <token>`.
A documentação interativa fica em `/api/docs`.

| Rota | O que devolve |
|---|---|
| `POST /api/login` | token de acesso (vale 7 dias) a partir de usuário e senha |
| `GET /api/eu` | usuário, conta, conta do Mercado Livre e hora da última atualização |
| `GET /api/resumo` | indicadores com comparação, "para onde foi o dinheiro", série para o gráfico |
| `GET /api/alertas` | margem baixa, SKUs sem custo, cancelamentos |
| `GET /api/ranking` | produtos ordenados por lucro, margem, unidades ou receita, com curva ABC |
| `GET /api/produtos` | SKUs com nome, anúncio, foto e custo atual |
| `GET /api/calculadora/base` | histórico do SKU, alíquota e TACoS para preencher a calculadora |
| `POST /api/calculadora/simular` | preço mínimo, preço de equilíbrio e composição do preço |

Período: `inicio` e `fim` (AAAA-MM-DD) ou `atalho` = `7d`, `30d`, `mes`, `mes_passado`, `tudo`.
A comparação é com o mês anterior quando o período começa no dia 1, senão com os mesmos dias logo antes.

## Variáveis de ambiente

- `DATABASE_URL`: o mesmo banco do Neon do painel atual.
- `SECRET_KEY`: chave longa e aleatória para assinar os logins (o Render gera sozinho).
- `APP_USUARIOS`: `paulo:senha1,maria:senha2`.
- `FRONTEND_ORIGINS`: endereço(s) do site novo, separados por vírgula.

## Publicar no Render

No Render: **New → Blueprint**, escolha o repositório. O arquivo `render.yaml` já configura tudo;
o Render pede `DATABASE_URL`, `APP_USUARIOS` e `FRONTEND_ORIGINS`.
No plano gratuito o servidor "dorme" depois de um tempo sem uso e leva alguns segundos para acordar.

## Várias contas

O login já carrega a conta da pessoa (hoje sempre 1). O script `migracao_contas.sql` separa os dados
por conta, mas **só deve ser aplicado no dia da troca**: depois dele o painel atual (Streamlit) e a
busca automática param de gravar vendas. O teste `tests/test_migracao.py` comprova num Postgres real
que ele não perde dados e pode rodar duas vezes.

## Testes

Rodam sozinhos no GitHub a cada envio (aba Actions → "Testes do servidor (API)"), com dados inventados.
No computador: `pip install -r api/requirements-dev.txt` e `python -m pytest api/tests`.
