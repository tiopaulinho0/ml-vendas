"use client";
import { useEffect, useMemo, useState } from "react";
import { Carregando, Erro, Foto, useDados } from "@/components/Estados";
import { api } from "@/lib/api";
import { brl, dataBR, pct } from "@/lib/formato";

type Valores = { custo: string; extra: string; frete: string; fixo: string; comissao: string; imposto: string; publicidade: string; margem: string; preco: string };
const VAZIO: Valores = { custo: "", extra: "0", frete: "0", fixo: "0", comissao: "12", imposto: "0", publicidade: "0", margem: "20", preco: "" };

// Mesma conta do core.py (preco_minimo / simular_preco)
function calcular(v: Valores) {
  const n = (k: keyof Valores) => Math.max(0, Number(String(v[k]).replace(",", ".")) || 0);
  const fixos = n("custo") + n("extra") + n("frete") + n("fixo");
  const pcts = (n("comissao") + n("imposto") + n("publicidade")) / 100;
  const den = 1 - pcts - n("margem") / 100;
  const minimo = den > 0 ? fixos / den : null;
  const equilibrio = 1 - pcts > 0 ? fixos / (1 - pcts) : null;
  const simular = (preco: number) => {
    const linhas = [
      { item: "Custo do produto", valor: n("custo"), cor: "#5B5B5B" },
      { item: "Tarifa do Mercado Livre", valor: (preco * n("comissao")) / 100, cor: "#2968C8" },
      { item: "Frete", valor: n("frete"), cor: "#7FB2FF" },
      { item: "Custo fixo do ML", valor: n("fixo"), cor: "#A9C8F5" },
      { item: "Imposto", valor: (preco * n("imposto")) / 100, cor: "#9A9A9A" },
      { item: "Publicidade", valor: (preco * n("publicidade")) / 100, cor: "#C4C4C4" },
      { item: "Embalagem e outros", valor: n("extra"), cor: "#DCDCD6" },
    ].filter((l) => l.valor > 0.004);
    const lucro = preco - linhas.reduce((s, l) => s + l.valor, 0);
    return { linhas, lucro, margem: preco ? (lucro / preco) * 100 : null };
  };
  return { minimo, equilibrio, simular, margemDesejada: n("margem") };
}

