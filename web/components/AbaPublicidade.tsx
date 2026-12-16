"use client";
// Aba Publicidade (Custos e impostos): Product Ads do Mercado Livre com gasto real por campanha, anúncio e
// variação, alertas, ações (pausar/ativar, orçamento, ACOS alvo) e calculadora de ACOS de equilíbrio.
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import SeletorPeriodo from "@/components/Periodo";
import { Carregando, Erro, Foto, useDados } from "@/components/Estados";
import { Aviso, BotaoRemover, hojeISO, lerNumero, nomeMes, paraCampo } from "@/components/Form";
import { IconeAlerta, IconeInfo, IconeRelogio } from "@/components/Icones";
import { api, avisarMudanca, type AlertaAds, type AnuncioAds, type CampanhaAds, type PainelAds, type SituacaoAds } from "@/lib/api";
import { brl, dataBR, num, pct, textoAtualizado } from "@/lib/formato";
import { usePeriodo } from "@/lib/periodo";
import { useValores } from "@/lib/privacidade";

type Msg = { ok: boolean; texto: string } | null;
const erroTexto = (e: unknown) => (e instanceof Error ? e.message : "Não foi possível salvar.");


const SITUACAO: Record<SituacaoAds, { nome: string; classe: string }> = {
  saudavel: { nome: "Saudável", classe: "ok" },
  acos_alto: { nome: "ACOS alto", classe: "alto" },
  sem_vendas: { nome: "Gasta e não vende", classe: "alto" },
  parado: { nome: "Sem gasto", classe: "cancelada" },
};
const STATUS: Record<string, string> = { active: "Ativa", paused: "Pausada", idle: "Sem campanha", hold: "Retida", deleted: "Apagada" };

function Kpi({ rotulo, valor, sub, destaque }: { rotulo: string; valor: string; sub: string; destaque?: boolean }) {
  return (
    <div className={`cartao kpi${destaque ? " kpi-destaque" : ""}`}>
      <div className="rot">{rotulo}</div>
      <div className="val">{valor}</div>
      <div className="sub">{sub}</div>
    </div>
  );
}

