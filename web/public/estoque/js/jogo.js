/* Jogo: score, conquistas, avisos, sincronização e som. A cena 2D do Armazém fica em cena.js */
/* ---------- gamificação (tudo com dados reais) ---------- */
const SCORE = [
  {
    n: "Anúncios vinculados a produtos",
    p: 30,
    v: () => (S.listings.length ? S.listings.filter((l) => l.comp.length).length / S.listings.length : 0),
    go: "anuncios",
  },
  { n: "Mercado Livre conectado", p: 20, v: () => +S.conn.ml, go: "configuracoes" },
  {
    n: "Depósitos com endereço físico",
    p: 15,
    v: () => (S.deps.length ? S.deps.filter((d) => d.end).length / S.deps.length : 0),
    go: "configuracoes",
  },
  { n: "Limite de envio preenchido", p: 10, v: () => +!!S.cutoff.ml, go: "configuracoes" },
  {
    n: "Todo produto com prateleira e saldo",
    p: 10,
    v: () => (S.skus.length ? S.skus.filter((s) => qtyIn(s.sku) > 0).length / S.skus.length : 0),
    go: "estoque",
  },
  { n: "Envio do disponível ao ML ligado", p: 10, v: () => +S.syncOn, go: "configuracoes" },
  {
    n: "Alertas sonoros escolhidos",
    p: 5,
    v: () => (Object.values(S.snd).some((x) => x.on) ? 1 : 0),
    go: "configuracoes",
  },
];
const score = () => Math.round(SCORE.reduce((t, s) => t + s.p * s.v(), 0));
const ACH = [
  { id: "porta", n: "Porta aberta", d: "Mercado Livre conectado", ok: () => S.conn.ml },
  {
    id: "kits",
    n: "Mestre dos kits",
    d: "3 ou mais anúncios kit",
    ok: () => S.listings.filter(isKit).length >= 3,
  },
  { id: "full", n: "Caminhão pro Full", d: "Criou um envio Full", ok: () => S.shipments.length > 0 },
  { id: "nfr", n: "NF relâmpago", d: "Separação até 5 min após a venda", ok: () => !!S.met.nf_rapida },
  {
    id: "vinc",
    n: "Tudo vinculado",
    d: "Nenhum anúncio sem produto",
    ok: () => S.listings.length > 0 && S.listings.every((l) => l.comp.length),
  },
  {
    id: "prazo",
    n: "Dez no prazo",
    d: "10 envios no prazo hoje",
    ok: () => (S.met.enviados_hoje || 0) - (S.met.atrasados_hoje || 0) >= 10,
  },
];
const MIS = [
  {
    n: "Cadastrar os itens dos anúncios novos",
    ok: () => S.listings.length > 0 && S.listings.every((l) => l.comp.length),
    go: "anuncios",
  },
  { n: "Cadastrar um produto", ok: () => S.skus.length > 0, go: "estoque" },
  { n: "Criar um envio para o Full", ok: () => S.shipments.length > 0, go: "envio-full" },
  { n: "Separar um pedido em até 5 min da venda", ok: () => !!S.met.nf_rapida, go: "pedidos" },
  { n: "Responder uma pergunta pelo app", ok: () => S.questions.some((q) => q.app), go: "perguntas" },
];
function checkAch() {
  let mudou = false;
  for (const a of ACH)
    if (!S.ach.has(a.id) && a.ok()) {
      S.ach.add(a.id);
      mudou = true;
      if (S.achInit) aviso("conquista", "Conquista: " + a.n, {});
    }
  if (mudou || !S.achInit) {
    S.achInit = true;
    try {
      localStorage.setItem("ep-ach", JSON.stringify([...S.ach]));
    } catch (_) {}
  }
}

