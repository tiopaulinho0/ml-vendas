/* Base: utilidades, conversa com o servidor, estado e regras de estoque usadas na tela */
const $ = (s) => document.querySelector(s),
  $$ = (s) => [...document.querySelectorAll(s)];
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const CH = { ml: { n: "Mercado Livre", s: "ML" } };
const chip = (ch) => `<span class="chip ${ch}">${CH[ch].s}</span>`;
/* tempo: minutos desde 1970 (UTC). hm mostra no fuso do navegador */
const nowMin = () => Math.floor(Date.now() / 60000);
const min = (s) => (s ? Math.floor(Date.parse(s) / 60000) : null);
const hm = (m) =>
  m == null
    ? "--:--"
    : new Date(m * 60000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
const dia = (m) => new Date(m * 60000).toDateString();
const dayLbl = (m) =>
  dia(m) === dia(S.T)
    ? "hoje"
    : dia(m) === dia(S.T + 1440)
      ? "amanhã"
      : new Date(m * 60000).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
const quando = (m) =>
  m == null
    ? ""
    : dia(m) === dia(S.T)
      ? hm(m)
      : new Date(m * 60000).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" }) + " " + hm(m);
const dur = (m) => (m >= 60 ? Math.floor(m / 60) + "h" + String(m % 60).padStart(2, "0") : m + " min");
const norm = (s) => String(s).toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
const meiaNoite = () => {
  const d = new Date();
  d.setHours(0, 0, 0, 0);
  return Math.floor(d.getTime() / 60000);
};

/* ---------- servidor ---------- */
const API = ((window.EP || {}).api || "").replace(/\/$/, "");
function sessao() {
  try {
    const s = JSON.parse(localStorage.getItem("duo_sessao") || "null");
    if (!s || !s.token || s.expira_em * 1000 < Date.now()) return null;
    return s;
  } catch (_) {
    return null;
  }
}
const entrar = () => {
  location.href = "/login?volta=" + encodeURIComponent("/estoque" + location.hash);
};
if (!sessao()) entrar();
async function api(caminho, corpo, metodo) {
  const s = sessao();
  if (!s) {
    entrar();
    throw new Error("Faça login");
  }
  let r;
  try {
    r = await fetch(API + caminho, {
      method: metodo || (corpo === undefined ? "GET" : "POST"),
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + s.token },
      body: corpo === undefined ? undefined : JSON.stringify(corpo),
    });
  } catch (_) {
    throw new Error(
      "Não consegui falar com o servidor. Ele pode estar acordando: tente de novo em alguns segundos.",
    );
  }
  if (r.status === 401) {
    entrar();
    throw new Error("Sessão expirada");
  }
  let j = null;
  try {
    j = await r.json();
  } catch (_) {}
  if (!r.ok) throw new Error(j && typeof j.detail === "string" ? j.detail : "Erro " + r.status);
  return j;
}