export default function AbaPublicidade() {
  const { periodo } = usePeriodo();
  const { brl: brlV } = useValores();
  const p = { inicio: periodo.inicio, fim: periodo.fim };
  const [d, erro, carregando, recarregar] = useDados(() => api.ads(p), [p.inicio, p.fim]);
  const [msg, setMsg] = useState<Msg>(null);
  const [buscando, setBuscando] = useState(false);
  const [tabela, setTabela] = useState<"anuncios" | "campanhas" | "variacoes">("anuncios");
  const [editando, setEditando] = useState<CampanhaAds | null>(null);
  const [manual, setManual] = useState(false);

  const ativo = !!d?.integracao.conectado;
  const mudou = (texto: string) => {
    setMsg({ ok: true, texto });
    recarregar();
    avisarMudanca();
  };

  async function buscar() {
    setBuscando(true);
    setMsg(null);
    try {
      const r = await api.adsBuscar();
      mudou(`Product Ads atualizado (${dataBR(r.inicio)} a ${dataBR(r.fim)}): ${r.campanhas} campanha(s), ${r.anuncios} anúncio(s), ${brl(r.gasto)} de gasto.`);
    } catch (e) {
      setMsg({ ok: false, texto: erroTexto(e) });
    } finally {
      setBuscando(false);
    }
  }

  async function mudarAnuncio(a: AnuncioAds) {
    const novo = a.status === "paused" ? "active" : "paused";
    try {
      await api.adsAnuncio(a.item_id, novo);
      mudou(`Publicidade de ${a.titulo ?? a.item_id} ${novo === "paused" ? "pausada" : "ativada"}.`);
    } catch (e) {
      setMsg({ ok: false, texto: erroTexto(e) });
    }
  }

  const c = d?.cartoes;
  return (
    <>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 12, justifyContent: "space-between", alignItems: "center" }}>
        <SeletorPeriodo />
        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          {d?.integracao.ultima_busca ? (
            <span className="texto-ajuda" style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
              <IconeRelogio tam={14} />Product Ads: {textoAtualizado(d.integracao.ultima_busca)?.toLowerCase()}
            </span>
          ) : null}
          {ativo ? (
            <button type="button" className="botao-sec" disabled={buscando} onClick={buscar}>
              {buscando ? "Buscando no Mercado Livre…" : "Atualizar do Mercado Livre"}
            </button>
          ) : null}
        </div>
      </div>

      <Aviso msg={msg} />
      {erro ? <Erro mensagem={erro} tentar={recarregar} /> : null}
      {!d && !erro ? <Carregando altura={320} /> : null}

      {d ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 18, opacity: carregando ? 0.6 : 1 }}>
          {!d.tem_dados ? <SemDados d={d} /> : null}

          <section className="kpis" aria-label="Indicadores de publicidade">
            <Kpi rotulo="Gasto no período" valor={brlV(c!.gasto)} destaque
              sub={c!.fonte === "ml"
                ? `${num(c!.cliques)} cliques · ${num(c!.impressoes)} impressões${c!.gasto_manual && c!.gasto_manual >= 0.01 ? ` · + ${brlV(c!.gasto_manual)} lançado à mão em dias sem dado` : ""}`
                : "lançado à mão (sem dado do Product Ads)"} />
            <Kpi rotulo="ACOS médio" valor={pct(c!.acos)} sub={c!.receita_ads !== null ? `gasto ÷ ${brlV(c!.receita_ads)} vendidos pela publicidade` : "precisa dos dados do Product Ads"} />
            <Kpi rotulo="ROAS" valor={c!.roas === null ? "—" : `${c!.roas.toFixed(1).replace(".", ",")}×`} sub={c!.roas === null ? "precisa dos dados do Product Ads" : "vendas pela publicidade ÷ gasto"} />
            <Kpi rotulo="TACOS" valor={pct(c!.tacos)} sub={`publicidade ÷ receita total de ${brlV(c!.receita_total)}`} />
          </section>

          {d.tem_dados && d.alertas.length ? (
            <section className="cartao" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <h2>Atenção</h2>
              {d.alertas.map((a, i) => <CartaoAlerta key={i} a={a} />)}
            </section>
          ) : null}

          {d.tem_dados && d.origem ? <Origem o={d.origem} /> : null}

          {d.tem_dados ? (
            <section className="cartao" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 10, justifyContent: "space-between", alignItems: "center" }}>
                <div>
                  <h2>Gasto real</h2>
                  <div className="texto-ajuda">{dataBR(d.periodo.inicio)} a {dataBR(d.periodo.fim)}, como o Mercado Livre cobrou.</div>
                </div>
                <div className="seg" role="tablist" aria-label="Ver gasto por">
                  {([["anuncios", "Por anúncio"], ["campanhas", "Por campanha"], ["variacoes", "Por variação"]] as const).map(([id, nome]) => (
                    <button key={id} type="button" role="tab" aria-selected={tabela === id} className={tabela === id ? "on" : ""} onClick={() => setTabela(id)}>{nome}</button>
                  ))}
                </div>
              </div>
              {!ativo ? <div className="texto-ajuda" style={{ fontSize: 12 }}>Pausar, ativar e mudar orçamento ficam disponíveis com a integração do Mercado Livre ativa.</div> : null}
              {tabela === "anuncios" ? <TabelaAnuncios itens={d.anuncios} ativo={ativo} aoMudar={mudarAnuncio} /> : null}
              {tabela === "campanhas" ? <TabelaCampanhas itens={d.campanhas} ativo={ativo} editar={setEditando} /> : null}
              {tabela === "variacoes" ? <TabelaVariacoes d={d} /> : null}
            </section>
          ) : null}

          <Calculadora skus={d.skus} />

          <section className="cartao" style={{ padding: 0 }}>
            <button type="button" className="abre-fecha" aria-expanded={manual} onClick={() => setManual(!manual)}>
              <span><b>Lançar gasto à mão</b><small>Para meses sem dado do Product Ads (antes da integração ou mais de 90 dias atrás)</small></span>
              <span aria-hidden="true">{manual ? "−" : "+"}</span>
            </button>
          </section>
          {manual ? <LancamentoManual aoMudar={recarregar} /> : null}
        </div>
      ) : null}

      {editando ? (
        <EditarCampanha c={editando} fechar={() => setEditando(null)} aoSalvar={(t) => { setEditando(null); mudou(t); }} />
      ) : null}
    </>
  );
}

