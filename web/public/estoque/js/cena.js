/* Cena 2D do Armazém (canvas puro, pixel art com os sprites de img/atlas.png). Só reage a eventos reais:
   avisos do ML e movimentos feitos no app.
   - O galpão cresce com os produtos do depósito: cada letra de endereço (A-01, A-02... B-01) vira um corredor.
   - Layout por depósito (S.deps[].lay): posição e nome de cada corredor e das mesas, salvo no servidor.
   - Clique numa prateleira: somar, tirar, mudar de lugar e quantas unidades vale cada caixa.
   - Câmera com zoom e arraste; minimapa quando o galpão não cabe na tela.
   Unidade: 1 = um pixel da arte. G = uma casa da grade (8 px). */
const G = 8;
const PAL = {
  ink: "#303040",
  wood: "#c88850",
  woodL: "#e8b070",
  woodD: "#a06838",
  woodDD: "#704820",
  teal: "#4aa0a8",
  paper: "#f8f8f0",
  paperD: "#d8d0c0",
  red: "#f04848",
  amber: "#f8b830",
  green: "#58b858",
  ml: "#ffe600",
  mlD: "#c9b400",
  mlink: "#2d3277",
  // lado de fora: rua escura e galpão Full (como antes)
  floorOut: [44, 43, 54],
  floorFull: [70, 66, 96],
  wall: "#342d4f",
  wallL: "#4a4170",
  asphalt: "#2a2932",
  road: "#d8d48a",
  box: "#e0b070",
  boxL: "#f8d8a0",
};
const UN_CAIXA = 10; // padrão: cada caixa vale até 10 unidades (o usuário muda por prateleira)
const RW = 20, // largura de uma vaga de prateleira (estante 18 + folga)
  RH = 38; // altura da estante
const BLOCO_H = 10 * G;
const blocoW = (n) => Math.max(n, 1) * RW + 2 * G;
const SX = 11 * G, // canto do estoque: à direita do balcão da NF
  SY = 6 * G; // abaixo da parede do fundo
// a equipe: os craques (mesma ordem dos sprites b1..b7)
const CRAQUES = ["Romário", "Bebeto", "Ronaldo", "Ronaldinho", "Pelé", "Marta", "Taffarel"];
const AVATAR_PADRAO = { nf: 6, sep: 4, exp: 1, rec: 2, full: 7 };
const PAPEL = { nf: "NF", sep: "Separação", exp: "Expedição", rec: "Recebimento", full: "Full ML" };

/* ---------- sprites ---------- */
const ATLAS = new Image();
let SPR = null;
ATLAS.src = "/estoque/img/atlas.png";
fetch("/estoque/img/atlas.json")
  .then((r) => r.json())
  .then((j) => {
    SPR = j;
    chaveFixa = "";
    renderAvatares();
  })
  .catch(() => {});
ATLAS.onload = () => (chaveFixa = "");
const pronto = () => !!(SPR && ATLAS.complete && ATLAS.naturalWidth);
function spr(nome, x, y, ctx = g) {
  const s = SPR && SPR[nome];
  if (!s || !pronto()) return null;
  ctx.drawImage(ATLAS, s[0], s[1], s[2], s[3], Math.round(x), Math.round(y), s[2], s[3]);
  return s;
}

/* ---------- geometria do galpão (calculada dos endereços cadastrados e do layout salvo) ---------- */
const corrDe = (a) => codeOf(a).split("-")[0] || "?";
const numCod = (a) => parseInt(codeOf(a).split("-")[1]) || 0;
function corredores(dep) {
  const m = new Map();
  for (const a of S.addrs.filter((x) => depOf(x) === String(dep))) {
    const k = corrDe(a);
    if (!m.has(k)) m.set(k, []);
    m.get(k).push(a);
  }
  return [...m.entries()]
    .sort((a, b) => a[0].localeCompare(b[0], "pt-BR", { numeric: true }))
    .map(([k, l]) => ({ k, l: l.sort((x, y) => numCod(x) - numCod(y)) }));
}
const cruza = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
const layoutDe = (dep) => (E.on && E.dep === dep ? E.draft : DEP(dep)?.lay) || {};
function geo(dep, minH = 0) {
  const lay = layoutDe(dep),
    lc = lay.corr || {},
    le = lay.est || {};
  const cs = dep ? corredores(dep) : [];
  const cols = { fila: 99, pilha: 1 }[lay.modo] || (cs.length < 3 ? 2 : 3);
  const cw = Math.max(blocoW(4), ...cs.map((c) => blocoW(c.l.length))) + G,
    ch = BLOCO_H + G;
  const blocks = [];
  const fixo = (c) => lc[c.k] && lc[c.k].x != null;
  for (const c of cs)
    if (fixo(c)) blocks.push({ ...c, nome: lc[c.k].nome || "", x: lc[c.k].x * G, y: lc[c.k].y * G, w: blocoW(c.l.length), h: BLOCO_H });
  const estR = (k) => le[k] && { x: le[k].x * G, y: le[k].y * G, w: 6 * G, h: 5 * G };
  let slot = 0;
  const vaga = (w) => {
    for (; ; slot++) {
      const r = { x: SX + (slot % cols) * cw, y: SY + Math.floor(slot / cols) * ch, w, h: BLOCO_H };
      if (!blocks.some((b) => cruza(b, r)) && !Object.keys(le).some((k) => cruza(estR(k), r))) {
        slot++;
        return r;
      }
    }
  };
  for (const c of cs) if (!fixo(c)) blocks.push({ ...c, nome: lc[c.k]?.nome || "", ...vaga(blocoW(c.l.length)) });
  const novo = dep ? vaga(blocoW(4)) : null; // área de expansão: onde nasce o próximo corredor
  const tudo = [...blocks, ...(novo ? [novo] : [])];
  const R = Math.max(SX + cw * Math.min(cols, Math.max(1, tudo.length)), ...tudo.map((b) => b.x + b.w)),
    B = Math.max(SY + 2 * BLOCO_H, ...tudo.map((b) => b.y + b.h));
  const st = {
    nf: estR("nf") || { x: 2 * G, y: 7 * G, w: 6 * G, h: 5 * G },
    exp: estR("exp") || { x: R + G, y: SY + 5 * G, w: 6 * G, h: 5 * G },
  };
  const wallR = Math.max(R + 9 * G, ...Object.values(st).map((s) => s.x + s.w + 3 * G));
  const wallB = Math.max(B + G, 26 * G, minH ? Math.floor((minH - G) / G) * G : 0, ...Object.values(st).map((s) => s.y + s.h + 2 * G));
  const roadX = wallR + G,
    fullX = roadX + 6 * G,
    W = fullX + 16 * G,
    H = wallB + G;
  return {
    dep, blocks, novo, st, W, H, wallR, wallB, roadX, fullX,
    doorML: { y: 14 * G, h: 6 * G },
    doca: { y: SY + 2 * G, h: 6 * G },
    portaFull: { y: SY + 2 * G, h: 5 * G },
  };
}
// retângulo da estante i do corredor b
const rackR = (b, i) => ({ x: b.x + G + i * RW + 1, y: b.y + 2 * G, w: 18, h: RH });

/* ---------- grade de caminhada (BFS) ---------- */
function grade(m) {
  const cw = Math.ceil(m.W / G),
    chh = Math.ceil(m.H / G),
    s = new Uint8Array(cw * chh);
  const marca = (x, y, w, h, v) => {
    for (let j = Math.floor(y / G); j < Math.ceil((y + h) / G); j++)
      for (let i = Math.floor(x / G); i < Math.ceil((x + w) / G); i++) if (i >= 0 && j >= 0 && i < cw && j < chh) s[j * cw + i] = v;
  };
  marca(0, 0, m.W, 5 * G, 1);
  marca(0, 0, G, m.H, 1);
  marca(0, m.wallB, m.W, G, 1);
  marca(m.wallR, 0, G, m.H, 1);
  marca(m.fullX, 0, G, m.H, 1);
  marca(m.W - G, 0, G, m.H, 1);
  marca(m.wallR, m.doca.y, G, m.doca.h, 0);
  marca(m.fullX, m.portaFull.y, G, m.portaFull.h, 0);
  marca(m.roadX, 5 * G, 5 * G, m.wallB - 5 * G, 0);
  for (const b of m.blocks) marca(b.x + G, b.y + 2 * G + 14, b.l.length * RW, RH - 14, 1);
  for (const k in m.st) marca(m.st[k].x, m.st[k].y + 2 * G, m.st[k].w, 2 * G, 1);
  return { cw, ch: chh, s };
}
function caminho(gr, de, para) {
  const cel = ([x, y]) => [Math.max(0, Math.min(gr.cw - 1, Math.floor(x / G))), Math.max(0, Math.min(gr.ch - 1, Math.floor(y / G)))];
  const [sx, sy] = cel(de);
  let [tx, ty] = cel(para);
  const ok = (i, j) => i >= 0 && j >= 0 && i < gr.cw && j < gr.ch && !gr.s[j * gr.cw + i];
  if (!ok(tx, ty)) {
    let best = null;
    for (let r = 1; r < 6 && !best; r++)
      for (let j = -r; j <= r; j++) for (let i = -r; i <= r; i++) if (!best && ok(tx + i, ty + j)) best = [tx + i, ty + j];
    if (!best) return [para];
    [tx, ty] = best;
  }
  const prev = new Int32Array(gr.cw * gr.ch).fill(-1),
    q = [sy * gr.cw + sx];
  prev[q[0]] = q[0];
  for (let h = 0; h < q.length; h++) {
    const c = q[h],
      i = c % gr.cw,
      j = (c - i) / gr.cw;
    if (i === tx && j === ty) break;
    for (const [di, dj] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const ni = i + di,
        nj = j + dj,
        n = nj * gr.cw + ni;
      if (ok(ni, nj) && prev[n] < 0) {
        prev[n] = c;
        q.push(n);
      }
    }
  }
  const alvo = ty * gr.cw + tx;
  if (prev[alvo] < 0) return [para];
  const pts = [];
  for (let c = alvo; c !== prev[c]; c = prev[c]) pts.push([(c % gr.cw) * G + G / 2, Math.floor(c / gr.cw) * G + G / 2]);
  pts.reverse();
  pts.push(para);
  return pts;
}

/* ---------- canvas, câmera e camada fixa (piso, paredes, rua) ---------- */
const cv = $("#cv"),
  g = cv.getContext("2d");
const fixa = document.createElement("canvas"),
  fg = fixa.getContext("2d");
let M = null,
  GR = null,
  chaveFixa = "",
  dz = 3, // pixels da tela por pixel da arte (inteiro: pixel nítido)
  cam = { x: 0, y: 0 },
  camAjustada = false;
