# Estoque Pixel (só Mercado Livre)

Gerenciador de estoque com visual de jogo idle em pixel art, dentro do mesmo site do painel:
**https://ml-vendas-teal.vercel.app/estoque** (o menu do painel tem o link "Estoque pixel").

## Como funciona

| Parte | Onde | Arquivo |
|---|---|---|
| Telas (as 7 abas) | Vercel | `web/public/estoque/`: `index.html` (HTML), `estoque.css` e `js/` (`base.js` estado e servidor, `jogo.js` avisos e gamificação, `cena.js` o armazém 2D, `telas.js` ajudantes, um `aba-*.js` por aba, `principal.js` liga tudo; a ordem dos `<script>` importa) |
| Recebe os avisos (webhooks) do ML | Vercel | `web/app/api/ml/notificacoes/route.ts` |
| Regras de estoque | Render | `estoque.py` |
| Conversa com o ML (anúncios, pedidos, perguntas, envio do disponível) | Render | `ml_estoque.py` |
| Rotas `/api/estoque/...` | Render | `api/rotas_estoque.py` |
| Banco | Neon (o mesmo do painel) | tabelas `ep_*` e `ml_notificacoes`, criadas sozinhas |

Regras:
- O estoque é contado por **SKU base** (produto físico). Cada prateleira guarda um produto; um produto tem no
  máximo uma prateleira por depósito (A-01, A-02... criadas sozinhas).
- Cada anúncio (ou variação) tem uma **composição**: SKU × unidades por venda. Kit de 2 potes = 2× POTE-500.
- **Disponível** do anúncio = menor `floor(livre do SKU ÷ unidades por venda)`, somando todos os depósitos.
  Livre = saldo nas prateleiras − unidades reservadas por pedidos ainda não separados.
- Anúncio **Full**: o disponível é o que o próprio ML informa (o app não mexe). O app só tira do depósito o
  que vai para o Full (aba Envio Full). A origem vem do ML (locais do estoque do user_product: meli_facility =
  Full, selling_address = depósito); não se escolhe no app.
- Anúncio **Full + depósito** (misto): disponível = saldo do Full (ML) + parte do depósito (calculada). O app só
  envia ao ML a parte do depósito (`PUT /user-products/{id}/stock/type/selling_address`, com `x-version`).
- Conferir um anúncio: `GET /api/estoque/diagnostico/item/MLB123` mostra logística, locais e saldo do Full.
- **Pedido**: venda (reserva) → aguardando NF → em separação (baixa da prateleira, a mais cheia primeiro) →
  enviado. As etapas andam sozinhas com o status do envio no ML (`invoice_pending` = aguardando NF, etiqueta
  pronta = separação, `shipped` = enviado); os botões da aba Pedidos servem para quando quiser adiantar.
- Vendas criadas **antes** de importar os anúncios pela primeira vez são ignoradas. Na importação, os pedidos
  dos últimos 10 dias ainda não enviados entram como reserva.
- Pedido cancelado antes da separação libera a reserva. Depois da separação, o app avisa para lançar a
  entrada se o produto voltar.
- O armazém 2D só se mexe com eventos reais (avisos do ML ou movimentos feitos no app).
- **Armazém 2D** (`cena.js`, canvas puro): cada letra de endereço (A-01..A-04) vira um corredor, então o galpão
  cresce com os produtos cadastrados no depósito; sempre aparece a área do próximo corredor. Os sprites ficam em
  `web/public/estoque/img/atlas.png` + `atlas.json`, gerados por `python3 arte/montar_sprites.py` a partir dos
  PNGs em `arte/sprites/`; o armazém é um campo de futebol (gramado, marcações, arquibancada), as estantes são de aço prateado e a equipe são os craques Romário, Bebeto, Ronaldo, Ronaldinho, Pelé, Marta e Taffarel, desenhados em código em `arte/craques.py`. Cada caixa na prateleira vale N unidades do saldo real (padrão 10, escolhido por
  prateleira em `ep_prateleiras.un_caixa`); luz vermelha = ruptura, amarela = acaba em menos de 3 dias.
  Passar o mouse mostra o saldo; clicar abre o painel para somar (entrada), tirar (acerto de saldo), mudar as
  unidades por caixa (`POST /api/estoque/prateleiras/caixa`) e mudar a prateleira de lugar
  (`POST /api/estoque/prateleiras/mover`: troca o endereço, o saldo não muda; se o destino estiver ocupado, as
  duas trocam). Zoom pela roda do mouse ou botões, arrastar para andar, minimapa quando não cabe.
  "Organizar depósito" deixa arrastar corredores e mesas, dar nome às áreas, escolher a arrumação e arrastar
  prateleiras entre corredores; o layout fica em `ep_depositos.layout`
  (`POST /api/estoque/depositos/{id}/layout`). Os avisos aparecem como bilhete dentro da cena. O avatar de cada
  tarefa (NF, separação, expedição, recebimento, Full) é um dos 7 craques, escolhido em Configurações e fica em `ep_avatares`.

  Em volta do campo: **Score da conta** e **Eventos e sincronização** são abas minimizadas que flutuam sobre o canto esquerdo do campo e o **Resumo do dia** sobre o canto direito (o campo ocupa
  sempre a largura toda, não abre nem fecha); cada aba abre para baixo (o estado fica guardado no navegador) e, com tudo fechado, a página não rola.
  Passar o mouse na porta do ML mostra as vendas de hoje (todos os marketplaces e só o ML, com valor e quantidade; o valor
  vem de `ep_pedidos.valor`, preço × unidades do pedido do ML). Clicar num corredor abre o painel com apelido, troca de
  lugar com outro corredor e "arrastar"; arrastar uma prateleira (mesmo fora do modo Organizar) e soltar num corredor move
  para o fim dele, e soltar em cima de outra prateleira troca as duas. O selo LIVE fica no canto do campo.

