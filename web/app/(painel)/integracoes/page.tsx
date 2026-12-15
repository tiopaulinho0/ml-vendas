"use client";
import { useEffect, useRef, useState } from "react";
import { Carregando, Erro, useDados } from "@/components/Estados";
import { Aviso, BotaoRemover, hojeISO } from "@/components/Form";
import { api, avisarMudanca } from "@/lib/api";
import { num, textoAtualizado } from "@/lib/formato";

type Msg = { ok: boolean; texto: string } | null;
const erroTexto = (e: unknown) => (e instanceof Error ? e.message : "Algo deu errado.");
const diasAtras = (n: number) => {
  const d = new Date(Date.now() - n * 86400000);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export default function Integracoes() {
  const [r, erro, carregando, recarregar] = useDados(() => api.integracoes(), []);
  const [msg, setMsg] = useState<Msg>(null);
  const [ocupado, setOcupado] = useState<"" | "conectar" | "buscar">("");
  const [inicio, setInicio] = useState(diasAtras(7));
  const [fim, setFim] = useState(hojeISO());
  const tratouRetorno = useRef(false);

  // volta da autorização do Mercado Livre: /integracoes?code=...&state=...
  useEffect(() => {
    if (tratouRetorno.current) return;
    tratouRetorno.current = true;
    const q = new URLSearchParams(window.location.search);
    const code = q.get("code");
    const state = q.get("state");
    const falha = q.get("error");
    if (!code && !falha) return;
    window.history.replaceState(null, "", "/integracoes");
    if (falha) {
      setMsg({ ok: false, texto: `O Mercado Livre não autorizou: ${q.get("error_description") || falha}` });
      return;
    }
    setOcupado("conectar");
    api.mlConcluir(code!, state ?? "")
      .then((x) => {
        setMsg({ ok: true, texto: `Painel conectado ao Mercado Livre${x.conta ? ` (conta ${x.conta.apelido})` : ""}!` });
        recarregar();
        avisarMudanca();
      })
      .catch((e) => setMsg({ ok: false, texto: erroTexto(e) }))
      .finally(() => setOcupado(""));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function conectar() {
    setOcupado("conectar");
    setMsg(null);
    try {
      const { url } = await api.mlLink();
      window.location.href = url;
    } catch (e) {
      setMsg({ ok: false, texto: erroTexto(e) });
      setOcupado("");
    }
  }

  async function buscar() {
    setOcupado("buscar");
    setMsg(null);
    try {
      const x = await api.mlBuscar(inicio, fim);
      setMsg({
        ok: true,
        texto: `${num(x.pedidos)} pedido${x.pedidos === 1 ? "" : "s"} encontrado${x.pedidos === 1 ? "" : "s"} no Mercado Livre: ${num(x.novas)} venda${x.novas === 1 ? " nova gravada" : "s novas gravadas"}, ${num(x.canceladas)} marcada${x.canceladas === 1 ? "" : "s"} como cancelada${x.canceladas === 1 ? "" : "s"}.`,
      });
      recarregar();
      avisarMudanca();
    } catch (e) {
      setMsg({ ok: false, texto: `A busca parou: ${erroTexto(e)}` });
    } finally {
      setOcupado("");
    }
  }

  const ml = r?.mercado_livre;
  const ultima = textoAtualizado(ml?.ultima_busca);

  return (
    <>
      <header className="topo">
        <div>
          <h1>Integrações</h1>
          <div className="sub">Contas de marketplace conectadas ao painel.</div>
        </div>
      </header>
      <Aviso msg={msg} />
      {erro ? <Erro mensagem={erro} tentar={recarregar} /> : null}
      {!r && !erro ? <Carregando altura={260} /> : null}

      {ml ? (
        <section className="cartao" style={{ display: "flex", flexDirection: "column", gap: 16, opacity: carregando ? 0.7 : 1 }}>
          <div className="integ">
            <div className="logo ml" aria-hidden="true">ML</div>
            <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
              <h2>Mercado Livre</h2>
              {ml.conectado ? (
                <span className="status"><span className="ponto" /><span>Conectado{ml.conta ? <> à conta <b>{ml.conta.apelido}</b></> : null}</span></span>
              ) : (
                <span className="status"><span className="ponto off" />Não conectado</span>
              )}
              <div className="texto-ajuda">
                {ultima ? <>Última busca: {ultima.replace("Atualizado ", "")}{ml.ultimo_resultado ? ` · ${ml.ultimo_resultado}` : ""}. </> : null}
                A busca automática roda a cada 12 horas (06:17 e 18:17) e traz os pedidos dos últimos 7 dias.
              </div>
            </div>
          </div>

          {!ml.configurado ? (
            <div className="alerta medio">
              <div>
                <b>Falta um passo no servidor.</b> Para conectar e buscar vendas por aqui, o servidor precisa dos dados da aplicação do
                Mercado Livre (as variáveis <code className="cod">ML_APP_ID</code>, <code className="cod">ML_CLIENT_SECRET</code> e{" "}
                <code className="cod">ML_REDIRECT_URI</code> no Render). Enquanto isso, a busca automática (a cada 12 horas) continua funcionando.
              </div>
            </div>
          ) : !ml.conectado ? (
            <div className="acoes">
              <button type="button" className="botao" disabled={!!ocupado} onClick={conectar}>
                {ocupado === "conectar" ? "Abrindo o Mercado Livre…" : "Conectar com o Mercado Livre"}
              </button>
              <span className="texto-ajuda">Você vai para o Mercado Livre, autoriza o acesso e volta para cá.</span>
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div className="titulo-grupo">Buscar vendas agora</div>
              <div className="acoes" style={{ alignItems: "flex-end" }}>
                <label className="campo" style={{ minWidth: 160 }}>De
                  <input type="date" value={inicio} max={fim} onChange={(e) => setInicio(e.target.value)} />
                </label>
                <label className="campo" style={{ minWidth: 160 }}>Até
                  <input type="date" value={fim} min={inicio} max={hojeISO()} onChange={(e) => setFim(e.target.value)} />
                </label>
                <button type="button" className="botao" disabled={!!ocupado || !inicio || !fim} onClick={buscar}>
                  {ocupado === "buscar" ? "Buscando… pode levar um minuto" : "Buscar vendas"}
                </button>
              </div>
              <div className="texto-ajuda" style={{ fontSize: 12 }}>
                Só entram pedidos que ainda não estão no painel. Os que já estão não mudam de valor; só passam a canceladas se o Mercado
                Livre cancelar. Até 92 dias por busca.
              </div>
            </div>
          )}

          <details className="saiba">
            <summary>Como os valores da busca automática são calculados</summary>
            <ul>
              <li><b>Receita</b> = preço × unidades. <b>Tarifa</b> = comissão do Mercado Livre por unidade × unidades.</li>
              <li><b>Frete</b> = custo do envio cobrado de você (dividido entre os produtos do mesmo envio).</li>
              <li>Bônus e reembolsos parciais não vêm por aqui, então o lucro dessas vendas é uma <b>estimativa</b>. Elas aparecem com a marca <span className="chip api">API</span> na tela Vendas.</li>
              <li>Para fechar o mês com os valores exatos, importe o relatório Excel na tela Vendas: ele substitui essas vendas sem duplicar.</li>
            </ul>
          </details>

          {ml.conectado && ml.configurado ? (
            <div className="acoes" style={{ borderTop: "1px solid rgba(17,17,17,.06)", paddingTop: 12 }}>
              <span className="texto-ajuda">Desconectar para também a busca automática, até você conectar de novo.</span>
              <BotaoRemover rotulo="Desconectar" descricao="Mercado Livre" aoConfirmar={async () => {
                try {
                  await api.mlDesconectar();
                  setMsg({ ok: true, texto: "Painel desconectado do Mercado Livre." });
                  recarregar();
                  avisarMudanca();
                } catch (e) {
                  setMsg({ ok: false, texto: erroTexto(e) });
                }
              }} />
            </div>
          ) : null}
        </section>
      ) : null}

      {r ? (
        <div className="linha">
          {["Shopee", "Amazon"].map((n) => (
            <section key={n} className="cartao em-breve" style={{ flex: "1 1 260px" }}>
              <div className="integ">
                <div className="logo cinza" aria-hidden="true">{n.slice(0, 2).toUpperCase()}</div>
                <div><h2>{n}</h2><div className="texto-ajuda">Em breve.</div></div>
              </div>
            </section>
          ))}
        </div>
      ) : null}
    </>
  );
}