/* ---------- eventos reais: feed, som, toast e animação ---------- */
const TOAST = {
  anuncio_novo: 1,
  resposta_externa: 1,
  pergunta: 1,
  limite: 1,
  atraso: 1,
  ruptura: 1,
  conquista: 1,
  baixo: 1,
  full_recebido: 1,
  falta: 1,
  erro_sync: 1,
  cancelada: 1,
  venda: 1,
};
const SNDOF = {
  venda: "venda",
  pergunta: "pergunta",
  aguardando_nf: "nf",
  limite: "limite",
  ruptura: "baixo",
  baixo: "baixo",
  atraso: "limite",
};
function aviso(tipo, txt, d) {
  const k = SNDOF[tipo];
  if (k && S.snd[k]?.on) beep(S.snd[k].t);
  // no armazém o aviso aparece como bilhete dentro da cena; nas outras abas, como toast
  if (!(typeof bilhete === "function" && bilhete(tipo, txt)) && TOAST[tipo]) toast(txt);
  anim(tipo, d);
}
function animDados(e) {
  const d = e.dados || {};
  switch (e.tipo) {
    case "venda":
      return { o: { full: !!d.full, ch: "ml" } };
    case "nf_emitida":
      return { o: { picks: d.picks || [] } };
    case "produto":
      return { s: { sku: d.sku }, a: d.a };
    case "envio_criado":
      return { e: { picks: d.picks || [] } };
    case "pergunta":
      return { q: { ch: "ml" } };
    case "sync":
      return { ch: "ml" };
    default:
      return d;
  }
}

/* ---------- sincronização com o servidor ---------- */
let ocupado = false,
  falhas = 0;
async function carregar() {
  aplicar(await api("/api/estoque/estado"));
  fillSelects();
  checkAch();
  render();
}
async function tick() {
  if (ocupado || !S.pronto) return;
  ocupado = true;
  try {
    const r = await api("/api/estoque/novidades?desde=" + S.last);
    falhas = 0;
    if (r.eventos.length) {
      S.last = r.ultimo;
      await carregar();
      for (const e of r.eventos) aviso(e.tipo, e.texto, animDados(e));
    }
    avisoTopo();
  } catch (e) {
    falhas++;
    if (falhas === 3) toast(e.message);
  } finally {
    ocupado = false;
  }
}
async function acao(fn, okMsg, idMsg) {
  try {
    const r = await fn();
    if (idMsg && okMsg) msg(idMsg, typeof okMsg === "function" ? okMsg(r) : okMsg, 1);
    const s = r && r.sync;
    if (s && s.erro) toast("Mercado Livre: " + s.erro);
    await tick();
    return r;
  } catch (e) {
    idMsg ? msg(idMsg, e.message) : toast(e.message);
    return null;
  }
}
function avisoTopo() {
  const t = $("#avisoTopo");
  let h = "";
  if (S.pronto && !S.mlcfg.configurado)
    h =
      "O servidor ainda não tem os dados da aplicação do Mercado Livre. Veja o passo a passo no LEIA-ME do repositório.";
  else if (S.pronto && !S.conn.ml)
    h =
      'Mercado Livre não conectado. <a href="/integracoes">Conectar na tela Integrações</a> e depois volte aqui para importar os anúncios.';
  else if (S.pronto && !S.syncOn)
    h =
      'Modo ensaio: o app calcula o disponível, mas ainda não envia ao Mercado Livre. Confira os números e <a href="#configuracoes">ligue o envio em Configurações</a>.';
  t.innerHTML = h;
  t.hidden = !h;
  const ult = S.feed.find((f) => String(f.src).startsWith("webhook"));
  $("#lbStatus").textContent = S.conn.ml
    ? ult
      ? "Último aviso do ML: " + quando(ult.T)
      : "Aguardando avisos do ML"
    : "ML desconectado";
}

/* ---------- som ---------- */
let ac;
function beep(t) {
  if (!S.sound) return;
  try {
    ac = ac || new AudioContext();
    const seq = {
      moeda: [
        [988, 0.07],
        [1319, 0.14],
      ],
      sino: [[1568, 0.3]],
      bip: [
        [660, 0.08],
        [0, 0.05],
        [660, 0.08],
      ],
      alarme: [
        [440, 0.12],
        [330, 0.12],
        [440, 0.12],
      ],
    }[t];
    let x = ac.currentTime;
    for (const [f, d] of seq) {
      if (f) {
        const o = ac.createOscillator(),
          g = ac.createGain();
        o.type = "square";
        o.frequency.value = f;
        g.gain.setValueAtTime(0.05, x);
        g.gain.exponentialRampToValueAtTime(0.001, x + d);
        o.connect(g).connect(ac.destination);
        o.start(x);
        o.stop(x + d);
      }
      x += d;
    }
  } catch (e) {}
}
function toast(m) {
  const t = document.createElement("div");
  t.className = "toast";
  t.textContent = m;
  $("#toasts").prepend(t);
  setTimeout(() => t.remove(), 5200);
  while ($("#toasts").children.length > 3) $("#toasts").lastChild.remove();
}