function SemDados({ d }: { d: PainelAds }) {
  const i = d.integracao;
  return (
    <div className="alerta info"><IconeInfo cor="#2968C8" tam={20} />
      <div>
        <b>Ainda sem os dados do Product Ads.</b><br />
        <span>
          {!i.configurado || !i.conectado ? (
            <>Quando a integração com o Mercado Livre estiver ativa, o painel busca todo dia o gasto real de cada campanha e anúncio e
              o lucro de cada produto passa a usar esse gasto. Até lá, os números abaixo vêm do que foi lançado à mão.{" "}
              <Link className="link" href="/integracoes">Ver integração</Link></>
          ) : (
            <>A conta está conectada. Clique em <b>Atualizar do Mercado Livre</b> para buscar os últimos 90 dias.</>
          )}
        </span>
      </div>
    </div>
  );
}

function CartaoAlerta({ a }: { a: AlertaAds }) {
  const { brl: brlV } = useValores();
  const nomes = (itens: { titulo: string | null; item_id: string }[]) => itens.slice(0, 3).map((x) => x.titulo ?? x.item_id).join(", ") + (itens.length > 3 ? "…" : "");
  if (a.tipo === "orcamento")
    return (
      <div className="alerta medio"><IconeAlerta cor="#8A6100" tam={20} />
        <div><b>Campanha &ldquo;{a.nome}&rdquo; estourando o orçamento diário</b><br />
          <span>Gastou {brlV(a.gasto_ultimo_dia)} de {brlV(a.orcamento)} no último dia{a.dias_no_limite > 1 ? `, e chegou no limite em ${a.dias_no_limite} dias do período` : ""}. Os anúncios param de aparecer quando o orçamento acaba.</span></div>
      </div>
    );
  if (a.tipo === "acos_alto")
    return (
      <div className="alerta alto"><IconeAlerta cor="#C62828" tam={20} />
        <div><b>{a.quantidade} anúncio{a.quantidade > 1 ? "s" : ""} com ACOS acima do equilíbrio</b><br />
          <span>{nomes(a.itens)}. Nesses, a publicidade come mais do que o produto deixa de lucro.</span></div>
      </div>
    );
  if (a.tipo === "sem_vendas")
    return (
      <div className="alerta alto"><IconeAlerta cor="#C62828" tam={20} />
        <div><b>{a.quantidade} anúncio{a.quantidade > 1 ? "s" : ""} gastando sem vender: {brlV(a.gasto)}</b><br />
          <span>{nomes(a.itens)}.</span></div>
      </div>
    );
  return (
    <div className="alerta info"><IconeInfo cor="#2968C8" tam={20} />
      <div><b>{a.quantidade} anúncio{a.quantidade > 1 ? "s" : ""} parou de vender</b><br />
        <span>{nomes(a.itens)}: nenhuma venda nos últimos {a.dias} dias do período, depois de vender bem antes. Confira estoque, preço e se o anúncio está ativo.</span></div>
    </div>
  );
}

function Origem({ o }: { o: NonNullable<PainelAds["origem"]> }) {
  const { brl: brlV } = useValores();
  const tot = o.unidades_ads + o.unidades_organicas;
  const pAds = tot ? (o.unidades_ads / tot) * 100 : 0;
  return (
    <section className="cartao" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8, alignItems: "baseline" }}>
        <h2>Vendas por publicidade x orgânicas</h2>
        <div className="legenda">
          <span><i className="quad" style={{ background: "#3483FA" }} />Publicidade</span>
          <span><i className="quad" style={{ background: "#FFD400" }} />Orgânicas</span>
        </div>
      </div>
      <div className="barra-origem" role="img" aria-label={`${pct(pAds)} das unidades vieram da publicidade`}>
        {o.unidades_ads ? <div className="ads" style={{ width: `${pAds}%` }}>{pAds >= 12 ? pct(pAds) : ""}</div> : null}
        {o.unidades_organicas ? <div className="org" style={{ width: `${100 - pAds}%` }}>{100 - pAds >= 12 ? pct(100 - pAds) : ""}</div> : null}
      </div>
      <div className="minis">
        <div className="mini"><div className="rot">Pela publicidade</div><b>{num(o.unidades_ads)} unid.</b><small> · {brlV(o.receita_ads)}</small></div>
        <div className="mini"><div className="rot">Orgânicas</div><b>{num(o.unidades_organicas)} unid.</b><small> · {brlV(o.receita_organica)}</small></div>
      </div>
      <div className="texto-ajuda" style={{ fontSize: 12 }}>Orgânicas = vendas do período (tela Vendas) menos as que o Mercado Livre atribui à publicidade.</div>
    </section>
  );
}