/* ---------- estado (vem do servidor) ---------- */
const lerLS = (k, p) => {
  try {
    const v = localStorage.getItem(k);
    return v ? JSON.parse(v) : p;
  } catch (_) {
    return p;
  }
};
const S = {
  T: nowMin(),
  sound: false,
  work: false,
  pronto: false,
  last: 0,
  viewDep: null,
  drafts: {},
  deps: [],
  skus: [],
  addrs: [],
  saldo: {},
  listings: [],
  orders: [],
  shipments: [],
  questions: [],
  moves: [],
  feed: [],
  conn: { ml: false },
  mlcfg: {},
  cutoff: { ml: "" },
  syncOn: false,
  health: 0,
  streak: 0,
  ruptToday: false,
  met: {},
  impact: null,
  v7: {},
  snd: lerLS("ep-snd", {
    venda: { on: true, t: "moeda" },
    pergunta: { on: true, t: "bip" },
    nf: { on: false, t: "sino" },
    limite: { on: true, t: "alarme" },
    baixo: { on: true, t: "alarme" },
  }),
  ach: new Set(lerLS("ep-ach", null) || []),
  achInit: lerLS("ep-ach", null) !== null,
  avisados: new Set(),
};
function aplicar(x) {
  S.deps = x.depositos.map((d) => ({ id: String(d.id), nome: d.nome, end: d.endereco, lay: d.layout || {} }));
  S.skus = x.produtos
    .map((p) => ({ sku: p.sku, nome: p.nome, col: p.cor || "#cccccc" }))
    .sort((a, b) => a.sku.localeCompare(b.sku, "pt-BR", { numeric: true }));
  S.addrs = x.prateleiras.map((p) => p.deposito_id + "/" + p.codigo);
  S.saldo = {};
  for (const p of x.prateleiras) {
    (S.saldo[p.sku] = S.saldo[p.sku] || {})[p.deposito_id + "/" + p.codigo] = p.saldo;
  }
  S.unCaixa = {};
  for (const p of x.prateleiras) if (p.un_caixa) S.unCaixa[p.deposito_id + "/" + p.codigo] = p.un_caixa;
  S.livre = x.livres || {};
  S.reserva = x.reservas || {};
  S.listings = x.anuncios.map((a) => ({
    id: a.chave,
    item: a.item_id,
    ch: "ml",
    tit: a.titulo + (a.variacao_nome ? " · " + a.variacao_nome : ""),
    loc: a.origem,
    comp: a.comp || [],
    sug: a.sug || [],
    conf: a.confianca,
    novo: !!a.novo,
    T: min(a.chegou_em),
    status: a.status,
    qml: a.qtd_ml,
    qdep: a.qtd_dep_ml,
    img: a.thumbnail || "",
    vend: a.vendidos || 0,
    calc: a.calculado,
    disp: a.disponivel ?? null,
    dispDep: a.disponivel_dep ?? 0,
    sent: a.enviado,
    sentT: min(a.enviado_em),
    err: a.erro_envio,
    link: a.permalink,
    skuMl: a.sku_ml,
  }));
  S.orders = x.pedidos.map((o) => ({
    id: o.id,
    lid: o.chave,
    qtd: o.qtd || 1,
    ch: "ml",
    st: o.etapa,
    T: min(o.criado_em),
    dl: min(o.limite_em),
    full: !!o.full_ml,
    picks: o.picks || [],
    tShip: min(o.enviado_em),
    late: !!o.atrasado,
    tit: o.titulo,
    valor: o.valor ?? null,
  }));
  S.shipments = x.envios_full.map((e) => ({
    id: "ENV-" + e.id,
    n: e.id,
    lid: e.chave,
    ch: "ml",
    q: e.qtd,
    st: e.status,
    T: min(e.criado_em),
    tR: min(e.recebido_em),
    qr: e.recebido_qtd ?? null,
    picks: e.picks || [],
  }));
  S.questions = x.perguntas.map((q) => ({
    id: q.id,
    ch: "ml",
    lid: q.item_id,
    T: min(q.criado_em),
    q: q.texto,
    a: q.status === "ANSWERED" ? q.resposta || "(respondida)" : null,
    fechada: q.status !== "UNANSWERED" && q.status !== "ANSWERED",
    via: q.via === "fora" ? "direto no site do Mercado Livre" : null,
    app: q.via === "app",
    aT: min(q.respondida_em),
  }));
  S.moves = x.movimentos.map((m) => ({
    T: min(m.quando),
    tipo: m.tipo,
    sku: m.sku,
    de: m.de,
    para: m.para,
    q: m.qtd,
    ref: m.ref,
  }));
  S.feed = [...x.eventos].reverse().map((e) => ({ T: min(e.quando), src: e.origem || "app", txt: e.texto }));
  S.conn = { ml: !!x.ml.conectado };
  S.mlcfg = x.ml;
  S.cutoff = { ml: x.config.corte_ml || "" };
  S.syncOn = !!x.config.sync_ativo;
  S.avatares = x.config.avatares || {};
  S.met = x.metricas;
  S.health = x.metricas.saude;
  S.streak = x.metricas.ofensiva;
  S.ruptToday = x.metricas.ruptura_hoje;
  S.impact = x.impacto;
  S.v7 = x.vendas_7d || {};
  if (!S.pronto) {
    S.last = x.ultimo_evento || 0;
  }
  if (!S.viewDep || !DEP(S.viewDep)) S.viewDep = S.deps[0]?.id || null;
  S.pronto = true;
}

