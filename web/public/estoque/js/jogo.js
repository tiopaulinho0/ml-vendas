/* Jogo: score, conquistas, avisos, sincronização, som e a cena 2D (só reage a eventos reais) */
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
  if (TOAST[tipo]) toast(txt);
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

/* ---------- cena 2D: só reage a eventos ---------- */
const cv = $("#cv"),
  g = cv.getContext("2d"),
  P = 4;
g.imageSmoothingEnabled = false;
const px = (x, y, w, h, c) => {
  g.fillStyle = c;
  g.fillRect(Math.round(x) * P, Math.round(y) * P, Math.round(w) * P, Math.round(h) * P);
};
const tx = (s, x, y, c, sz = 5) => {
  g.fillStyle = c;
  g.font = `bold ${sz * P}px "Work Sans",system-ui,sans-serif`;
  g.fillText(s, x * P, y * P);
};
const mk = (x, y, col, o = {}) => ({ x, y, home: [x, y], col, q: [], cur: null, f: 0, ...o });
const A = {
  nf: mk(30, 37, "#3d6fd8"),
  sep: mk(100, 48, "#8a4fd0"),
  exp: mk(124, 58, "#1aa38a"),
  rec: mk(132, 30, "#e0782f"),
  full: mk(176, 72, "#f2c200"),
};
const V = { truck: mk(146, -26, null, { v: 1 }), van: mk(146, 72, null, { v: 1 }) };
let fly = [],
  bub = [],
  flash = { ml: 0 },
  fr = 0;
