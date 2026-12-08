"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import SeletorPeriodo from "@/components/Periodo";
import { Carregando, Erro, Foto, useDados } from "@/components/Estados";
import { api, avisarMudanca, type Importacao, type LinhaVenda } from "@/lib/api";
import { brl, dataBR, num } from "@/lib/formato";
import { usePeriodo } from "@/lib/periodo";

const FILTROS = [
  { id: "todas", nome: "Todas" },
  { id: "efetivas", nome: "Efetivas" },
  { id: "canceladas", nome: "Canceladas" },
  { id: "sem_custo", nome: "Sem custo" },
] as const;
type Filtro = (typeof FILTROS)[number]["id"];
const POR_PAGINA = 50;
const SITUACAO = { ok: "Efetiva", cancelada: "Cancelada", sem_custo: "Sem custo" } as const;

const dataHora = (s: string) => `${dataBR(s)} ${s.slice(11, 16)}`;

function baixarCsv(linhas: LinhaVenda[], nome: string) {
  const cab = ["Data", "Nº da venda", "Pacote", "SKU", "Produto", "Unidades", "Estado", "Situação", "Receita", "Tarifa", "Frete",
    "Bônus/ajustes", "Líquido ML", "Custo", "Imposto", "Lucro", "Origem"];
  const n = (x: number | null) => (x === null || x === undefined ? "" : String(Math.round(x * 100) / 100).replace(".", ","));
  const t = (x: string | null) => (x ?? "").replace(/[;\n]/g, " ");
  const corpo = linhas.map((x) => [dataHora(x.data), x.venda, t(x.pacote), t(x.sku), t(x.nome), x.unidades, t(x.estado), SITUACAO[x.situacao],
    n(x.receita), n(x.tarifa), n(x.frete), n(x.ajustes), n(x.liquido), n(x.custo), n(x.imposto), n(x.lucro),
    x.origem === "api" ? "API (estimativa)" : "Excel"].join(";"));
  const blob = new Blob(["﻿" + [cab.join(";"), ...corpo].join("\n")], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = nome;
  a.click();
  URL.revokeObjectURL(a.href);
}

export default function VendasPagina() {
  const { periodo } = usePeriodo();
  const [filtro, setFiltro] = useState<Filtro>("todas");
  const [texto, setTexto] = useState("");
  const [busca, setBusca] = useState("");
  const [pagina, setPagina] = useState(0);
  const [importando, setImportando] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setBusca(texto.trim()), 350);
    return () => clearTimeout(t);
  }, [texto]);
  useEffect(() => setPagina(0), [periodo.inicio, periodo.fim, filtro, busca]);

  const [r, erro, carregando, recarregar] = useDados(
    () => api.vendas({ inicio: periodo.inicio, fim: periodo.fim, filtro, busca }),
    [periodo.inicio, periodo.fim, filtro, busca],
  );
  const linhas = r?.linhas ?? [];
  const paginas = Math.max(1, Math.ceil(linhas.length / POR_PAGINA));
  const visiveis = linhas.slice(pagina * POR_PAGINA, (pagina + 1) * POR_PAGINA);
  const s = r?.resumo ?? {};

  return (
    <>
      <header className="topo">
        <div>
          <h1>Vendas</h1>
          <div className="sub">{dataBR(periodo.inicio)} a {dataBR(periodo.fim)} · uma linha por produto vendido</div>
        </div>
        <SeletorPeriodo />
      </header>

      <div className="acoes" style={{ justifyContent: "space-between" }}>
        <div className="acoes">
          <div className="seg" role="group" aria-label="Mostrar">
            {FILTROS.map((x) => (
              <button key={x.id} type="button" className={filtro === x.id ? "on" : ""} aria-pressed={filtro === x.id} onClick={() => setFiltro(x.id)}>
                {x.nome}{r?.contagem ? <span className="conta">{num(r.contagem[x.id])}</span> : null}
              </button>
            ))}
          </div>
          <input className="busca" type="search" placeholder="Buscar nº da venda, SKU ou produto" aria-label="Buscar venda" value={texto} onChange={(e) => setTexto(e.target.value)} />
        </div>
        <div className="acoes">
          {linhas.length ? (
            <button type="button" className="botao-sec" onClick={() => baixarCsv(linhas, `vendas_${filtro}_${periodo.inicio}_${periodo.fim}.csv`)}>Baixar planilha (CSV)</button>
          ) : null}
          <button type="button" className="botao" onClick={() => setImportando((x) => !x)} aria-expanded={importando}>
            {importando ? "Fechar importação" : "Importar planilha do ML"}
          </button>
        </div>
      </div>

      {importando ? <Importar aoConcluir={() => { recarregar(); avisarMudanca(); }} /> : null}

      {erro ? <Erro mensagem={erro} tentar={recarregar} /> : null}
      {carregando && !r ? <Carregando altura={360} /> : null}
      {r?.vazio ? <div className="cartao vazio">Nenhuma venda ainda. Importe a planilha de vendas do Mercado Livre ou conecte a conta em Integrações.</div> : null}

      {r && !r.vazio ? (
        <>
          <div className="minis">
            <div className="mini"><div className="rot">Linhas</div><div className="val">{num(s.linhas)}</div></div>
            <div className="mini"><div className="rot">Unidades efetivas</div><div className="val">{num(s.unidades)}</div></div>
            <div className="mini"><div className="rot">Receita efetiva</div><div className="val">{brl(s.receita)}</div></div>
            <div className="mini"><div className="rot">Líquido do ML</div><div className="val">{brl(s.liquido)}</div></div>
            <div className="mini"><div className="rot">Lucro antes dos anúncios</div><div className={`val ${(s.lucro ?? 0) < 0 ? "neg" : ""}`}>{brl(s.lucro)}</div></div>
          </div>
          {s.api ? (
            <div className="texto-ajuda" style={{ fontSize: 12 }}>
              {num(s.api)} linha{s.api === 1 ? " veio" : "s vieram"} da busca automática (marcada{s.api === 1 ? "" : "s"} como <span className="chip api">API</span>):
              os valores são estimativas até você importar o relatório Excel do mês, que os substitui. A publicidade entra no lucro da Visão geral.
            </div>
          ) : null}

          <section className="cartao" style={{ padding: "6px 8px 10px", opacity: carregando ? 0.6 : 1 }}>
            {linhas.length ? (
              <div className="tabela-caixa">
                <table className="tb" style={{ minWidth: 1060 }}>
                  <thead>
                    <tr>
                      <th>Data</th><th>Venda</th><th>Produto</th><th className="n">Un.</th><th className="n">Receita</th>
                      <th className="n">Tarifa</th><th className="n">Frete</th><th className="n">Líquido ML</th><th className="n">Custo</th>
                      <th className="n">Imposto</th><th className="n">Lucro</th><th>Situação</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visiveis.map((x) => (
                      <tr key={`${x.venda}-${x.sku}`}>
                        <td style={{ whiteSpace: "nowrap" }}>{dataHora(x.data)}</td>
                        <td style={{ whiteSpace: "nowrap" }}>{x.venda}{x.pacote ? <small style={{ display: "block", color: "var(--texto-3)" }}>pacote</small> : null}</td>
                        <td>
                          <div className="produto"><Foto url={x.foto} sku={x.sku} tam={32} />
                            <div style={{ maxWidth: 260 }}><b style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{x.nome ?? x.sku}</b><small>{x.sku}</small></div>
                          </div>
                        </td>
                        <td className="n">{num(x.unidades)}</td>
                        <td className="n">{brl(x.receita)}</td>
                        <td className="n">{brl(x.tarifa)}</td>
                        <td className="n">{brl(x.frete)}</td>
                        <td className="n">{brl(x.liquido)}</td>
                        <td className="n">{x.custo === null ? "—" : brl(x.custo)}</td>
                        <td className="n">{brl(x.imposto)}</td>
                        <td className={`n forte ${(x.lucro ?? 0) < 0 ? "neg" : ""}`}>{brl(x.lucro)}</td>
                        <td style={{ whiteSpace: "nowrap" }}>
                          <span className={`chip ${x.situacao}`}>{SITUACAO[x.situacao]}</span>
                          {x.origem === "api" ? <> <span className="chip api" title="Veio da busca automática: valores estimados">API</span></> : null}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <div className="vazio">Nenhuma venda com esse filtro.</div>}
            {paginas > 1 ? (
              <div className="paginas">
                <span>{num(pagina * POR_PAGINA + 1)}–{num(Math.min(linhas.length, (pagina + 1) * POR_PAGINA))} de {num(linhas.length)}</span>
                <button type="button" className="botao-sec" disabled={pagina === 0} onClick={() => setPagina(pagina - 1)}>Anterior</button>
                <button type="button" className="botao-sec" disabled={pagina >= paginas - 1} onClick={() => setPagina(pagina + 1)}>Próxima</button>
              </div>
            ) : null}
          </section>
          {filtro === "canceladas" && linhas.length ? (
            <div className="texto-ajuda" style={{ fontSize: 12 }}>
              Motivo de cada cancelamento e quanto foi reembolsado ou perdido: veja em <Link className="link" href="/canceladas">Cancelamentos</Link>.
            </div>
          ) : null}
          {r.cortado ? <div className="texto-ajuda" style={{ fontSize: 12 }}>Mostrando as {num(linhas.length)} vendas mais recentes. Diminua o período para ver as outras.</div> : null}
        </>
      ) : null}
    </>
  );
}

// ------------------------------------------------------------------ importação do Excel
function Importar({ aoConcluir }: { aoConcluir: () => void }) {
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [previa, setPrevia] = useState<Importacao | null>(null);
  const [feito, setFeito] = useState<Importacao | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [emCima, setEmCima] = useState(false);
  const entrada = useRef<HTMLInputElement>(null);

  async function escolher(f: File | null | undefined) {
    setErro(null);
    setPrevia(null);
    setFeito(null);
    if (!f) return;
    if (!f.name.toLowerCase().endsWith(".xlsx")) {
      setErro("Escolha a planilha .xlsx baixada do Mercado Livre.");
      return;
    }
    setArquivo(f);
    setOcupado(true);
    try {
      setPrevia(await api.importar(f, false));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não consegui ler a planilha.");
    } finally {
      setOcupado(false);
    }
  }

  async function confirmar() {
    if (!arquivo) return;
    setOcupado(true);
    setErro(null);
    try {
      const r = await api.importar(arquivo, true);
      setFeito(r);
      setPrevia(null);
      setArquivo(null);
      aoConcluir();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "A importação falhou.");
    } finally {
      setOcupado(false);
    }
  }

  return (
    <section className="cartao" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div>
        <h2>Importar planilha de vendas</h2>
        <div className="texto-ajuda">
          No Mercado Livre: <b>Vendas → Baixar relatório</b> (Excel). Pode reenviar meses já importados: as vendas são atualizadas
          (status, cancelamentos, valores) sem duplicar, e as que vieram da busca automática passam a ter os valores exatos.
        </div>
      </div>
      {feito ? (
        <div className="ok-msg" role="status">
          Importação concluída: <b>{num(feito.novas)}</b> venda{feito.novas === 1 ? " nova" : "s novas"} e <b>{num(feito.atualizadas)}</b> atualizada{feito.atualizadas === 1 ? "" : "s"}
          ({dataBR(feito.inicio)} a {dataBR(feito.fim)}).
          {feito.skus_novos.length ? <> Há {feito.skus_novos.length} produto{feito.skus_novos.length === 1 ? "" : "s"} novo{feito.skus_novos.length === 1 ? "" : "s"}: cadastre o custo em <Link className="link" href="/custos">Custos</Link>.</> : null}
        </div>
      ) : null}
      {erro ? <div className="erro" role="alert">{erro}</div> : null}

      {!previa ? (
        <div
          className={`soltar${emCima ? " em-cima" : ""}`}
          role="button"
          tabIndex={0}
          onClick={() => entrada.current?.click()}
          onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && entrada.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setEmCima(true); }}
          onDragLeave={() => setEmCima(false)}
          onDrop={(e) => { e.preventDefault(); setEmCima(false); escolher(e.dataTransfer.files?.[0]); }}
        >
          <b>{ocupado ? "Lendo a planilha…" : "Arraste a planilha aqui ou clique para escolher"}</b>
          <span>Arquivo .xlsx do relatório de vendas</span>
          <input ref={entrada} type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" hidden
            onChange={(e) => { escolher(e.target.files?.[0]); e.target.value = ""; }} />
        </div>
      ) : (
        <>
          <div className="texto-ajuda">Conferi a planilha <b>{arquivo?.name}</b>. Nada foi gravado ainda:</div>
          <div className="minis">
            <div className="mini"><div className="rot">Período</div><div className="val" style={{ fontSize: 14 }}>{dataBR(previa.inicio)} a {dataBR(previa.fim)}</div></div>
            <div className="mini"><div className="rot">Produtos vendidos</div><div className="val">{num(previa.linhas)}</div></div>
            <div className="mini"><div className="rot">Vendas novas</div><div className="val">{num(previa.novas)}</div></div>
            <div className="mini"><div className="rot">Já no painel (atualizar)</div><div className="val">{num(previa.atualizadas)}</div></div>
            <div className="mini"><div className="rot">Canceladas/devolvidas</div><div className="val">{num(previa.canceladas)}</div></div>
            <div className="mini"><div className="rot">Receita efetiva</div><div className="val">{brl(previa.receita)}</div></div>
          </div>
          {previa.skus_novos.length ? (
            <div className="texto-ajuda">{previa.skus_novos.length} produto{previa.skus_novos.length === 1 ? "" : "s"} ainda não aparece{previa.skus_novos.length === 1 ? "" : "m"} no painel: {previa.skus_novos.slice(0, 6).join(", ")}{previa.skus_novos.length > 6 ? "…" : ""}</div>
          ) : null}
          <div className="acoes">
            <button type="button" className="botao" disabled={ocupado} onClick={confirmar}>{ocupado ? "Importando…" : "Importar vendas"}</button>
            <button type="button" className="botao-sec" disabled={ocupado} onClick={() => { setPrevia(null); setArquivo(null); }}>Escolher outra planilha</button>
          </div>
        </>
      )}
    </section>
  );
}
