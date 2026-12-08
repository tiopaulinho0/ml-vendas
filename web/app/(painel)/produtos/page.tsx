"use client";
import { useState } from "react";
import SeletorPeriodo from "@/components/Periodo";
import { Carregando, Erro, Foto, useDados } from "@/components/Estados";
import { api, type ItemRanking } from "@/lib/api";
import { brl, dataBR, num, pct } from "@/lib/formato";
import { usePeriodo } from "@/lib/periodo";

const CRITERIOS = [
  { id: "lucro", nome: "Maior lucro", destaque: "Lucro total", campo: "lucro" },
  { id: "margem", nome: "Maior margem", destaque: "Margem média", campo: "margem" },
  { id: "unidades", nome: "Mais vendidos", destaque: "Unidades vendidas", campo: "unidades" },
  { id: "receita", nome: "Maior receita", destaque: "Receita total", campo: "receita" },
] as const;

type Coluna = { chave: keyof ItemRanking; nome: string; fmt: (x: ItemRanking) => string; classe?: (x: ItemRanking) => string };
const COLUNAS: Coluna[] = [
  { chave: "unidades", nome: "Unid.", fmt: (x) => num(x.unidades) },
  { chave: "preco_medio", nome: "Preço médio", fmt: (x) => brl(x.preco_medio) },
  { chave: "receita", nome: "Receita", fmt: (x) => brl(x.receita) },
  { chave: "publicidade", nome: "Anúncios", fmt: (x) => brl(x.publicidade) },
  { chave: "lucro", nome: "Lucro", fmt: (x) => brl(x.lucro), classe: (x) => (x.lucro < 0 ? "neg" : "") },
  { chave: "margem", nome: "Margem", fmt: (x) => pct(x.margem), classe: (x) => ((x.margem ?? 0) < 0 ? "neg" : "") },
];

