"use client";
import { useState } from "react";
import { diaMes, num, pct } from "@/lib/formato";
import { useValores } from "@/lib/privacidade";
import type { Resumo } from "@/lib/api";

type Ponto = NonNullable<Resumo["serie"]>[number];

/** Escala "redonda" para o eixo: 1.500, 2.000, 5.000... */
function topo(max: number) {
  if (max <= 0) return 100;
  const base = Math.pow(10, Math.floor(Math.log10(max)));
  for (const m of [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (m * base >= max) return m * base;
  return 10 * base;
}

/** Barras de receita e lucro por período, com dica ao passar o mouse ou tocar. */
export function GraficoReceitaLucro({ serie, agrupar }: { serie: Ponto[]; agrupar: string }) {
  const [foco, setFoco] = useState<number | null>(null);
  const { brl, compacto } = useValores();
  const max = topo(Math.max(...serie.map((p) => Math.max(p.receita, p.lucro)), 0));
  const alt = (v: number) => `${Math.max(v > 0 ? 2 : 0, (v / max) * 100)}%`;
  const passo = Math.max(1, Math.ceil(serie.length / 6));
  const rotulo = (p: Ponto) => (agrupar === "mes" ? p.rotulo : diaMes(p.inicio));
  return (
    <>
      <div className="grafico">
        <div className="eixo" aria-hidden="true">
          {[1, 0.75, 0.5, 0.25, 0].map((f) => <span key={f}>{compacto(max * f)}</span>)}
        </div>
        <div className="barras" role="img"
          aria-label={`Receita e lucro por ${agrupar === "mes" ? "mês" : agrupar === "semana" ? "semana" : "dia"}: ${serie.length} períodos`}>
          {serie.map((p, i) => (
            <div key={p.inicio} className="coluna" onMouseEnter={() => setFoco(i)} onMouseLeave={() => setFoco(null)}
              onClick={() => setFoco(foco === i ? null : i)}>
              <div className="b rec" style={{ height: alt(p.receita) }} />
              <div className={`b ${p.lucro < 0 ? "neg" : "luc"}`} style={{ height: p.lucro < 0 ? "3px" : alt(p.lucro) }} />
              {foco === i ? (
                <div className="dica">
                  <b>{p.rotulo}</b><br />Receita {brl(p.receita)}<br />Lucro {brl(p.lucro)}<br />{num(p.vendas)} vendas
                </div>
              ) : null}
            </div>
          ))}
        </div>
      </div>
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11, color: "var(--texto-3)", margin: "6px 0 0 54px", gap: 6 }}>
        {serie.filter((_, i) => i % passo === 0).map((p) => <span key={p.inicio}>{rotulo(p)}</span>)}
      </div>
    </>
  );
}

const COR: Record<string, string> = {
  receita: "linear-gradient(90deg,#3483FA,#8DBBFF)",
  lucro: "linear-gradient(90deg,#00A650,#7BD9A2)",
};

/** "Para onde foi o dinheiro": de cada R$ 100 vendidos, quanto foi para cada custo e quanto sobrou. */
export function Cascata({ itens }: { itens: NonNullable<Resumo["cascata"]> }) {
  const { brl } = useValores();
  return (
    <div className="cascata">
      {itens.map((c) => {
        const forte = c.chave === "receita" || c.chave === "lucro";
        const largura = Math.min(100, Math.max(0, Math.abs(c.pct ?? 0)));
        const cor = c.chave === "lucro" && c.valor < 0 ? "linear-gradient(90deg,#C62828,#F3A7A7)"
          : COR[c.chave] ?? "linear-gradient(90deg,#AEB9CF,#DCE3F0)";
        return (
          <div key={c.chave}>
            <div className="lin">
              <span style={forte ? { fontWeight: 700 } : { color: "#2E2E2E" }}>{c.rotulo}</span>
              <span style={forte ? { fontWeight: 700, whiteSpace: "nowrap" } : { whiteSpace: "nowrap" }}>
                {brl(c.valor)} <span style={{ color: "var(--texto-3)", fontWeight: 500 }}>· {pct(Math.abs(c.pct ?? 0))}</span>
              </span>
            </div>
            <div className="trilho"><i style={{ width: `${largura}%`, background: cor }} /></div>
          </div>
        );
      })}
    </div>
  );
}
