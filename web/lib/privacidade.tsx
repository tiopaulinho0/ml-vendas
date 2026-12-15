"use client";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { brl, compactoBR } from "@/lib/formato";

// Modo "olhinho": esconde os valores em dinheiro (para mostrar a tela sem expor faturamento).
// A escolha fica guardada no navegador e vale nas próximas visitas.
const CHAVE = "duo:ocultar-valores";
export const MASCARA = "R$ ••••";

type Ctx = { oculto: boolean; alternar: () => void };
const Contexto = createContext<Ctx>({ oculto: false, alternar: () => {} });

export function PrivacidadeProvider({ children }: { children: ReactNode }) {
  const [oculto, setOculto] = useState(false);
  useEffect(() => {
    try {
      setOculto(localStorage.getItem(CHAVE) === "1");
    } catch {}
  }, []);
  const alternar = useCallback(() => {
    setOculto((o) => {
      try {
        localStorage.setItem(CHAVE, o ? "0" : "1");
      } catch {}
      return !o;
    });
  }, []);
  return <Contexto.Provider value={{ oculto, alternar }}>{children}</Contexto.Provider>;
}

/** Formatadores de dinheiro que respeitam o olhinho. */
export function useValores() {
  const { oculto, alternar } = useContext(Contexto);
  return {
    oculto,
    alternar,
    brl: (x: number | null | undefined) => (oculto && x !== null && x !== undefined && !Number.isNaN(x) ? MASCARA : brl(x)),
    compacto: (x: number) => (oculto ? "••••" : compactoBR(x)),
  };
}
