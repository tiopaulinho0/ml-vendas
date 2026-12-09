/* Cena 2D do Armazém (canvas puro, pixel art). Só reage a eventos reais: avisos do ML e movimentos feitos no app.
   - O galpão cresce com os produtos do depósito: cada letra de endereço (A-01..A-04, B-01...) vira um corredor.
   - Layout por depósito (S.deps[].lay): posição e nome de cada corredor e das mesas, salvo no servidor.
   - Câmera com zoom e arraste; minimapa quando o galpão não cabe na tela.
   Unidade: 1 = um pixel da arte. G = uma casa da grade (8 px). */
const G = 8;
const PAL = {
  ink: "#141221",
  wallD: "#231f36",
  wall: "#342d4f",
  wallL: "#4a4170",
  trim: "#6e6494",
  floor: [58, 53, 80],
  floorOut: [44, 43, 54],
  floorFull: [70, 66, 96],
  seam: "#2d2942",
  line: "#e0bb3e",
  lineD: "#8f7426",
  post: "#5a7fc4",
  postD: "#34508a",
  beam: "#e8823e",
  beamD: "#a4521f",
  rackBack: "#1f1b31",
  box: "#c9975a",
  boxL: "#e7c28a",
  boxD: "#8e6233",
  wood: "#9a6a3c",
  woodL: "#c18a52",
  woodD: "#5e3d22",
  paper: "#f4efdc",
  paperD: "#cfc7a8",
  skin: "#f0c39c",
  skinD: "#c88e68",
  pants: "#2c3557",
  shoe: "#17141f",
  red: "#ff5a5a",
  amber: "#ffc061",
  green: "#7fd894",
  ml: "#ffe600",
  mlD: "#c9b400",
  mlink: "#2d3277",
  asphalt: "#2a2932",
  road: "#d8d48a",
  glass: "#1d2a4a",
  glassDay: "#7fb6e6",
};
const UN_CAIXA = 10; // cada caixa desenhada vale até 10 unidades do saldo real
const RACK_W = 2 * G,
  RACK_H = 3 * G;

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
const blocoW = (n) => (Math.max(n, 1) * 2 + 2) * G,
  BLOCO_H = 6 * G;
const SX = 9 * G,
  SY = 4 * G; // canto do estoque: à direita da área da NF, abaixo da parede do fundo
const cruza = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
const layoutDe = (dep) => (E.on && E.dep === dep ? E.draft : DEP(dep)?.lay) || {};
function geo(dep) {
  const lay = layoutDe(dep),
    lc = lay.corr || {},
    le = lay.est || {};
  const cs = dep ? corredores(dep) : [];
  const cols = { fila: 99, pilha: 1 }[lay.modo] || (cs.length < 3 ? 2 : 3);
  const cw = Math.max(blocoW(4), ...cs.map((c) => blocoW(c.l.length))) + G,
    ch = BLOCO_H + G;
  const blocks = [];
  // corredores com posição escolhida primeiro; os outros vão para a próxima vaga livre
  for (const c of cs)
    if (lc[c.k] && lc[c.k].x != null)
      blocks.push({ ...c, nome: lc[c.k].nome || "", x: lc[c.k].x * G, y: lc[c.k].y * G, w: blocoW(c.l.length), h: BLOCO_H, fixo: 1 });
  let slot = 0;
  const vaga = (w) => {
    for (; ; slot++) {
      const r = { x: SX + (slot % cols) * cw, y: SY + Math.floor(slot / cols) * ch, w, h: BLOCO_H };
      if (!blocks.some((b) => cruza(b, r)) && !Object.values(le).some((s) => cruza({ ...s, x: s.x * G, y: s.y * G, w: 4 * G, h: 3 * G }, r))) {
        slot++;
        return r;
      }
    }
  };
  for (const c of cs) if (!(lc[c.k] && lc[c.k].x != null)) blocks.push({ ...c, nome: lc[c.k]?.nome || "", ...vaga(blocoW(c.l.length)) });
  const novo = dep ? vaga(blocoW(4)) : null; // área de expansão: onde nasce o próximo corredor
  const tudo = [...blocks, ...(novo ? [novo] : [])];
  const R = Math.max(SX + cw * Math.min(cols, Math.max(1, tudo.length)), ...tudo.map((b) => b.x + b.w)),
    B = Math.max(SY + 10 * G, ...tudo.map((b) => b.y + b.h));
  const st = {
    nf: le.nf ? { x: le.nf.x * G, y: le.nf.y * G } : { x: 2 * G, y: 7 * G },
    exp: le.exp ? { x: le.exp.x * G, y: le.exp.y * G } : { x: R + G, y: SY + 4 * G },
  };
  for (const k in st) Object.assign(st[k], { w: 4 * G, h: 3 * G });
  const wallR = Math.max(R + 8 * G, ...Object.values(st).map((s) => s.x + s.w + 3 * G));
  const wallB = Math.max(B + G, 17 * G, ...Object.values(st).map((s) => s.y + s.h + 2 * G));
  const roadX = wallR + G,
    fullX = roadX + 5 * G,
    W = fullX + 13 * G,
    H = wallB + G;
  return {
    dep, blocks, novo, st, W, H, wallR, wallB, roadX, fullX,
    doorML: { x: 0, y: 8 * G, h: 3 * G },
    doca: { y: SY + G, h: 3 * G },
    portaFull: { y: SY + G, h: 3 * G },
  };
}

