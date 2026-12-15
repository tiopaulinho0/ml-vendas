"use client";
import Link from "next/link";
import { useState } from "react";
import SeletorPeriodo from "@/components/Periodo";
import SemVendas from "@/components/SemVendas";
import BotaoOlho from "@/components/BotaoOlho";
import { Cascata, GraficoReceitaLucro } from "@/components/Graficos";
import { Carregando, Erro, Foto, useDados } from "@/components/Estados";
import { IconeAlerta, IconeInfo, IconeVolta } from "@/components/Icones";
import { api, type Alerta, type Indicador } from "@/lib/api";
import { dataBR, num, pct, variacao } from "@/lib/formato";
import { useValores } from "@/lib/privacidade";
import { usePeriodo } from "@/lib/periodo";

const AGRUPAR = [
  { id: "dia", nome: "Dia" },
  { id: "semana", nome: "Semana" },
  { id: "mes", nome: "Mês" },
];

function Kpi({ rotulo, ind, formato, pontos, sub }: { rotulo: string; ind?: Indicador; formato: (x: number | null) => string; pontos?: boolean; sub?: string }) {
  const v = variacao(ind?.variacao, pontos);
  return (
    <div className="cartao kpi">
      <div className="rot">{rotulo}</div>
      <div className="val">{formato(ind?.valor ?? null)}</div>
      <div className="delta"><span className={v.tom}>{v.texto}</span>{ind?.variacao !== null && ind?.variacao !== undefined ? <span style={{ color: "var(--texto-3)" }}>vs. período anterior</span> : null}</div>
      {sub ? <div className="sub">{sub}</div> : null}
    </div>
  );
}

function CartaoAlerta({ a }: { a: Alerta }) {
  const { brl } = useValores();
  if (a.tipo === "margem_baixa")
    return (
      <div className="alerta alto"><IconeAlerta cor="#C62828" tam={20} />
        <div><b>{a.sku} com margem de {pct(a.margem)}</b><br /><span>{num(a.unidades)} unidades vendidas, {brl(a.lucro)} de lucro. Vale rever preço, custo ou frete.</span></div>
      </div>
    );
  if (a.tipo === "sem_custo")
    return (
      <div className="alerta medio"><IconeInfo cor="#8A6100" tam={20} />
        <div><b>{a.quantidade} produto{a.quantidade > 1 ? "s" : ""} sem custo cadastrado</b><br /><span>As vendas deles ficam fora do lucro.</span>{" "}
          <Link className="link" href="/custos">Cadastrar</Link></div>
      </div>
    );
  return (
    <div className="alerta info"><IconeVolta cor="#2968C8" tam={20} />
      <div><b>{a.quantidade} venda{a.quantidade > 1 ? "s" : ""} cancelada{a.quantidade > 1 ? "s" : ""} ou devolvida{a.quantidade > 1 ? "s" : ""}</b><br />
        <span>{pct(a.taxa)} dos pedidos{a.taxa_anterior !== null ? ` (período anterior: ${pct(a.taxa_anterior)})` : ""}. <Link className="link" href="/canceladas">Ver motivos e valores</Link></span></div>
    </div>
  );
}

