/* Liga tudo: rotas das abas, botões do topo, busca e o relógio */
const R = {
  armazem: renderArmazem,
  pedidos: renderPedidos,
  estoque: renderEstoque,
  anuncios: renderAnuncios,
  "envio-full": renderFull,
  perguntas: renderPerguntas,
  configuracoes: renderConfig,
};
function render() {
  if (!S.pronto) return;
  renderHeader();
  R[view]();
  avisoTopo();
}

function go() {
  const h = location.hash.slice(1);
  view = R[h] ? h : "armazem";
  $$(".view").forEach((v) => v.classList.toggle("on", v.id === "v-" + view));
  $$("#tabs a").forEach((a) => {
    if (a.getAttribute("href") === "#" + view) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  render();
}
addEventListener("hashchange", go);
$("#bSync").onclick = async (e) => {
  const b = e.currentTarget;
  b.disabled = true;
  b.textContent = "Buscando…";
  await acao(() => api("/api/estoque/buscar-novidades", {}), null);
  b.disabled = false;
  b.textContent = "Buscar novidades no ML";
};
$("#bImp").onclick = async (e) => {
  const b = e.currentTarget;
  b.disabled = true;
  b.textContent = "Importando… pode levar um minuto";
  const r = await acao(() => api("/api/estoque/anuncios/importar", {}), null);
  b.disabled = false;
  b.textContent = "Importar anúncios do ML";
  if (r)
    toast(
      `${r.anuncios} anúncio(s) no ML, ${r.novos} novo(s) no app. ${r.pedidos_abertos} pedido(s) em aberto e ${r.perguntas} pergunta(s) sem resposta trazidos.`,
    );
};
$("#bSom").onclick = (e) => {
  S.sound = !S.sound;
  e.currentTarget.textContent = S.sound ? "Som ligado" : "Som desligado";
  e.currentTarget.setAttribute("aria-pressed", S.sound);
  if (S.sound) beep("moeda");
};
$("#work").onchange = (e) => {
  S.work = e.target.checked;
  document.body.classList.toggle("work", S.work);
  if (S.work) {
    if (E.on) fecharEdicao();
    resetScene();
  }
  try {
    localStorage.setItem("ep-work", S.work ? "1" : "");
  } catch (_) {}
  render();
};
for (const [id, pg] of [
  ["#bPed", null],
  ["#bSku", "skus"],
  ["#bAnu", "list"],
  ["#bFull", "fullst"],
])
  $(id).addEventListener("input", () => {
    if (pg) S.pg[pg] = 0;
    if (id === "#bAnu") S.pg.imp = 0;
    render();
  });
try {
  if (localStorage.getItem("ep-work")) {
    S.work = true;
    $("#work").checked = true;
    document.body.classList.add("work");
  }
} catch (_) {}

/* coleta chegando: aviso 30 min antes do limite dos pedidos ainda não enviados */
function checarLimites() {
  for (const o of S.orders) {
    if (o.full || o.st === "env" || o.st === "cancelada" || o.dl == null) continue;
    const left = o.dl - S.T;
    if (left <= 30 && left > 0 && !S.avisados.has(o.id)) {
      S.avisados.add(o.id);
      const n = S.orders.filter(
        (x) =>
          !x.full && x.st !== "env" && x.st !== "cancelada" && x.dl != null && x.dl - S.T <= 30 && x.dl > S.T,
      ).length;
      aviso("limite", `Limite de envio em ${left} min e ${n} pedido(s) não enviados`, {});
    }
  }
}

newForm();
carregar()
  .then(() => {
    go();
    requestAnimationFrame(loop);
  })
  .catch((e) => {
    $("#avisoTopo").hidden = false;
    $("#avisoTopo").textContent = e.message;
  });
setInterval(() => {
  S.T = nowMin();
  if (S.pronto) {
    renderHeader();
    checarLimites();
  }
}, 20000);
setInterval(() => {
  if (!document.hidden) tick();
}, 15000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) tick();
});
/* rótulo de coluna nas tabelas empilhadas (celular) */
new MutationObserver(() => {
  for (const c of document.querySelectorAll(".stack td:not([data-l])")) {
    let i = 0,
      p = c;
    while ((p = p.previousElementSibling)) i += p.colSpan;
    c.dataset.l = c.closest("table").rows[0].cells[i]?.textContent || "";
  }
}).observe(document, { childList: true, subtree: true });