function Situacao({ s }: { s: SituacaoAds }) {
  const x = SITUACAO[s];
  return <span className={`chip sit-${x.classe}`}>{x.nome}</span>;
}

function TabelaAnuncios({ itens, ativo, aoMudar }: { itens: AnuncioAds[]; ativo: boolean; aoMudar: (a: AnuncioAds) => Promise<void> }) {
  const { brl: brlV } = useValores();
  const [busca, setBusca] = useState("");
  const [ocupado, setOcupado] = useState<string | null>(null);
  const lista = useMemo(() => {
    const t = busca.trim().toLowerCase();
    return t ? itens.filter((a) => `${a.item_id} ${a.titulo ?? ""} ${a.skus.join(" ")} ${a.campanha ?? ""}`.toLowerCase().includes(t)) : itens;
  }, [itens, busca]);
  return (
    <>
      <div style={{ display: "flex" }}>
        <input className="busca" type="search" placeholder="Buscar anúncio, SKU ou campanha" aria-label="Buscar anúncio" value={busca} onChange={(e) => setBusca(e.target.value)} />
      </div>
      <div className="tabela-caixa">
        <table className="tb" style={{ minWidth: 980 }}>
          <thead>
            <tr>
              <th>Anúncio</th><th className="n">Gasto</th><th className="n">Cliques</th><th className="n">Vendas</th>
              <th className="n">ACOS</th><th className="n" title="Quanto da receita sobra depois de tarifa, frete, custo e imposto. Acima disso, o anúncio dá prejuízo.">ACOS de equilíbrio</th>
              <th>Situação</th><th><span className="sr">Ações</span></th>
            </tr>
          </thead>
          <tbody>
            {lista.map((a) => (
              <tr key={a.item_id}>
                <td>
                  <div className="produto"><Foto url={a.foto} sku={a.skus[0] ?? a.item_id.slice(3)} />
                    <div><b>{a.titulo ?? a.item_id}</b>
                      <small>{a.item_id}{a.campanha ? ` · ${a.campanha}` : ""}{a.status && a.status !== "active" ? ` · ${STATUS[a.status] ?? a.status}` : ""}</small></div>
                  </div>
                </td>
                <td className="n forte">{brlV(a.gasto)}</td>
                <td className="n">{num(a.cliques)}</td>
                <td className="n">{num(a.unidades)}</td>
                <td className={`n${a.situacao === "acos_alto" ? " neg forte" : ""}`}>{pct(a.acos)}</td>
                <td className="n">{a.acos_equilibrio === null ? <span className="texto-ajuda" title={a.acos_alvo !== null ? `Sem custo cadastrado: comparando com o ACOS alvo da campanha (${pct(a.acos_alvo)})` : "Sem custo cadastrado"}>{a.acos_alvo !== null ? `alvo ${pct(a.acos_alvo)}` : "sem custo"}</span> : pct(a.acos_equilibrio)}</td>
                <td><Situacao s={a.situacao} /></td>
                <td className="n">
                  {a.status === "active" || a.status === "paused" ? (
                    <button type="button" className="botao-leve" disabled={!ativo || ocupado === a.item_id}
                      title={ativo ? undefined : "Disponível com a integração do Mercado Livre ativa"}
                      onClick={async () => { setOcupado(a.item_id); await aoMudar(a); setOcupado(null); }}>
                      {ocupado === a.item_id ? "…" : a.status === "paused" ? "Ativar" : "Pausar"}
                    </button>
                  ) : null}
                </td>
              </tr>
            ))}
            {!lista.length ? <tr><td colSpan={8} className="vazio">Nenhum anúncio com publicidade.</td></tr> : null}
          </tbody>
        </table>
      </div>
    </>
  );
}

