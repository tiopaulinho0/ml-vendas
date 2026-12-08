# Site do painel (Next.js)

As telas do painel. Os números vêm do servidor da pasta `api/` (FastAPI), que usa os cálculos do `core.py`.

## Telas

- **Login** (`/login`): usuário e senha do `APP_USUARIOS` do servidor.
- **Visão geral** (`/`): indicadores com comparação, gráfico de receita e lucro por dia/semana/mês,
  "para onde foi o dinheiro", produtos que mais deram lucro e alertas.
- **Produtos** (`/produtos`): ranking por lucro, margem, unidades ou receita, com curva ABC e fotos.
- **Calculadora de preço** (`/calculadora`): preço mínimo e simulação, com o histórico real do SKU.
- **Custos e impostos** (`/custos`): custo de cada produto com histórico, publicidade por mês e alíquota.
- **Vendas** (`/vendas`): lista com filtros, busca, CSV e importação do Excel do Mercado Livre.
- **Integrações** (`/integracoes`): conexão com o Mercado Livre e busca de vendas na hora.

O período escolhido vale para todas as telas e fica guardado no navegador.

## Publicar na Vercel

1. Publique primeiro o servidor no Render (veja `api/LEIA-ME.md`) e anote o endereço dele,
   por exemplo `https://duo-painel-api.onrender.com`.
2. Na Vercel: **Add New → Project** e importe o repositório `ml-vendas`.
3. Em **Root Directory**, escolha **`web`**. O framework é detectado sozinho (Next.js).
4. Em **Environment Variables**, crie:
   - `NEXT_PUBLIC_API_URL` = o endereço do servidor no Render;
5. Clique em **Deploy**. A Vercel dá um endereço como `https://ml-vendas.vercel.app`.
6. Volte ao Render e coloque esse endereço em `FRONTEND_ORIGINS` do servidor
   (sem isso o servidor recusa os pedidos do site).

A cada envio para o GitHub, a Vercel publica a versão nova sozinha.

## Testes

No GitHub, o workflow **"Site: compilar e fotografar"** compila o site, sobe o servidor com dados
inventados (`api/tests/dados_demo.py`), abre o navegador, faz login e tira fotos das telas.
As fotos ficam na execução, em **Artifacts → fotos-das-telas**.

## Rodar no computador

```
cd web
npm install
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```
