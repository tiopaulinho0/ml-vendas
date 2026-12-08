"use client";
import { ATALHOS, intervalo, usePeriodo } from "@/lib/periodo";

/** Atalhos de período + datas personalizadas. O período vale para todas as telas. */
export default function SeletorPeriodo() {
  const { periodo, mudar } = usePeriodo();
  return (
    <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
      <div className="seg" role="group" aria-label="Período">
        {ATALHOS.map((a) => (
          <button key={a.id} type="button" className={periodo.atalho === a.id ? "on" : ""} aria-pressed={periodo.atalho === a.id}
            onClick={() => mudar({ atalho: a.id, ...intervalo(a.id) })}>
            {a.nome}
          </button>
        ))}
      </div>
      <div className="datas">
        <label>
          <span className="sr">De </span>
          <input type="date" aria-label="Data inicial" value={periodo.inicio} max={periodo.fim}
            onChange={(e) => e.target.value && mudar({ atalho: "personalizado", inicio: e.target.value, fim: periodo.fim })} />
        </label>
        até
        <label>
          <input type="date" aria-label="Data final" value={periodo.fim} min={periodo.inicio}
            onChange={(e) => e.target.value && mudar({ atalho: "personalizado", inicio: periodo.inicio, fim: e.target.value })} />
        </label>
      </div>
    </div>
  );
}
