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

   [login]
   usuario = "seu_usuario"
   senha = "uma senha longa"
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

## Rodar no seu computador (opcional)
```
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # edite usuário e senha; apague DATABASE_URL para usar SQLite
streamlit run app.py
```
Sem `DATABASE_URL`, usa o arquivo `vendas.db` (faça backup dele).

## Fluxo de uso
1. **Importar vendas**: envie o Excel do ML (pode reenviar períodos já importados, não duplica).
2. **Custos**: preencha o custo dos SKUs marcados em vermelho.
3. **Relatórios**: escolha período e agrupamento (diário, semanal, mensal). Baixe em Excel se quiser.

## Regras de cálculo
- Líquido = coluna "Total (BRL)" do ML (já com tarifa, frete, bônus e reembolsos).
- Lucro = Líquido − custo unitário vigente na data da venda × unidades.
- Venda cancelada/devolvida: sem custo de mercadoria (volta ao estoque); prejuízo de frete aparece em "Perdas em canceladas".
- Pedido em pacote: valores do pacote rateados entre os produtos pelo preço.
- Venda sem custo cadastrado: fica fora do lucro e da margem até você cadastrar.