### Envio do disponível ao ML (começa desligado)
Enquanto estiver em **modo ensaio**, o app calcula e mostra o que enviaria ("ensaio: enviaria X" na aba
Anúncios), mas não muda nada no Mercado Livre. Em **Configurações → Envio do disponível**, clique em
"Ligar envio": o app mostra a lista do que vai mandar e só liga no segundo clique. Anúncio com 0 fica pausado
por falta de estoque no ML até voltar a ter saldo. Só entram anúncios do depósito próprio **com composição**.

Para anúncios com variações, o app manda todas as variações do anúncio juntas (as que não têm composição
mantêm o número que já estava no ML), porque o ML apaga variações que ficam de fora.

### Avisos do Mercado Livre
1. O ML manda o aviso para `https://ml-vendas-teal.vercel.app/api/ml/notificacoes` (Vercel, responde na hora).
2. A Vercel grava o aviso na tabela `ml_notificacoes` e acorda o servidor no Render.
3. O servidor consulta o pedido/pergunta/anúncio no ML, atualiza o estoque e, se o envio estiver ligado,
   manda o disponível novo de **todos os anúncios que usam o mesmo SKU**.

Redes de segurança: a tela do Estoque Pixel processa a fila a cada 15 segundos enquanto está aberta; o botão
"Buscar novidades no ML" confere pedidos e perguntas dos últimos 2 dias direto na API; e o GitHub Actions
(`estoque-fila.yml`) pede o processamento a cada 10 minutos das 7h às 23h.

## Configurar (uma vez)

### 1. Aplicação no DevCenter do Mercado Livre
Você já tem uma aplicação (a do painel, `ML_APP_ID`). Em https://developers.mercadolivre.com.br/devcenter
abra a aplicação e edite:
- **Permissões (scopes)**: marque leitura **e escrita** (`read`, `write`) e acesso offline (`offline_access`).
  Escrita é necessária para mudar o estoque dos anúncios e responder perguntas.
- **URL de retorno de notificações**: `https://ml-vendas-teal.vercel.app/api/ml/notificacoes`
- **Tópicos**: Orders (`orders_v2`), Questions, Items, Shipments e, em Fulfillment, **fbm stock operations** (o app confirma sozinho o recebimento dos envios Full e atualiza o saldo do Full).
- A URL de redirecionamento continua `https://ml-vendas-teal.vercel.app/integracoes`.

Depois de mudar as permissões, **reconecte** o ML na tela Integrações do painel, para o token novo valer com
permissão de escrita.

### 2. Um segredo para a fila
Invente uma frase longa e aleatória (um gerador de senhas serve, com 40 caracteres ou mais). Ela vai em três lugares com o **mesmo valor**:
- **Render** → serviço `duo-painel-api` → Environment → `FILA_SEGREDO`
- **Vercel** → projeto → Settings → Environment Variables → `FILA_SEGREDO`
- **GitHub** → Settings → Secrets and variables → Actions → New repository secret → `FILA_SEGREDO`

### 3. Variáveis na Vercel (Settings → Environment Variables, todas sem `NEXT_PUBLIC`)
- `DATABASE_URL`: a mesma do Render (banco Neon)
- `ML_APP_ID`: o id da aplicação no DevCenter
- `FILA_SEGREDO`: o do passo 2
Depois, **Redeploy** na Vercel para valer.

### 4. Primeiro uso
1. Abra `/estoque` → **Configurações**: crie os depósitos (nome + endereço) e o horário de coleta.
2. **Estoque**: cadastre os produtos (SKU base) com a quantidade de cada depósito.
3. **Anúncios → Importar anúncios do ML**. Aceite as sugestões (as de confiança alta vêm do SKU do anúncio no
   ML ou do título) ou ajuste a composição. Para kits, ponha cada produto e quantas unidades vão por venda.
4. Confira o disponível ("ensaio: enviaria X"). Quando estiver certo, **Configurações → Ligar envio**.

## Testes
`python -m pytest api/tests/test_estoque.py` (o ML é simulado). No GitHub Actions também roda com Postgres.
