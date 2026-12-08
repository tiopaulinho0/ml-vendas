"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { Carregando, Erro, Foto, useDados } from "@/components/Estados";
import { Aviso, BotaoRemover, hojeISO, inicioDoMesISO, lerNumero, nomeMes, paraCampo } from "@/components/Form";
import { api, avisarMudanca, type CustoSku, type ProdutoCusto } from "@/lib/api";
import { brl, dataBR, num, pct } from "@/lib/formato";

type Aba = "produtos" | "publicidade" | "imposto";
type Msg = { ok: boolean; texto: string } | null;
const ABAS: { id: Aba; nome: string }[] = [
  { id: "produtos", nome: "Custo dos produtos" },
  { id: "publicidade", nome: "Publicidade" },
  { id: "imposto", nome: "Imposto" },
];

const erroTexto = (e: unknown) => (e instanceof Error ? e.message : "Não foi possível salvar.");

export default function CustosPagina() {
  const [aba, setAba] = useState<Aba>("produtos");
  useEffect(() => {
    const a = new URLSearchParams(window.location.search).get("aba");
    if (a === "publicidade" || a === "imposto") setAba(a);
  }, []);
  const mudar = (a: Aba) => {
    setAba(a);
    window.history.replaceState(null, "", a === "produtos" ? "/custos" : `/custos?aba=${a}`);
  };
  return (
    <>
      <header className="topo">
        <div>
          <h1>Custos e impostos</h1>
          <div className="sub">O que entra no cálculo do lucro além do que o Mercado Livre desconta.</div>
        </div>
      </header>
      <div className="seg" role="tablist" aria-label="Cadastro" style={{ alignSelf: "flex-start" }}>
        {ABAS.map((x) => (
          <button key={x.id} type="button" role="tab" aria-selected={aba === x.id} className={aba === x.id ? "on" : ""} onClick={() => mudar(x.id)}>
            {x.nome}
          </button>
        ))}
      </div>
      {aba === "produtos" ? <AbaProdutos /> : aba === "publicidade" ? <AbaPublicidade /> : <AbaImposto />}
    </>
  );
}

// ------------------------------------------------------------------ custo dos produtos
function AbaProdutos() {
  const [c, erro, carregando, recarregar] = useDados(() => api.custos(), []);
  const [msg, setMsg] = useState<Msg>(null);
  const [editando, setEditando] = useState<ProdutoCusto | null>(null);
  const [busca, setBusca] = useState("");
  const salvo = (texto: string) => {
    setMsg({ ok: true, texto });
    recarregar();
    avisarMudanca();
  };
  const lista = useMemo(() => {
    const t = busca.trim().toLowerCase();
    const ps = c?.produtos ?? [];
    return t ? ps.filter((p) => p.sku.toLowerCase().includes(t) || (p.nome ?? "").toLowerCase().includes(t)) : ps;
  }, [c, busca]);

  if (erro) return <Erro mensagem={erro} tentar={recarregar} />;
  if (!c) return <Carregando altura={320} />;
  if (c.vazio) return <div className="cartao vazio">Importe suas vendas primeiro (tela Vendas).</div>;

  return (
    <>
      <Aviso msg={msg} />
      {c.sem_custo.length ? (
        <SemCusto itens={c.sem_custo} aoSalvar={salvo} aoErro={(t) => setMsg({ ok: false, texto: t })} />
      ) : (
        <div className="ok-msg">Todas as vendas têm custo cadastrado: o lucro está completo.</div>
      )}

      <section className="cartao" style={{ display: "flex", flexDirection: "column", gap: 12, opacity: carregando ? 0.6 : 1 }}>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 10, justifyContent: "space-between", alignItems: "center" }}>
          <div>
            <h2>Custo dos produtos</h2>
            <div className="texto-ajuda">Custo unitário de cada produto. Quando ele muda, cadastre o novo com a data: as vendas antigas continuam com o custo antigo.</div>
          </div>
          <input className="busca" type="search" placeholder="Buscar produto ou SKU" aria-label="Buscar produto ou SKU" value={busca} onChange={(e) => setBusca(e.target.value)} />
        </div>
        <div className="tabela-caixa">
          <table className="tb" style={{ minWidth: 700 }}>
            <thead>
              <tr>
                <th>Produto</th>
                <th className="n">Custo atual</th>
                <th>Vale desde</th>
                <th className="n">Alterações</th>
                <th>Última venda</th>
                <th><span className="sr">Ações</span></th>
              </tr>
            </thead>
            <tbody>
              {lista.map((p) => (
                <tr key={p.sku}>
                  <td>
                    <div className="produto"><Foto url={p.foto} sku={p.sku} />
                      <div><b>{p.nome ?? p.sku}</b><small>{p.sku}{p.vendas_sem_custo ? <span className="aviso-sku"> · {p.vendas_sem_custo} venda{p.vendas_sem_custo === 1 ? "" : "s"} sem custo</span> : null}</small></div>
                    </div>
                  </td>
                  <td className="n forte">{p.custo === null ? <span className="aviso-sku">sem custo</span> : brl(p.custo)}</td>
                  <td>{dataBR(p.desde)}</td>
                  <td className="n">{p.registros ? num(p.registros) : "—"}</td>
                  <td>{dataBR(p.ultima_venda)}</td>
                  <td className="n">
                    <button type="button" className="botao-leve" onClick={() => setEditando(p)} aria-label={`Alterar custo de ${p.sku}`}>
                      {p.custo === null ? "Cadastrar" : "Alterar"}
                    </button>
                  </td>
                </tr>
              ))}
              {!lista.length ? <tr><td colSpan={6} className="vazio">Nenhum produto encontrado.</td></tr> : null}
            </tbody>
          </table>
        </div>
      </section>
      {editando ? (
        <EditarCusto
          p={editando}
          fechar={() => setEditando(null)}
          aoMudar={(texto, fechar) => {
            if (fechar) setEditando(null);
            salvo(texto);
          }}
        />
      ) : null}
    </>
  );
}

