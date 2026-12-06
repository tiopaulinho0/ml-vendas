# Vendas Mercado Livre

Painel web com login. Roda de graça na nuvem (Streamlit Community Cloud + banco Postgres no Neon)
ou no seu computador.

## Publicar na nuvem (grátis)

### 1. Banco de dados (Neon)
1. Crie uma conta em https://neon.tech e um projeto novo.
2. Copie a **connection string** (começa com `postgresql://...`). Guarde, você vai colar no passo 3.
   As tabelas são criadas sozinhas na primeira execução.

### 2. Código no GitHub
1. Crie um repositório **privado** no GitHub e envie o conteúdo desta pasta.
2. Confira que `.streamlit/secrets.toml` e `vendas.db` **não** foram enviados (o `.gitignore` já impede).

### 3. Streamlit Community Cloud
1. Entre em https://share.streamlit.io com sua conta do GitHub e clique em **Create app**.
2. Escolha o repositório, a branch e o arquivo principal `app.py`.
3. Em **Advanced settings → Secrets**, cole (trocando pelos seus dados):
   ```
   DATABASE_URL = "postgresql://USUARIO:SENHA@HOST/BANCO?sslmode=require"

   [usuarios]              # uma linha por pessoa: nome = "senha"
   paulo = "uma senha longa"
   maria = "outra senha longa"

   [mercadolivre]          # opcional: só para buscar vendas pela API
   app_id = "número da aplicação no DevCenter"
   client_secret = "client secret da aplicação"
   redirect_uri = "https://algum-nome.streamlit.app"   # idêntico ao cadastrado no DevCenter
   ```
4. Clique em **Deploy**. O endereço do app será `https://algum-nome.streamlit.app`.

Confira no rodapé do menu lateral: deve aparecer **Banco: nuvem (Postgres)**. Se aparecer
"arquivo local", o `DATABASE_URL` não foi lido e seus dados seriam perdidos a cada reinício.

### Observações do plano gratuito
- O app "dorme" se ficar sem uso e acorda com um clique. O banco do Neon também pode levar alguns
  segundos para acordar no primeiro acesso.
- Recarregar a página (F5) pede o login de novo.
- Após 5 senhas erradas em 15 minutos, o login é bloqueado por 15 minutos.
- Use uma senha longa e única. Quem tiver o endereço do app vê a tela de login, e só ela.
- Para dar acesso a alguém, acrescente uma linha em `[usuarios]` nos Secrets; para tirar, apague a linha
  (a pessoa é desconectada na próxima vez que mexer no painel). O formato antigo `[login]` continua valendo.

## Rodar no seu computador (opcional)
```
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # edite usuário e senha; apague DATABASE_URL para usar SQLite
streamlit run app.py
```
Sem `DATABASE_URL`, usa o arquivo `vendas.db` (faça backup dele).

## Fluxo de uso
1. **Importar vendas**: envie o Excel do ML (pode reenviar períodos já importados, não duplica).
2. **Mercado Livre** (opcional): conecte a conta uma vez e use **Buscar vendas** para trazer pedidos novos
   pela API, sem baixar o Excel. Esses valores são estimativas até o Excel do mês ser importado.
3. **Custos → Custo dos produtos**: preencha o custo dos SKUs marcados em vermelho.
4. **Custos → Publicidade**: lance o gasto do mês com Product Ads (conta inteira ou por SKU).
5. **Custos → Imposto**: cadastre a alíquota que você paga sobre o faturamento (ex.: DAS do Simples).
6. **Relatórios** e **Ranking de produtos**: escolha período, agrupamento e produtos. Baixe em Excel se quiser.
7. **Calculadora de preço**: preço mínimo para a margem desejada e simulação de quanto sobra em cada preço.

## Busca automática diária (GitHub Actions)
Todo dia às 06:17 (Brasília) o GitHub roda `buscar_vendas.py`, que traz os pedidos dos últimos 7 dias
pela API e grava no banco. Para funcionar:
1. Conecte o painel ao Mercado Livre uma vez (menu **Mercado Livre**).
2. No GitHub: **Settings → Secrets and variables → Actions → New repository secret**, crie os 4 secrets:
   `DATABASE_URL`, `ML_APP_ID`, `ML_CLIENT_SECRET`, `ML_REDIRECT_URI` (os mesmos valores dos Secrets do Streamlit).
3. Para testar na hora: aba **Actions → Buscar vendas do Mercado Livre → Run workflow**.

O GitHub pausa agendamentos de repositórios sem nenhuma alteração por 60 dias; se isso acontecer,
basta reativar em **Actions**.

## Regras de cálculo
- Líquido = coluna "Total (BRL)" do ML (já com tarifa, frete, bônus e reembolsos).
- Lucro = Líquido − custo unitário vigente na data da venda × unidades − imposto.
- Imposto = receita × alíquota vigente na data da venda (vendas canceladas não pagam).
- Venda cancelada/devolvida: sem custo de mercadoria (volta ao estoque); prejuízo de frete aparece em "Perdas em canceladas".
- Pedido em pacote: valores do pacote rateados entre os produtos pelo preço.
- Venda sem custo cadastrado: fica fora do lucro e da margem até você cadastrar.
- Publicidade: o valor do mês é espalhado igualmente pelos dias. O valor da conta inteira é dividido entre os
  produtos pela receita de cada um no mês. Lucro = lucro antes da publicidade − publicidade.
- Preço médio = receita ÷ unidades. TACoS = publicidade ÷ receita.
- Vendas vindas da API: receita = preço × unidades; tarifa = comissão do ML; frete = custo do envio cobrado
  do vendedor. Impostos, bônus e reembolsos parciais não vêm pela API. Ao importar o Excel, ele substitui
  essas vendas pelos valores exatos.