function TabelaCampanhas({ itens, ativo, editar }: { itens: CampanhaAds[]; ativo: boolean; editar: (c: CampanhaAds) => void }) {
  const { brl: brlV } = useValores();
  return (
    <div className="tabela-caixa">
      <table className="tb" style={{ minWidth: 900 }}>
        <thead>
          <tr><th>Campanha</th><th className="n">Orçamento/dia</th><th className="n">ACOS alvo</th><th className="n">Gasto</th><th className="n">Vendas</th><th className="n">ACOS</th><th className="n">Anúncios</th><th><span className="sr">Ações</span></th></tr>
        </thead>
        <tbody>
          {itens.map((c) => (
            <tr key={c.campanha_id}>
              <td><b>{c.nome}</b><br /><small className="texto-ajuda">{STATUS[c.status ?? ""] ?? c.status ?? "—"}{c.estourando ? <span className="aviso-sku"> · no limite do orçamento</span> : null}</small></td>
              <td className="n">{brlV(c.orcamento)}</td>
              <td className="n">{pct(c.acos_alvo)}</td>
              <td className="n forte">{brlV(c.gasto)}</td>
              <td className="n">{num(c.unidades)}</td>
              <td className={`n${c.acos !== null && c.acos_alvo !== null && c.acos > c.acos_alvo ? " neg forte" : ""}`}>{pct(c.acos)}</td>
              <td className="n">{num(c.anuncios)}</td>
              <td className="n">
                <button type="button" className="botao-leve" disabled={!ativo} title={ativo ? undefined : "Disponível com a integração do Mercado Livre ativa"} onClick={() => editar(c)}>Editar</button>
              </td>
            </tr>
          ))}
          {!itens.length ? <tr><td colSpan={8} className="vazio">Nenhuma campanha.</td></tr> : null}
        </tbody>
      </table>
    </div>
  );
}

function TabelaVariacoes({ d }: { d: PainelAds }) {
  const { brl: brlV } = useValores();
  return (
    <>
      {d.variacoes_estimadas ? (
        <div className="alerta medio"><IconeInfo cor="#8A6100" tam={18} />
          <div><b>Valores estimados nas variações.</b> <span>O Mercado Livre informa o gasto por anúncio, não por variação. Quando um anúncio tem várias, o gasto é dividido pela receita de cada uma no mês.</span></div>
        </div>
      ) : null}
      <div className="tabela-caixa">
        <table className="tb" style={{ minWidth: 820 }}>
          <thead><tr><th>Variação</th><th>Anúncio</th><th className="n">Gasto</th><th className="n">Unid. vendidas</th><th className="n">Receita</th><th className="n">TACOS</th><th className="n">ACOS de equilíbrio</th></tr></thead>
          <tbody>
            {d.variacoes.map((v) => (
              <tr key={`${v.item_id}-${v.sku}`}>
                <td><b>{v.variacao || v.nome || v.sku}</b><br /><small className="texto-ajuda">{v.sku}</small></td>
                <td>{v.item_id}</td>
                <td className="n forte">{brlV(v.gasto)}{v.estimado ? <span className="texto-ajuda" title="Estimado pela receita de cada variação"> *</span> : null}</td>
                <td className="n">{num(v.unidades)}</td>
                <td className="n">{brlV(v.receita)}</td>
                <td className="n">{pct(v.tacos)}</td>
                <td className="n">{v.acos_equilibrio === null ? <span className="texto-ajuda">sem custo</span> : pct(v.acos_equilibrio)}</td>
              </tr>
            ))}
            {!d.variacoes.length ? <tr><td colSpan={7} className="vazio">Sem gasto no período.</td></tr> : null}
          </tbody>
        </table>
      </div>
    </>
  );
}

