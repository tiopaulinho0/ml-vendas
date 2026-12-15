"use client";
// Período escolhido, o mesmo em todas as telas (fica salvo no navegador).

import { createContext, useContext, useState, type ReactNode } from "react";

export type Atalho = "hoje" | "7d" | "30d" | "mes" | "mes_passado" | "personalizado";
export type Periodo = { atalho: Atalho; inicio: string; fim: string };

export const ATALHOS: { id: Atalho; nome: string }[] = [
  { id: "hoje", nome: "Hoje" },
  { id: "7d", nome: "7 dias" },
  { id: "30d", nome: "30 dias" },
  { id: "mes", nome: "Este mês" },
  { id: "mes_passado", nome: "Mês passado" },
];

const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** Dia de hoje em Brasília (as vendas são gravadas no horário de Brasília), ao meio-dia. */
function hojeBrasilia(): Date {
  try {
    const p = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit", day: "2-digit" })
      .format(new Date())
      .split("-")
      .map(Number);
    return new Date(p[0], p[1] - 1, p[2], 12, 0, 0, 0);
  } catch {
    const h = new Date();
    h.setHours(12, 0, 0, 0);
    return h;
  }
}

export function intervalo(a: Atalho): { inicio: string; fim: string } {
  const h = hojeBrasilia();
  const menos = (n: number) => new Date(h.getTime() - n * 86400000);
  if (a === "hoje") return { inicio: iso(h), fim: iso(h) };
  if (a === "7d") return { inicio: iso(menos(6)), fim: iso(h) };
  if (a === "mes") return { inicio: iso(new Date(h.getFullYear(), h.getMonth(), 1)), fim: iso(h) };
  if (a === "mes_passado") {
    const fim = new Date(h.getFullYear(), h.getMonth(), 0);
    return { inicio: iso(new Date(fim.getFullYear(), fim.getMonth(), 1)), fim: iso(fim) };
  }
  return { inicio: iso(menos(29)), fim: iso(h) };
}

const CHAVE = "duo_periodo";
const padrao = (): Periodo => ({ atalho: "30d", ...intervalo("30d") });

const Ctx = createContext<{ periodo: Periodo; mudar: (p: Periodo) => void }>({ periodo: padrao(), mudar: () => {} });

/** Período salvo no navegador (lido já no primeiro desenho, para as telas não buscarem os dados duas vezes). */
function salvo(): Periodo {
  try {
    const s = JSON.parse(window.localStorage.getItem(CHAVE) || "null") as Periodo | null;
    if (s && s.atalho) {
      // atalhos são recalculados (ex.: "Hoje" vira o novo dia; "Este mês", o mês atual)
      return s.atalho === "personalizado" ? s : { atalho: s.atalho, ...intervalo(s.atalho) };
    }
  } catch {}
  return padrao();
}

export function PeriodoProvider({ children }: { children: ReactNode }) {
  // só é montado no navegador (o layout do painel espera conferir o login antes de desenhar)
  const [periodo, setPeriodo] = useState<Periodo>(() => (typeof window === "undefined" ? padrao() : salvo()));

  const mudar = (p: Periodo) => {
    setPeriodo(p);
    try {
      window.localStorage.setItem(CHAVE, JSON.stringify(p));
    } catch {}
  };

  return <Ctx.Provider value={{ periodo, mudar }}>{children}</Ctx.Provider>;
}

export const usePeriodo = () => useContext(Ctx);
