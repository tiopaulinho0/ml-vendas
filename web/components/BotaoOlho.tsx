"use client";
import { IconeOlho, IconeOlhoFechado } from "@/components/Icones";
import { useValores } from "@/lib/privacidade";

/** Botão discreto que mostra/esconde os valores em dinheiro. */
export default function BotaoOlho() {
  const { oculto, alternar } = useValores();
  const rotulo = oculto ? "Mostrar valores" : "Ocultar valores";
  return (
    <button type="button" className={`olho${oculto ? " on" : ""}`} onClick={alternar} aria-pressed={oculto} aria-label={rotulo} title={rotulo}>
      {oculto ? <IconeOlhoFechado tam={18} /> : <IconeOlho tam={18} />}
    </button>
  );
}