function EditarCampanha({ c, fechar, aoSalvar }: { c: CampanhaAds; fechar: () => void; aoSalvar: (texto: string) => void }) {
  const [orc, setOrc] = useState(paraCampo(c.orcamento));
  const [alvo, setAlvo] = useState(paraCampo(c.acos_alvo, 1));
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === "Escape" && fechar();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [fechar]);
  const o = lerNumero(orc);
  const a = lerNumero(alvo);
  const okAlvo = a > 3 && a < 500;

  async function enviar(d: { orcamento?: number; acos_alvo?: number; status?: "active" | "paused" }, texto: string) {
    setOcupado(true);
    setErro(null);
    try {
      await api.adsCampanha(c.campanha_id, d);
      aoSalvar(texto);
    } catch (e) {
      setErro(erroTexto(e));
      setOcupado(false);
    }
  }
  const mudou: { orcamento?: number; acos_alvo?: number } = {};
  if (o > 0 && o !== c.orcamento) mudou.orcamento = o;
  if (okAlvo && a !== c.acos_alvo) mudou.acos_alvo = a;

  return (
    <div className="fundo-gaveta" onClick={(e) => e.target === e.currentTarget && fechar()}>
      <aside className="gaveta" role="dialog" aria-modal="true" aria-labelledby="titulo-campanha">
        <div className="cab-gaveta">
          <div><h2 id="titulo-campanha">{c.nome}</h2><small className="texto-ajuda">{STATUS[c.status ?? ""] ?? c.status} · {c.anuncios} anúncio{c.anuncios === 1 ? "" : "s"}</small></div>
          <button type="button" className="fechar" onClick={fechar} aria-label="Fechar">×</button>
        </div>
        {erro ? <div className="erro" role="alert">{erro}</div> : null}
        <label className="campo">Orçamento médio por dia (R$)
          <input inputMode="decimal" value={orc} onChange={(e) => setOrc(e.target.value)} />
        </label>
        <label className="campo">ACOS alvo (%)
          <input inputMode="decimal" value={alvo} onChange={(e) => setAlvo(e.target.value)} />
          {!okAlvo && alvo ? <span className="aviso-sku" style={{ fontSize: 12 }}>O Mercado Livre aceita entre 3% e 500%.</span> : null}
        </label>
        <div className="texto-ajuda">A mudança vai direto para a campanha no Mercado Livre.</div>
        <div className="acoes">
          <button type="button" className="botao" disabled={ocupado || !Object.keys(mudou).length} onClick={() => enviar(mudou, `Campanha "${c.nome}" atualizada no Mercado Livre.`)}>
            {ocupado ? "Enviando…" : "Salvar no Mercado Livre"}
          </button>
          {c.status === "active" || c.status === "paused" ? (
            <button type="button" className={c.status === "active" ? "botao-perigo" : "botao-sec"} disabled={ocupado}
              onClick={() => enviar({ status: c.status === "active" ? "paused" : "active" }, `Campanha "${c.nome}" ${c.status === "active" ? "pausada" : "ativada"}.`)}>
              {c.status === "active" ? "Pausar campanha" : "Ativar campanha"}
            </button>
          ) : null}
        </div>
      </aside>
    </div>
  );
}