function baixarCsv(itens: ItemRanking[], nome: string) {
  const cab = ["Posição", "SKU", "Produto", "Curva ABC", "Unidades", "Preço médio", "Receita", "Anúncios", "Lucro", "Margem %", "Participação %"];
  const n = (x: number | null) => (x === null || x === undefined ? "" : String(x).replace(".", ","));
  const linhas = itens.map((x) => [x.posicao, x.sku, (x.nome ?? "").replace(/;/g, ","), x.curva, x.unidades, n(x.preco_medio), n(x.receita),
    n(x.publicidade), n(x.lucro), n(x.margem), n(x.participacao)].join(";"));
  const blob = new Blob(["﻿" + [cab.join(";"), ...linhas].join("\n")], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = nome;
  a.click();
  URL.revokeObjectURL(a.href);
}

export default function Produtos() {
  const { periodo } = usePeriodo();
  const [criterio, setCriterio] = useState<(typeof CRITERIOS)[number]["id"]>("lucro");
  const [r, erro, carregando, recarregar] = useDados(
    () => api.ranking({ inicio: periodo.inicio, fim: periodo.fim, criterio }),
    [periodo.inicio, periodo.fim, criterio],
  );
  const c = CRITERIOS.find((x) => x.id === criterio)!;
  const t = r?.totais ?? {};
  const valorDestaque =
    criterio === "lucro" ? brl(t.lucro_final) : criterio === "margem" ? pct(t.margem) : criterio === "unidades" ? num(t.unidades) : brl(t.receita);
  const subDestaque =
    criterio === "lucro" ? "depois de custos, tarifas, frete, imposto e anúncios"
      : criterio === "margem" ? "só produtos com custo cadastrado"
      : criterio === "unidades" ? `${num(t.vendas)} vendas efetivas` : `preço médio de ${brl(t.preco_medio)}`;
  const abc = r?.curva_abc ?? { A: 0, B: 0, C: 0 };
  const totalAbc = abc.A + abc.B + abc.C || 1;

  return (
    <>
      <header className="topo">
        <div>
          <h1>Ranking de produtos</h1>
          <div className="sub">{dataBR(periodo.inicio)} a {dataBR(periodo.fim)}{r && !r.vazio ? ` · ${r.itens.length} produtos` : ""}</div>
        </div>
        <SeletorPeriodo />
      </header>

      <div style={{ display: "flex", flexWrap: "wrap", gap: 10, justifyContent: "space-between", alignItems: "center" }}>
        <div className="seg" role="group" aria-label="Ordenar por">
          {CRITERIOS.map((x) => (
            <button key={x.id} type="button" className={criterio === x.id ? "on" : ""} aria-pressed={criterio === x.id} onClick={() => setCriterio(x.id)}>{x.nome}</button>
          ))}
        </div>
        {r && !r.vazio ? (
          <button type="button" className="botao-sec" onClick={() => baixarCsv(r.itens, `ranking_${criterio}_${periodo.inicio}_${periodo.fim}.csv`)}>
            Baixar planilha (CSV)
          </button>
        ) : null}
      </div>

      {erro ? <Erro mensagem={erro} tentar={recarregar} /> : null}
      {carregando && !r ? <Carregando altura={300} /> : null}
      {r?.vazio ? <div className="cartao vazio">Sem vendas nesse período.</div> : null}

      {r && !r.vazio ? (
        <>
          <div className="linha">
            <div className="destaque" style={{ flex: "1 1 260px" }}>
              <div className="rot">{c.destaque}</div>
              <div className="val">{valorDestaque}</div>
              <div className="sub">{subDestaque}</div>
            </div>
            <div className="cartao" style={{ flex: "2 1 420px", display: "flex", flexDirection: "column", gap: 10 }}>
              <div style={{ fontSize: 13, fontWeight: 700 }}>Curva ABC por lucro</div>
              <div style={{ display: "flex", height: 12, borderRadius: 6, overflow: "hidden", gap: 2 }} aria-hidden="true">
                <div style={{ flex: abc.A / totalAbc, background: "var(--verde-escuro)" }} />
                <div style={{ flex: abc.B / totalAbc, background: "var(--azul-escuro)" }} />
                <div style={{ flex: abc.C / totalAbc, background: "#BDBDBD" }} />
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: "8px 18px", fontSize: 12, color: "#4A4A4A" }}>
                <span><b style={{ color: "var(--verde-escuro)" }}>A</b> · {abc.A} produto{abc.A === 1 ? "" : "s"} somam 80% do lucro</span>
                <span><b style={{ color: "var(--azul-escuro)" }}>B</b> · {abc.B} nos próximos 15%</span>
                <span><b>C</b> · {abc.C} nos últimos 5% ou sem lucro</span>
              </div>
            </div>
          </div>

          <section className="cartao" style={{ padding: "6px 8px 10px", opacity: carregando ? 0.6 : 1 }}>
            <div className="tabela-caixa">
              <table className="tb" style={{ minWidth: 780 }}>
                <thead>
                  <tr>
                    <th>#</th><th>Produto</th>
                    {COLUNAS.map((col) => <th key={col.chave} className="n">{col.nome}</th>)}
                    <th>Participação</th>
                  </tr>
                </thead>
                <tbody>
                  {r.itens.map((x) => (
                    <tr key={x.sku}>
                      <td><span className={`pos ${x.curva}`}>{x.posicao}º</span></td>
                      <td>
                        <div className="produto"><Foto url={x.foto} sku={x.sku} />
                          <div><b>{x.nome ?? x.sku}</b><small>{x.sku}{x.sem_custo ? <span className="aviso-sku"> · sem custo</span> : null}</small></div>
                        </div>
                      </td>
                      {COLUNAS.map((col) => (
                        <td key={col.chave} className={`n ${col.classe?.(x) ?? ""} ${col.chave === c.campo ? "forte" : ""}`}>{col.fmt(x)}</td>
                      ))}
                      <td>
                        <div className="part"><div className="trilho"><i style={{ width: `${Math.min(100, Math.max(0, x.participacao))}%` }} /></div>
                          <span style={{ fontSize: 12, color: "#4A4A4A" }}>{pct(x.participacao)}</span></div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          {criterio === "margem" ? <div style={{ fontSize: 12, color: "var(--texto-3)" }}>No ranking por margem entram só os produtos com custo cadastrado.</div> : null}
        </>
      ) : null}
    </>
  );
}