export default function VisaoGeral() {
  const { periodo } = usePeriodo();
  const { brl } = useValores();
  const [agrupar, setAgrupar] = useState("dia");
  const p = { inicio: periodo.inicio, fim: periodo.fim };
  const [r, erro, carregando, recarregar] = useDados(() => api.resumo({ ...p, agrupar }), [p.inicio, p.fim, agrupar]);
  const [alertas] = useDados(() => api.alertas(p), [p.inicio, p.fim]);
  const [top] = useDados(() => api.ranking({ ...p, criterio: "lucro" }), [p.inicio, p.fim]);

  const t = r?.totais ?? {};
  const ind = r?.indicadores;
  return (
    <>
      <header className="topo">
        <div>
          <h1>Visão geral</h1>
          <div className="sub">
            {r ? (r.periodo.inicio === r.periodo.fim
              ? <>{dataBR(r.periodo.inicio)} · comparado com {dataBR(r.periodo.anterior_inicio)}</>
              : <>{dataBR(r.periodo.inicio)} a {dataBR(r.periodo.fim)} · comparado com {dataBR(r.periodo.anterior_inicio)} a {dataBR(r.periodo.anterior_fim)}</>) : "Carregando…"}
          </div>
        </div>
        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <BotaoOlho />
          <SeletorPeriodo />
        </div>
      </header>

      <SemVendas />

      {erro ? <Erro mensagem={erro} tentar={recarregar} /> : null}
      {carregando && !r ? <Carregando altura={150} /> : null}
      {r?.vazio ? <div className="cartao vazio">Sem vendas nesse período. Escolha outro período acima.</div> : null}

      {r && !r.vazio && ind ? (
        <>
          <section className="kpis" aria-label="Indicadores" style={{ opacity: carregando ? 0.6 : 1 }}>
            <Kpi rotulo="Receita" ind={ind.receita} formato={brl} sub={`${num(t.unidades)} unidades · preço médio ${brl(t.preco_medio)}`} />
            <Kpi rotulo="Lucro" ind={ind.lucro} formato={brl} sub="depois de custos, tarifas, frete, imposto e anúncios" />
            <Kpi rotulo="Margem" ind={ind.margem} formato={pct} pontos sub="lucro ÷ receita das vendas com custo" />
            <Kpi rotulo="Vendas" ind={ind.vendas} formato={num} sub={`${num(t.canceladas)} canceladas ou devolvidas`} />
          </section>

          <div className="linha">
            <section className="cartao col-2">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                <h2>Receita e lucro</h2>
                <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
                  <div className="legenda"><span><i className="quad" style={{ background: "#3483FA" }} />Receita</span><span><i className="quad" style={{ background: "#00A650" }} />Lucro</span></div>
                  <div className="seg" role="group" aria-label="Agrupar por">
                    {AGRUPAR.map((g) => (
                      <button key={g.id} type="button" className={agrupar === g.id ? "on" : ""} aria-pressed={agrupar === g.id} onClick={() => setAgrupar(g.id)}>{g.nome}</button>
                    ))}
                  </div>
                </div>
              </div>
              {r.serie && r.serie.length ? <GraficoReceitaLucro serie={r.serie} agrupar={agrupar} /> : null}
            </section>
            <section className="cartao col-1">
              <h2>Para onde foi o dinheiro</h2>
              <div style={{ fontSize: 12, color: "var(--texto-3)", marginTop: 4 }}>De cada R$ 100 vendidos</div>
              {r.cascata ? <Cascata itens={r.cascata} /> : null}
            </section>
          </div>

          <div className="linha">
            <section className="cartao col-2">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 10 }}>
                <h2>Produtos que mais deram lucro</h2>
                <Link href="/produtos" className="link" style={{ fontSize: 13 }}>Ver ranking completo →</Link>
              </div>
              <div className="tabela-caixa" style={{ marginTop: 8 }}>
                <table className="tb" style={{ minWidth: 520 }}>
                  <thead><tr><th>Produto</th><th className="n">Unid.</th><th className="n">Receita</th><th className="n">Lucro</th><th className="n">Margem</th></tr></thead>
                  <tbody>
                    {(top?.itens ?? []).slice(0, 5).map((x) => (
                      <tr key={x.sku}>
                        <td><div className="produto"><Foto url={x.foto} sku={x.sku} /><div><b>{x.nome ?? x.sku}</b><small>{x.sku}</small></div></div></td>
                        <td className="n">{num(x.unidades)}</td>
                        <td className="n">{brl(x.receita)}</td>
                        <td className={`n forte${x.lucro < 0 ? " neg" : ""}`}>{brl(x.lucro)}</td>
                        <td className="n">{pct(x.margem)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
            <section className="cartao col-1" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <h2>Pede sua atenção</h2>
              {alertas && alertas.length ? alertas.map((a, i) => <CartaoAlerta key={i} a={a} />)
                : <div style={{ fontSize: 13, color: "var(--texto-3)" }}>Nada fora do normal nesse período.</div>}
            </section>
          </div>

          <section className="minis" aria-label="Outros números">
            {[
              ["Líquido recebido", brl(t.liquido)],
              ["Tarifas do ML", brl(t.tarifa_venda)],
              ["Frete", brl(t.frete)],
              ["Custo dos produtos", brl(t.custo)],
              ["Imposto", brl(t.imposto)],
              ["Publicidade", brl(t.publicidade)],
              ["TACoS", pct(t.tacos)],
              ["Lucro por venda", brl(r.lucro_por_venda)],
            ].map(([rot, val]) => (
              <div key={rot} className="mini"><div className="rot">{rot}</div><div className="val">{val}</div></div>
            ))}
          </section>
        </>
      ) : null}
    </>
  );
}