/* ---------- estoque: os números vêm prontos do servidor (estoque.py); a tela só mostra ---------- */
const L = (id) => S.listings.find((l) => l.id === id),
  SKU = (id) => S.skus.find((s) => s.sku === id),
  LI = (item) => S.listings.find((l) => l.item === item);
const depOf = (a) => String(a).split("/")[0],
  codeOf = (a) => String(a).split("/")[1] || a,
  DEP = (id) => S.deps.find((d) => d.id === String(id));
const skuAt = (a) => S.skus.find((s) => S.saldo[s.sku]?.[a] !== undefined);
const where = (a) =>
  a && String(a).includes("/") && DEP(depOf(a)) ? DEP(depOf(a)).nome + " · " + codeOf(a) : (a ?? "");
const shelfOf = (dep, sku) =>
  S.addrs.find((a) => depOf(a) === String(dep) && S.saldo[sku]?.[a] !== undefined);
const qtyIn = (sku) => S.addrs.reduce((t, a) => t + (S.saldo[sku]?.[a] || 0), 0);
const open = (o) => o.st === "venda" || o.st === "nf";
// reservado e livre por SKU: calculados no servidor (reservas/livres)
const reserved = (sku) => S.reserva[sku] || 0;
const free = (sku) => (sku in S.livre ? S.livre[sku] : qtyIn(sku));
const fullQ = (l) => Math.max(0, l.qml || 0);
const temFull = (l) => l.loc === "full" || l.loc === "misto",
  temDep = (l) => l.loc !== "full";
const LOCN = { dep: "Depósito", full: "Full ML", misto: "Full + depósito" };
// disponível do anúncio: calculado no servidor (disponivel / disponivel_dep)
const depAvail = (l) => (l.comp.length ? l.dispDep : 0);
const avail = (l) => (l.comp.length ? l.disp : null);
// simulação para uma composição ainda não salva (formulário e sugestões): menor floor(livre ÷ unidades)
const porComp = (comp) =>
  comp.length ? Math.max(0, Math.min(...comp.map((c) => Math.floor(Math.max(0, free(c.sku)) / c.u)))) : null;
const isKit = (l) => l.comp.length > 1 || l.comp.some((c) => c.u > 1);
const usedBy = (sku) => S.listings.filter((l) => l.comp.some((c) => c.sku === sku));
const transit = (l) =>
  S.shipments.filter((e) => e.lid === l.id && e.st !== "recebido").reduce((a, e) => a + e.q, 0);
const inFull = (sku) =>
  S.listings.filter(temFull).reduce((t, l) => {
    const c = l.comp.find((c) => c.sku === sku);
    return t + (c ? c.u * (fullQ(l) + transit(l)) : 0);
  }, 0);
// prévia do que sai de cada prateleira num envio ao Full (o servidor refaz e decide ao registrar)
function pick(comp, mult) {
  const picks = [];
  for (const c of comp) {
    let need = c.u * mult;
    for (const a of [...S.addrs].sort((x, y) => (S.saldo[c.sku]?.[y] || 0) - (S.saldo[c.sku]?.[x] || 0))) {
      const h = S.saldo[c.sku]?.[a] || 0,
        q = Math.min(h, need);
      if (q > 0) {
        picks.push({ sku: c.sku, a, q });
        need -= q;
      }
      if (!need) break;
    }
    if (need) return { err: "Falta " + need + "× " + c.sku + " no depósito" };
  }
  return { picks };
}

/* mensagens dos formulários */
const msg = (id, t, ok) => {
  const e = $(id);
  e.textContent = t;
  e.className = "msg " + (ok ? "s" : "e");
};
const int = (v) => parseInt(v) || 0;