export default function Calculadora() {
  const [produtos] = useDados(() => api.produtos(), []);
  const [sku, setSku] = useState("");
  const [base, erro, carregando, recarregar] = useDados(() => api.calculadoraBase(sku || undefined), [sku]);
  const [v, setV] = useState<Valores>(VAZIO);

  // ao escolher um produto, preenche com o histórico real dele
  useEffect(() => {
    if (!base) return;
    const h = base.historico;
    setV((atual) => ({
      ...atual,
      custo: h?.custo != null ? String(h.custo) : sku ? "" : atual.custo,
      frete: h ? h.frete.toFixed(2) : atual.frete,
      comissao: h ? h.comissao.toFixed(2) : atual.comissao,
      imposto: String(base.aliquota ?? 0),
      publicidade: (base.tacos ?? 0).toFixed(2),
      preco: h ? h.preco_medio.toFixed(2) : "",
    }));
  }, [base, sku]);

  const c = useMemo(() => calcular(v), [v]);
  const precoSim = Number(String(v.preco).replace(",", ".")) || c.minimo || 0;
  const sim = precoSim ? c.simular(precoSim) : null;
  const comp = c.minimo ? c.simular(c.minimo) : null;
  const produto = produtos?.find((p) => p.sku === sku);
  const campo = (k: keyof Valores, rotulo: string, passo = "0.01") => (
    <label className="campo">{rotulo}
      <input type="number" inputMode="decimal" min="0" step={passo} value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} />
    </label>
  );

  return (
    <>
      <header className="topo">
        <div>
          <h1>Calculadora de preço</h1>
          <div className="sub">Escolha um produto para preencher com as vendas reais dele, ou digite os valores.</div>
        </div>
      </header>

      <div className="linha" style={{ alignItems: "flex-start" }}>
        <section className="cartao" style={{ flex: "3 1 420px", minWidth: 0, display: "flex", flexDirection: "column", gap: 18 }}>
          <label className="campo">Produto
            <select value={sku} onChange={(e) => setSku(e.target.value)}>
              <option value="">Produto novo (digitar os valores)</option>
              {(produtos ?? []).map((p) => <option key={p.sku} value={p.sku}>{p.sku} — {(p.nome ?? "").slice(0, 50)}</option>)}
            </select>
          </label>
          {erro ? <Erro mensagem={erro} tentar={recarregar} /> : null}
          {carregando && sku ? <Carregando altura={56} /> : null}
          {base?.historico && produto ? (
            <div className="produto" style={{ padding: 12, border: "1px solid var(--borda)", borderRadius: 12, background: "rgba(255,255,255,.6)" }}>
              <Foto url={produto.foto} sku={produto.sku} tam={46} />
              <div style={{ fontSize: 13 }}>
                <b>{produto.nome ?? produto.sku}</b>
                <small>{base.historico.vendas} vendas entre {dataBR(base.historico.desde)} e {dataBR(base.historico.ate)} · preço médio {brl(base.historico.preco_medio)}</small>
              </div>
            </div>
          ) : null}
          <div className="titulo-grupo">Custos por unidade (R$)</div>
          <div className="campos">
            {campo("custo", "Custo do produto")}
            {campo("extra", "Embalagem e outros")}
            {campo("frete", "Frete pago por você")}
            {campo("fixo", "Custo fixo do ML")}
          </div>
          <div className="titulo-grupo">Percentuais sobre o preço (%)</div>
          <div className="campos">
            {campo("comissao", "Tarifa de venda", "0.1")}
            {campo("imposto", "Imposto", "0.1")}
            {campo("publicidade", "Publicidade", "0.1")}
            {campo("margem", "Margem desejada", "1")}
          </div>
          {base?.historico ? (
            <div className="alerta medio" style={{ fontSize: 12 }}>
              <div>A <b>tarifa de venda</b> foi preenchida com a média real deste produto e <b>já inclui o custo fixo do Mercado Livre</b>{" "}
                (cobrado em itens abaixo de R$ 79). Deixe o campo &quot;Custo fixo do ML&quot; em zero para não contar duas vezes.</div>
            </div>
          ) : null}
          <div style={{ fontSize: 12, color: "var(--texto-3)" }}>
            Abaixo de R$ 79 o Mercado Livre cobra um custo por unidade, que varia com peso e preço; acima disso o frete grátis é obrigatório.
            Confira os dois valores no simulador do Mercado Livre.
          </div>
        </section>

        <section style={{ flex: "2 1 340px", minWidth: 0, display: "flex", flexDirection: "column", gap: 14 }}>
          <div className="destaque">
            <div className="rot">Preço mínimo para {pct(c.margemDesejada)} de margem</div>
            <div className="val" style={{ fontSize: 40 }}>{c.minimo ? brl(c.minimo) : "impossível"}</div>
            <div className="sub">{c.minimo ? `Lucro de ${brl((c.minimo * c.margemDesejada) / 100)} por unidade` : "Tarifa + imposto + anúncios + margem chegam a 100% do preço."}</div>
          </div>
          <div className="linha">
            <div className="cartao" style={{ flex: "1 1 140px", padding: 16 }}>
              <div style={{ fontSize: 12, color: "var(--texto-2)", fontWeight: 600 }}>Preço de equilíbrio</div>
              <div style={{ fontSize: 22, fontWeight: 800, marginTop: 4 }}>{brl(c.equilibrio)}</div>
              <div style={{ fontSize: 12, color: "var(--texto-3)", marginTop: 2 }}>abaixo disso dá prejuízo</div>
            </div>
            <div className="cartao" style={{ flex: "1 1 160px", padding: 16 }}>
              <label className="campo" style={{ fontSize: 12 }}>Se eu vender por (R$)
                <input type="number" inputMode="decimal" min="0" step="0.5" value={v.preco} placeholder={c.minimo ? c.minimo.toFixed(2) : ""}
                  onChange={(e) => setV({ ...v, preco: e.target.value })} />
              </label>
              {sim ? <div className={sim.lucro < 0 ? "ruim" : "bom"} style={{ fontSize: 13, marginTop: 8 }}>
                {sim.lucro < 0 ? "Prejuízo" : "Lucro"} de {brl(Math.abs(sim.lucro))} · margem {pct(sim.margem)}</div> : null}
            </div>
          </div>
          {comp && c.minimo ? (
            <div className="cartao" style={{ padding: "16px 18px", display: "flex", flexDirection: "column", gap: 10 }}>
              <div style={{ fontSize: 14, fontWeight: 700 }}>Composição do preço mínimo</div>
              <div style={{ display: "flex", height: 14, borderRadius: 7, overflow: "hidden", gap: 2 }} aria-hidden="true">
                {comp.linhas.map((l) => <div key={l.item} style={{ flex: l.valor, background: l.cor }} />)}
                <div style={{ flex: Math.max(0, comp.lucro), background: "#00873F" }} />
              </div>
              {[...comp.linhas, { item: "Seu lucro", valor: comp.lucro, cor: "#00873F" }].map((l) => (
                <div key={l.item} style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13 }}>
                  <span style={{ width: 10, height: 10, borderRadius: 3, background: l.cor, flex: "none" }} />
                  <span style={{ flex: 1 }}>{l.item}</span>
                  <span style={{ fontWeight: 600 }}>{brl(l.valor)}</span>
                </div>
              ))}
            </div>
          ) : null}
        </section>
      </div>
    </>
  );
}
