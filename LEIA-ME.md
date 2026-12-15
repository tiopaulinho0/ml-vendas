# DUO Painel — vendas do Mercado Livre

Painel com login que mostra receita, lucro, margem e ranking dos produtos vendidos no Mercado Livre,
com custos, publicidade e imposto. Pronto para atender várias empresas (cada uma é uma **conta**).

## Como está montado

| Parte | Onde roda | Pasta / arquivo |
|---|---|---|
| Site (telas) | Vercel | `web/` — Next.js. Guia: `web/LEIA-ME.md` |
| Servidor (números e cadastros) | Render | `api/` — FastAPI. Guia: `api/LEIA-ME.md` |
| Cálculos e banco | usado pelo servidor e pela busca automática | `core.py` |
| Mercado Livre (login, pedidos, fotos) | idem | `ml_api.py` |
| Busca automática das vendas | GitHub Actions, 06:17 e 18:17 | `buscar_vendas.py` |
| Banco de dados | Neon (Postgres) | tabelas criadas e atualizadas sozinhas |

Endereços: site em https://ml-vendas-teal.vercel.app e servidor em https://duo-painel-api.onrender.com.

## Estoque Pixel

Gerenciador de estoque por SKU com armazém em pixel art, em `/estoque` no mesmo site. Guia completo,
regras e configuração (DevCenter, avisos do ML, variáveis): **[ESTOQUE-PIXEL.md](ESTOQUE-PIXEL.md)**.

## Segredos (nunca no GitHub)

- **Render** (servidor): `DATABASE_URL`, `SECRET_KEY` (gerada pelo Render), `APP_USUARIOS`
  (`usuario:senha,outro:senha`), `FRONTEND_ORIGINS` (endereço do site) e, para a tela Integrações,
  `ML_APP_ID`, `ML_CLIENT_SECRET`, `ML_REDIRECT_URI` (= endereço do site + `/integracoes`).
- **GitHub → Settings → Secrets and variables → Actions** (busca automática): `DATABASE_URL`, `ML_APP_ID`,
  `ML_CLIENT_SECRET`, `ML_REDIRECT_URI`.
- **Vercel** (site): `NEXT_PUBLIC_API_URL` (não é segredo) e, para os avisos do Estoque Pixel,
  `DATABASE_URL`, `ML_APP_ID` e `FILA_SEGREDO` (veja ESTOQUE-PIXEL.md).
- **Render** e **GitHub Actions**: também `FILA_SEGREDO`, com o mesmo valor da Vercel.

No **DevCenter do Mercado Livre**, a aplicação precisa ter `https://ml-vendas-teal.vercel.app/integracoes`
entre as URLs de redirecionamento.

## Fluxo de uso
1. **Integrações**: conecte a conta do Mercado Livre uma vez. A busca automática (a cada 12 horas) traz os pedidos dos últimos
   7 dias; dá para buscar um período na hora. Esses valores são estimativas até o Excel do mês ser importado.
2. **Vendas → Importar planilha do ML**: envie o Excel do Mercado Livre (pode reenviar meses já
   importados, não duplica, e substitui as estimativas pelos valores exatos).
3. **Custos e impostos**: custo de cada produto (com data, as vendas antigas não mudam), gasto mensal
   com publicidade e alíquota de imposto.
4. **Visão geral**, **Produtos** (ranking e curva ABC) e **Calculadora de preço**.
5. **Cancelamentos**: cada venda cancelada ou devolvida com data, motivo, valor da venda, quanto foi
   reembolsado ao comprador e quanto você perdeu, mais um resumo por motivo e download em CSV.
   Filtro por categoria (cancelada antes da entrega, devolvida pelo cliente, problema na entrega, defeito no
   produto, outros) e por motivo. O botão **Buscar motivos no Mercado Livre** consulta cada venda no ML.

## Busca automática a cada 12 horas (GitHub Actions)
Todo dia às 06:17 e às 18:17 (Brasília) o GitHub roda `buscar_vendas.py` para **todas as contas conectadas** ao
Mercado Livre. Para testar na hora: aba **Actions → Buscar vendas do Mercado Livre → Run workflow**.
O GitHub pausa agendamentos de repositórios sem alteração por 60 dias; se acontecer, reative em **Actions**.

## Regras de cálculo
- Líquido = coluna "Total (BRL)" do ML (já com tarifa, frete, bônus e reembolsos).
- Lucro = Líquido − custo unitário vigente na data da venda × unidades − imposto − publicidade.
- Imposto = receita × alíquota vigente na data da venda (vendas canceladas não pagam).
- Venda cancelada/devolvida: sem custo de mercadoria (volta ao estoque); o prejuízo de frete entra no lucro.
- Cancelamentos: motivo = coluna "Descrição do status" do Excel (se não houver, o "Estado"); pela API, o
  motivo informado pelo ML no pedido. Reembolsado = "Cancelamentos e reembolsos" (devolvido ao comprador, não
  sai do seu bolso). Perdido = "Total" negativo da venda cancelada (frete e tarifas que ficaram com você).
  Vendas importadas antes de dezembro/2026 ganham o motivo exato ao reimportar o Excel do mês.
- Categoria do cancelamento: consultando cada venda no ML (tabela `motivos_ml`): reclamação de produto não
  recebido (PNR) ou envio extraviado/devolvido/não entregue = problema na entrega; reclamação de defeito ou
  produto diferente (PDD) = defeito no produto (se o motivo for arrependimento, devolvida pelo cliente);
  devolução aberta = devolvida pelo cliente; pedido cancelado sem entrega = cancelada antes da entrega.
  Sem consulta ao ML, a categoria é deduzida pelo texto da planilha. A busca automática consulta sozinha os
  cancelamentos dos últimos ~2 meses e reconsulta reclamações/devoluções ainda abertas.
- Pedido em pacote: valores do pacote rateados entre os produtos pelo preço.
- Venda sem custo cadastrado: fica fora do lucro e da margem até você cadastrar.
- Publicidade: o valor do mês é espalhado igualmente pelos dias. O valor da conta inteira é dividido entre
  os produtos pela receita de cada um no mês.
- Preço médio = receita ÷ unidades. TACoS = publicidade ÷ receita.
- Vendas vindas da API: receita = preço × unidades; tarifa = comissão do ML; frete = custo do envio cobrado
  do vendedor. Bônus e reembolsos parciais não vêm pela API.

## Cópias de segurança
Na separação por conta (dezembro de 2026), cada tabela foi copiada para `backup_antes_contas_<tabela>`
no próprio banco. Podem ser apagadas no Neon depois de algumas semanas.
