// Abre o site num navegador, faz login com o usuário de demonstração e fotografa as telas.
// Roda no GitHub Actions (workflow "Site: compilar e fotografar"). Falha se a página der erro.
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";

const SITE = process.env.SITE_URL || "http://localhost:3000";
const OUT = process.env.FOTOS_DIR || "fotos";
mkdirSync(OUT, { recursive: true });

const erros = [];
const browser = await chromium.launch();

async function abrir(viewport) {
  const ctx = await browser.newContext({ viewport, locale: "pt-BR", timezoneId: "America/Sao_Paulo", deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => erros.push(`[erro na página] ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") erros.push(`[console] ${m.text()}`); });
  return page;
}

async function esperarDados(page) {
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(600);
}

// ---------- computador
const page = await abrir({ width: 1440, height: 900 });
await page.goto(`${SITE}/`);
await page.waitForURL("**/login");
await page.screenshot({ path: `${OUT}/0-login.png` });

// senha errada mostra aviso
await page.getByLabel("Usuário").fill("demo");
await page.getByLabel("Senha").fill("errada");
await page.getByRole("button", { name: "Entrar" }).click();
await page.getByRole("alert").waitFor();

await page.getByLabel("Senha").fill("demo123");
await page.getByRole("button", { name: "Entrar" }).click();
await page.waitForURL(`${SITE}/`);
await page.getByRole("button", { name: "Mês passado" }).click();
await page.getByText("Para onde foi o dinheiro").waitFor();
await esperarDados(page);
await page.screenshot({ path: `${OUT}/1-visao-geral.png`, fullPage: true });

// olhinho: esconde os valores em dinheiro e volta a mostrar
await page.getByRole("button", { name: "Ocultar valores" }).click();
await page.screenshot({ path: `${OUT}/1b-visao-geral-oculta.png`, fullPage: false });
await page.getByRole("button", { name: "Mostrar valores" }).click();

await page.getByRole("button", { name: "Semana" }).click();
await esperarDados(page);
await page.locator(".coluna").nth(2).hover();
await page.screenshot({ path: `${OUT}/2-visao-geral-semana.png`, fullPage: false });

await page.getByRole("link", { name: "Produtos" }).first().click();
await page.getByRole("heading", { name: "Ranking de produtos" }).waitFor();
await esperarDados(page);
await page.screenshot({ path: `${OUT}/3-produtos-lucro.png`, fullPage: true });
await page.getByRole("button", { name: "Mais vendidos" }).click();
await esperarDados(page);
await page.screenshot({ path: `${OUT}/4-produtos-vendidos.png`, fullPage: true });

await page.getByRole("link", { name: /Calculadora/ }).first().click();
await page.getByRole("heading", { name: "Calculadora de preço" }).waitFor();
await esperarDados(page);
await page.locator("select").first().selectOption({ index: 1 });
await esperarDados(page);
await page.screenshot({ path: `${OUT}/5-calculadora.png`, fullPage: true });

// ---------- custos
await page.getByRole("link", { name: /Custos/ }).first().click();
await page.getByRole("heading", { name: "Custos e impostos" }).waitFor();
await page.getByRole("heading", { name: "Custo dos produtos" }).waitFor();
await esperarDados(page);
await page.screenshot({ path: `${OUT}/6-custos.png`, fullPage: true });
// cadastra o custo do produto que está sem custo
await page.getByLabel("Custo unitário de MEIA-CORRIDA").fill("12,50");
await page.getByRole("button", { name: "Salvar custos" }).click();
await page.getByText("1 custo salvo").waitFor();
await page.getByText("Todas as vendas têm custo cadastrado").waitFor();
// muda o custo de um produto a partir de hoje (gaveta)
await page.getByRole("button", { name: "Alterar custo de BONE-PRETO" }).click();
await page.getByRole("dialog").getByText(/O novo custo vale para/).waitFor();
await page.getByRole("dialog").getByLabel("Novo custo unitário (R$)").fill("22,00");
await page.screenshot({ path: `${OUT}/7-custos-gaveta.png` });
await page.getByRole("button", { name: "Salvar custo" }).click();
await page.getByText("Custo de BONE-PRETO salvo").waitFor();

await page.getByRole("tab", { name: "Publicidade" }).click();
await page.getByRole("heading", { name: "Gasto real" }).waitFor();
await esperarDados(page);
await page.screenshot({ path: `${OUT}/8a-publicidade.png`, fullPage: true });
await page.getByRole("tab", { name: "Por campanha" }).click();
await page.screenshot({ path: `${OUT}/8b-publicidade-campanhas.png`, fullPage: false });
await page.getByRole("tab", { name: "Por variação" }).click();
await page.getByText("Valores estimados nas variações.").waitFor();
await page.getByLabel("Produto da calculadora").selectOption("BONE-PRETO");
await page.getByText("ACOS de equilíbrio", { exact: true }).waitFor();
await esperarDados(page);
await page.screenshot({ path: `${OUT}/8c-publicidade-variacoes-calculadora.png`, fullPage: true });
await page.getByRole("button", { name: /Lançar gasto à mão/ }).click();
await page.getByRole("heading", { name: "Lançamentos" }).waitFor();
await page.getByLabel("Valor do mês (R$)").fill("210");
await page.getByRole("button", { name: "Salvar publicidade" }).click();
await page.getByText(/Publicidade de .* salva/).waitFor();
await esperarDados(page);
await page.screenshot({ path: `${OUT}/8-custos-publicidade.png`, fullPage: true });

await page.getByRole("tab", { name: "Imposto" }).click();
await page.getByRole("heading", { name: "Histórico de alíquotas" }).waitFor();
await esperarDados(page);
await page.screenshot({ path: `${OUT}/9-custos-imposto.png`, fullPage: true });

// ---------- vendas
await page.getByRole("link", { name: "Vendas", exact: true }).click();
await page.getByRole("heading", { name: "Vendas", exact: true }).waitFor();
await page.locator("table.tb tbody tr").first().waitFor();
await esperarDados(page);
await page.screenshot({ path: `${OUT}/10-vendas.png`, fullPage: false });
await page.getByRole("button", { name: /^Canceladas/ }).click();
await esperarDados(page);
await page.getByRole("button", { name: "Importar planilha do ML" }).click();
await page.locator('input[type="file"]').setInputFiles(process.env.PLANILHA || "planilha.xlsx");
await page.getByText("Nada foi gravado ainda").waitFor();
await page.screenshot({ path: `${OUT}/11-vendas-importar.png`, fullPage: false });
await page.getByRole("button", { name: "Importar vendas" }).click();
await page.getByText("Importação concluída").waitFor();

// ---------- cancelamentos
await page.getByLabel("Menu principal").getByRole("link", { name: "Cancelamentos" }).click();
await page.getByRole("heading", { name: "Cancelamentos", exact: true }).waitFor();
await page.getByRole("heading", { name: "Motivos" }).waitFor();
await esperarDados(page);
await page.screenshot({ path: `${OUT}/12b-cancelamentos.png`, fullPage: true });
await page.getByRole("group", { name: "Filtrar por motivo" }).getByRole("button", { name: /Defeito no produto/ }).click();
await esperarDados(page);
await page.screenshot({ path: `${OUT}/12c-cancelamentos-defeito.png`, fullPage: true });

// ---------- integrações (no teste, o servidor não tem a aplicação do Mercado Livre)
await page.getByRole("link", { name: /Integrações/ }).first().click();
await page.getByRole("heading", { name: "Mercado Livre" }).waitFor();
await esperarDados(page);
await page.screenshot({ path: `${OUT}/12-integracoes.png`, fullPage: true });

// ---------- celular
const cel = await abrir({ width: 390, height: 844 });
await cel.goto(`${SITE}/login`);
await cel.getByLabel("Usuário").fill("demo");
await cel.getByLabel("Senha").fill("demo123");
await cel.getByRole("button", { name: "Entrar" }).click();
await cel.waitForURL(`${SITE}/`);
await cel.getByRole("button", { name: "Mês passado" }).click();
await cel.getByText("Para onde foi o dinheiro").waitFor();
await esperarDados(cel);
await cel.screenshot({ path: `${OUT}/13-celular-visao-geral.png`, fullPage: true });
await cel.goto(`${SITE}/produtos`);
await esperarDados(cel);
await cel.screenshot({ path: `${OUT}/14-celular-produtos.png`, fullPage: true });
await cel.goto(`${SITE}/vendas`);
await cel.locator("table.tb tbody tr").first().waitFor();
await esperarDados(cel);
await cel.screenshot({ path: `${OUT}/15-celular-vendas.png`, fullPage: false });
await cel.goto(`${SITE}/custos`);
await esperarDados(cel);
await cel.getByRole("button", { name: "Alterar custo de BONE-PRETO" }).click();
await cel.getByRole("dialog").getByText(/O novo custo vale para/).waitFor();
await cel.screenshot({ path: `${OUT}/16-celular-custos-gaveta.png`, fullPage: false });

await browser.close();
const relevantes = erros.filter((e) => !/favicon/i.test(e) && !/status of 401/.test(e));
if (relevantes.length) {
  console.error("Erros no navegador:\n" + relevantes.join("\n"));
  process.exit(1);
}
console.log("Fotos salvas em", OUT);
