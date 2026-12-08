"use client";
import { useState } from "react";

/** Lê um valor digitado no padrão brasileiro ("1.234,56", "12,5", "12.5"). NaN se não for número. */
export function lerNumero(s: string): number {
  const t = s.trim().replace(/\s|R\$|%/g, "");
  if (!t) return NaN;
  const n = t.includes(",") ? t.replace(/\./g, "").replace(",", ".") : t;
  return /^-?\d*\.?\d+$/.test(n) ? Number(n) : NaN;
}

/** Número para mostrar num campo de texto: 12.5 -> "12,50". */
export function paraCampo(x: number | null | undefined, casas = 2) {
  if (x === null || x === undefined || Number.isNaN(x)) return "";
  return x.toFixed(casas).replace(".", ",");
}

export function hojeISO() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function inicioDoMesISO() {
  return `${hojeISO().slice(0, 8)}01`;
}

const NOMES_MES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];

/** "2026-11" -> "novembro de 2026" */
export function nomeMes(m: string) {
  const [a, mes] = m.split("-");
  return `${NOMES_MES[Number(mes) - 1] ?? mes} de ${a}`;
}

/** Botão de remover em dois passos (sem janela de confirmação do navegador). */
export function BotaoRemover({ aoConfirmar, rotulo = "Remover", descricao }: { aoConfirmar: () => Promise<unknown> | void; rotulo?: string; descricao?: string }) {
  const [confirmando, setConfirmando] = useState(false);
  const [ocupado, setOcupado] = useState(false);
  if (!confirmando) {
    return (
      <button type="button" className="botao-leve perigo" onClick={() => setConfirmando(true)} aria-label={descricao ? `${rotulo}: ${descricao}` : rotulo}>
        {rotulo}
      </button>
    );
  }
  return (
    <span style={{ display: "inline-flex", gap: 4, alignItems: "center", whiteSpace: "nowrap" }}>
      <button
        type="button"
        className="botao-leve perigo"
        style={{ fontWeight: 800 }}
        disabled={ocupado}
        onClick={async () => {
          setOcupado(true);
          try {
            await aoConfirmar();
          } finally {
            setOcupado(false);
            setConfirmando(false);
          }
        }}
      >
        {ocupado ? "Removendo…" : "Confirmar"}
      </button>
      <button type="button" className="botao-leve" onClick={() => setConfirmando(false)}>Cancelar</button>
    </span>
  );
}

/** Mensagem de sucesso ou erro depois de salvar. */
export function Aviso({ msg }: { msg: { ok: boolean; texto: string } | null }) {
  if (!msg) return null;
  return msg.ok ? <div className="ok-msg" role="status">{msg.texto}</div> : <div className="erro" role="alert">{msg.texto}</div>;
}