const DOOR = { ml: [8, 28] };
const slot = (i) => ({ x: 44 + (i % 4) * 22, y: i < 4 ? 14 : 62, r: i < 4 ? 0 : 1 });
function shelf(a) {
  return slot(S.addrs.filter((x) => depOf(x) === depOf(a)).indexOf(a));
}
function front(a) {
  if (a === "FULL") return [170, 56];
  if (
    !a ||
    depOf(a) !== S.viewDep ||
    shelf(a).y === undefined ||
    S.addrs.filter((x) => depOf(x) === depOf(a)).indexOf(a) > 7
  )
    return [139, 14];
  const s = shelf(a);
  return [s.x + 7, s.r ? s.y - 4 : s.y + 26];
}
function moveTo(a, [x, y], sp) {
  sp = sp || (a.v ? 1 : 0.7);
  const dx = x - a.x,
    dy = y - a.y,
    d = Math.hypot(dx, dy);
  if (d <= sp) {
    a.x = x;
    a.y = y;
    return true;
  }
  a.x += (dx / d) * sp;
  a.y += (dy / d) * sp;
  a.f++;
  return false;
}
function run(a) {
  if (!a.cur) {
    a.cur = a.q.shift() || null;
    if (!a.cur) {
      moveTo(a, a.home);
      return;
    }
  }
  const s = a.cur[0];
  if (!s) {
    a.cur = null;
    return;
  }
  if (s.to) {
    if (moveTo(a, s.to)) a.cur.shift();
  } else if (s.wait != null) {
    a.busy = true;
    if (--s.wait <= 0) {
      a.busy = false;
      a.cur.shift();
    }
  } else if (s.until) {
    if (s.until()) a.cur.shift();
  } else if ("carry" in s) {
    a.carry = s.carry;
    a.cur.shift();
  } else if (s.fn) {
    s.fn();
    a.cur.shift();
  }
}
const vanHome = () => !V.van.cur && !V.van.q.length && V.van.y === 72;
function flier(from, to, col) {
  fly.push({ x0: from[0], y0: from[1], x1: to[0], y1: to[1], t: 0, col });
}
const col = (s) => SKU(s)?.col || "#ccc";
function anim(t, d) {
  if (S.work || !d) return;
  const o = d.o;
  if (t === "venda") {
    o.full ? flier(DOOR.ml, [172, 40], "#fffbe0") : flier(DOOR.ml, [30, 42], "#fffbe0");
  } else if (t === "nf_emitida") {
    A.nf.q.push([{ to: A.nf.home }, { wait: 24 }, { fn: () => flier([31, 40], [100, 56], "#fffbe0") }]);
    A.sep.q.push([
      { wait: 34 },
      ...(o.picks || []).flatMap((p) => [{ to: front(p.a) }, { wait: 8 }, { carry: col(p.sku) }]),
      { to: [112, 50] },
      { carry: null },
    ]);
  } else if (t === "enviado") {
    A.exp.q.push([
      { to: [120, 52] },
      { carry: "#c9a36b" },
      { to: [134, 74] },
      { until: vanHome },
      { to: [140, 74] },
      { carry: null },
      { fn: () => V.van.q.push([{ to: [146, 112] }, { wait: 50 }, { to: [146, 72] }]) },
      { to: A.exp.home },
    ]);
  } else if (t === "full_enviado") {
    A.full.q.push([{ to: [172, 56] }, { wait: 8 }, { carry: "#c9a36b" }, { to: [176, 90] }, { carry: null }]);
  } else if (t === "entrada") {
    if (!d.a || depOf(d.a) !== S.viewDep) return;
    const trips = Math.min(3, Math.ceil((d.q || 1) / 10));
    V.truck.q.push([
      { to: [146, 6] },
      { fn: () => (V.truck.unl = (V.truck.unl || 0) + 1) },
      { until: () => !V.truck.unl },
      { to: [146, -26] },
    ]);
    A.rec.q.push([
      { until: () => V.truck.unl },
      ...Array.from({ length: trips }, () => [
        { to: [139, 12] },
        { carry: col(d.sku) },
        { to: front(d.a) },
        { wait: 6 },
        { carry: null },
      ]).flat(),
      { fn: () => (V.truck.unl = 0) },
    ]);
  } else if (t === "produto") {
    if (!d.a || depOf(d.a) !== S.viewDep) return;
    A.rec.q.push([
      { to: [134, 44] },
      { carry: col(d.s.sku) },
      { to: front(d.a) },
      { wait: 10 },
      { carry: null },
    ]);
  } else if (t === "ajuste") {
    if (!d.a || depOf(d.a) !== S.viewDep) return;
    A.rec.q.push([{ to: front(d.a) }, { wait: 16 }]);
  } else if (t === "transferencia") {
    A.rec.q.push([
      { to: front(d.de) },
      { wait: 8 },
      { carry: col(d.sku) },
      { to: front(d.para) },
      { carry: null },
    ]);
  } else if (t === "envio_criado") {
    A.sep.q.push([
      ...(d.e.picks || []).flatMap((p) => [{ to: front(p.a) }, { wait: 10 }, { carry: col(p.sku) }]),
      { to: [132, 46] },
      { carry: null },
    ]);
  } else if (t === "envio_despachado") {
    A.rec.q.push([
      { to: [132, 46] },
      { carry: "#c9a36b" },
      { to: [139, 48] },
      { to: [159, 50] },
      { carry: null },
      { to: [139, 48] },
    ]);
  } else if (t === "full_recebido") {
    A.full.q.push([
      { to: [164, 52] },
      { carry: "#c9a36b" },
      { to: front("FULL") },
      { wait: 10 },
      { carry: null },
    ]);
  } else if (t === "pergunta") bub.push({ ch: "ml", t: 260 });
  else if (t === "sync") flash.ml = 50;
  else if (t === "atraso") A.exp.alert = 200;
}
function resetScene() {
  for (const a of [...Object.values(A), ...Object.values(V)]) {
    a.q = [];
    a.cur = null;
    a.carry = null;
    a.busy = false;
    a.x = a.home[0];
    a.y = a.home[1];
  }
  V.truck.unl = 0;
  fly = [];
  bub = [];
}
function person(a) {
  const b = Math.floor(a.f / 6) % 2,
    bob = a.busy && fr % 12 < 6 ? 1 : 0;
  px(a.x - 1, a.y - 9 - bob, 3, 3, "#f1c9a5");
  px(a.x - 1, a.y - 10 - bob, 3, 1, "#3a2a20");
  px(a.x - 1, a.y - 6, 3, 4, a.col);
  px(a.x - 1, a.y - 2, 1, 2 - b, "#2b2b35");
  px(a.x + 1, a.y - 2, 1, 1 + b, "#2b2b35");
  if (a.carry) px(a.x - 2, a.y - 13, 5, 3, a.carry);
  if (a.alert && fr % 30 < 18) {
    px(a.x, a.y - 17, 1, 3, "#ff4d4d");
    px(a.x, a.y - 13, 1, 1, "#ff4d4d");
  }
}
function draw() {
  fr++;
  px(0, 0, 192, 100, "#2e2b44");
  for (let y = 10; y < 100; y += 6)
    for (let x = 12 + ((y / 6) % 2) * 6; x < 138; x += 12) px(x, y, 6, 6, "#34314c");
  px(0, 0, 140, 10, "#433f63");
  px(0, 9, 140, 1, "#000");
  px(138, 10, 2, 90, "#433f63");
  px(138, 4, 2, 16, "#2e2b44");
  px(138, 40, 2, 14, "#2e2b44");
  px(138, 66, 2, 16, "#2e2b44");
  px(0, 10, 2, 90, "#433f63");
  [...S.ach].forEach((id, i) => {
    px(46 + i * 10, 2, 7, 6, "#000");
    px(47 + i * 10, 3, 5, 4, "#ffd34d");
    px(49 + i * 10, 4, 1, 2, "#b07a00");
  });
  {
    const [, cy] = DOOR.ml,
      y = cy - 9;
    if (!S.conn.ml) {
      px(0, y, 9, 18, "#5a4a3a");
      for (let k = 0; k < 3; k++) px(0, y + 3 + k * 5, 9, 2, "#8a7058");
    } else {
      px(0, y, 9, 18, "#ffe600");
      px(1, y + 2, 7, 14, "#f5d800");
      tx("ML", 1.5, y + 11, "#2d3277", 5);
    }
    if (flash.ml > 0) {
      flash.ml--;
      if (flash.ml % 10 < 5) {
        px(10, y + 2, 1, 2, "#9dff9d");
        px(12, y + 1, 1, 4, "#9dff9d");
        px(14, y, 1, 6, "#9dff9d");
      }
    }
  }
  px(22, 40, 16, 6, "#7a5230");
  px(22, 40, 16, 1, "#a0703f");
  px(23, 46, 1, 4, "#5a3a20");
  px(36, 46, 1, 4, "#5a3a20");
  const nfp = S.orders.filter((o) => !o.full && open(o)).length;
  for (let i = 0; i < Math.min(nfp, 8); i++) px(24, 39 - i, 5, 1, i % 2 ? "#fffbe0" : "#e8e2c8");
  if (nfp) tx(String(nfp), 30, 39, "#fffbe0", 5);
  const da = S.addrs.filter((a) => depOf(a) === S.viewDep);
  for (let i = 0; i < 8; i++) {
    const a = da[i],
      s = slot(i);
    if (!a) {
      for (let k = 0; k < 14; k += 3) {
        px(s.x + k, s.y, 1, 1, "#55507a");
        px(s.x + k, s.y + 15, 1, 1, "#55507a");
      }
      tx("+", s.x + 5, s.y + 10, "#55507a", 6);
      continue;
    }
    px(s.x, s.y, 14, 16, "#3a3654");
    px(s.x, s.y, 1, 16, "#8a87a0");
    px(s.x + 13, s.y, 1, 16, "#8a87a0");
    for (const r of [5, 10, 15]) px(s.x, s.y + r, 14, 1, "#8a87a0");
    const k = skuAt(a);
    g.textAlign = "center";
    if (k) {
      const q = S.saldo[k.sku][a],
        n = Math.min(12, Math.ceil(q / 10));
      for (let j = 0; j < n; j++) {
        const lv = Math.floor(j / 4),
          c = j % 4;
        px(s.x + 1.5 + c * 3, s.y + 2 + lv * 5, 2, 3, k.col);
      }
      px(s.x - 3, s.y + 17, 20, 5, k.col);
      tx(k.sku.slice(0, 12), s.x + 7, s.y + 21, "#1c1a2e", 3);
      if (free(k.sku) <= 0 && fr % 40 < 20) px(s.x + 6, s.y - 5, 2, 4, "#ff4d4d");
    } else tx("vazia", s.x + 7, s.y + 21, "#8a87a0", 3);
    g.textAlign = "left";
  }
  if (da.length > 8) tx("+" + (da.length - 8) + " prateleiras", 44, 98, "#c9c5d8", 3.5);
  px(108, 52, 16, 6, "#7a5230");
  px(108, 52, 16, 1, "#a0703f");
  const sp = S.orders.filter((o) => o.st === "sep").length;
  for (let i = 0; i < Math.min(sp, 4); i++) px(109 + i * 4, 48, 3, 4, "#c9a36b");
  const ep = S.shipments.filter((e) => e.st === "prep").length;
  if (ep) {
    px(126, 42, 10, 8, "#c9a36b");
    px(126, 45, 10, 1, "#8a6a3a");
    tx("FULL", 125.5, 40, "#ffe600", 3.5);
  }
  px(140, 0, 18, 100, "#3b3b44");
  for (let y = (fr % 8) - 8; y < 100; y += 8) px(148.5, y, 1, 4, "#d8d48a");
  const t = V.truck;
  px(t.x - 4, t.y, 9, 10, "#e8e4d8");
  px(t.x - 4, t.y + 10, 9, 5, "#3d6fd8");
  px(t.x - 3, t.y + 11, 7, 2, "#9fd3ff");
  const v = V.van;
  px(v.x - 4, v.y, 9, 13, "#f4f4f4");
  px(v.x - 4, v.y + 4, 9, 2, "#1aa38a");
  px(v.x - 3, v.y + 10, 7, 2, "#9fd3ff");
  px(158, 14, 34, 86, "#3a3654");
  px(158, 14, 34, 8, "#ffe600");
  tx("FULL ML", 162, 20.5, "#2d3277", 5);
  px(158, 44, 2, 12, "#2e2b44");
  const fl = S.listings.filter((l) => temFull(l) && l.comp.length).slice(0, 4);
  fl.forEach((l, i) => {
    const y = 26 + i * 14;
    px(162, y, 28, 12, "#4a4666");
    tx(l.id.replace(/^MLB/, "").slice(-4), 163, y + 4, "#c9c5d8", 3.5);
    const n = Math.min(fullQ(l), 10);
    for (let j = 0; j < n; j++) {
      const x = 163 + (j % 5) * 5,
        yy = y + 5 + Math.floor(j / 5) * 3.5;
      l.comp.forEach((c, ci) =>
        px(x + ci * (4 / l.comp.length), yy, Math.max(1, 4 / l.comp.length), 3, col(c.sku)),
      );
    }
  });
  px(170, 92, 14, 8, "#2d3277");
  Object.values(A)
    .sort((a, b) => a.y - b.y)
    .forEach(person);
  fly = fly.filter((f) => {
    f.t += 0.02;
    const e = Math.min(1, f.t),
      x = f.x0 + (f.x1 - f.x0) * e,
      y = f.y0 + (f.y1 - f.y0) * e - Math.sin(e * Math.PI) * 10;
    px(x, y, 3, 2, f.col);
    px(x, y + 2, 3, 1, "#b9b29a");
    return e < 1;
  });
  bub = bub.filter((b) => {
    b.t--;
    const [, y] = DOOR.ml;
    px(11, y - 16, 8, 7, "#fff");
    px(13, y - 9, 2, 2, "#fff");
    tx("?", 13.5, y - 10.5, "#fe2c55", 6);
    return b.t > 0;
  });
}
function loop() {
  if (!S.work) {
    Object.values(A).forEach(run);
    Object.values(V).forEach(run);
    for (const a of Object.values(A)) if (a.alert) a.alert--;
  }
  if (view === "armazem" && !S.work) draw();
  requestAnimationFrame(loop);
}