/* ---------- grade de caminhada (BFS) ---------- */
function grade(m) {
  const cw = Math.ceil(m.W / G),
    chh = Math.ceil(m.H / G),
    s = new Uint8Array(cw * chh);
  const bloq = (x, y, w, h) => {
    for (let j = Math.floor(y / G); j < Math.ceil((y + h) / G); j++)
      for (let i = Math.floor(x / G); i < Math.ceil((x + w) / G); i++) if (i >= 0 && j >= 0 && i < cw && j < chh) s[j * cw + i] = 1;
  };
  const livre = (x, y, w, h) => {
    for (let j = Math.floor(y / G); j < Math.ceil((y + h) / G); j++)
      for (let i = Math.floor(x / G); i < Math.ceil((x + w) / G); i++) if (i >= 0 && j >= 0 && i < cw && j < chh) s[j * cw + i] = 0;
  };
  bloq(0, 0, m.W, 3 * G); // parede do fundo
  bloq(0, 0, G, m.H);
  bloq(0, m.wallB, m.W, G);
  bloq(m.wallR, 0, G, m.H);
  bloq(m.fullX, 0, G, m.H);
  bloq(m.W - G, 0, G, m.H);
  livre(m.wallR, m.doca.y, G, m.doca.h);
  livre(m.fullX, m.portaFull.y, G, m.portaFull.h);
  livre(m.roadX, 3 * G, 4 * G, m.wallB - 3 * G);
  for (const b of m.blocks) bloq(b.x + G, b.y + G, b.l.length * RACK_W, RACK_H);
  for (const k in m.st) bloq(m.st[k].x, m.st[k].y + G, m.st[k].w, 2 * G - 4);
  for (let i = 0; i < 6; i++) bloq(m.fullX + 2 * G + (i % 2) * 5 * G, SY + 5 * G + Math.floor(i / 2) * 4 * G, 4 * G, G);
  return { cw, ch: chh, s };
}
function caminho(gr, de, para) {
  const cel = ([x, y]) => [Math.max(0, Math.min(gr.cw - 1, Math.floor(x / G))), Math.max(0, Math.min(gr.ch - 1, Math.floor(y / G)))];
  const [sx, sy] = cel(de);
  let [tx, ty] = cel(para);
  const ok = (i, j) => i >= 0 && j >= 0 && i < gr.cw && j < gr.ch && !gr.s[j * gr.cw + i];
  if (!ok(tx, ty)) {
    // destino dentro de algo sólido: a casa livre mais perto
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
const dzMin = () => Math.max(1, Math.min(Math.floor(cv.width / M.W), Math.floor(cv.height / M.H)) || 1);
const dzMax = () => Math.max(dzMin() + 1, Math.round((window.devicePixelRatio || 1) * 8));
function enquadrar() {
  // cabe a altura do galpão; no celular a rua e o Full ficam à direita, é só arrastar
  dz = Math.max(dzMin(), Math.min(dzMax(), Math.floor(cv.height / M.H) || 1));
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
  const img = fg.createImageData(m.W, m.H),
    d = img.data;
  // lâmpadas do teto: poças de luz no piso
  const lamps = [];
  for (let y = SY + 2 * G; y < m.wallB; y += 7 * G) for (let x = 5 * G; x < m.wallR; x += 9 * G) lamps.push([x, y]);
  for (let y = SY + 2 * G; y < m.wallB; y += 8 * G) lamps.push([m.fullX + 6.5 * G, y]);
  for (let y = 0; y < m.H; y++)
    for (let x = 0; x < m.W; x++) {
      const dentro = x < m.wallR,
        fora = x >= m.wallR && x < m.fullX,
        base = dentro ? PAL.floor : fora ? PAL.floorOut : PAL.floorFull;
      let v = (hash(x, y) - 0.5) * 7;
      if (hash(x >> 1, y >> 1) > 0.985) v -= 9; // manchinhas do concreto
      if (!fora && (x % 32 === 0 || y % 32 === 0)) v -= 10; // juntas de dilatação
      if (!fora && (x % 32 === 1 || y % 32 === 1)) v += 3;
      let luz = 0;
      if (!fora)
        for (const [lx, ly] of lamps) {
          const dd = Math.hypot(x - lx, (y - ly) * 1.4);
          luz = Math.max(luz, dd < 16 ? 3 : dd < 26 ? 2 : dd < 38 ? 1 : 0);
        }
      // dither ordenado na borda da luz: passo de pixel art, sem degradê liso
      const b = BAYER[(y % 4) * 4 + (x % 4)] / 16;
      const nivel = luz >= 3 ? 3 : luz === 2 ? (b < 0.6 ? 2 : 1) : luz === 1 ? (b < 0.35 ? 1 : 0) : 0;
      v += nivel * 6;
      const i = (y * m.W + x) * 4;
      d[i] = base[0] + v + nivel * 2;
      d[i + 1] = base[1] + v + nivel;
      d[i + 2] = base[2] + v - nivel;
      d[i + 3] = 255;
    }
  fg.putImageData(img, 0, 0);
  const p = (x, y, w, h, c) => {
    fg.fillStyle = c;
    fg.fillRect(x, y, w, h);
  };
  // sombra das paredes no piso
  p(G, 3 * G, m.wallR - G, 3, "rgba(10,8,20,.35)");
  p(G, 3 * G + 3, m.wallR - G, 2, "rgba(10,8,20,.18)");
  p(G, 3 * G, 3, m.wallB - 3 * G, "rgba(10,8,20,.25)");
  // faixas de segurança: corredor de passagem entre a NF e o estoque e diante da expedição
  for (let y = SY; y < m.wallB - G; y += 6) p(SX - G - 2, y, 2, 3, PAL.line);
  for (const b of m.blocks) {
    for (let x = b.x + G; x < b.x + G + b.l.length * RACK_W; x += 6) p(x, b.y + 6 * G - 3, 3, 1, PAL.lineD);
    p(b.x + G - 1, b.y + G - 1, b.l.length * RACK_W + 2, RACK_H + 2, "rgba(224,187,62,.35)");
  }
  // área de expansão: piso cru tracejado
  if (m.novo) {
    const n = m.novo;
    p(n.x + G, n.y + G, n.w - 2 * G, RACK_H, "rgba(20,18,33,.25)");
    for (let x = n.x + G; x < n.x + n.w - G; x += 4) {
      p(x, n.y + G, 2, 1, "#6e6494");
      p(x, n.y + G + RACK_H - 1, 2, 1, "#6e6494");
    }
    for (let y = n.y + G; y < n.y + G + RACK_H; y += 4) {
      p(n.x + G, y, 1, 2, "#6e6494");
      p(n.x + n.w - G - 1, y, 1, 2, "#6e6494");
    }
    const cx = n.x + n.w / 2,
      cy = n.y + G + RACK_H / 2;
    p(cx - 3, cy - 1, 7, 2, "#6e6494");
    p(cx - 1, cy - 3, 2, 7, "#6e6494");
  }
  // paredes do galpão: fundo com chapas, laterais e frente
  p(0, 0, m.wallR + G, 3 * G, PAL.wall);
  for (let x = 0; x < m.wallR + G; x += 4) {
    p(x, 2, 1, 3 * G - 6, PAL.wallL);
    p(x + 2, 2, 1, 3 * G - 6, PAL.wallD);
  }
  p(0, 0, m.wallR + G, 2, PAL.trim);
  p(0, 3 * G - 4, m.wallR + G, 4, PAL.wallD);
  p(0, 3 * G - 1, m.wallR + G, 1, PAL.ink);
  // janelas altas
  for (let x = 4 * G; x < m.wallR - 2 * G; x += 10 * G) {
    p(x, 5, 18, 10, PAL.ink);
    p(x + 1, 6, 16, 8, PAL.glass);
    p(x + 9, 6, 1, 8, PAL.ink);
  }
  p(0, 3 * G, G, m.H - 3 * G, PAL.wall);
  p(G - 1, 3 * G, 1, m.H - 3 * G, PAL.ink);
  p(m.wallR, 3 * G, G, m.H - 3 * G, PAL.wall);
  p(m.wallR, 3 * G, 1, m.H - 3 * G, PAL.ink);
  p(0, m.wallB, m.wallR + G, G, PAL.wall);
  p(0, m.wallB, m.wallR + G, 1, PAL.ink);
  p(0, m.wallB + 2, m.wallR + G, 1, PAL.wallL);
  // porta do ML (parede esquerda) e doca (parede direita)
  p(0, m.doorML.y, G, m.doorML.h, PAL.ink);
  p(m.wallR, m.doca.y - 2, G, m.doca.h + 4, PAL.ink);
  p(m.wallR + 1, m.doca.y, G - 2, m.doca.h, "#4b4661");
  for (let y = m.doca.y; y < m.doca.y + m.doca.h; y += 3) p(m.wallR + 2, y, G - 4, 1, "#3a3650");
  // rua
  p(m.roadX, 0, 4 * G, m.H, PAL.asphalt);
  for (let y = 0; y < m.H; y++) for (let x = m.roadX; x < m.roadX + 4 * G; x++) if (hash(x, y) > 0.93) p(x, y, 1, 1, "#33323d");
  p(m.roadX - 1, 0, 1, m.H, "#55535f");
  p(m.roadX + 4 * G, 0, 1, m.H, "#55535f");
  // galpão Full do Mercado Livre (do outro lado da rua)
  p(m.fullX, 0, m.W - m.fullX, 3 * G, PAL.wall);
  p(m.fullX, 0, m.W - m.fullX, 9, PAL.ml);
  p(m.fullX, 9, m.W - m.fullX, 1, PAL.mlD);
  for (let x = m.fullX; x < m.W; x += 4) p(x + 1, 11, 1, 3 * G - 15, PAL.wallL);
  p(m.fullX, 3 * G - 1, m.W - m.fullX, 1, PAL.ink);
  p(m.fullX, 3 * G, G, m.H - 3 * G, PAL.wall);
  p(m.fullX + G - 1, 3 * G, 1, m.H - 3 * G, PAL.ink);
  p(m.fullX, m.portaFull.y, G, m.portaFull.h, "#4b4661");
  p(m.W - G, 3 * G, G, m.H - 3 * G, PAL.wall);
  p(m.fullX, m.wallB, m.W - m.fullX, G, PAL.wall);
  p(m.fullX, m.wallB, m.W - m.fullX, 1, PAL.ink);
}

/* ---------- desenho por quadro ---------- */
let fr = 0;
const tr = () => g.setTransform(dz, 0, 0, dz, -Math.round(cam.x * dz), -Math.round(cam.y * dz));
const px = (x, y, w, h, c) => {
  g.fillStyle = c;
  g.fillRect(Math.round(x), Math.round(y), w, h);
};
// texto nítido em pixels da tela (Pixelify Sans), posicionado em coordenadas do mundo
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
    g.fillStyle = t.c || "#f1efe8";
    g.fillText(s, X, Y);
  }
  TXT.length = 0;
}
const corSku = (sku) => SKU(sku)?.col || "#cccccc";
function caixa(x, y, cor) {
  px(x, y, 4, 5, PAL.box);
  px(x, y, 4, 1, PAL.boxL);
  px(x + 3, y + 1, 1, 4, PAL.boxD);
  px(x + 1, y + 2, 2, 2, cor);
}
function estadoPrat(a) {
  const k = skuAt(a);
  if (!k) return { k: null, q: 0, n: 0, alerta: null };
  const q = S.saldo[k.sku]?.[a] || 0,
    vd = (S.met.vendas_dia_sku || {})[k.sku] || 0,
    livre = free(k.sku);
  const alerta = livre <= 0 ? "ruptura" : vd > 0 && livre / vd < 3 ? "baixo" : null;
  return { k, q, n: q > 0 ? Math.min(9, Math.ceil(q / UN_CAIXA)) : 0, alerta, livre };
}
function prateleira(b, i, a) {
  const x = b.x + G + i * RACK_W,
    y = b.y + G,
    e = estadoPrat(a);
  px(x + 2, y + RACK_H, RACK_W, 3, "rgba(8,6,18,.35)"); // sombra
  px(x + 1, y + 1, RACK_W - 2, RACK_H - 2, PAL.rackBack);
  px(x, y, RACK_W, 2, "#3b3458");
  for (const by of [9, 16, 23]) {
    px(x, y + by - 1, RACK_W, 2, PAL.beam);
    px(x, y + by, RACK_W, 1, PAL.beamD);
  }
  px(x, y, 2, RACK_H, PAL.postD);
  px(x, y, 1, RACK_H, PAL.post);
  px(x + RACK_W - 2, y, 2, RACK_H, PAL.postD);
  px(x + RACK_W - 2, y, 1, RACK_H, PAL.post);
  for (let j = 0; j < e.n; j++) {
    const nv = 2 - Math.floor(j / 3),
      c = j % 3;
    caixa(x + 2 + c * 4, y + 3 + nv * 7, e.k ? corSku(e.k.sku) : "#ccc");
  }
  // plaquinha com a cor do produto
  px(x + 2, y + RACK_H + 1, RACK_W - 4, 4, PAL.ink);
  px(x + 3, y + RACK_H + 2, RACK_W - 6, 2, e.k ? corSku(e.k.sku) : "#55507a");
  if (e.alerta === "ruptura" || (e.k && e.q <= 0)) {
    if (fr % 40 < 22) {
      px(x + 6, y - 3, 4, 3, PAL.red);
      g.fillStyle = "rgba(255,90,90,.18)";
      g.fillRect(x - 2, y - 6, RACK_W + 4, 10);
    } else px(x + 6, y - 3, 4, 3, "#7a2a2a");
  } else if (e.alerta === "baixo") px(x + 6, y - 3, 4, 3, PAL.amber);
  else if (e.k) px(x + 6, y - 2, 4, 2, "#2f6b3e");
  txt(codeOf(a), x + RACK_W / 2, y + RACK_H + 9, { sz: 2.6, min: 3, c: "#c9c5d8", claro: 1 });
  if (e.k) {
    txt(e.k.sku, x + RACK_W / 2, y + RACK_H + 14, { sz: 2.2, min: 3, max: RACK_W - 1, c: "#f1efe8", claro: 1 });
    if (e.q <= 0) txt("vazia", x + RACK_W / 2, y + 12, { sz: 2.8, min: 3, c: PAL.red });
  }
}
function bloco(b) {
  // placa do corredor: letra grande e o nome da área
  const sx = b.x + G;
  px(sx, b.y + 1, 9, 7, PAL.ink);
  px(sx + 1, b.y + 2, 7, 5, PAL.ml);
  txt(b.k, sx + 4.5, b.y + 4.6, { sz: 4, c: PAL.mlink, fundo: false, claro: 1 });
  if (b.nome) txt(b.nome, sx + 12, b.y + 4.6, { sz: 3, al: "left", c: "#fff3a6", max: b.w - 3 * G });
  b.l.forEach((a, i) => prateleira(b, i, a));
}
function mesa(s, tipo) {
  const { x, y } = s;
  px(x + 2, y + 2 * G + 1, s.w, 3, "rgba(8,6,18,.35)");
  px(x, y + G, s.w, 5, PAL.woodL);
  px(x, y + G + 5, s.w, 4, PAL.wood);
  px(x, y + G + 9, s.w, 1, PAL.woodD);
  px(x + 1, y + G + 10, 2, 5, PAL.woodD);
  px(x + s.w - 3, y + G + 10, 2, 5, PAL.woodD);
  if (tipo === "nf") {
    // computador e a pilha de pedidos aguardando NF (número real)
    px(x + 3, y + 1, 10, 7, PAL.ink);
    px(x + 4, y + 2, 8, 5, S.conn.ml ? "#3d6fd8" : "#3a3650");
    if (S.conn.ml && fr % 60 < 50) px(x + 5, y + 3, 4, 1, "#9fd3ff");
    px(x + 7, y + 8, 2, 1, PAL.ink);
    const n = S.orders.filter((o) => !o.full && open(o)).length;
    for (let i = 0; i < Math.min(n, 8); i++) px(x + 19, y + G + 2 - i, 8, 1, i % 2 ? PAL.paper : PAL.paperD);
    if (n) txt(String(n), x + 23, y + G - 6 - Math.min(n, 8), { sz: 3.4, c: PAL.paper });
    txt("NF", x + s.w / 2, y + 2 * G + 9, { sz: 2.6, min: 3, c: "#c9c5d8" });
  } else {
    // caixas na mesa = pedidos em separação (número real); fita e balança
    const n = S.orders.filter((o) => o.st === "sep").length;
    for (let i = 0; i < Math.min(n, 5); i++) caixa(x + 2 + i * 5, y + G - 4, "#c9975a");
    if (n > 5) txt("+" + (n - 5), x + s.w - 2, y + G - 6, { sz: 2.8, c: PAL.paper });
    px(x + s.w - 6, y + G + 1, 4, 3, "#8a87a0");
    txt("EXPEDIÇÃO", x + s.w / 2, y + 2 * G + 9, { sz: 2.6, min: 3, c: "#c9c5d8" });
  }
}
function cenario() {
  const m = M;
  // conquistas na parede do fundo (dados reais do app)
  [...S.ach].forEach((id, i) => {
    px(2 * G + i * 10, 9, 8, 8, PAL.ink);
    px(2 * G + 1 + i * 10, 10, 6, 6, "#ffd34d");
    px(2 * G + 3 + i * 10, 11, 2, 4, "#b07a00");
  });
  // janelas com o céu da hora real
  const h = new Date().getHours(),
    dia = h >= 6 && h < 18;
  for (let x = 4 * G; x < m.wallR - 2 * G; x += 10 * G) {
    px(x + 1, 6, 8, 8, dia ? PAL.glassDay : PAL.glass);
    px(x + 10, 6, 7, 8, dia ? PAL.glassDay : PAL.glass);
    if (dia) px(x + 2, 7, 3, 1, "#cfe6fa");
    else {
      px(x + 3, 8, 1, 1, "#fff8c0");
      px(x + 13, 11, 1, 1, "#fff8c0");
    }
  }
  // porta do Mercado Livre: fechada se a conta não está conectada
  const dy = m.doorML.y;
  if (S.conn.ml) {
    px(0, dy, G, m.doorML.h, PAL.ml);
    px(1, dy + 2, G - 2, m.doorML.h - 4, "#f5d800");
    txt("ML", G / 2, dy + m.doorML.h / 2, { sz: 2.8, c: PAL.mlink, fundo: false, peso: 700 });
  } else {
    px(0, dy, G, m.doorML.h, "#5a4a3a");
    for (let k = 0; k < 4; k++) px(0, dy + 3 + k * 5, G, 2, "#8a7058");
  }
  if (flash.ml > 0) {
    flash.ml--;
    if (flash.ml % 10 < 5) for (let k = 0; k < 3; k++) px(G + 2 + k * 2, dy + 8 - k * 2, 1, 4 + k * 4, PAL.green);
  }
  // doca aberta quando o caminhão encosta
  if (V.truck.y > -20 && Math.abs(V.truck.y - m.doca.y) < 30) px(m.wallR + 1, m.doca.y, G - 2, m.doca.h, "#2a2639");
  // rua: faixa central andando
  for (let y = (fr % 12) - 12; y < m.H; y += 12) px(m.roadX + 2 * G - 1, y, 2, 6, PAL.road);
  // galpão Full: paletes com o saldo do Full que o ML informa
  txt("FULL MERCADO LIVRE", (m.fullX + m.W) / 2, 4.6, { sz: 3, c: PAL.mlink, fundo: false, peso: 700 });
  const fl = S.listings.filter((l) => temFull(l) && l.comp.length);
  fl.slice(0, 6).forEach((l, i) => {
    const x = m.fullX + 2 * G + (i % 2) * 5 * G,
      y = SY + 5 * G + Math.floor(i / 2) * 4 * G - 2 * G;
    px(x + 2, y + 2 * G + 2, 4 * G, 3, "rgba(8,6,18,.35)");
    px(x, y + 2 * G - 2, 4 * G, 4, PAL.woodD);
    for (let k = 0; k < 4; k++) px(x + 2 + k * 8, y + 2 * G - 2, 4, 1, PAL.wood);
    const n = Math.min(12, Math.ceil(fullQ(l) / UN_CAIXA));
    for (let j = 0; j < n; j++) {
      const c = j % 6,
        nv = Math.floor(j / 6);
      caixa(x + 2 + c * 5, y + 2 * G - 7 - nv * 6, corSku(l.comp[j % l.comp.length].sku));
    }
    txt(l.id.replace(/^MLB/, "…").slice(-6) + " · " + fullQ(l), x + 2 * G, y + 2 * G + 7, { sz: 2.4, min: 3, c: "#e9e6f5" });
  });
  if (fl.length > 6) txt("+" + (fl.length - 6) + " anúncios no Full", (m.fullX + m.W) / 2, m.wallB - G, { sz: 2.6, c: "#c9c5d8" });
  if (!fl.length) txt("Nenhum anúncio Full", (m.fullX + m.W) / 2, SY + 4 * G, { sz: 2.6, min: 3, c: "#8a87a0" });
  // envio Full sendo preparado: palete com etiqueta amarela perto da expedição
  if (S.shipments.some((e) => e.st === "prep")) {
    const x = m.st.exp.x + G,
      y = m.st.exp.y + 5 * G;
    px(x, y + 8, 3 * G, 3, PAL.woodD);
    caixa(x + 2, y + 3, PAL.ml);
    caixa(x + 7, y + 3, PAL.ml);
    caixa(x + 4, y - 2, PAL.ml);
    txt("FULL", x + 1.5 * G, y - 5, { sz: 2.6, c: PAL.ml });
  }
  // área de expansão
  if (m.novo) txt(m.blocks.length ? "próximo corredor" : "primeiro corredor", m.novo.x + m.novo.w / 2, m.novo.y + G + RACK_H + 6, { sz: 2.6, min: 3, c: "#8a87a0" });
  if (!M.dep) txt("Crie um depósito em Configurações", m.wallR / 2, m.wallB / 2, { sz: 4, c: "#f1efe8" });
  else if (!m.blocks.length) txt("Cadastre um produto neste depósito para ganhar o primeiro corredor", m.wallR / 2, m.wallB - 2 * G, { sz: 3, c: "#c9c5d8" });
}

