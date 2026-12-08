"use client";
import { useEffect, useState } from "react";
import SeletorPeriodo from "@/components/Periodo";
import { Carregando, Erro, Foto, useDados } from "@/components/Estados";
import { api, type LinhaCancelada } from "@/lib/api";
import { brl, dataBR, num, pct } from "@/lib/formato";
import { usePeriodo } from "@/lib/periodo";

const POR_PAGINA = 50;
const dataHora = (s: string) => `${dataBR(s)} ${s.slice(11, 16)}`;

function baixarCsv(linhas: LinhaCancelada[], nome: string) {
  const cab = ["Data", "Nº da venda", "Pacote", "SKU", "Produto", "Unidades", "Motivo", "Valor da venda", "Reembolsado",
    "Perdido", "Resultado ML", "Origem"];
  const n = (x: number | null) => (x === null || x === undefined ? "" : String(Math.round(x * 100) / 100).replace(".", ","));
  const t = (x: string | null) => (x ?? "").replace(/[;\n]/g, " ");
  const corpo = linhas.map((x) => [dataHora(x.data), x.venda, t(x.pacote), t(x.sku), t(x.nome), x.unidades, t(x.motivo),
    n(x.valor_venda), n(x.reembolsado), n(x.perdido), n(x.resultado), x.origem === "api" ? "API (estimativa)" : "Excel"].join(";"));
  const blob = new Blob(["﻿" + [cab.join(";"), ...corpo].join("\n")], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = nome;
  a.click();
  URL.revokeObjectURL(a.href);
}

export default function CanceladasPagina() {
  const { periodo } = usePeriodo();
  const [texto, setTexto] = useState("");
  const [busca, setBusca] = useState("");
  const [pagina, setPagina] = useState(0);
  useEffect(() => {
    const t = setTimeout(() => setBusca(texto.trim()), 350);
    return () => clearTimeout(t);
  }, [texto]);
  useEffect(() => setPagina(0), [periodo.inicio, periodo.fim, busca]);

  const [r, erro, carregando, recarregar] = useDados(
    () => api.canceladas({ inicio: periodo.inicio, fim: periodo.fim, busca }),
    [periodo.inicio, periodo.fim, busca],
  );
  const linhas = r?.linhas ?? [];
  const paginas = Math.max(1, Math.ceil(linhas.length / POR_PAGINA));
  const visiveis = linhas.slice(pagina * POR_PAGINA, (pagina + 1) * POR_PAGINA);
  const s = r?.resumo ?? {};
  const motivos = r?.motivos ?? [];
  const maxMotivo = Math.max(1, ...motivos.map((m) => m.quantidade));

  return (
    <>
      <header className="topo">
        <div>
          <h1>Cancelamentos</h1>
          <div className="sub">{dataBR(periodo.inicio)} a {dataBR(periodo.fim)} · vendas canceladas e devolvidas, com motivo e valores</div>
        </div>
        <SeletorPeriodo />
      </header>

      <div className="acoes" style={{ justifyContent: "space-between" }}>
        <input className="busca" type="search" placeholder="Buscar nº da venda, SKU, produto ou motivo" aria-label="Buscar cancelamento"
          value={texto} onChange={(e) => setTexto(e.target.value)} />
        {linhas.length ? (
          <button type="button" className="botao-sec" onClick={() => baixarCsv(linhas, `cancelamentos_${periodo.inicio}_${periodo.fim}.csv`)}>
            Baixar planilha (CSV)
          </button>
        ) : null}
      </div>

      {erro ? <Erro mensagem={erro} tentar={recarregar} /> : null}
      {carregando && !r ? <Carregando altura={360} /> : null}
      {r?.vazio ? <div className="cartao vazio">Nenhuma venda ainda. Importe a planilha de vendas do Mercado Livre ou conecte a conta em Integrações.</div> : null}

      {r && !r.vazio ? (
        <>
          <div className="minis">
            <div className="mini"><div className="rot">Pedidos cancelados</div><div className="val">{num(s.pedidos)}</div></div>
            <div className="mini"><div className="rot">Taxa de cancelamento</div><div className="val">{s.taxa === null || s.taxa === undefined ? "—" : pct(s.taxa)}</div></div>
            <div className="mini"><div className="rot">Valor das vendas</div><div className="val">{brl(s.valor_venda)}</div></div>
            <div className="mini"><div className="rot">Reembolsado ao comprador</div><div className="val">{brl(s.reembolsado)}</div></div>
            <div className="mini"><div className="rot">Perdido por você</div><div className={`val ${(s.perdido ?? 0) > 0 ? "neg" : ""}`}>{brl(s.perdido ? -s.perdido : 0)}</div></div>
          </div>
          <div className="texto-ajuda" style={{ fontSize: 12 }}>
            <b>Reembolsado</b> é o que o Mercado Livre devolveu ao comprador (não sai do seu bolso). <b>Perdido</b> é o prejuízo que ficou
            com você, como frete e tarifas não devolvidas, e já entra no lucro da Visão geral.
            {s.api ? <> {num(s.api)} linha{s.api === 1 ? " veio" : "s vieram"} da busca automática (<span className="chip api">API</span>): valores estimados até importar o Excel do mês.</> : null}
          </div>

          {motivos.length ? (
            <section className="cartao" style={{ opacity: carregando ? 0.6 : 1 }}>
              <h2 style={{ marginBottom: 12 }}>Motivos</h2>
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                {motivos.slice(0, 8).map((m) => (
                  <div key={m.motivo} style={{ display: "grid", gridTemplateColumns: "minmax(140px, 2fr) 3fr auto", gap: 12, alignItems: "center", fontSize: 13 }}>
                    <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={m.motivo}>{m.motivo}</span>
                    <div style={{ background: "rgba(17,17,17,0.06)", borderRadius: 999, height: 8 }} aria-hidden="true">
                      <div style={{ width: `${(m.quantidade / maxMotivo) * 100}%`, background: "#c62828", opacity: 0.75, borderRadius: 999, height: 8 }} />
                    </div>
                    <span style={{ whiteSpace: "nowrap", textAlign: "right" }}>
                      <b>{num(m.quantidade)}</b> pedido{m.quantidade === 1 ? "" : "s"} · perdido <span className={m.perdido > 0 ? "neg" : ""}>{brl(m.perdido ? -m.perdido : 0)}</span>
                    </span>
                  </div>
                ))}
              </div>
            </section>
          ) : null}

          <section className="cartao" style={{ padding: "6px 8px 10px", opacity: carregando ? 0.6 : 1 }}>
            {linhas.length ? (
              <div className="tabela-caixa">
                <table className="tb" style={{ minWidth: 980 }}>
                  <thead>
                    <tr>
                      <th>Data da venda</th><th>Venda</th><th>Produto</th><th className="n">Un.</th><th>Motivo</th>
                      <th className="n">Valor da venda</th><th className="n">Reembolsado</th><th className="n">Perdido</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visiveis.map((x) => (
                      <tr key={`${x.venda}-${x.sku}`}>
                        <td style={{ whiteSpace: "nowrap" }}>{dataHora(x.data)}</td>
                        <td style={{ whiteSpace: "nowrap" }}>
                          {x.venda}
                          {x.pacote ? <small style={{ display: "block", color: "var(--texto-3)" }}>pacote</small> : null}
                          {x.origem === "api" ? <small style={{ display: "block" }}><span className="chip api" title="Veio da busca automática: valores estimados">API</span></small> : null}
                        </td>
                        <td>
                          <div className="produto"><Foto url={x.foto} sku={x.sku} tam={32} />
                            <div style={{ maxWidth: 240 }}><b style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{x.nome ?? x.sku}</b><small>{x.sku}</small></div>
                          </div>
                        </td>
                        <td className="n">{num(x.unidades)}</td>
                        <td style={{ maxWidth: 260 }}>{x.motivo}</td>
                        <td className="n">{brl(x.valor_venda)}</td>
                        <td className="n">{brl(x.reembolsado)}</td>
                        <td className={`n forte ${x.perdido > 0 ? "neg" : ""}`}>{brl(x.perdido ? -x.perdido : 0)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <div className="vazio">Nenhuma venda cancelada nesse período.</div>}
            {paginas > 1 ? (
              <div className="paginas">
                <span>{num(pagina * POR_PAGINA + 1)}–{num(Math.min(linhas.length, (pagina + 1) * POR_PAGINA))} de {num(linhas.length)}</span>
                <button type="button" className="botao-sec" disabled={pagina === 0} onClick={() => setPagina(pagina - 1)}>Anterior</button>
                <button type="button" className="botao-sec" disabled={pagina >= paginas - 1} onClick={() => setPagina(pagina + 1)}>Próxima</button>
              </div>
            ) : null}
          </section>
          {r.cortado ? <div className="texto-ajuda" style={{ fontSize: 12 }}>Mostrando os {num(linhas.length)} cancelamentos mais recentes. Diminua o período para ver os outros.</div> : null}
        </>
      ) : null}
    </>
  );
}
