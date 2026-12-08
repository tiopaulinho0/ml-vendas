// Formatação no padrão brasileiro: R$ 1.234,56 · 12,3% · 1.315 · 17/11/2026

const moeda = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const inteiro = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });
const decimal1 = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const compacto = new Intl.NumberFormat("pt-BR", { notation: "compact", maximumFractionDigits: 1 });

const vazio = (x: number | null | undefined): x is null | undefined => x === null || x === undefined || Number.isNaN(x);

export function brl(x: number | null | undefined) {
  if (vazio(x)) return "—";
  // Intl usa espaço não separável entre R$ e o número; troca por espaço comum para alinhar melhor
  return moeda.format(x).replace(/ /g, " ");
}

export function num(x: number | null | undefined) {
  return vazio(x) ? "—" : inteiro.format(x);
}

export function pct(x: number | null | undefined) {
  return vazio(x) ? "—" : `${decimal1.format(x)}%`;
}

export function compactoBR(x: number) {
  return compacto.format(x);
}

export function dataBR(iso: string | null | undefined) {
  if (!iso) return "—";
  const [a, m, d] = iso.slice(0, 10).split("-");
  return `${d}/${m}/${a}`;
}

export function diaMes(iso: string) {
  const [, m, d] = iso.slice(0, 10).split("-");
  return `${d}/${m}`;
}

/** Variação vs. período anterior: texto e se é boa ou ruim (subir é bom). */
export function variacao(v: number | null | undefined, pontos = false): { texto: string; tom: "bom" | "ruim" | "neutro" } {
  if (vazio(v)) return { texto: "sem base de comparação", tom: "neutro" };
  if (Math.abs(v) < 0.05) return { texto: "= igual", tom: "neutro" };
  const seta = v > 0 ? "▲" : "▼";
  const valor = pontos ? `${decimal1.format(Math.abs(v))} p.p.` : `${decimal1.format(Math.abs(v))}%`;
  return { texto: `${seta} ${valor}`, tom: v > 0 ? "bom" : "ruim" };
}

/** "Atualizado hoje às 06:17" a partir de "06/12/2026 06:17 (automática)". */
export function textoAtualizado(s: string | null | undefined) {
  if (!s) return null;
  const m = s.match(/^(\d{2})\/(\d{2})\/(\d{4}) (\d{2}:\d{2})/);
  if (!m) return s;
  const [, d, mes, a, hora] = m;
  const dt = new Date(Number(a), Number(mes) - 1, Number(d));
  const hoje = new Date();
  hoje.setHours(0, 0, 0, 0);
  const dias = Math.round((hoje.getTime() - dt.getTime()) / 86400000);
  if (dias === 0) return `Atualizado hoje às ${hora}`;
  if (dias === 1) return `Atualizado ontem às ${hora}`;
  return `Atualizado em ${d}/${mes} às ${hora}`;
}