function medir() {
  const r = cv.getBoundingClientRect(),
    dpr = window.devicePixelRatio || 1,
    w = Math.max(1, Math.round(r.width * dpr)),
    h = Math.max(1, Math.round(r.height * dpr));
  if (cv.width !== w || cv.height !== h) {
    cv.width = w;
    cv.height = h;
    camAjustada = false;
  }
}
// "ver tudo" usa escala quebrada para o galpão encher a cena; o zoom de verdade anda em inteiros (pixel nítido)
const dzMin = () => Math.max(0.5, Math.min(cv.width / M.W, cv.height / M.H) || 1);
const dzMax = () => Math.max(dzMin() + 1, Math.round((window.devicePixelRatio || 1) * 7));
function enquadrar() {
  // cabe a altura do galpão; no celular a rua e o Full ficam à direita, é só arrastar
  dz = innerWidth > 960 ? dzMin() : Math.max(dzMin(), Math.min(dzMax(), cv.height / M.H || 1));
  cam.x = 0;
  cam.y = 0;
  prender();
}
function prender() {
  const vw = cv.width / dz,
    vh = cv.height / dz;
  cam.x = vw >= M.W ? (M.W - vw) / 2 : Math.max(0, Math.min(M.W - vw, cam.x));
  cam.y = vh >= M.H ? (M.H - vh) / 2 : Math.max(0, Math.min(M.H - vh, cam.y));
}
function zoom(novo, sx, sy) {
  if (novo !== Math.round(novo)) novo = novo > dz ? Math.floor(dz) + 1 : Math.ceil(dz) - 1;
  novo = Math.max(dzMin(), Math.min(dzMax(), novo));
  if (novo === dz) return;
  sx = sx ?? cv.width / 2;
  sy = sy ?? cv.height / 2;
  const wx = cam.x + sx / dz,
    wy = cam.y + sy / dz;
  dz = novo;
  cam.x = wx - sx / dz;
  cam.y = wy - sy / dz;
  prender();
}
const hash = (x, y) => {
  let h = (x * 374761393 + y * 668265263) ^ 0x5bd1e995;
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
};
const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5];
function montarFixa() {
  const m = M;
  fixa.width = m.W;
  fixa.height = m.H;
  const p = (x, y, w, h, c) => {
    fg.fillStyle = c;
    fg.fillRect(x, y, w, h);
  };
  // lado de fora: rua e galpão Full com textura e poças de luz (estilo noturno)
  const img = fg.createImageData(m.W, m.H),
    d = img.data;
  const lamps = [];
  for (let y = SY + 3 * G; y < m.wallB; y += 9 * G) lamps.push([m.fullX + 8 * G, y]);
  for (let y = 0; y < m.H; y++)
    for (let x = m.wallR; x < m.W; x++) {
      const fora = x < m.fullX,
        base = fora ? PAL.floorOut : PAL.floorFull;
      let v = (hash(x, y) - 0.5) * 7,
        nivel = 0;
      if (!fora) {
        if (x % 32 === 0 || y % 32 === 0) v -= 10;
        let luz = 0;
        for (const [lx, ly] of lamps) {
          const dd = Math.hypot(x - lx, (y - ly) * 1.4);
          luz = Math.max(luz, dd < 18 ? 3 : dd < 30 ? 2 : dd < 44 ? 1 : 0);
        }
        const b = BAYER[(y % 4) * 4 + (x % 4)] / 16;
        nivel = luz >= 3 ? 3 : luz === 2 ? (b < 0.6 ? 2 : 1) : luz === 1 ? (b < 0.35 ? 1 : 0) : 0;
        v += nivel * 6;
      }
      const i = (y * m.W + x) * 4;
      d[i] = base[0] + v + nivel * 2;
      d[i + 1] = base[1] + v + nivel;
      d[i + 2] = base[2] + v - nivel;
      d[i + 3] = 255;
    }
  fg.putImageData(img, 0, 0);
  // campo de futebol: gramado listrado com as marcações do campo
  const gx = G,
    gy = 5 * G,
    gw = m.wallR - G,
    gh = m.wallB - 5 * G;
  for (let x = gx; x < m.wallR; x += 24) p(x, gy, Math.min(24, m.wallR - x), gh, ((x - gx) / 24) % 2 ? "#3f9a47" : "#47a850");
  for (let y = gy; y < m.wallB; y++)
    for (let x = gx; x < m.wallR; x++) if (hash(x, y) > 0.965) p(x, y, 1, 1, hash(y, x) > 0.5 ? "#368a3e" : "#58bb5f");
  const L = "rgba(255,255,255,.55)",
    ix = gx + 6,
    iy = gy + 6,
    iw = gw - 12,
    ih = gh - 12;
  p(ix, iy, iw, 1, L);
  p(ix, iy + ih - 1, iw, 1, L);
  p(ix, iy, 1, ih, L);
  p(ix + iw - 1, iy, 1, ih, L);
  const mx = gx + Math.round(gw / 2);
  p(mx, iy, 1, ih, L);
  const cy0 = iy + Math.round(ih / 2),
    rc = Math.min(5 * G, Math.floor(ih / 4));
  for (let a = 0; a < 360; a += 2) p(mx + Math.round(Math.cos((a * Math.PI) / 180) * rc), cy0 + Math.round(Math.sin((a * Math.PI) / 180) * rc), 1, 1, L);
  p(mx - 1, cy0 - 1, 3, 3, L);
  // grandes áreas e pequenas áreas nas duas pontas (a da esquerda fica em volta da porta do ML)
  const ga = Math.min(9 * G, Math.floor(iw / 6)),
    gh2 = Math.min(Math.round(ih * 0.62), ih - 4),
    pa = Math.round(ga * 0.45),
    ph = Math.round(gh2 * 0.5);
  for (const [bx, dir] of [[ix, 1], [ix + iw - 1, -1]]) {
    const x0 = dir > 0 ? bx : bx - ga + 1,
      x1 = dir > 0 ? bx : bx - pa + 1,
      yA = cy0 - Math.round(gh2 / 2),
      yB = cy0 - Math.round(ph / 2);
    p(x0, yA, ga, 1, L);
    p(x0, yA + gh2, ga, 1, L);
    p(dir > 0 ? bx + ga - 1 : bx - ga + 1, yA, 1, gh2 + 1, L);
    p(x1, yB, pa, 1, L);
    p(x1, yB + ph, pa, 1, L);
    p(dir > 0 ? bx + pa - 1 : bx - pa + 1, yB, 1, ph + 1, L);
  }
  // faixa do corredor de passagem e marcações dos corredores
  for (let y = SY + G; y < m.wallB - G; y += 8) p(SX - G - 2, y, 2, 4, PAL.amber);
  for (const b of m.blocks) for (let x = b.x + G; x < b.x + G + b.l.length * RW; x += 8) p(x, b.y + BLOCO_H - 4, 4, 1, "rgba(255,255,255,.6)");
  // área de expansão: tracejada
  if (m.novo) {
    const n = m.novo,
      c = "rgba(255,255,255,.7)";
    for (let x = n.x + G; x < n.x + n.w - G; x += 6) {
      p(x, n.y + 2 * G, 3, 1, c);
      p(x, n.y + 2 * G + RH, 3, 1, c);
    }
    for (let y = n.y + 2 * G; y < n.y + 2 * G + RH; y += 6) {
      p(n.x + G, y, 1, 3, c);
      p(n.x + n.w - G - 1, y, 1, 3, c);
    }
    const cx = n.x + n.w / 2,
      cy = n.y + 2 * G + RH / 2;
    p(cx - 4, cy, 9, 1, c);
    p(cx, cy - 4, 1, 9, c);
  }
  // arquibancada no fundo: degraus de concreto com a torcida, e placas de publicidade
  p(0, 0, m.wallR + G, 5 * G, "#4a4a5c");
  for (let y = 0; y < 5 * G - 10; y += 8) {
    p(0, y, m.wallR + G, 7, y % 16 ? "#5d5d72" : "#52526a");
    p(0, y + 7, m.wallR + G, 1, "#2f2f40");
  }
  const torcida = ["#ffd800", "#009646", "#1e50c8", "#f4f4f0", "#ffd800", "#009646"];
  for (let y = 2; y < 5 * G - 12; y += 8)
    for (let x = 2; x < m.wallR + G - 2; x += 5) {
      const h = hash(x, y);
      if (h > 0.18) {
        p(x, y + 1, 3, 3, torcida[Math.floor(h * 17) % torcida.length]);
        p(x, y, 3, 1, h > 0.6 ? "#3a2a22" : "#c88850");
      }
    }
  p(0, 5 * G - 10, m.wallR + G, 10, "#1e50c8");
  p(0, 5 * G - 10, m.wallR + G, 1, "#141221");
  for (let x = 6; x < m.wallR + G - 40; x += 70) {
    p(x, 5 * G - 8, 28, 6, "#f4f4f0");
    p(x + 2, 5 * G - 7, 24, 1, "#ffd800");
  }
  p(0, 5 * G - 1, m.wallR + G, 1, "#141221");
  // laterais e frente: grade baixa em volta do campo
  const grade = (x, y, w, h) => {
    p(x, y, w, h, "#2f2f40");
    p(x + (w > h ? 0 : 1), y + (w > h ? 1 : 0), w > h ? w : 1, h > w ? h : 1, "#a8aab8");
  };
  grade(0, 5 * G, G, m.H - 5 * G);
  grade(m.wallR, 5 * G, G, m.H - 5 * G);
  grade(0, m.wallB, m.wallR + G, G);
  // porta do ML (parede esquerda) e doca (parede direita)
  p(0, m.doorML.y, G, m.doorML.h, "#141221");
  p(m.wallR, m.doca.y - 2, G, m.doca.h + 4, PAL.ink);
  p(m.wallR + 1, m.doca.y, G - 2, m.doca.h, "#c8c0d0");
  for (let y = m.doca.y + 2; y < m.doca.y + m.doca.h; y += 4) p(m.wallR + 2, y, G - 4, 1, "#a8a0b8");
  // tapete vermelho na entrada do ML
  p(G + 2, m.doorML.y + 4, 4 * G, m.doorML.h - 8, PAL.ink);
  p(G + 3, m.doorML.y + 5, 4 * G - 2, m.doorML.h - 10, "#d05858");
  for (let y = m.doorML.y + 8; y < m.doorML.y + m.doorML.h - 8; y += 4) p(G + 6, y, 4 * G - 8, 1, "#e87070");
  // rua
  p(m.roadX, 0, 5 * G, m.H, PAL.asphalt);
  for (let y = 0; y < m.H; y++) for (let x = m.roadX; x < m.roadX + 5 * G; x++) if (hash(x, y) > 0.93) p(x, y, 1, 1, "#33323d");
  p(m.roadX - 1, 0, 1, m.H, "#55535f");
  p(m.roadX + 5 * G, 0, 1, m.H, "#55535f");
  // galpão Full do Mercado Livre
  p(m.fullX, 0, m.W - m.fullX, 5 * G, PAL.wall);
  p(m.fullX, 0, m.W - m.fullX, 12, PAL.ml);
  p(m.fullX, 12, m.W - m.fullX, 1, PAL.mlD);
  for (let x = m.fullX; x < m.W; x += 4) p(x + 1, 15, 1, 5 * G - 19, PAL.wallL);
  p(m.fullX, 5 * G - 1, m.W - m.fullX, 1, "#141221");
  p(m.fullX, 5 * G, G, m.H - 5 * G, PAL.wall);
  p(m.fullX + G - 1, 5 * G, 1, m.H - 5 * G, "#141221");
  p(m.fullX, m.portaFull.y, G, m.portaFull.h, "#4b4661");
  p(m.W - G, 5 * G, G, m.H - 5 * G, PAL.wall);
  p(m.fullX, m.wallB, m.W - m.fullX, G, PAL.wall);
}

