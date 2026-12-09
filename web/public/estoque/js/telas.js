/* Telas: ajudantes comuns de render (busca, paginação, cabeçalho, selects) */
/* ---------- render ---------- */
let view = "armazem";
const porTitulo = (a, b) =>
  a.tit.localeCompare(b.tit, "pt-BR", { sensitivity: "base", numeric: true }) || a.id.localeCompare(b.id);
const semAc = (t) =>
  String(t ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
const casa = (q, ...txt) => {
  const ws = semAc(q).trim().split(/\s+/).filter(Boolean);
  if (!ws.length) return true;
  const tudo = txt.map(semAc).join(" ");
  return ws.every((w) => tudo.includes(w));
};
const txtAnu = (l) => [
  l.id,
  l.item,
  l.tit,
  l.skuMl,
  ...l.comp.map((c) => c.sku),
  ...(l.sug || []).map((c) => c.sku),
];
const qv = (id) => $(id)?.value || "";
const nRes = (id, n, tot) => {
  const e = $(id);
  if (e) e.textContent = qv(id.replace(/N$/, "")) ? `${n} de ${tot} encontrados` : "";
};
const porVendas = (a, b) => b.vend - a.vend || porTitulo(a, b);
const thumb = (l, c = "") =>
  l && l.img
    ? `<img class="th ${c}" src="${esc(l.img)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
    : `<span class="th ${c}" aria-hidden="true"></span>`;
const vendTxt = (l) => `<span class="vend">${l.vend} vendido${l.vend === 1 ? "" : "s"}</span>`;
S.pg = {};
function pag(key, arr, n, tabela) {
  const tot = Math.max(1, Math.ceil(arr.length / n)),
    p = Math.min(S.pg[key] || 0, tot - 1);
  S.pg[key] = p;
  const nav =
    arr.length > n
      ? `<div class="pager" data-pg="${key}"><button type="button" class="ghost sm" data-d="-1" ${p ? "" : "disabled"}>‹ Anterior</button><span>Página ${p + 1} de ${tot} · ${arr.length} no total</span><button type="button" class="ghost sm" data-d="1" ${p < tot - 1 ? "" : "disabled"}>Próxima ›</button></div>`
      : "";
  return {
    rows: arr.slice(p * n, p * n + n),
    nav: tabela && nav ? `<caption class="pager-cap" style="caption-side:bottom">${nav}</caption>` : nav,
  };
}
document.addEventListener("click", (e) => {
  const b = e.target.closest(".pager button");
  if (!b) return;
  const k = b.closest(".pager").dataset.pg;
  S.pg[k] = Math.max(0, (S.pg[k] || 0) + Number(b.dataset.d));
  render();
});
const compTxt = (l) => l.comp.map((c) => c.u + "× " + esc(c.sku)).join(" + ");
const mlLink = (l) =>
  l && l.link
    ? `<a href="${esc(l.link)}" target="_blank" rel="noopener">${esc(l.id)}</a>`
    : esc(l ? l.id : "");
function renderHeader() {
  $("#clock").textContent = hm(S.T);
  $("#hScore").textContent = score();
  $("#hHealth").textContent = S.health;
  const b = (id, n) => {
    $(id).textContent = n || "";
    $(id).hidden = !n;
  };
  b("#bdP", S.orders.filter((o) => o.st !== "env" && o.st !== "cancelada").length);
  b("#bdQ", S.questions.filter((q) => !q.a && !q.fechada).length);
  b("#bdA", S.listings.filter((l) => !l.comp.length && l.status !== "closed").length);
}
function fillSelects() {
  const so = S.skus
    .map((s) => `<option value="${esc(s.sku)}">${esc(s.sku)} · ${esc(s.nome)}</option>`)
    .join("");
  $$(".skusel").forEach((e) => {
    const v = e.value;
    e.innerHTML = so;
    if (v) e.value = v;
  });
  const dop = S.deps.map((d) => `<option value="${d.id}">${esc(d.nome)}</option>`).join("");
  $$(".depsel").forEach((e) => {
    const v = e.value;
    e.innerHTML = dop;
    if (v) e.value = v;
  });
  if (S.deps.length > 1 && $("#mFrom").value === $("#mTo").value) $("#mTo").value = S.deps[1].id;
  const h = $("#hSku"),
    hv = h.value;
  h.innerHTML = '<option value="">Todos</option>' + so;
  h.value = hv;
  refreshComp();
  renderDepBar();
}
function renderDepBar() {
  $("#depBar").innerHTML =
    '<span class="lab">Depósito:</span>' +
    (S.deps
      .map(
        (d) =>
          `<button data-dep="${d.id}" class="${d.id === S.viewDep ? "on" : ""}" aria-pressed="${d.id === S.viewDep}">${esc(d.nome)}</button>`,
      )
      .join("") ||
      '<span class="lab">nenhum ainda · <a href="#configuracoes" style="color:#fff">criar</a></span>');
}