/* ---------- pessoas e veículos ---------- */
const mk = (casa, roupa, cabelo, o = {}) => ({ casa, x: 0, y: 0, roupa, cabelo, q: [], cur: null, f: 0, dir: 0, ...o });
const A = {
  nf: mk((m) => [m.st.nf.x + 2 * G, m.st.nf.y + 5], "#3d6fd8", "#3a2a20"),
  sep: mk((m) => [SX - 2 * G, SY + 5 * G], "#8a4fd0", "#1d1a28"),
  exp: mk((m) => [m.st.exp.x + 2 * G, m.st.exp.y + 5], "#1aa38a", "#7a4a26"),
  rec: mk((m) => [m.wallR - 2 * G, m.doca.y + 2 * G], "#e0782f", "#d8b070"),
  full: mk((m) => [m.fullX + 7 * G, SY + 2 * G], "#f2c200", "#2a1d14", { bone: PAL.mlink }),
};
const V = { truck: { x: 0, y: -40, q: [], cur: null, v: 1 }, van: { x: 0, y: 0, q: [], cur: null, v: 1 } };
let fly = [],
  bub = [],
  flash = { ml: 0 };
const vanCasa = () => [M.roadX + 3 * G, M.wallB - 3 * G];
function posicionar() {
  for (const a of Object.values(A)) [a.x, a.y] = a.casa(M);
  V.truck.x = M.roadX + G;
  V.truck.y = -40;
  [V.van.x, V.van.y] = vanCasa();
}
function frente(a) {
  if (a === "FULL") return [M.fullX + 4 * G, SY + 5 * G];
  if (!a || depOf(a) !== String(S.viewDep)) return [M.wallR - G, M.doca.y + G]; // outro depósito: sai pela doca
  for (const b of M.blocks) {
    const i = b.l.indexOf(a);
    if (i >= 0) return [b.x + G + i * RACK_W + RACK_W / 2, b.y + G + RACK_H + 9];
  }
  return [M.wallR - G, M.doca.y + G];
}
function andar(a, alvo, sp) {
  sp = sp || (a.v ? 1 : 0.6);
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
        if (Math.hypot(c[0] - a.x, c[1] - a.y) > 0.5) {
          a.cur = [{ to: c }];
        } else a.dir = 0;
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
    nfMesa = [m.st.nf.x + 22, m.st.nf.y + G],
    expMesa = () => [M.st.exp.x + 2 * G, M.st.exp.y + 2 * G + 6],
    porta = [G + 2, m.doorML.y + m.doorML.h / 2],
    doca = () => [M.wallR - G, M.doca.y + G],
    caminhao = () => [M.roadX + G, M.doca.y - 2];
  if (t === "venda") {
    flier(porta, o.full ? [m.fullX + 4 * G, SY + 3 * G] : nfMesa, PAL.paper);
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
      { to: () => [M.roadX + 2 * G, M.wallB - 4 * G] },
      { carry: null },
      { fn: () => V.van.q.push([{ to: [V.van.x, M.H + 30] }, { wait: 60 }, { to: vanCasa() }]) },
      { to: doca },
    ]);
  } else if (t === "full_enviado") {
    A.full.q.push([{ to: [m.fullX + 4 * G, SY + 5 * G] }, { wait: 8 }, { carry: PAL.box }, { to: [m.fullX + 6 * G, m.wallB - 2 * G] }, { wait: 10 }, { carry: null }]);
  } else if (t === "entrada") {
    if (!d.a || depOf(d.a) !== String(S.viewDep)) return;
    const trips = Math.min(3, Math.ceil((d.q || 1) / UN_CAIXA));
    V.truck.q.push([{ to: caminhao() }, { fn: () => (V.truck.unl = (V.truck.unl || 0) + 1) }, { until: () => !V.truck.unl }, { to: [V.truck.x, -40] }]);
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
    A.sep.q.push([
      ...(d.e.picks || []).flatMap((p) => [{ to: () => frente(p.a) }, { wait: 10 }, { carry: corSku(p.sku) }]),
      { to: () => [M.st.exp.x + 2.5 * G, M.st.exp.y + 7 * G] },
      { carry: null },
    ]);
  } else if (t === "envio_despachado") {
    A.rec.q.push([
      { to: () => [M.st.exp.x + 2.5 * G, M.st.exp.y + 7 * G] },
      { carry: PAL.ml },
      { to: doca },
      { to: () => [M.fullX - G, M.portaFull.y + G] },
      { carry: null },
      { to: doca },
    ]);
  } else if (t === "full_recebido") {
    A.full.q.push([{ to: () => [M.fullX + 2 * G, M.portaFull.y + G] }, { carry: PAL.box }, { to: () => frente("FULL") }, { wait: 10 }, { carry: null }]);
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
function pessoa(a) {
  const x = Math.round(a.x),
    y = Math.round(a.y),
    passo = a.cur && !a.busy ? Math.floor(a.f / 5) % 4 : 0,
    bob = (a.busy && fr % 12 < 6) || passo % 2 ? 1 : 0,
    top = y - 13 + bob;
  px(x - 3, y, 7, 2, "rgba(8,6,18,.4)"); // sombra
  // pernas (alternam no passo)
  const pe = [0, 1, 0, -1][passo];
  px(x - 2, y - 4, 2, 4 - Math.max(0, pe), PAL.pants);
  px(x + 1, y - 4, 2, 4 - Math.max(0, -pe), PAL.pants);
  px(x - 2, y - 1 - Math.max(0, pe), 2, 1, PAL.shoe);
  px(x + 1, y - 1 - Math.max(0, -pe), 2, 1, PAL.shoe);
  // corpo com colete refletivo
  px(x - 3, top + 6, 7, 5, PAL.ink);
  px(x - 2, top + 6, 5, 5, a.roupa);
  px(x + 2, top + 7, 1, 4, "rgba(0,0,0,.25)");
  px(x - 2, top + 9, 5, 1, "#e8e4d0");
  // braços: para cima se carrega caixa
  if (a.carry) {
    px(x - 4, top + 3, 1, 4, PAL.skin);
    px(x + 4, top + 3, 1, 4, PAL.skin);
  } else {
    const bal = passo % 2;
    px(x - 4, top + 7 + bal, 1, 3, PAL.skin);
    px(x + 4, top + 7 + (1 - bal), 1, 3, PAL.skin);
  }
  // cabeça
  px(x - 3, top, 7, 6, PAL.ink);
  px(x - 2, top + 1, 5, 5, PAL.skin);
  px(x + 2, top + 2, 1, 4, PAL.skinD);
  px(x - 2, top, 5, 2, a.bone || a.cabelo);
  if (a.bone) px(x - 3, top + 1, a.dir === 2 ? 2 : 0, 1, a.bone);
  if (a.dir === 1) px(x - 2, top + 1, 5, 3, a.cabelo);
  else if (a.dir === 0) {
    px(x - 1, top + 3, 1, 1, PAL.ink);
    px(x + 1, top + 3, 1, 1, PAL.ink);
  } else px(a.dir === 3 ? x + 1 : x - 2, top + 3, 1, 1, PAL.ink);
  if (a.carry) {
    px(x - 3, top - 5, 7, 5, PAL.ink);
    px(x - 2, top - 4, 5, 4, a.carry === PAL.box || a.carry === PAL.ml ? a.carry : PAL.box);
    px(x - 2, top - 4, 5, 1, PAL.boxL);
    if (a.carry !== PAL.box && a.carry !== PAL.ml) px(x - 1, top - 3, 3, 2, a.carry);
  }
  if (a.alert && fr % 30 < 18) {
    px(x - 1, top - 10, 3, 7, PAL.ink);
    px(x, top - 9, 1, 3, PAL.red);
    px(x, top - 5, 1, 1, PAL.red);
  }
}
function veiculos() {
  const t = V.truck,
    v = V.van;
  if (t.y > -36) {
    const x = Math.round(t.x),
      y = Math.round(t.y);
    px(x + 2, y + 2, 2 * G + 2, 4 * G, "rgba(8,6,18,.35)");
    px(x, y, 2 * G, 3 * G, PAL.ink);
    px(x + 1, y + 1, 2 * G - 2, 3 * G - 2, "#e8e4d8");
    px(x + 1, y + 6, 2 * G - 2, 1, "#c9c5b8");
    px(x, y + 3 * G, 2 * G, G, PAL.ink);
    px(x + 1, y + 3 * G, 2 * G - 2, G - 1, "#3d6fd8");
    px(x + 3, y + 3 * G + 1, 2 * G - 6, 3, "#9fd3ff");
  }
  const x = Math.round(v.x),
    y = Math.round(v.y);
  px(x + 2, y + 2, 2 * G, 3 * G, "rgba(8,6,18,.35)");
  px(x, y, 2 * G - 2, 3 * G, PAL.ink);
  px(x + 1, y + 1, 2 * G - 4, 3 * G - 2, "#f4f4f4");
  px(x + 1, y + 9, 2 * G - 4, 3, PAL.ml);
  px(x + 3, y + 3 * G - 6, 2 * G - 8, 3, "#9fd3ff");
}
function draw() {
  fr++;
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
  g.drawImage(fixa, 0, 0);
  cenario();
  for (const k in M.st) mesa(M.st[k], k);
  for (const b of M.blocks) bloco(b);
  veiculos();
  if (!E.on)
    Object.values(A)
      .sort((a, b) => a.y - b.y)
      .forEach(pessoa);
  fly = fly.filter((f) => {
    f.t += 0.02;
    const e = Math.min(1, f.t),
      x = f.x0 + (f.x1 - f.x0) * e,
      y = f.y0 + (f.y1 - f.y0) * e - Math.sin(e * Math.PI) * 14;
    px(x, y, 4, 3, f.col);
    px(x, y + 3, 4, 1, PAL.paperD);
    return e < 1;
  });
  bub = bub.filter((b) => {
    b.t--;
    const y = M.doorML.y - 12;
    px(G + 1, y, 9, 8, PAL.ink);
    px(G + 2, y + 1, 7, 6, "#fff");
    px(G + 3, y + 8, 2, 2, "#fff");
    txt("?", G + 5.5, y + 4.4, { sz: 3.4, c: "#fe2c55", fundo: false, peso: 700 });
    return b.t > 0;
  });
  if (E.on) desenharEdicao();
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
  g.fillStyle = PAL.ink;
  g.fillRect(x - 2 * dpr, y - 2 * dpr, w + 4 * dpr, h + 4 * dpr);
  g.imageSmoothingEnabled = true;
  g.drawImage(fixa, x, y, w, h);
  g.imageSmoothingEnabled = false;
  for (const b of M.blocks) {
    g.fillStyle = PAL.beam;
    g.fillRect(x + (b.x + G) * s, y + (b.y + G) * s, Math.max(1, b.l.length * RACK_W * s), Math.max(1, RACK_H * s));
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
  const k = [M.W, M.H, M.blocks.map((b) => [b.k, b.x, b.y, b.l.length].join()).join("|"), M.novo && [M.novo.x, M.novo.y], JSON.stringify(M.st)].join(";");
  if (k !== chaveFixa) {
    const novoDep = !chaveFixa || chaveFixa.split(";")[0] === "" || dep !== sincronizar.dep;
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

/* ---------- mouse/toque: arrastar a câmera, zoom, dica da prateleira, edição ---------- */
const tip = $("#armTip");
function mundo(ev) {
  const r = cv.getBoundingClientRect(),
    dpr = cv.width / r.width,
    sx = (ev.clientX - r.left) * dpr,
    sy = (ev.clientY - r.top) * dpr;
  return { sx, sy, x: cam.x + sx / dz, y: cam.y + sy / dz };
}
function pratEm(p) {
  for (const b of M.blocks) {
    const i = Math.floor((p.x - b.x - G) / RACK_W);
    if (i >= 0 && i < b.l.length && p.y >= b.y + G - 4 && p.y < b.y + G + RACK_H + 16) return b.l[i];
  }
  return null;
}
function noMini(p) {
  return MM && p.sx >= MM.x && p.sx <= MM.x + MM.w && p.sy >= MM.y && p.sy <= MM.y + MM.h;
}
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
  if (E.on) {
    const alvo = pegar(p);
    if (alvo) {
      arr = { ed: alvo, x0: p.x, y0: p.y, ox: alvo.r.x - p.x, oy: alvo.r.y - p.y, mexeu: 0 };
      return;
    }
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
  if (arr?.ed) return arrastarEd(p);
  dica(p, ev);
});
cv.addEventListener("pointerup", (ev) => {
  const p = M && mundo(ev);
  if (arr?.ed) soltarEd();
  else if (arr?.cam && !arr.mexeu && p && !E.on) {
    const a = pratEm(p),
      k = a && skuAt(a);
    if (k) {
      $("#bSku").value = k.sku;
      location.hash = "estoque";
    }
  }
  arr = null;
  cv.classList.remove("arrastando");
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
function dica(p, ev) {
  const a = !E.on && pratEm(p);
  if (!a) {
    tip.hidden = true;
    cv.style.cursor = "";
    return;
  }
  const e = estadoPrat(a),
    r = cv.getBoundingClientRect();
  cv.style.cursor = e.k ? "pointer" : "";
  tip.innerHTML = e.k
    ? `<b>${esc(codeOf(a))} · ${esc(e.k.sku)}</b><span>${esc(e.k.nome)}</span><span>Saldo aqui: <b>${e.q}</b> · livre no total: <b>${e.livre}</b></span>` +
      `<span class="nt">${e.n} caixa${e.n === 1 ? "" : "s"} na prateleira (cada uma ≈ ${UN_CAIXA} un.)</span>` +
      (e.alerta === "ruptura" ? '<span class="z">Sem disponível: ruptura</span>' : e.alerta === "baixo" ? '<span class="lo">Acaba em menos de 3 dias</span>' : "") +
      '<span class="nt">Clique para abrir no Estoque</span>'
    : `<b>${esc(codeOf(a))}</b><span>vazia</span>`;
  tip.hidden = false;
  const x = ev.clientX - r.left + 14,
    y = ev.clientY - r.top + 14;
  tip.style.left = Math.min(x, r.width - tip.offsetWidth - 4) + "px";
  tip.style.top = Math.min(y, r.height - tip.offsetHeight - 4) + "px";
}
$("#armZoom").onclick = (ev) => {
  const b = ev.target.closest("[data-z]");
  if (!b || !M) return;
  const z = b.dataset.z;
  if (z === "fit") {
    dz = dzMin();
    prender();
  } else zoom(dz + +z);
};

/* ---------- modo de edição do layout ---------- */
const E = { on: false, dep: null, draft: null, sel: null, inval: false };
const clone = (o) => JSON.parse(JSON.stringify(o || {}));
function abrirEdicao() {
  if (!S.viewDep || S.work) return;
  E.on = true;
  E.dep = S.viewDep;
  E.draft = { modo: "grade", corr: {}, est: {}, ...clone(DEP(S.viewDep).lay) };
  E.sel = null;
  tip.hidden = true;
  resetScene();
  renderEdicao();
}
function fecharEdicao() {
  E.on = false;
  chaveFixa = ""; // remonta o galpão e a proporção da cena
  E.draft = null;
  E.sel = null;
  tip.hidden = true;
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
    $("#armAreaL").textContent = "Nome da área do corredor " + b.k;
    const n = $("#armNome");
    if (document.activeElement !== n) n.value = E.draft.corr[b.k]?.nome || "";
  }
}
function pegar(p) {
  for (const k in M.st) {
    const s = M.st[k];
    if (p.x >= s.x && p.x < s.x + s.w && p.y >= s.y && p.y < s.y + s.h) return { tipo: "est", k, r: { ...s } };
  }
  for (const b of M.blocks) if (p.x >= b.x && p.x < b.x + b.w && p.y >= b.y && p.y < b.y + b.h) return { tipo: "corr", k: b.k, r: { x: b.x, y: b.y, w: b.w, h: b.h } };
  return null;
}
function valido(tipo, k, r) {
  if (r.x < G || r.y < 3 * G) return false;
  for (const b of M.blocks) if (!(tipo === "corr" && b.k === k) && cruza(b, r)) return false;
  for (const kk in M.st) if (!(tipo === "est" && kk === k) && cruza(M.st[kk], r)) return false;
  return true;
}
function arrastarEd(p) {
  const a = arr.ed;
  if (Math.hypot(p.x - arr.x0, p.y - arr.y0) > 3) arr.mexeu = 1;
  if (!arr.mexeu) return;
  const cx = Math.max(1, Math.min(190, Math.round((p.x + arr.ox) / G))),
    cy = Math.max(3, Math.min(190, Math.round((p.y + arr.oy) / G)));
  const r = { x: cx * G, y: cy * G, w: a.r.w, h: a.r.h };
  a.ok = valido(a.tipo, a.k, r);
  a.pos = { x: cx, y: cy };
  a.fantasma = r;
}
function soltarEd() {
  const a = arr.ed;
  if (!arr.mexeu) {
    E.sel = a.tipo === "corr" ? a.k : null;
    renderEdicao();
    if (E.sel) $("#armNome").focus();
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
function desenharEdicao() {
  // grade de casas e destaque do que está selecionado ou sendo arrastado
  g.fillStyle = "rgba(255,255,255,.07)";
  for (let y = 3 * G; y < M.wallB; y += G) for (let x = G; x < M.wallR; x += G) g.fillRect(x, y, 1, 1);
  const contorno = (r, c) => {
    g.strokeStyle = c;
    g.lineWidth = 1;
    g.strokeRect(r.x + 0.5, r.y + 0.5, r.w - 1, r.h - 1);
  };
  for (const b of M.blocks) contorno(b, b.k === E.sel ? PAL.ml : "rgba(255,230,0,.35)");
  for (const k in M.st) contorno(M.st[k], "rgba(127,216,148,.5)");
  const a = arr?.ed;
  if (a?.fantasma) {
    g.fillStyle = a.ok ? "rgba(127,216,148,.25)" : "rgba(255,90,90,.3)";
    g.fillRect(a.fantasma.x, a.fantasma.y, a.fantasma.w, a.fantasma.h);
    contorno(a.fantasma, a.ok ? PAL.green : PAL.red);
  }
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