// ------------------------------------------------------------------ calculadora de ACOS de equilíbrio
function Calculadora({ skus }: { skus: { sku: string; nome: string | null }[] }) {
  const [sku, setSku] = useState("");
  const [base] = useDados(() => (sku ? api.calculadoraBase(sku) : Promise.resolve(null)), [sku]);
  const [preco, setPreco] = useState("");
  const [custo, setCusto] = useState("");
  const [comissao, setComissao] = useState("");
  const [frete, setFrete] = useState("");
  const [imposto, setImposto] = useState("");
  const [extra, setExtra] = useState("");
  useEffect(() => {
    if (!base) return;
    const h = base.historico;
    setPreco(paraCampo(h?.preco_medio));
    setCusto(paraCampo(base.custo_atual ?? h?.custo ?? null));
    setComissao(paraCampo(h?.comissao, 1));
    setFrete(paraCampo(h?.frete));
    setImposto(paraCampo(base.aliquota, 1));
  }, [base]);

  const n = (s: string) => (s.trim() ? lerNumero(s) : 0);
  const pr = n(preco);
  const valido = pr > 0 && [custo, comissao, frete, imposto, extra].every((s) => !Number.isNaN(n(s)));
  const partes = valido
    ? [
        { nome: "Tarifa do ML", v: (pr * n(comissao)) / 100 },
        { nome: "Frete", v: n(frete) },
        { nome: "Custo do produto", v: n(custo) },
        { nome: "Imposto", v: (pr * n(imposto)) / 100 },
        { nome: "Embalagem e outros", v: n(extra) },
      ]
    : [];
  const sobra = valido ? pr - partes.reduce((s, x) => s + x.v, 0) : null;
  const eq = sobra !== null ? (sobra / pr) * 100 : null;

  return (
    <section className="cartao calc-acos" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div>
        <h2>Calculadora de ACOS de equilíbrio</h2>
        <div className="texto-ajuda">O maior ACOS que o produto aguenta sem dar prejuízo: o que sobra do preço depois de tarifa, frete, custo vigente e imposto. Escolha o produto para preencher com o histórico dos últimos 90 dias; dá para mudar qualquer valor.</div>
      </div>
      <label className="campo" style={{ maxWidth: 520 }}>Produto
        <select aria-label="Produto da calculadora" value={sku} onChange={(e) => setSku(e.target.value)}>
          <option value="">Escolha um produto…</option>
          {skus.map((s) => <option key={s.sku} value={s.sku}>{s.sku}{s.nome ? ` · ${s.nome}` : ""}</option>)}
        </select>
      </label>
      <div className="campos">
        <label className="campo">Preço de venda (R$)<input inputMode="decimal" value={preco} onChange={(e) => setPreco(e.target.value)} placeholder="0,00" /></label>
        <label className="campo">Custo do produto (R$)<input inputMode="decimal" value={custo} onChange={(e) => setCusto(e.target.value)} placeholder="0,00" /></label>
        <label className="campo">Tarifa do ML (%)<input inputMode="decimal" value={comissao} onChange={(e) => setComissao(e.target.value)} placeholder="0,0" /></label>
        <label className="campo">Frete por unidade (R$)<input inputMode="decimal" value={frete} onChange={(e) => setFrete(e.target.value)} placeholder="0,00" /></label>
        <label className="campo">Imposto (%)<input inputMode="decimal" value={imposto} onChange={(e) => setImposto(e.target.value)} placeholder="0,0" /></label>
        <label className="campo">Embalagem e outros (R$)<input inputMode="decimal" value={extra} onChange={(e) => setExtra(e.target.value)} placeholder="0,00" /></label>
      </div>
      {sku && base && !base.historico ? <div className="texto-ajuda">Sem vendas desse produto nos últimos 90 dias: preencha o preço.</div> : null}
      {eq !== null ? (
        <div className="resultado-acos">
          <div>
            <div className="rot">ACOS de equilíbrio</div>
            <div className={`val${eq <= 0 ? " neg" : ""}`}>{pct(eq)}</div>
            <small>{eq <= 0 ? "Esse preço já dá prejuízo sem publicidade." : `Sobram ${brl(sobra)} por unidade para pagar a publicidade. Com ACOS acima de ${pct(eq)}, cada venda pela publicidade dá prejuízo.`}</small>
          </div>
          <ul>
            {partes.filter((x) => x.v).map((x) => <li key={x.nome}><span>{x.nome}</span><b>− {brl(x.v)}</b></li>)}
            <li className="total"><span>Sobra antes da publicidade</span><b>{brl(sobra)}</b></li>
          </ul>
        </div>
      ) : null}
    </section>
  );
}

// ------------------------------------------------------------------ lançamento manual (sem dado do ML)
function LancamentoManual({ aoMudar }: { aoMudar: () => void }) {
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
      aoMudar();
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
            <h2>Lançar gasto à mão</h2>
            <div className="texto-ajuda">
              Só vale para os dias sem dado do Product Ads (antes da integração, ou mais de 90 dias atrás): nos dias com
              dado do Mercado Livre, o painel usa o gasto real de cada anúncio e ignora o lançamento manual. No Mercado Livre, abra <b>Publicidade → Product Ads</b>, escolha o mês e veja o <b>investimento</b>. Lance o total do mês para a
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
                          aoMudar();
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