/* ---------- desenho por quadro ---------- */
let fr = 0;
const tr = () => g.setTransform(dz, 0, 0, dz, -Math.round(cam.x * dz), -Math.round(cam.y * dz));
const px = (x, y, w, h, c) => {
  g.fillStyle = c;
  g.fillRect(Math.round(x), Math.round(y), w, h);
};
// texto nítido em pixels da tela, posicionado em coordenadas do mundo
const TXT = [];
function txt(s, x, y, o = {}) {
  TXT.push({ s, x, y, ...o });
}
function escreverTextos() {
  g.setTransform(1, 0, 0, 1, 0, 0);
  const dpr = window.devicePixelRatio || 1;
  g.textBaseline = "middle";
  for (const t of TXT) {
    const tam = Math.round(Math.max(9 * dpr, Math.min(15 * dpr, dz * (t.sz || 3.2))));
    if (t.min && dz < t.min * dpr) continue;
    g.font = t.claro ? `600 ${tam}px "Work Sans",system-ui,sans-serif` : `${t.peso || 600} ${tam}px "Pixelify Sans","Work Sans",monospace`;
    g.textAlign = t.al || "center";
    let s = t.s;
    if (t.max) while (s.length > 1 && g.measureText(s).width > t.max * dz) s = s.slice(0, -2) + "…";
    const X = Math.round((t.x - cam.x) * dz),
      Y = Math.round((t.y - cam.y) * dz);
    if (t.fundo !== false) {
      g.lineWidth = Math.max(2, Math.round(tam / 4));
      g.strokeStyle = t.borda || PAL.ink;
      g.lineJoin = "round";
      g.strokeText(s, X, Y);
    }
    g.fillStyle = t.c || "#fffdf4";
    g.fillText(s, X, Y);
  }
  TXT.length = 0;
}
const corSku = (sku) => SKU(sku)?.col || "#cccccc";
function caixa(x, y, cor) {
  if (!spr("caixa-0", x, y)) {
    px(x, y, 4, 5, PAL.ink);
    px(x + 1, y + 1, 2, 3, PAL.box);
  }
  px(x + 1, y + 2, 2, 1, cor);
}
const unCaixa = (a) => S.unCaixa?.[a] || UN_CAIXA;
function estadoPrat(a) {
  const k = skuAt(a);
  if (!k) return { k: null, q: 0, n: 0, alerta: null, un: unCaixa(a) };
  const q = S.saldo[k.sku]?.[a] || 0,
    un = unCaixa(a),
    vd = (S.met.vendas_dia_sku || {})[k.sku] || 0,
    livre = free(k.sku);
  const alerta = livre <= 0 ? "ruptura" : vd > 0 && livre / vd < 3 ? "baixo" : null;
  const tot = q > 0 ? Math.ceil(q / un) : 0;
  return { k, q, n: Math.min(9, tot), extra: Math.max(0, tot - 9), alerta, livre, un };
}
const NIVEIS = [10, 21, 32]; // fundo de cada prateleira dentro da estante
function prateleira(b, i, a) {
  const r = rackR(b, i),
    e = estadoPrat(a),
    pisca = (e.alerta === "ruptura" || (e.k && e.q <= 0)) && fr % 40 < 22;
  px(r.x + 2, r.y + RH - 2, 18, 4, "rgba(120,90,40,.28)"); // sombra
  if (pisca) spr("estante-alerta", r.x, r.y - 7) || px(r.x, r.y, 18, RH, PAL.red);
  else if (!spr("estante", r.x, r.y)) {
    px(r.x, r.y, 18, RH, PAL.ink);
    px(r.x + 1, r.y + 1, 16, RH - 2, PAL.wood);
  }
  for (let j = 0; j < e.n; j++) {
    const nv = 2 - Math.floor(j / 3),
      c = j % 3;
    caixa(r.x + 3 + c * 4, r.y + NIVEIS[nv] - 5, e.k ? corSku(e.k.sku) : "#ccc");
  }
  if (e.alerta === "baixo") {
    px(r.x + 7, r.y - 3, 4, 3, PAL.ink);
    px(r.x + 8, r.y - 2, 2, 2, PAL.amber);
  }
  if (e.extra) txt("+" + e.extra, r.x + 15, r.y + 4, { sz: 2.2, min: 3, c: PAL.ml, claro: 1 });
  if (e.k && e.q <= 0) txt("vazia", r.x + 9, r.y + 17, { sz: 2.6, min: 3, c: PAL.red, claro: 1 });
}
function chaoBloco(b) {
  // placa do corredor e etiquetas coloridas no chão (desenho plano, antes das estantes e pessoas)
  if (!spr("placa", b.x + G, b.y)) px(b.x + G, b.y, 15, 15, PAL.paper);
  txt(b.k, b.x + G + 7.5, b.y + 8, { sz: 4.4, c: PAL.ink, fundo: false, claro: 1 });
  if (b.nome) txt(b.nome, b.x + G + 18, b.y + 8, { sz: 3, al: "left", c: "#fffdf4", max: b.w - 4 * G });
  b.l.forEach((a, i) => {
    const r = rackR(b, i),
      k = skuAt(a),
      y = r.y + RH + 3;
    px(r.x + 3, y, 12, 6, PAL.ink);
    px(r.x + 4, y + 1, 10, 4, k ? corSku(k.sku) : "#bbb");
    px(r.x + 4, y + 4, 10, 1, "rgba(0,0,0,.2)");
    txt(codeOf(a), r.x + 9, y + 11, { sz: 2.4, min: 3, c: "#fffdf4", claro: 1 });
    if (k) txt(k.sku, r.x + 9, y + 16, { sz: 2.1, min: 4, max: RW - 1, c: "#fffdf4", claro: 1 });
  });
}
function mesa(s, tipo) {
  const { x, y, w } = s,
    t = y + 2 * G;
  px(x + 3, t + 3 * G - 2, w, 4, "rgba(120,90,40,.28)");
  px(x, t, w, 3 * G, PAL.ink);
  px(x + 1, t + 1, w - 2, 10, PAL.woodL);
  px(x + 1, t + 11, w - 2, 1, PAL.woodD);
  px(x + 1, t + 12, w - 2, 3 * G - 13, PAL.wood);
  px(x + 3, t + 15, w - 6, 1, PAL.woodD);
  px(x + w - 12, t + 15, 1, 3 * G - 17, PAL.woodD);
  if (tipo === "nf") {
    // computador e a pilha de pedidos aguardando NF (número real)
    px(x + 4, y + 2, 16, 15, PAL.ink);
    px(x + 5, y + 3, 14, 10, S.conn.ml ? "#58a0e8" : "#706880");
    if (S.conn.ml && fr % 60 < 50) px(x + 6, y + 4, 6, 2, "#a0d8ff");
    px(x + 10, y + 14, 4, 3, "#c0c0c8");
    px(x + 6, t + 3, 12, 4, "#e0e0e8");
    const n = S.orders.filter((o) => !o.full && open(o)).length;
    for (let i = 0; i < Math.min(n, 8); i++) px(x + 28, t + 6 - i * 2, 14, 2, i % 2 ? PAL.paper : PAL.paperD);
    if (n) txt(String(n), x + 35, t - 3 - Math.min(n, 8) * 2, { sz: 3.4, c: PAL.ink, fundo: false, claro: 1 });
    txt("NF", x + w / 2, t + 3 * G + 7, { sz: 2.6, min: 3, c: "#fffdf4", claro: 1 });
  } else {
    // caixas na mesa = pedidos em separação (número real)
    const n = S.orders.filter((o) => o.st === "sep").length;
    for (let i = 0; i < Math.min(n, 6); i++) {
      px(x + 4 + i * 7, t - 5, 7, 8, PAL.ink);
      px(x + 5 + i * 7, t - 4, 5, 6, PAL.box);
      px(x + 5 + i * 7, t - 4, 5, 1, PAL.boxL);
    }
    if (n > 6) txt("+" + (n - 6), x + w - 2, t - 8, { sz: 2.8, c: PAL.ink, fundo: false, claro: 1 });
    px(x + w - 10, t + 3, 7, 6, PAL.paper);
    px(x + w - 9, t + 5, 5, 1, PAL.paperD);
    txt("EXPEDIÇÃO", x + w / 2, t + 3 * G + 7, { sz: 2.6, min: 3, c: "#fffdf4", claro: 1 });
  }
}
function cenario() {
  const m = M;
  // conquistas na parede (dados reais do app)
  [...S.ach].forEach((id, i) => {
    px(2 * G + i * 9, 24, 7, 9, PAL.ink);
    px(2 * G + 1 + i * 9, 25, 5, 7, "#f8d030");
    px(2 * G + 2 + i * 9, 26, 2, 2, "#fff8a0");
  });
  // relógio com a hora real
  const cx = m.wallR - 3 * G,
    d = new Date();
  px(cx - 7, 12, 15, 15, PAL.ink);
  px(cx - 6, 13, 13, 13, PAL.paper);
  const ang = (v, t) => (v / t) * Math.PI * 2 - Math.PI / 2;
  for (const [a, l] of [[ang(d.getHours() % 12, 12), 3], [ang(d.getMinutes(), 60), 5]])
    for (let k = 0; k <= l; k++) px(cx + Math.round(Math.cos(a) * k), 19 + Math.round(Math.sin(a) * k), 1, 1, PAL.ink);
  // porta do Mercado Livre: fechada se a conta não está conectada
  const dy = m.doorML.y;
  if (S.conn.ml) {
    px(0, dy, G, m.doorML.h, PAL.ml);
    px(1, dy + 2, G - 2, m.doorML.h - 4, "#f5d800");
    txt("ML", G / 2, dy + m.doorML.h / 2, { sz: 2.8, c: PAL.mlink, fundo: false, peso: 700 });
  } else {
    px(0, dy, G, m.doorML.h, "#5a4a3a");
    for (let k = 0; k < 6; k++) px(0, dy + 3 + k * 8, G, 3, "#8a7058");
  }
  if (flash.ml > 0) {
    flash.ml--;
    if (flash.ml % 10 < 5) for (let k = 0; k < 3; k++) px(G + 2 + k * 3, dy + 12 - k * 3, 2, 6 + k * 6, PAL.green);
  }
  if (V.truck.y > -30 && Math.abs(V.truck.y - m.doca.y) < 40) px(m.wallR + 1, m.doca.y, G - 2, m.doca.h, "#4a4660");
  for (let y = (fr % 16) - 16; y < m.H; y += 16) px(m.roadX + 2.5 * G - 1, y, 2, 8, PAL.road);
  // galpão Full: paletes com o saldo do Full que o ML informa
  txt("FULL MERCADO LIVRE", (m.fullX + m.W) / 2, 6, { sz: 3, c: PAL.mlink, fundo: false, peso: 700 });
  const fl = S.listings.filter((l) => temFull(l) && l.comp.length);
  fl.slice(0, 6).forEach((l, i) => {
    const x = m.fullX + 2 * G + (i % 2) * 7 * G,
      y = SY + 3 * G + Math.floor(i / 2) * 6 * G;
    px(x + 2, y + 2 * G + 2, 5 * G, 3, "rgba(8,6,18,.35)");
    px(x, y + 2 * G - 2, 5 * G, 4, PAL.woodDD);
    for (let k = 0; k < 5; k++) px(x + 2 + k * 8, y + 2 * G - 2, 4, 1, PAL.woodD);
    const n = Math.min(16, Math.ceil(fullQ(l) / UN_CAIXA));
    for (let j = 0; j < n; j++) caixa(x + 2 + (j % 8) * 5, y + 2 * G - 7 - Math.floor(j / 8) * 6, corSku(l.comp[j % l.comp.length].sku));
    txt(l.id.replace(/^MLB/, "…").slice(-6) + " · " + fullQ(l), x + 2.5 * G, y + 2 * G + 7, { sz: 2.4, min: 3, c: "#e9e6f5", claro: 1 });
  });
  if (fl.length > 6) txt("+" + (fl.length - 6) + " anúncios no Full", (m.fullX + m.W) / 2, m.wallB - G, { sz: 2.6, c: "#c9c5d8" });
  if (!fl.length) txt("Nenhum anúncio Full", (m.fullX + m.W) / 2, SY + 5 * G, { sz: 2.6, min: 3, c: "#8a87a0" });
  // envio Full sendo preparado: palete com caixas amarelas perto da expedição
  if (S.shipments.some((e) => e.st === "prep")) {
    const x = m.st.exp.x + G,
      y = m.st.exp.y + 7 * G;
    px(x, y + 8, 4 * G, 4, PAL.woodDD);
    for (let k = 0; k < 3; k++) {
      px(x + 2 + k * 10, y - 2, 9, 10, PAL.ink);
      px(x + 3 + k * 10, y - 1, 7, 8, PAL.ml);
    }
    txt("FULL", x + 2 * G, y - 7, { sz: 2.6, c: PAL.mlink, fundo: false, claro: 1 });
  }
  if (m.novo) txt(m.blocks.length ? "próximo corredor" : "primeiro corredor", m.novo.x + m.novo.w / 2, m.novo.y + 2 * G + RH + 8, { sz: 2.6, min: 3, c: "#8a7a58", fundo: false, claro: 1 });
  if (!M.dep) txt("Crie um depósito em Configurações", m.wallR / 2, m.wallB / 2, { sz: 4 });
  else if (!m.blocks.length) txt("Cadastre um produto neste depósito para ganhar o primeiro corredor", m.wallR / 2, m.wallB - 3 * G, { sz: 3 });
}

