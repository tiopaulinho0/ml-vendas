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

/** Tempo decorrido legível: "12min", "5h 20min", "2 dias e 3h". */
export function tempoDecorrido(minutos: number | null | undefined) {
  if (vazio(minutos)) return "—";
  const m = Math.max(0, Math.floor(minutos));
  if (m < 1) return "menos de 1min";
  if (m < 60) return `${m}min`;
  const h = Math.floor(m / 60);
  if (h < 24) return m % 60 ? `${h}h ${m % 60}min` : `${h}h`;
  const d = Math.floor(h / 24);
  const resto = h % 24;
  return `${d} dia${d > 1 ? "s" : ""}${resto ? ` e ${resto}h` : ""}`;
}

/** "hoje às 14:02", "ontem às 09:10" ou "12/12 às 18:40" a partir de "2026-12-15T14:02" (horário de Brasília). */
export function quandoBR(isoDataHora: string | null | undefined, hojeIso: string) {
  if (!isoDataHora) return "—";
  const dia = isoDataHora.slice(0, 10);
  const hora = isoDataHora.slice(11, 16);
  const ontem = new Date(new Date(`${hojeIso.slice(0, 10)}T12:00:00`).getTime() - 86400000);
  const ontemIso = `${ontem.getFullYear()}-${String(ontem.getMonth() + 1).padStart(2, "0")}-${String(ontem.getDate()).padStart(2, "0")}`;
  const quando = dia === hojeIso.slice(0, 10) ? "hoje" : dia === ontemIso ? "ontem" : diaMes(dia);
  return hora ? `${quando} às ${hora}` : quando;
}