function SemCusto({ itens, aoSalvar, aoErro }: { itens: ProdutoCusto[]; aoSalvar: (t: string) => void; aoErro: (t: string) => void }) {
  const [valores, setValores] = useState<Record<string, string>>({});
  const [modo, setModo] = useState<"desde" | "data">("desde");
  const [data, setData] = useState(hojeISO());
  const [ocupado, setOcupado] = useState(false);
  const vendas = itens.reduce((s, x) => s + x.vendas_sem_custo, 0);

  async function salvar() {
    const prontos = itens
      .map((p) => ({ p, v: lerNumero(valores[p.sku] ?? "") }))
      .filter((x) => x.v > 0)
      .map(({ p, v }) => ({ sku: p.sku, custo: v, vigencia: modo === "desde" ? (p.sem_custo_desde ?? p.primeira_venda) : data }));
    if (!prontos.length) {
      aoErro("Preencha o custo de pelo menos um produto.");
      return;
    }
    setOcupado(true);
    try {
      await api.salvarCustos(prontos);
      setValores({});
      aoSalvar(`${prontos.length} custo${prontos.length === 1 ? "" : "s"} salvo${prontos.length === 1 ? "" : "s"}. O lucro já foi recalculado.`);
    } catch (e) {
      aoErro(erroTexto(e));
    } finally {
      setOcupado(false);
    }
  }

  return (
    <section className="cartao" style={{ display: "flex", flexDirection: "column", gap: 12, background: "linear-gradient(135deg, rgba(255,244,194,.85), rgba(255,252,235,.85))" }}>
      <div>
        <h2>{itens.length} produto{itens.length === 1 ? "" : "s"} sem custo</h2>
        <div className="texto-ajuda">{num(vendas)} venda{vendas === 1 ? " está" : "s estão"} fora do cálculo de lucro. Preencha o custo unitário e salve.</div>
      </div>
      <div className="tabela-caixa">
        <table className="tb" style={{ minWidth: 560 }}>
          <thead><tr><th>Produto</th><th className="n">Vendas sem custo</th><th>1ª venda sem custo</th><th className="n">Custo unitário (R$)</th></tr></thead>
          <tbody>
            {itens.map((p) => (
              <tr key={p.sku}>
                <td><div className="produto"><Foto url={p.foto} sku={p.sku} /><div><b>{p.nome ?? p.sku}</b><small>{p.sku}</small></div></div></td>
                <td className="n">{num(p.vendas_sem_custo)}</td>
                <td>{dataBR(p.sem_custo_desde)}</td>
                <td className="n">
                  <input className="num" inputMode="decimal" placeholder="0,00" aria-label={`Custo unitário de ${p.sku}`}
                    value={valores[p.sku] ?? ""} onChange={(e) => setValores({ ...valores, [p.sku]: e.target.value })} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <fieldset className="opcoes" style={{ border: 0, padding: 0 }}>
        <legend className="titulo-grupo" style={{ marginBottom: 6 }}>Esse custo vale</legend>
        <label><input type="radio" name="modo-sem" checked={modo === "desde"} onChange={() => setModo("desde")} />Desde a 1ª venda sem custo (cobre todo o histórico)</label>
        <label><input type="radio" name="modo-sem" checked={modo === "data"} onChange={() => setModo("data")} />A partir de uma data
          {modo === "data" ? <input type="date" value={data} onChange={(e) => setData(e.target.value)} style={{ marginLeft: 8, font: "inherit", padding: "4px 8px", borderRadius: 8, border: "1px solid #dadad5" }} aria-label="Data" /> : null}
        </label>
      </fieldset>
      <div><button type="button" className="botao" disabled={ocupado} onClick={salvar}>{ocupado ? "Salvando…" : "Salvar custos"}</button></div>
    </section>
  );
}

function EditarCusto({ p, fechar, aoMudar }: { p: ProdutoCusto; fechar: () => void; aoMudar: (texto: string, fechar: boolean) => void }) {
  const [d, setD] = useState<CustoSku | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [valor, setValor] = useState(paraCampo(p.custo));
  const [modo, setModo] = useState<"hoje" | "data" | "tudo">(p.custo === null ? "tudo" : "hoje");
  const [data, setData] = useState(hojeISO());
  const [entendi, setEntendi] = useState(false);
  const [ocupado, setOcupado] = useState(false);
  const campo = useRef<HTMLInputElement>(null);

  const carregar = () => api.custoSku(p.sku).then(setD).catch((e) => setErro(erroTexto(e)));
  useEffect(() => {
    carregar();
    campo.current?.focus();
    const esc = (e: KeyboardEvent) => e.key === "Escape" && fechar();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.sku]);

  const vig = modo === "hoje" ? hojeISO() : modo === "data" ? data : (d?.primeira_venda ?? p.primeira_venda);
  const total = d ? d.vendas_por_dia.reduce((s, x) => s + x.vendas, 0) : 0;
  const depois = d ? d.vendas_por_dia.filter((x) => x.dia >= vig).reduce((s, x) => s + x.vendas, 0) : 0;
  const v = lerNumero(valor);
  const pode = v > 0 && !!vig && (modo !== "tudo" || entendi || !d?.historico.length);

  async function salvar() {
    setOcupado(true);
    setErro(null);
    try {
      await api.salvarCusto({ sku: p.sku, custo: v, vigencia: vig, substituir: modo === "tudo" });
      aoMudar(`Custo de ${p.sku} salvo: ${brl(v)} a partir de ${dataBR(vig)}.`, true);
    } catch (e) {
      setErro(erroTexto(e));
      setOcupado(false);
    }
  }

  return (
    <div className="fundo-gaveta" onClick={(e) => e.target === e.currentTarget && fechar()}>
      <aside className="gaveta" role="dialog" aria-modal="true" aria-labelledby="titulo-gaveta">
        <div className="cab-gaveta">
          <div className="produto"><Foto url={p.foto} sku={p.sku} tam={46} />
            <div><h2 id="titulo-gaveta">{p.custo === null ? "Cadastrar custo" : "Alterar custo"}</h2><small>{p.nome ?? p.sku} · {p.sku}</small></div>
          </div>
          <button type="button" className="fechar" onClick={fechar} aria-label="Fechar">×</button>
        </div>
        {erro ? <div className="erro" role="alert">{erro}</div> : null}
        <label className="campo">Novo custo unitário (R$)
          <input ref={campo} inputMode="decimal" placeholder="0,00" value={valor} onChange={(e) => setValor(e.target.value)} />
        </label>
        <fieldset className="opcoes" style={{ border: 0, padding: 0 }}>
          <legend className="titulo-grupo" style={{ marginBottom: 6 }}>A partir de quando?</legend>
          <label><input type="radio" name="modo" checked={modo === "hoje"} onChange={() => setModo("hoje")} />Hoje</label>
          <label><input type="radio" name="modo" checked={modo === "data"} onChange={() => setModo("data")} />Uma data específica</label>
          {modo === "data" ? <input type="date" value={data} onChange={(e) => setData(e.target.value)} aria-label="Data" style={{ font: "inherit", padding: "8px 10px", borderRadius: 10, border: "1px solid #dadad5", marginLeft: 26, width: "fit-content" }} /> : null}
          <label><input type="radio" name="modo" checked={modo === "tudo"} onChange={() => setModo("tudo")} />Todo o histórico (corrige também as vendas antigas)</label>
        </fieldset>
        {d ? (
          <div className="alerta info">
            <div>O novo custo vale para <b>{num(depois)} venda{depois === 1 ? "" : "s"}</b> a partir de {dataBR(vig)}.
              {total - depois > 0 ? <> As <b>{num(total - depois)} anteriores</b> não mudam.</> : null}</div>
          </div>
        ) : null}
        {modo === "tudo" && d?.historico.length ? (
          <label className="opcoes" style={{ flexDirection: "row" }}>
            <input type="checkbox" checked={entendi} onChange={(e) => setEntendi(e.target.checked)} />
            <span>Entendo que os {d.historico.length} custo{d.historico.length === 1 ? "" : "s"} cadastrado{d.historico.length === 1 ? "" : "s"} deste produto serão substituídos por este.</span>
          </label>
        ) : null}
        <div><button type="button" className="botao" disabled={!pode || ocupado} onClick={salvar}>{ocupado ? "Salvando…" : "Salvar custo"}</button></div>

        {d?.historico.length ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            <div className="titulo-grupo">Histórico deste produto</div>
            <table className="tb">
              <thead><tr><th>Vale a partir de</th><th className="n">Custo</th><th><span className="sr">Ações</span></th></tr></thead>
              <tbody>
                {d.historico.map((h) => (
                  <tr key={h.id}>
                    <td>{dataBR(h.vigencia_inicio)}</td>
                    <td className="n">{brl(h.custo)}</td>
                    <td className="n">
                      <BotaoRemover descricao={`custo de ${dataBR(h.vigencia_inicio)}`} aoConfirmar={async () => {
                        try {
                          await api.apagarCusto(h.id);
                          await carregar();
                          aoMudar(`Registro de ${dataBR(h.vigencia_inicio)} removido.`, false);
                        } catch (e) {
                          setErro(erroTexto(e));
                        }
                      }} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </aside>
    </div>
  );
}

// ------------------------------------------------------------------ publicidade
function AbaPublicidade() {
  const [p, erro, carregando, recarregar] = useDados(() => api.publicidade(), []);
  const [msg, setMsg] = useState<Msg>(null);
  const [mes, setMes] = useState("");
  const [alvo, setAlvo] = useState("");
  const [valor, setValor] = useState("");
  const [ocupado, setOcupado] = useState(false);

  const mesEscolhido = mes || hojeISO().slice(0, 7);
  const existente = p?.itens.find((x) => x.mes === mesEscolhido && x.sku === alvo);
  useEffect(() => {
    setValor(existente ? paraCampo(existente.valor) : "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mesEscolhido, alvo, existente?.valor]);

  if (erro) return <Erro mensagem={erro} tentar={recarregar} />;
  if (!p) return <Carregando altura={320} />;
  const v = lerNumero(valor);
  const nomeAlvo = (sku: string, nome: string | null) => (sku ? `${sku}${nome ? ` · ${nome}` : ""}` : "Conta inteira");

  async function salvar() {
    setOcupado(true);
    try {
      await api.salvarPublicidade({ mes: mesEscolhido, sku: alvo, valor: v });
      setMsg({ ok: true, texto: `Publicidade de ${nomeMes(mesEscolhido)} salva: ${brl(v)}.` });
      recarregar();
    } catch (e) {
      setMsg({ ok: false, texto: erroTexto(e) });
    } finally {
      setOcupado(false);
    }
  }

  return (
    <>
      <Aviso msg={msg} />
      <div className="linha">
        <section className="cartao col-2" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div>
            <h2>Lançar gasto com publicidade</h2>
            <div className="texto-ajuda">
              No Mercado Livre, abra <b>Publicidade → Product Ads</b>, escolha o mês e veja o <b>investimento</b>. Lance o total do mês para a
              conta inteira: o painel divide entre os produtos pela receita de cada um. Se uma campanha for de um produto só, lance esse
              valor no produto e deixe na conta inteira só o restante, para não contar duas vezes.
            </div>
          </div>
          <div className="campos">
            <label className="campo">Mês
              <select value={mesEscolhido} onChange={(e) => setMes(e.target.value)}>
                {p.meses.map((m) => <option key={m} value={m}>{nomeMes(m)}</option>)}
              </select>
            </label>
            <label className="campo" style={{ gridColumn: "span 2" }}>Aplicar a
              <select value={alvo} onChange={(e) => setAlvo(e.target.value)}>
                <option value="">Conta inteira (dividido pela receita de cada produto)</option>
                {p.skus.map((s) => <option key={s.sku} value={s.sku}>{nomeAlvo(s.sku, s.nome)}</option>)}
              </select>
            </label>
            <label className="campo">Valor do mês (R$)
              <input inputMode="decimal" placeholder="0,00" value={valor} onChange={(e) => setValor(e.target.value)} />
            </label>
          </div>
          {existente ? <div className="texto-ajuda">Já há {brl(existente.valor)} lançado para esse mês e destino. Salvar vai substituir o valor.</div> : null}
          <div><button type="button" className="botao" disabled={!(v > 0) || ocupado} onClick={salvar}>{ocupado ? "Salvando…" : "Salvar publicidade"}</button></div>
        </section>

        <section className="cartao col-1" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <h2>Por mês</h2>
          {p.por_mes.length ? (
            <table className="tb">
              <thead><tr><th>Mês</th><th className="n">Investido</th><th className="n" title="Publicidade ÷ receita do mês">TACoS</th></tr></thead>
              <tbody>
                {p.por_mes.map((x) => (
                  <tr key={x.mes}><td>{nomeMes(x.mes)}</td><td className="n forte">{brl(x.total)}</td><td className="n">{pct(x.tacos)}</td></tr>
                ))}
              </tbody>
            </table>
          ) : <div className="texto-ajuda">Nada lançado ainda.</div>}
          <div className="texto-ajuda" style={{ fontSize: 12 }}>TACoS = quanto da receita do mês foi para publicidade.</div>
        </section>
      </div>

      <section className="cartao" style={{ display: "flex", flexDirection: "column", gap: 8, opacity: carregando ? 0.6 : 1 }}>
        <h2>Lançamentos</h2>
        {p.itens.length ? (
          <div className="tabela-caixa">
            <table className="tb" style={{ minWidth: 520 }}>
              <thead><tr><th>Mês</th><th>Aplicado a</th><th className="n">Valor</th><th><span className="sr">Ações</span></th></tr></thead>
              <tbody>
                {p.itens.map((x) => (
                  <tr key={x.id}>
                    <td>{nomeMes(x.mes)}</td>
                    <td>{nomeAlvo(x.sku, x.nome)}</td>
                    <td className="n forte">{brl(x.valor)}</td>
                    <td className="n">
                      <BotaoRemover descricao={`${nomeMes(x.mes)}, ${nomeAlvo(x.sku, x.nome)}`} aoConfirmar={async () => {
                        try {
                          await api.apagarPublicidade(x.id);
                          setMsg({ ok: true, texto: "Lançamento removido." });
                          recarregar();
                        } catch (e) {
                          setMsg({ ok: false, texto: erroTexto(e) });
                        }
                      }} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <div className="texto-ajuda">Nenhum gasto com publicidade lançado ainda.</div>}
      </section>
    </>
  );
}

// ------------------------------------------------------------------ imposto
function AbaImposto() {
  const [im, erro, carregando, recarregar] = useDados(() => api.impostos(), []);
  const [msg, setMsg] = useState<Msg>(null);
  const [aliq, setAliq] = useState<string | null>(null);
  const [vig, setVig] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  if (erro) return <Erro mensagem={erro} tentar={recarregar} />;
  if (!im) return <Carregando altura={260} />;
  const vazio = !im.itens.length;
  const aliqCampo = aliq ?? (vazio ? "" : paraCampo(im.itens[0].aliquota));
  const vigCampo = vig ?? (vazio ? (im.primeira_venda ?? inicioDoMesISO()) : inicioDoMesISO());
  const a = lerNumero(aliqCampo);

  async function salvar() {
    setOcupado(true);
    try {
      await api.salvarImposto({ aliquota: a, vigencia: vigCampo });
      setMsg({ ok: true, texto: `Alíquota de ${paraCampo(a)}% salva, valendo a partir de ${dataBR(vigCampo)}. O lucro já foi recalculado.` });
      setAliq(null);
      setVig(null);
      recarregar();
      avisarMudanca();
    } catch (e) {
      setMsg({ ok: false, texto: erroTexto(e) });
    } finally {
      setOcupado(false);
    }
  }

  return (
    <>
      <Aviso msg={msg} />
      {vazio ? (
        <div className="alerta medio"><div><b>Nenhuma alíquota cadastrada:</b> hoje o lucro não desconta imposto. Cadastre a sua abaixo.</div></div>
      ) : null}
      <div className="linha">
        <section className="cartao col-2" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div>
            <h2>Imposto sobre as vendas</h2>
            <div className="texto-ajuda">
              A alíquota que você paga sobre o faturamento (no Simples Nacional, a alíquota efetiva do DAS; seu contador informa). O painel
              desconta <b>receita × alíquota</b> de cada venda efetiva. Se a alíquota mudar, cadastre a nova com a data em que passou a valer:
              as vendas anteriores não mudam.
            </div>
          </div>
          <div className="campos">
            <label className="campo">Alíquota (%)
              <input inputMode="decimal" placeholder="Ex.: 6,00" value={aliqCampo} onChange={(e) => setAliq(e.target.value)} />
            </label>
            <label className="campo">Vale para vendas a partir de
              <input type="date" value={vigCampo} onChange={(e) => setVig(e.target.value)} />
            </label>
          </div>
          {vazio && im.primeira_venda ? (
            <div className="texto-ajuda">A data sugerida é a da sua primeira venda ({dataBR(im.primeira_venda)}), para o imposto valer para todo o histórico.</div>
          ) : null}
          <div><button type="button" className="botao" disabled={!(a >= 0 && a <= 50) || Number.isNaN(a) || !vigCampo || ocupado} onClick={salvar}>{ocupado ? "Salvando…" : "Salvar alíquota"}</button></div>
        </section>
        <section className="cartao col-1" style={{ display: "flex", flexDirection: "column", gap: 8, opacity: carregando ? 0.6 : 1 }}>
          <h2>Histórico de alíquotas</h2>
          {vazio ? <div className="texto-ajuda">Nada cadastrado ainda.</div> : (
            <table className="tb">
              <thead><tr><th>Vale a partir de</th><th className="n">Alíquota</th><th><span className="sr">Ações</span></th></tr></thead>
              <tbody>
                {im.itens.map((x) => (
                  <tr key={x.id}>
                    <td>{dataBR(x.vigencia_inicio)}</td>
                    <td className="n forte">{paraCampo(x.aliquota)}%</td>
                    <td className="n">
                      <BotaoRemover descricao={`alíquota de ${dataBR(x.vigencia_inicio)}`} aoConfirmar={async () => {
                        try {
                          await api.apagarImposto(x.id);
                          setMsg({ ok: true, texto: "Alíquota removida." });
                          recarregar();
                        } catch (e) {
                          setMsg({ ok: false, texto: erroTexto(e) });
                        }
                      }} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>
    </>
  );
}