/* ---------- pessoas e veículos ---------- */
const mk = (papel, casa) => ({ papel, casa, x: 0, y: 0, q: [], cur: null, f: 0, dir: 0 });
const A = {
  nf: mk("nf", (m) => [m.st.nf.x + 3 * G, m.st.nf.y + 2 * G - 1]),
  sep: mk("sep", () => [SX - 3 * G, SY + 7 * G]),
  exp: mk("exp", (m) => [m.st.exp.x + 3 * G, m.st.exp.y + 2 * G - 1]),
  rec: mk("rec", (m) => [m.wallR - 2 * G, m.doca.y + 3 * G]),
  full: mk("full", (m) => [m.fullX + 9 * G, SY + 2 * G]),
};
const V = { truck: { x: 0, y: -60, q: [], cur: null, v: 1 }, van: { x: 0, y: 0, q: [], cur: null, v: 1 } };
let fly = [],
  bub = [],
  flash = { ml: 0 };
const vanCasa = () => [M.roadX + 3 * G, M.wallB - 5 * G];
function posicionar() {
  for (const a of Object.values(A)) [a.x, a.y] = a.casa(M);
  V.truck.x = M.roadX + G;
  V.truck.y = -60;
  [V.van.x, V.van.y] = vanCasa();
}
function frente(a) {
  if (a === "FULL") return [M.fullX + 5 * G, SY + 7 * G];
  if (!a || depOf(a) !== String(S.viewDep)) return [M.wallR - G, M.doca.y + 2 * G]; // outro depósito: sai pela doca
  for (const b of M.blocks) {
    const i = b.l.indexOf(a);
    if (i >= 0) return [rackR(b, i).x + 9, b.y + BLOCO_H - 8];
  }
  return [M.wallR - G, M.doca.y + 2 * G];
}
function andar(a, alvo, sp) {
  sp = sp || (a.v ? 1.3 : 0.75);
  const dx = alvo[0] - a.x,
    dy = alvo[1] - a.y,
    d = Math.hypot(dx, dy);
  if (d <= sp) {
    a.x = alvo[0];
    a.y = alvo[1];
    return true;
  }
  a.x += (dx / d) * sp;
  a.y += (dy / d) * sp;
  a.dir = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 3 : 2) : dy > 0 ? 0 : 1;
  a.f++;
  return false;
}
function irPara(a, s) {
  if (a.v) return andar(a, s.to);
  if (!s.path) s.path = caminho(GR, [a.x, a.y], s.to);
  while (s.path.length && andar(a, s.path[0])) s.path.shift();
  return !s.path.length;
}
function run(a) {
  if (!a.cur) {
    a.cur = a.q.shift() || null;
    if (!a.cur) {
      if (!a.v) {
        const c = a.casa(M);
        if (Math.hypot(c[0] - a.x, c[1] - a.y) > 0.5) a.cur = [{ to: c }];
        else a.dir = 0;
      }
      return;
    }
  }
  const s = a.cur[0];
  if (!s) {
    a.cur = null;
    return;
  }
  if (s.to) {
    if (typeof s.to === "function") s.to = s.to();
    if (irPara(a, s)) a.cur.shift();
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
const vanEmCasa = () => !V.van.cur && !V.van.q.length && Math.abs(V.van.y - vanCasa()[1]) < 1;
function flier(from, to, col) {
  fly.push({ x0: from[0], y0: from[1], x1: to[0], y1: to[1], t: 0, col });
}
function anim(t, d) {
  if (S.work || E.on || !d || !M) return;
  const o = d.o,
    m = M,
    nfMesa = [m.st.nf.x + 34, m.st.nf.y + 2 * G],
    expMesa = () => [M.st.exp.x + 3 * G, M.st.exp.y + 5 * G + 6],
    porta = [G + 2, m.doorML.y + m.doorML.h / 2],
    doca = () => [M.wallR - G, M.doca.y + 2 * G],
    caminhao = () => [M.roadX + G, M.doca.y - 4],
    palete = () => [M.st.exp.x + 3 * G, M.st.exp.y + 9 * G];
  if (t === "venda") {
    flier(porta, o.full ? [m.fullX + 5 * G, SY + 3 * G] : nfMesa, PAL.paper);
  } else if (t === "nf_emitida") {
    A.nf.q.push([{ to: A.nf.casa(m) }, { wait: 24 }, { fn: () => flier(nfMesa, expMesa(), PAL.paper) }]);
    A.sep.q.push([
      { wait: 34 },
      ...(o.picks || []).flatMap((p) => [{ to: () => frente(p.a) }, { wait: 10 }, { carry: corSku(p.sku) }]),
      { to: expMesa },
      { carry: null },
    ]);
  } else if (t === "enviado") {
    A.exp.q.push([
      { to: expMesa },
      { carry: PAL.box },
      { to: doca },
      { until: vanEmCasa },
      { to: () => [M.roadX + 2 * G, M.wallB - 7 * G] },
      { carry: null },
      { fn: () => V.van.q.push([{ to: [V.van.x, M.H + 40] }, { wait: 60 }, { to: vanCasa() }]) },
      { to: doca },
    ]);
  } else if (t === "full_enviado") {
    A.full.q.push([{ to: [m.fullX + 5 * G, SY + 7 * G] }, { wait: 8 }, { carry: PAL.box }, { to: [m.fullX + 8 * G, m.wallB - 3 * G] }, { wait: 10 }, { carry: null }]);
  } else if (t === "entrada") {
    if (!d.a || depOf(d.a) !== String(S.viewDep)) return;
    const trips = Math.min(3, Math.ceil((d.q || 1) / unCaixa(d.a)));
    V.truck.q.push([{ to: caminhao() }, { fn: () => (V.truck.unl = (V.truck.unl || 0) + 1) }, { until: () => !V.truck.unl }, { to: [V.truck.x, -60] }]);
    A.rec.q.push([
      { until: () => V.truck.unl },
      ...Array.from({ length: trips }, () => [{ to: doca }, { carry: corSku(d.sku) }, { to: () => frente(d.a) }, { wait: 8 }, { carry: null }]).flat(),
      { fn: () => (V.truck.unl = 0) },
    ]);
  } else if (t === "produto") {
    if (!d.a || depOf(d.a) !== String(S.viewDep)) return;
    A.rec.q.push([{ to: doca }, { carry: corSku(d.s.sku) }, { to: () => frente(d.a) }, { wait: 12 }, { carry: null }]);
  } else if (t === "ajuste") {
    if (!d.a || depOf(d.a) !== String(S.viewDep)) return;
    A.rec.q.push([{ to: () => frente(d.a) }, { wait: 20 }]);
  } else if (t === "transferencia") {
    A.rec.q.push([{ to: () => frente(d.de) }, { wait: 8 }, { carry: corSku(d.sku) }, { to: () => frente(d.para) }, { carry: null }]);
  } else if (t === "envio_criado") {
    A.sep.q.push([...(d.e.picks || []).flatMap((p) => [{ to: () => frente(p.a) }, { wait: 10 }, { carry: corSku(p.sku) }]), { to: palete }, { carry: null }]);
  } else if (t === "envio_despachado") {
    A.rec.q.push([{ to: palete }, { carry: PAL.ml }, { to: doca }, { to: () => [M.fullX - G, M.portaFull.y + 2 * G] }, { carry: null }, { to: doca }]);
  } else if (t === "full_recebido") {
    A.full.q.push([{ to: () => [M.fullX + 2 * G, M.portaFull.y + 2 * G] }, { carry: PAL.box }, { to: () => frente("FULL") }, { wait: 10 }, { carry: null }]);
  } else if (t === "pergunta") bub.push({ t: 260 });
  else if (t === "sync") flash.ml = 50;
  else if (t === "atraso") A.exp.alert = 200;
}
function resetScene() {
  for (const a of [...Object.values(A), ...Object.values(V)]) {
    a.q = [];
    a.cur = null;
    a.carry = null;
    a.busy = false;
  }
  V.truck.unl = 0;
  fly = [];
  bub = [];
  tip.hidden = true;
  if (M) posicionar();
}
const DIRN = ["baixo", "cima", "esq", "dir"];
const avatarDe = (papel) => S.avatares?.[papel] || AVATAR_PADRAO[papel];
function pessoa(a) {
  const x = Math.round(a.x),
    y = Math.round(a.y),
    av = "b" + avatarDe(a.papel),
    dn = DIRN[a.dir],
    anda = a.cur && !a.busy,
    passo = anda ? [0, 1, 2, 1][Math.floor(a.f / 7) % 4] : 1,
    bob = (a.busy && fr % 12 < 6) || (anda && a.carry && Math.floor(a.f / 7) % 2) ? 1 : 0;
  px(x - 6, y - 1, 12, 3, "rgba(120,90,40,.3)");
  const nome = a.carry ? `${av}-${dn}-caixa` : `${av}-${dn}-${passo}`,
    s = SPR?.[nome];
  if (s && spr(nome, x - Math.floor(s[2] / 2), y - s[3] + bob)) {
    // etiqueta da caixa carregada com a cor do produto
    if (a.carry === PAL.ml) px(x - 3, y - s[3] + 2 + bob, 6, 4, PAL.ml);
    else if (a.carry && a.carry !== PAL.box) px(x - 2, y - s[3] + 3 + bob, 4, 2, a.carry);
  } else {
    px(x - 4, y - 24, 8, 24, PAL.ink);
    px(x - 3, y - 23, 6, 8, "#f8c8a0");
  }
  if (a.alert && fr % 30 < 18) {
    px(x - 2, y - 44, 5, 10, PAL.ink);
    px(x - 1, y - 43, 3, 5, PAL.red);
    px(x - 1, y - 37, 3, 2, PAL.red);
  }
}
function veiculos() {
  const t = V.truck,
    v = V.van;
  if (t.y > -56) {
    const x = Math.round(t.x),
      y = Math.round(t.y);
    px(x + 2, y + 2, 3 * G + 2, 6 * G, "rgba(8,6,18,.35)");
    px(x, y, 3 * G, 4 * G, "#141221");
    px(x + 1, y + 1, 3 * G - 2, 4 * G - 2, "#e8e4d8");
    px(x + 1, y + 8, 3 * G - 2, 1, "#c9c5b8");
    px(x, y + 4 * G, 3 * G, 2 * G, "#141221");
    px(x + 1, y + 4 * G, 3 * G - 2, 2 * G - 1, "#3d6fd8");
    px(x + 4, y + 4 * G + 3, 3 * G - 8, 5, "#9fd3ff");
  }
  const x = Math.round(v.x),
    y = Math.round(v.y);
  px(x + 2, y + 2, 3 * G - 2, 5 * G, "rgba(8,6,18,.35)");
  px(x, y, 3 * G - 4, 5 * G, "#141221");
  px(x + 1, y + 1, 3 * G - 6, 5 * G - 2, "#f4f4f4");
  px(x + 1, y + 14, 3 * G - 6, 4, PAL.ml);
  px(x + 4, y + 5 * G - 9, 3 * G - 12, 4, "#9fd3ff");
}
// a cena ocupa o que sobra da tela: com os painéis fechados a página não precisa rolar
function ajustarAltura() {
  const arm3 = $("#arm3"),
    st = $("#v-armazem .stage");
  if (!arm3 || view !== "armazem") return;
  if (innerWidth <= 960) {
    arm3.style.removeProperty("--figmax");
    arm3.style.removeProperty("--ladomax");
    return;
  }
  const fig = cv.parentElement,
    topo = st.getBoundingClientRect().top + scrollY,
    resto = st.offsetHeight - fig.offsetHeight,
    mx = Math.max(240, Math.floor(innerHeight - topo - resto - 20));
  if (arm3.style.getPropertyValue("--figmax") !== mx + "px") arm3.style.setProperty("--figmax", mx + "px");
  const lm = st.offsetHeight + "px";
  if (arm3.style.getPropertyValue("--ladomax") !== lm) arm3.style.setProperty("--ladomax", lm);
}
addEventListener("resize", ajustarAltura);
function draw() {
  fr++;
  if (fr % 15 === 1) {
    ajustarAltura();
    $("#armLive")?.classList.toggle("off", !S.conn?.ml);
  }
  medir();
  sincronizar();
  if (!camAjustada) {
    enquadrar();
    camAjustada = true;
  }
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.imageSmoothingEnabled = false;
  g.fillStyle = "#15131f";
  g.fillRect(0, 0, cv.width, cv.height);
  tr();
  g.imageSmoothingEnabled = false;
  g.drawImage(fixa, 0, 0);
  cenario();
  for (const b of M.blocks) chaoBloco(b);
  // estantes, mesas, pessoas e veículos na ordem da profundidade (quem está mais embaixo fica na frente)
  const lista = [];
  for (const b of M.blocks) b.l.forEach((a, i) => lista.push([b.y + 2 * G + RH, () => prateleira(b, i, a)]));
  for (const k in M.st) lista.push([M.st[k].y + 5 * G, () => mesa(M.st[k], k)]);
  if (!E.on) for (const a of Object.values(A)) lista.push([a.y, () => pessoa(a)]);
  lista.push([1e9, veiculos]);
  lista.sort((a, b) => a[0] - b[0]).forEach((l) => l[1]());
  fly = fly.filter((f) => {
    f.t += 0.02;
    const e = Math.min(1, f.t),
      x = f.x0 + (f.x1 - f.x0) * e,
      y = f.y0 + (f.y1 - f.y0) * e - Math.sin(e * Math.PI) * 18;
    px(x, y, 6, 4, PAL.ink);
    px(x + 1, y + 1, 4, 2, f.col);
    return e < 1;
  });
  bub = bub.filter((b) => {
    b.t--;
    const y = M.doorML.y - 16;
    px(G + 1, y, 13, 12, PAL.ink);
    px(G + 2, y + 1, 11, 10, "#fff");
    px(G + 4, y + 12, 3, 2, PAL.ink);
    txt("?", G + 7.5, y + 6, { sz: 4, c: PAL.red, fundo: false, peso: 700 });
    return b.t > 0;
  });
  if (E.on) desenharEdicao();
  else if (arr?.ed?.fantasma) desenharFantasma();
  escreverTextos();
  minimapa();
}

/* ---------- minimapa (aparece quando o galpão não cabe na tela) ---------- */
let MM = null;
function minimapa() {
  MM = null;
  if (M.W * dz <= cv.width + 1 && M.H * dz <= cv.height + 1) return;
  const dpr = window.devicePixelRatio || 1,
    w = Math.round(Math.min(cv.width * 0.24, 200 * dpr)),
    s = w / M.W,
    h = Math.round(M.H * s),
    x = cv.width - w - 8 * dpr,
    y = cv.height - h - 8 * dpr;
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.fillStyle = "#141221";
  g.fillRect(x - 2 * dpr, y - 2 * dpr, w + 4 * dpr, h + 4 * dpr);
  g.imageSmoothingEnabled = true;
  g.drawImage(fixa, x, y, w, h);
  g.imageSmoothingEnabled = false;
  for (const b of M.blocks) {
    g.fillStyle = PAL.woodD;
    g.fillRect(x + (b.x + G) * s, y + (b.y + 2 * G) * s, Math.max(1, b.l.length * RW * s), Math.max(1, RH * s));
  }
  g.strokeStyle = PAL.ml;
  g.lineWidth = Math.max(1, dpr);
  g.strokeRect(x + cam.x * s, y + cam.y * s, (cv.width / dz) * s, (cv.height / dz) * s);
  MM = { x, y, w, h, s };
}

/* ---------- sincronizar geometria com o estado ---------- */
function sincronizar() {
  const dep = S.viewDep;
  M = geo(dep);
  // no desktop o campo cresce para baixo até encher a altura da cena (a largura define a escala)
  if (innerWidth > 960 && cv.width > 1 && cv.height > 1) M = geo(dep, Math.round((M.W * cv.height) / cv.width));
  const k = [M.W, M.H, M.blocks.map((b) => [b.k, b.x, b.y, b.l.length].join()).join("|"), M.novo && [M.novo.x, M.novo.y], JSON.stringify(M.st), pronto()].join(";");
  if (k !== chaveFixa) {
    const novoDep = !chaveFixa || dep !== sincronizar.dep;
    chaveFixa = k;
    montarFixa();
    GR = grade(M);
    if (!E.on) cv.parentElement.style.aspectRatio = `${M.W} / ${M.H}`;
    if (novoDep) {
      posicionar();
      camAjustada = false;
    } else for (const a of Object.values(A)) if (a.cur) for (const s of a.cur) delete s.path;
    prender();
  }
  sincronizar.dep = dep;
}

/* ---------- aviso de evento (bilhete) dentro da cena ---------- */
const TIT = {
  venda: "Venda nova!",
  nf_emitida: "NF emitida",
  enviado: "Pedido enviado",
  pergunta: "Pergunta nova",
  entrada: "Entrada no estoque",
  ajuste: "Saldo acertado",
  produto: "Produto",
  transferencia: "Transferência",
  envio_criado: "Envio Full montado",
  envio_despachado: "Envio Full saiu",
  full_recebido: "Recebido no Full",
  full_enviado: "Venda no Full",
  atraso: "Passou do limite",
  ruptura: "Ruptura",
  baixo: "Estoque baixo",
  conquista: "Conquista!",
  cancelada: "Pedido cancelado",
  endereco: "Prateleira mudou de lugar",
  sync: "Disponível enviado ao ML",
};
let bilheteT = null;
function bilhete(tipo, texto) {
  if (S.work || view !== "armazem" || !TIT[tipo]) return;
  const b = $("#armAviso");
  b.className = "armaviso" + (["atraso", "ruptura", "baixo", "cancelada", "falta"].includes(tipo) ? " mau" : "");
  b.innerHTML = `<i aria-hidden="true"></i><div><b>${esc(TIT[tipo])}</b><span>${esc(texto)}</span></div><time>agora</time><u></u>`;
  b.hidden = false;
  clearTimeout(bilheteT);
  bilheteT = setTimeout(() => (b.hidden = true), 6000);
  return true;
}

/* ---------- mouse/toque: câmera, zoom, ficha da prateleira, painel e edição ---------- */
const tip = $("#armTip"),
  pan = $("#armPainel");
function mundo(ev) {
  const r = cv.getBoundingClientRect(),
    dpr = cv.width / r.width,
    sx = (ev.clientX - r.left) * dpr,
    sy = (ev.clientY - r.top) * dpr;
  return { sx, sy, x: cam.x + sx / dz, y: cam.y + sy / dz };
}
function pratEm(p) {
  for (const b of M.blocks)
    for (let i = 0; i < b.l.length; i++) {
      const r = rackR(b, i);
      if (p.x >= r.x - 1 && p.x < r.x + RW - 1 && p.y >= r.y - 4 && p.y < r.y + RH + 10) return { a: b.l[i], b, i, r };
    }
  return null;
}
const noMini = (p) => MM && p.sx >= MM.x && p.sx <= MM.x + MM.w && p.sy >= MM.y && p.sy <= MM.y + MM.h;
function irMini(p) {
  cam.x = (p.sx - MM.x) / MM.s - cv.width / dz / 2;
  cam.y = (p.sy - MM.y) / MM.s - cv.height / dz / 2;
  prender();
}
let arr = null;
cv.addEventListener("pointerdown", (ev) => {
  if (!M) return;
  ev.preventDefault(); // não seleciona o texto da página ao arrastar
  const p = mundo(ev);
  cv.setPointerCapture(ev.pointerId);
  if (noMini(p)) {
    arr = { mini: 1 };
    irMini(p);
    return;
  }
  // pegar a prateleira e soltar no corredor vale sempre; no modo "Organizar" também dá para mexer em corredores e mesas
  const alvo = E.on ? pegar(p) : pratPegavel(p);
  if (alvo) {
    arr = { ed: alvo, x0: p.x, y0: p.y, ox: alvo.r.x - p.x, oy: alvo.r.y - p.y, mexeu: 0 };
    return;
  }
  arr = { cam: 1, sx: p.sx, sy: p.sy, cx: cam.x, cy: cam.y, mexeu: 0 };
  cv.classList.add("arrastando");
});
cv.addEventListener("pointermove", (ev) => {
  if (!M) return;
  const p = mundo(ev);
  if (arr?.mini) return irMini(p);
  if (arr?.cam) {
    if (Math.hypot(p.sx - arr.sx, p.sy - arr.sy) > 4) arr.mexeu = 1;
    cam.x = arr.cx - (p.sx - arr.sx) / dz;
    cam.y = arr.cy - (p.sy - arr.sy) / dz;
    prender();
    tip.hidden = true;
    return;
  }
  if (arr?.ed) {
    tip.hidden = true;
    return arrastarEd(p);
  }
  ficha(p, ev);
});
cv.addEventListener("pointerup", (ev) => {
  const p = M && mundo(ev);
  const a = arr;
  arr = null;
  cv.classList.remove("arrastando");
  if (a?.ed && !E.on) {
    if (!a.mexeu) abrirPainel(a.ed.k, ev);
    else if (a.ed.ok && a.ed.dest) moverPrat(a.ed.k, a.ed.dest.cod, null);
  } else if (a?.ed) soltarEd(a, p);
  else if (a?.cam && !a.mexeu && p && !E.on) {
    const h = pratEm(p);
    const c = !h && corrEm(p);
    if (h && skuAt(h.a)) abrirPainel(h.a, ev);
    else if (c) abrirPainelCorr(c.k, ev);
    else {
      pan.hidden = true;
      PC = null;
    }
  }
});
cv.addEventListener("pointerleave", () => (tip.hidden = true));
cv.addEventListener(
  "wheel",
  (ev) => {
    if (!M) return;
    ev.preventDefault();
    const p = mundo(ev);
    zoom(dz + (ev.deltaY < 0 ? 1 : -1), p.sx, p.sy);
  },
  { passive: false },
);
function posicionarJunto(el, ev) {
  const r = cv.getBoundingClientRect(),
    x = ev.clientX - r.left + 14,
    y = ev.clientY - r.top + 14;
  el.style.left = Math.max(4, Math.min(x, r.width - el.offsetWidth - 4)) + "px";
  el.style.top = Math.max(4, Math.min(y, r.height - el.offsetHeight - 4)) + "px";
}
const brl = (v) => v.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const mlEm = (p) => p.x >= 0 && p.x < 6 * G + 2 && p.y >= M.doorML.y && p.y < M.doorML.y + M.doorML.h;
function corrEm(p) {
  for (const b of M.blocks) if (p.x >= b.x && p.x < b.x + b.w && p.y >= b.y && p.y < b.y + b.h) return b;
  return null;
}
// vendas de hoje (somando todos os marketplaces; hoje só o Mercado Livre) pelos pedidos que chegaram ao app
function vendasHoje() {
  const hoje = meiaNoite(),
    por = {};
  for (const o of S.orders) {
    if (o.T < hoje || o.st === "cancelada") continue;
    const c = (por[o.ch] = por[o.ch] || { ids: new Set(), valor: 0, semValor: 0 });
    c.ids.add(o.id);
    if (o.valor == null) c.semValor++;
    else c.valor += o.valor;
  }
  const tot = { n: 0, valor: 0, semValor: 0 };
  for (const c of Object.values(por)) {
    tot.n += c.ids.size;
    tot.valor += c.valor;
    tot.semValor += c.semValor;
  }
  const ml = por.ml || { ids: new Set(), valor: 0, semValor: 0 };
  return { tot, ml: { n: ml.ids.size, valor: ml.valor, semValor: ml.semValor } };
}
const linhaVenda = (c) => `<em>${brl(c.valor)}</em> · ${c.n} venda${c.n === 1 ? "" : "s"}` + (c.semValor ? ` <span class="nt">(${c.semValor} sem valor)</span>` : "");
function ficha(p, ev) {
  if (!E.on && pan.hidden && mlEm(p)) {
    const v = vendasHoje();
    cv.style.cursor = "";
    tip.innerHTML = `<b>Mercado Livre</b><span class="nt">Vendas totais de hoje (todos os marketplaces)</span><span class="q">${linhaVenda(v.tot)}</span><span class="nt">Mercado Livre hoje</span><span class="q">${linhaVenda(v.ml)}</span>`;
    tip.hidden = false;
    posicionarJunto(tip, ev);
    return;
  }
  const h = !E.on && pan.hidden && pratEm(p);
  if (!h) {
    const c = !E.on && pan.hidden && corrEm(p);
    if (c) {
      const ap = DEP(S.viewDep).lay?.corr?.[c.k]?.nome;
      cv.style.cursor = "pointer";
      tip.innerHTML = `<b>Corredor ${esc(c.k)}${ap ? " · " + esc(ap) : ""}</b><span class="nt">${c.l.length} prateleira${c.l.length === 1 ? "" : "s"} · clique para dar apelido ou mover</span>`;
      tip.hidden = false;
      posicionarJunto(tip, ev);
      return;
    }
    tip.hidden = true;
    cv.style.cursor = "";
    return;
  }
  const e = estadoPrat(h.a),
    cx = e.n + (e.extra || 0);
  cv.style.cursor = e.k ? "pointer" : "";
  tip.innerHTML = e.k
    ? `<b>${esc(codeOf(h.a))} · ${esc(e.k.sku)}</b><span class="nm">${esc(e.k.nome)}</span>` +
      `<span class="q"><em>${e.q}</em> em estoque aqui · livre ${e.livre}</span>` +
      `<span class="nt">${cx} caixa${cx === 1 ? "" : "s"} · 1 caixa = ${e.un} un.</span>` +
      (e.alerta === "ruptura" ? '<span class="z">Sem disponível: ruptura</span>' : e.alerta === "baixo" ? '<span class="lo">Acaba em menos de 3 dias</span>' : "") +
      '<span class="nt">Clique para mexer no estoque</span>'
    : `<b>${esc(codeOf(h.a))}</b><span>vazia</span>`;
  tip.hidden = false;
  posicionarJunto(tip, ev);
}
$("#armZoom").onclick = (ev) => {
  const b = ev.target.closest("[data-z]");
  if (!b || !M) return;
  if (b.dataset.z === "fit") {
    dz = dzMin();
    prender();
  } else zoom(dz + +b.dataset.z);
};

/* ---------- painel da prateleira: somar, tirar, mudar de lugar e unidades por caixa ---------- */
let PA = null,
  PC = null; // PC = corredor aberto no painel
function proximoCod(dep, letra) {
  const n = Math.max(0, ...S.addrs.filter((a) => depOf(a) === String(dep) && corrDe(a) === letra).map(numCod)) + 1;
  return letra + "-" + String(n).padStart(2, "0");
}
function letraNova(dep) {
  const usadas = new Set(S.addrs.filter((a) => depOf(a) === String(dep)).map(corrDe));
  for (let i = 0; i < 26; i++) if (!usadas.has(String.fromCharCode(65 + i))) return String.fromCharCode(65 + i);
  return "Z";
}
function opcoesLugar(a) {
  const dep = depOf(a),
    eu = codeOf(a),
    out = [];
  for (const c of corredores(dep)) {
    const nome = DEP(dep)?.lay?.corr?.[c.k]?.nome,
      nx = proximoCod(dep, c.k);
    out.push(
      `<optgroup label="Corredor ${esc(c.k)}${nome ? " · " + esc(nome) : ""}">` +
        (corrDe(a) === c.k ? "" : `<option value="${nx}">${nx} (fim do corredor)</option>`) +
        c.l
          .filter((x) => codeOf(x) !== eu)
          .map((x) => `<option value="${esc(codeOf(x))}">${esc(codeOf(x))} (trocar com ${esc(skuAt(x)?.sku || "vazia")})</option>`)
          .join("") +
        "</optgroup>",
    );
  }
  const nl = letraNova(dep) + "-01";
  out.push(`<option value="${nl}">${nl} (corredor novo)</option>`);
  return out.join("");
}
function abrirPainel(a, ev) {
  const e = estadoPrat(a);
  PA = a;
  PC = null;
  tip.hidden = true;
  pan.innerHTML = `<button type="button" class="x" data-ac="fechar" aria-label="Fechar">×</button>
    <b>${esc(codeOf(a))} · ${esc(e.k.sku)}</b><span class="nm">${esc(e.k.nome)}</span>
    <span class="q"><em>${e.q}</em> em estoque aqui · livre ${e.livre}</span>
    <label for="paQ">Somar ou tirar</label><div class="ln"><button type="button" data-ac="tirar" aria-label="Tirar do estoque">−</button><input id="paQ" type="number" min="1" value="1" inputmode="numeric"><button type="button" data-ac="somar" aria-label="Somar ao estoque">+</button></div>
    <label for="paUn">Unidades por caixa</label><div class="ln"><input id="paUn" type="number" min="1" value="${e.un}" inputmode="numeric"><button type="button" class="sm" data-ac="un">Salvar</button></div>
    <label for="paLug">Mudar de lugar</label><div class="ln"><select id="paLug">${opcoesLugar(a)}</select><button type="button" class="sm" data-ac="mover">Mover</button></div>
    <p class="msg" id="paMsg"></p><a href="#estoque" data-ac="abrir">Abrir no Estoque</a>`;
  pan.hidden = false;
  posicionarJunto(pan, ev);
}
function abrirPainelCorr(k, ev) {
  const b = M.blocks.find((x) => x.k === k);
  if (!b) return;
  PC = k;
  PA = null;
  tip.hidden = true;
  const ap = DEP(S.viewDep).lay?.corr?.[k]?.nome || "";
  const n = b.l.filter((a) => skuAt(a)).length;
  pan.innerHTML = `<button type="button" class="x" data-ac="fechar" aria-label="Fechar">×</button>
    <b>Corredor ${esc(k)}</b><span class="nm">${ap ? esc(ap) : "Sem apelido"}</span>
    <span class="q"><em>${n}</em> prateleira${n === 1 ? "" : "s"} neste corredor</span>
    <label for="pcNome">Apelido do corredor</label><div class="ln"><input id="pcNome" maxlength="24" value="${esc(ap)}" placeholder="Ex.: Potes e tampas" autocomplete="off"><button type="button" class="sm" data-ac="apelido">Salvar</button></div>
    <label for="pcTroca">Trocar de lugar com outro corredor</label><div class="ln"><select id="pcTroca">${M.blocks.filter((x) => x.k !== k).map((x) => `<option value="${esc(x.k)}">Corredor ${esc(x.k)}${DEP(S.viewDep).lay?.corr?.[x.k]?.nome ? " · " + esc(DEP(S.viewDep).lay.corr[x.k].nome) : ""}</option>`).join("")}</select><button type="button" class="sm" data-ac="troca-corr"${M.blocks.length < 2 ? " disabled" : ""}>Trocar</button></div>
    <div class="ln"><button type="button" class="sm" data-ac="mover-corr" style="flex:1">Arrastar o corredor para outro lugar</button></div>
    <p class="msg" id="paMsg"></p>`;
  pan.hidden = false;
  posicionarJunto(pan, ev);
}
async function salvarLayoutBase(mexer) {
  const dep = S.viewDep,
    lay = clone(DEP(dep).lay);
  lay.modo = lay.modo || "grade";
  lay.corr = lay.corr || {};
  lay.est = lay.est || {};
  mexer(lay);
  const r = await api(`/api/estoque/depositos/${dep}/layout`, { layout: lay });
  DEP(dep).lay = r.layout;
  chaveFixa = "";
}
pan.addEventListener("click", async (ev) => {
  const b = ev.target.closest("[data-ac]");
  if (b && PC) {
    if (b.dataset.ac === "fechar") {
      pan.hidden = true;
      PC = null;
    } else if (b.dataset.ac === "apelido") {
      const k = PC,
        nome = $("#pcNome").value.trim().slice(0, 24);
      try {
        await salvarLayoutBase((lay) => {
          lay.corr[k] = { ...(lay.corr[k] || {}), nome };
          if (!nome && lay.corr[k].x == null) delete lay.corr[k];
        });
        abrirPainelCorr(k, { clientX: pan.getBoundingClientRect().left - 14, clientY: pan.getBoundingClientRect().top - 14 });
        posicionarJunto(pan, { clientX: pan.getBoundingClientRect().left - 14, clientY: pan.getBoundingClientRect().top - 14 });
        msg("#paMsg", nome ? "Apelido salvo" : "Apelido tirado", 1);
      } catch (e) {
        msg("#paMsg", e.message);
      }
    } else if (b.dataset.ac === "troca-corr") {
      const k = PC,
        o = $("#pcTroca").value,
        pl = planoTroca(k, o);
      if (!pl) return msg("#paMsg", "Os corredores têm tamanhos diferentes e não cabem trocados. Mova um deles antes.");
      try {
        await salvarLayoutBase((lay) => aplicarTroca(lay, pl));
        pan.hidden = true;
        PC = null;
        toast(`Corredor ${k} trocou de lugar com o ${o}`);
      } catch (e) {
        msg("#paMsg", e.message);
      }
    } else if (b.dataset.ac === "mover-corr") {
      const k = PC;
      pan.hidden = true;
      PC = null;
      abrirEdicao();
      E.sel = k;
      renderEdicao();
      toast("Arraste o corredor " + k + " pela barra amarela de cima. As prateleiras vão junto.");
    }
    return;
  }
  if (!b || !PA) return;
  const ac = b.dataset.ac,
    k = skuAt(PA),
    dep = +depOf(PA);
  if (ac === "fechar") return (pan.hidden = true);
  if (ac === "abrir") {
    $("#bSku").value = k.sku;
    pan.hidden = true;
    return;
  }
  const q = Math.max(1, int($("#paQ").value));
  let r = null;
  if (ac === "somar") r = await acao(() => api("/api/estoque/entrada", { sku: k.sku, deposito_id: dep, qtd: q }), `+${q} ${k.sku}`, "#paMsg");
  else if (ac === "tirar") {
    const atual = S.saldo[k.sku]?.[PA] || 0;
    if (q > atual) return msg("#paMsg", `Só tem ${atual} nesta prateleira`);
    r = await acao(() => api("/api/estoque/ajuste", { sku: k.sku, deposito_id: dep, saldo: atual - q }), `−${q} ${k.sku}`, "#paMsg");
  } else if (ac === "un") {
    const un = int($("#paUn").value);
    if (un < 1) return msg("#paMsg", "Cada caixa vale pelo menos 1 unidade");
    r = await acao(() => api("/api/estoque/prateleiras/caixa", { sku: k.sku, deposito_id: dep, un }), `1 caixa = ${un} un.`, "#paMsg");
    if (r) await carregar();
  } else if (ac === "mover") {
    const cod = $("#paLug").value;
    r = await moverPrat(PA, cod, "#paMsg");
    if (r) PA = dep + "/" + cod;
  }
  if (r && PA && skuAt(PA)) {
    const m = $("#paMsg").textContent,
      pr = pan.getBoundingClientRect();
    abrirPainel(PA, { clientX: pr.left - 14, clientY: pr.top - 14 });
    msg("#paMsg", m, 1);
    posicionarJunto(pan, { clientX: pr.left - 14, clientY: pr.top - 14 });
  }
});
async function moverPrat(a, codigo, idMsg) {
  const k = skuAt(a);
  const r = await acao(
    () => api("/api/estoque/prateleiras/mover", { sku: k.sku, deposito_id: +depOf(a), codigo }),
    (x) => `${k.sku} foi para ${x.para}` + (x.troca ? ` (trocou com ${x.troca})` : ""),
    idMsg,
  );
  if (r) await carregar();
  return r;
}

/* ---------- modo de edição do layout ---------- */
const E = { on: false, dep: null, draft: null, sel: null };
const clone = (o) => JSON.parse(JSON.stringify(o || {}));
function abrirEdicao() {
  if (!S.viewDep || S.work) return;
  E.on = true;
  E.dep = S.viewDep;
  E.draft = { modo: "grade", corr: {}, est: {}, ...clone(DEP(S.viewDep).lay) };
  E.sel = null;
  pan.hidden = true;
  resetScene();
  renderEdicao();
}
function fecharEdicao() {
  E.on = false;
  E.draft = null;
  E.sel = null;
  chaveFixa = ""; // remonta o galpão e a proporção da cena
  renderEdicao();
}
function renderEdicao() {
  const on = E.on;
  $("#armEdit").hidden = !on;
  $("#bOrg").hidden = on;
  $("#v-armazem .stage").classList.toggle("editando", on);
  if (!on) return;
  $("#armModo").value = E.draft.modo || "grade";
  const b = E.sel && M?.blocks.find((x) => x.k === E.sel);
  $("#armArea").hidden = !b;
  if (b) {
    $("#armAreaL").textContent = "Apelido do corredor " + b.k;
    const n = $("#armNome");
    if (document.activeElement !== n) n.value = E.draft.corr[b.k]?.nome || "";
  }
}
function pratPegavel(p) {
  const h = pratEm(p);
  return h && skuAt(h.a) ? { tipo: "prat", k: h.a, r: { x: h.r.x, y: h.r.y, w: 18, h: RH } } : null;
}
function pegar(p) {
  // a barra de cima do corredor (com a placa) é a alça: move o corredor inteiro, com as prateleiras
  for (const b of M.blocks) if (p.x >= b.x && p.x < b.x + b.w && p.y >= b.y && p.y < b.y + 2 * G) return { tipo: "corr", k: b.k, r: { x: b.x, y: b.y, w: b.w, h: b.h } };
  const h = pratEm(p);
  if (h && skuAt(h.a)) return { tipo: "prat", k: h.a, r: { x: h.r.x, y: h.r.y, w: 18, h: RH } };
  for (const k in M.st) {
    const s = M.st[k];
    if (p.x >= s.x && p.x < s.x + s.w && p.y >= s.y && p.y < s.y + s.h) return { tipo: "est", k, r: { ...s } };
  }
  for (const b of M.blocks) if (p.x >= b.x && p.x < b.x + b.w && p.y >= b.y && p.y < b.y + b.h) return { tipo: "corr", k: b.k, r: { x: b.x, y: b.y, w: b.w, h: b.h } };
  return null;
}
function valido(tipo, k, r) {
  if (r.x < G || r.y < 5 * G) return false;
  for (const b of M.blocks) if (!(tipo === "corr" && b.k === k) && cruza(b, r)) return false;
  for (const kk in M.st) if (!(tipo === "est" && kk === k) && cruza(M.st[kk], r)) return false;
  return true;
}
// onde uma prateleira arrastada cai: outra prateleira (troca), outro corredor (vai para o fim) ou a área nova
function destinoPrat(p, a) {
  const h = pratEm(p);
  if (h) return h.a === a ? null : { cod: codeOf(h.a), txt: "trocar com " + codeOf(h.a), r: { x: h.r.x, y: h.r.y, w: 18, h: RH } };
  for (const b of M.blocks)
    if (p.x >= b.x && p.x < b.x + b.w && p.y >= b.y && p.y < b.y + b.h) {
      if (corrDe(a) === b.k) return null;
      const cod = proximoCod(M.dep, b.k);
      return { cod, txt: "ir para " + cod, r: { x: b.x, y: b.y, w: b.w, h: b.h } };
    }
  const n = M.novo;
  if (n && p.x >= n.x && p.x < n.x + n.w && p.y >= n.y && p.y < n.y + n.h) {
    const cod = letraNova(M.dep) + "-01";
    return { cod, txt: "corredor novo " + cod, r: { x: n.x, y: n.y + 2 * G, w: n.w, h: RH } };
  }
  return null;
}
function arrastarEd(p) {
  const a = arr.ed;
  if (Math.hypot(p.x - arr.x0, p.y - arr.y0) > 3) arr.mexeu = 1;
  if (!arr.mexeu) return;
  if (a.tipo === "prat") {
    a.fantasma = { x: Math.round(p.x + arr.ox), y: Math.round(p.y + arr.oy), w: 18, h: RH };
    a.dest = destinoPrat(p, a.k);
    a.ok = !!a.dest;
    return;
  }
  if (a.tipo === "corr") {
    const o = corrEm(p);
    if (o && o.k !== a.k) {
      const pl = planoTroca(a.k, o.k);
      a.troca = o.k;
      a.plano = pl;
      a.ok = !!pl;
      a.pos = null;
      a.fantasma = { x: o.x, y: o.y, w: o.w, h: o.h };
      a.dest = { txt: pl ? "trocar com o corredor " + o.k : "não cabe trocado" };
      return;
    }
    a.troca = a.plano = a.dest = null;
  }
  const cx = Math.max(1, Math.min(190, Math.round((p.x + arr.ox) / G))),
    cy = Math.max(5, Math.min(190, Math.round((p.y + arr.oy) / G)));
  const r = { x: cx * G, y: cy * G, w: a.r.w, h: a.r.h };
  a.ok = valido(a.tipo, a.k, r);
  a.pos = { x: cx, y: cy };
  a.fantasma = r;
}
async function soltarEd(st, p) {
  const a = st.ed;
  if (!st.mexeu) {
    E.sel = a.tipo === "corr" ? a.k : a.tipo === "prat" ? corrDe(a.k) : null;
    renderEdicao();
    if (E.sel) $("#armNome").focus();
    return;
  }
  if (a.tipo === "prat") {
    if (a.ok && a.dest) await moverPrat(a.k, a.dest.cod, null);
    return;
  }
  if (a.tipo === "corr" && a.troca) {
    if (a.ok && a.plano) {
      aplicarTroca(E.draft, a.plano);
      E.sel = a.k;
    } else toast("Os corredores têm tamanhos diferentes e não cabem trocados. Mova um deles antes.");
    renderEdicao();
    return;
  }
  if (a.ok && a.pos) {
    if (a.tipo === "corr") E.draft.corr[a.k] = { ...(E.draft.corr[a.k] || {}), ...a.pos };
    else E.draft.est[a.k] = a.pos;
    if (a.tipo === "corr") E.sel = a.k;
    // corredores que estavam no automático ficam onde estão: só o arrastado muda de lugar
    for (const b of M.blocks) if (!(E.draft.corr[b.k] && E.draft.corr[b.k].x != null)) E.draft.corr[b.k] = { ...(E.draft.corr[b.k] || {}), x: b.x / G, y: b.y / G };
  }
  renderEdicao();
}
// trocar dois corredores de lugar: cada um ocupa a posição do outro (alinhado pelo canto que couber)
function planoTroca(ka, kb) {
  const A = M.blocks.find((b) => b.k === ka),
    B = M.blocks.find((b) => b.k === kb);
  if (!A || !B) return null;
  const sn = (v) => Math.round(v / G) * G;
  const ancoras = (src, dst) => [
    { x: dst.x, y: dst.y },
    { x: sn(dst.x + dst.w - src.w), y: dst.y },
    { x: dst.x, y: sn(dst.y + dst.h - src.h) },
    { x: sn(dst.x + dst.w - src.w), y: sn(dst.y + dst.h - src.h) },
  ];
  const livre = (r) =>
    r.x >= G && r.y >= 5 * G && !M.blocks.some((b) => b.k !== ka && b.k !== kb && cruza(b, r)) && !Object.values(M.st).some((e) => cruza(e, r));
  for (const pa of ancoras(A, B))
    for (const pb of ancoras(B, A)) {
      const ra = { x: pa.x, y: pa.y, w: A.w, h: A.h },
        rb = { x: pb.x, y: pb.y, w: B.w, h: B.h };
      if (livre(ra) && livre(rb) && !cruza(ra, rb)) return { [ka]: { x: ra.x / G, y: ra.y / G }, [kb]: { x: rb.x / G, y: rb.y / G } };
    }
  return null;
}
function aplicarTroca(lay, plano) {
  lay.corr = lay.corr || {};
  // quem estava no automático fica onde está: só os dois corredores trocados mudam de lugar
  for (const b of M.blocks) if (!(lay.corr[b.k] && lay.corr[b.k].x != null)) lay.corr[b.k] = { ...(lay.corr[b.k] || {}), x: b.x / G, y: b.y / G };
  for (const k in plano) lay.corr[k] = { ...(lay.corr[k] || {}), ...plano[k] };
}
function desenharFantasma() {
  const a = arr?.ed;
  if (!a?.fantasma) return;
  const contorno = (r, c) => {
    g.strokeStyle = c;
    g.lineWidth = 1;
    g.strokeRect(r.x + 0.5, r.y + 0.5, r.w - 1, r.h - 1);
  };
  if (a.tipo === "prat" && a.dest?.r) {
    g.fillStyle = "rgba(255,216,0,.22)";
    g.fillRect(a.dest.r.x, a.dest.r.y, a.dest.r.w, a.dest.r.h);
    contorno(a.dest.r, "#ffd800");
  }
  g.fillStyle = a.ok ? "rgba(88,184,88,.3)" : "rgba(240,72,72,.3)";
  g.fillRect(a.fantasma.x, a.fantasma.y, a.fantasma.w, a.fantasma.h);
  contorno(a.fantasma, a.ok ? PAL.green : PAL.red);
  if (a.dest?.txt) txt(a.dest.txt, a.fantasma.x + a.fantasma.w / 2, a.fantasma.y - 5, { sz: 2.8 });
}
function desenharEdicao() {
  g.fillStyle = "rgba(60,40,20,.14)";
  for (let y = 5 * G; y < M.wallB; y += G) for (let x = G; x < M.wallR; x += G) g.fillRect(x, y, 1, 1);
  const contorno = (r, c) => {
    g.strokeStyle = c;
    g.lineWidth = 1;
    g.strokeRect(r.x + 0.5, r.y + 0.5, r.w - 1, r.h - 1);
  };
  for (const b of M.blocks) {
    const sel = b.k === E.sel;
    contorno(b, sel ? "#ffd800" : "rgba(255,255,255,.55)");
    g.fillStyle = sel ? "rgba(255,216,0,.55)" : "rgba(255,216,0,.22)";
    g.fillRect(b.x + 1, b.y + 1, b.w - 2, 2 * G - 2);
    g.fillStyle = sel ? "#141221" : "rgba(20,18,33,.6)";
    for (let i = 0; i < 3; i++) for (let j = 0; j < 2; j++) g.fillRect(b.x + b.w - 12 + i * 3, b.y + 5 + j * 4, 2, 2);
    if (sel)
      for (let i = 0; i < b.l.length; i++) {
        const r = rackR(b, i);
        g.fillStyle = "rgba(255,216,0,.28)";
        g.fillRect(r.x, r.y, 18, RH);
      }
  }
  for (const k in M.st) contorno(M.st[k], "rgba(60,140,60,.6)");
  desenharFantasma();
}
$("#bOrg").onclick = abrirEdicao;
$("#armCancel").onclick = fecharEdicao;
$("#armModo").onchange = (e) => {
  E.draft.modo = e.target.value;
  // trocar a arrumação devolve os corredores ao automático (os nomes ficam)
  for (const k in E.draft.corr) {
    const n = E.draft.corr[k].nome;
    E.draft.corr[k] = n ? { nome: n } : {};
  }
  E.draft.est = {};
};
$("#armAuto").onclick = () => $("#armModo").onchange({ target: $("#armModo") });
$("#armNome").oninput = (e) => {
  if (!E.sel) return;
  E.draft.corr[E.sel] = { ...(E.draft.corr[E.sel] || {}), nome: e.target.value.slice(0, 24) };
};
$("#armSalvar").onclick = async (e) => {
  const b = e.currentTarget,
    dep = E.dep;
  b.disabled = true;
  try {
    const corr = {};
    for (const [k, c] of Object.entries(E.draft.corr)) if (c && (c.x != null || (c.nome || "").trim())) corr[k] = c;
    const r = await api(`/api/estoque/depositos/${dep}/layout`, { layout: { ...E.draft, corr } });
    DEP(dep).lay = r.layout;
    fecharEdicao();
    toast("Layout do " + DEP(dep).nome + " salvo");
  } catch (err) {
    toast(err.message);
  } finally {
    b.disabled = false;
  }
};

/* ---------- avatares da equipe (Configurações) ---------- */
function avatarCss(n, escala = 2) {
  const s = SPR?.[`b${n}-baixo-1`];
  if (!s) return "";
  return `background:url(/estoque/img/atlas.png) -${s[0] * escala}px -${s[1] * escala}px/${512 * escala}px auto;width:${s[2] * escala}px;height:${s[3] * escala}px`;
}
function renderAvatares() {
  const el = $("#avatares");
  if (!el || !SPR) return;
  el.innerHTML = Object.keys(PAPEL)
    .map(
      (p) =>
        `<div class="avlin"><span>${PAPEL[p]}</span><div role="radiogroup" aria-label="Avatar de ${PAPEL[p]}">${[1, 2, 3, 4, 5, 6, 7]
          .map((n) => `<button type="button" role="radio" aria-checked="${avatarDe(p) === n}" aria-label="${CRAQUES[n - 1]}" title="${CRAQUES[n - 1]}" data-p="${p}" data-n="${n}"><i style="${avatarCss(n)}"></i><em>${CRAQUES[n - 1]}</em></button>`)
          .join("")}</div></div>`,
    )
    .join("");
}
$("#avatares").addEventListener("click", async (ev) => {
  const b = ev.target.closest("[data-n]");
  if (!b) return;
  S.avatares = { ...AVATAR_PADRAO, ...(S.avatares || {}), [b.dataset.p]: +b.dataset.n };
  renderAvatares();
  try {
    await api("/api/estoque/config", { avatares: S.avatares });
  } catch (e) {
    toast(e.message);
  }
});

function loop() {
  if (!S.work && !E.on) {
    if (M) {
      Object.values(A).forEach(run);
      Object.values(V).forEach(run);
    }
    for (const a of Object.values(A)) if (a.alert) a.alert--;
  }
  if (view === "armazem" && !S.work) draw();
  requestAnimationFrame(loop);
}
new ResizeObserver(() => (camAjustada = false)).observe(cv);
