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

await page.getByRole("link", { name: /Custos/ }).first().click();
await page.getByRole("heading", { name: "Custos e impostos" }).waitFor();
await page.screenshot({ path: `${OUT}/6-custos-em-breve.png` });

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
await cel.screenshot({ path: `${OUT}/7-celular-visao-geral.png`, fullPage: true });
await cel.goto(`${SITE}/produtos`);
await esperarDados(cel);
await cel.screenshot({ path: `${OUT}/8-celular-produtos.png`, fullPage: true });

await browser.close();
const relevantes = erros.filter((e) => !/favicon/i.test(e) && !/status of 401/.test(e));
if (relevantes.length) {
  console.error("Erros no navegador:\n" + relevantes.join("\n"));
  process.exit(1);
}
console.log("Fotos salvas em", OUT);
