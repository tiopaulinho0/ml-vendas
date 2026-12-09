/* Aba Pedidos: quadro venda → NF → separação → enviado */
const COLS = [
  ["venda", "Venda"],
  ["nf", "Aguardando NF"],
  ["sep", "Em separação"],
  ["env", "Enviado"],
];
function orderCard(o) {
  const l = L(o.lid),
    left = o.dl != null ? o.dl - S.T : null;
  let lim = "";
  if (o.full) lim = '<p class="sub">Full: o Mercado Livre separa e envia</p>';
  else if (o.st === "env")
    lim = `<p class="sub">Enviado ${quando(o.tShip)}${o.dl != null ? " · " + (o.tShip > o.dl ? '<span class="lt">com atraso</span>' : "no prazo") : ""}</p>`;
  else if (left == null) lim = '<p class="sub">Sem limite de envio informado</p>';
  else
    lim = `<p class="${left < 0 ? "lt" : left <= 60 ? "soon" : "sub"}">Limite ${dayLbl(o.dl)} ${hm(o.dl)} · ${left < 0 ? "atrasado" : "faltam " + dur(left)}</p>`;
  const btn =
    {
      venda: o.full ? "" : `<button class="sm" data-a="nf" data-o="${esc(o.id)}">Pedir NF</button>`,
      nf: `<button class="sm" data-a="sep" data-o="${esc(o.id)}">NF emitida, separar</button>`,
      sep: `<button class="sm" data-a="env" data-o="${esc(o.id)}">Despachar</button>`,
      env: "",
    }[o.st] || "";
  return `<div class="oc ${o.late && o.st !== "env" ? "late" : ""}"><div class="r"><b>${esc(o.id)}</b>${chip(o.ch)}${o.full ? '<span class="chip full">Full</span>' : ""}</div><div class="anc" style="margin:4px 0">${thumb(l, "sm")}<p style="margin:0">${o.qtd > 1 ? o.qtd + "× " : ""}${esc(l ? l.tit : o.tit)}</p></div><p class="sub">${mlLink(l) || esc(o.lid)} · ${l && l.comp.length ? compTxt(l) : '<span class="lo">sem composição</span>'} · venda ${quando(o.T)} · <a href="https://www.mercadolivre.com.br/vendas/${encodeURIComponent(o.id)}/detalhe" target="_blank" rel="noopener">ver no ML</a></p>${o.st === "sep" && o.picks?.length ? `<p class="sub">Pegar: ${o.picks.map((p) => p.q + "× " + esc(p.sku) + " em <b>" + esc(where(p.a)) + "</b>").join(", ")}</p>` : ""}${lim}${btn}</div>`;
}
function renderPedidos() {
  const todos = [...new Map(S.orders.map((o) => [o.id + "|" + o.lid, o])).values()],
    q = qv("#bPed");
  const ds = todos.filter((o) => {
    const l = L(o.lid);
    return casa(q, o.id, o.lid, o.tit, l?.tit, ...(l ? l.comp.map((c) => c.sku) : []));
  });
  nRes("#bPedN", ds.length, todos.length);
  $("#kan").innerHTML = COLS.map(([st, n]) => {
    let os = ds.filter((o) => o.st === st);
    const tot = os.length;
    os =
      st === "env"
        ? os.sort((a, b) => (b.tShip || 0) - (a.tShip || 0)).slice(0, q ? 200 : 30)
        : os.sort((a, b) => (a.full ? 1e12 : (a.dl ?? 1e11)) - (b.full ? 1e12 : (b.dl ?? 1e11)));
    return `<div class="col"><h3>${n}<span class="badge" style="background:var(--ink);color:var(--bg)">${tot}</span></h3><div class="colcorpo">${os.map(orderCard).join("") || '<p class="note">' + (q ? "Nada encontrado" : "Vazio") + "</p>"}</div></div>`;
  }).join("");
}

$("#kan").onclick = (e) => {
  const b = e.target.closest("[data-a]");
  if (!b) return;
  b.disabled = true;
  acao(() => api("/api/estoque/pedidos/etapa", { id: b.dataset.o, etapa: b.dataset.a }), null);
};
