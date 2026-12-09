/* Aba Envio Full: registrar saída para o Full e acompanhar recebimento */
const STN = { prep: "A caminho do Full", transito: "A caminho do Full", recebido: "Recebido no Full" };
function fullOpts() {
  const v = $("#fLid").value,
    ls = S.listings.filter((l) => temFull(l) && l.comp.length).sort(porVendas);
  $("#fLid").innerHTML =
    ls.map((l) => `<option value="${esc(l.id)}">${esc(l.id)} · ${esc(l.tit)}</option>`).join("") ||
    '<option value="">Nenhum anúncio Full com composição</option>';
  if (v && ls.some((l) => l.id === v)) $("#fLid").value = v;
}
function renderFull() {
  fullOpts();
  const l = L($("#fLid").value),
    q = Math.max(0, parseInt($("#fQ").value) || 0);
  $("#tFullPrev").innerHTML = l
    ? `<thead><tr><th>Produto</th><th class="n">Por anúncio</th><th class="n">Sai do depósito</th><th class="n">Livre hoje</th><th>De onde</th></tr></thead><tbody>${l.comp
        .map((c) => {
          const need = c.u * q,
            f = free(c.sku),
            r = pick([c], q);
          return `<tr><td>${esc(c.sku)}</td><td class="n">${c.u}</td><td class="n"><b>${need}</b></td><td class="n ${f < need ? "z" : ""}">${f}</td><td>${r.err ? '<span class="z">insuficiente</span>' : r.picks.map((p) => p.q + " de " + esc(where(p.a))).join(", ")}</td></tr>`;
        })
        .join("")}</tbody>`
    : "";
  const pf = pag(
    "fullst",
    S.listings.filter((l) => temFull(l) && casa(qv("#bFull"), ...txtAnu(l))).sort(porVendas),
    8,
    1,
  );
  $("#tFullStock").innerHTML =
    `${pf.nav}<thead><tr><th>Anúncio</th><th class="n">No Full</th><th class="n">A caminho</th></tr></thead><tbody>${pf.rows.map((l) => `<tr><td><div class="anc">${thumb(l, "sm")}<div>${chip(l.ch)} <b>${mlLink(l)}</b> ${vendTxt(l)}<br><span class="note" style="margin:0">${esc(l.tit)}<br>${l.comp.length ? compTxt(l) : "sem composição"}</span></div></div></td><td class="n"><b class="px" style="font-size:18px">${fullQ(l)}</b></td><td class="n">${transit(l) || ""}</td></tr>`).join("")}</tbody>`;
  const ps = pag("ship", S.shipments, 8, 1);
  $("#tShip").innerHTML =
    `${ps.nav}<thead><tr><th>Envio</th><th>Anúncio</th><th class="n">Qtd</th><th>Itens tirados do depósito</th><th>Status</th><th></th></tr></thead><tbody>${ps.rows.map((e) => `<tr><td><b class="px">${e.id}</b><br><span class="note" style="margin:0">criado ${quando(e.T)}</span></td><td><div class="anc">${thumb(L(e.lid), "sm")}<div>${chip(e.ch)} ${esc(e.lid)}<br><span class="note" style="margin:0">${esc(L(e.lid)?.tit || "")}</span></div></div></td><td class="n">${e.q}</td><td>${e.picks.map((p) => p.q + "× " + esc(p.sku) + " de " + esc(where(p.a))).join("<br>")}</td><td><span class="st-${e.st}">${STN[e.st]}</span>${e.tR ? '<br><span class="note" style="margin:0">' + quando(e.tR) + (e.qr != null ? ` · ML contou <b class="${e.qr !== e.q ? "z" : ""}">${e.qr}</b>` : "") + "</span>" : e.st !== "recebido" ? '<br><span class="note" style="margin:0">esperando o ML registrar o recebimento</span>' : ""}</td><td>${e.st !== "recebido" ? `<button class="ghost sm" data-rcv="${e.n}" title="Use só se o ML já recebeu e o app não percebeu">Marcar recebido</button>` : ""}</td></tr>`).join("")}</tbody>`;
}

$("#fLid").onchange = renderFull;
$("#fQ").oninput = renderFull;
$("#fFull").onsubmit = (e) => {
  e.preventDefault();
  const lid = $("#fLid").value,
    q = int($("#fQ").value);
  if (!lid) return msg("#fMsg", "Escolha um anúncio Full");
  if (!(q > 0)) return msg("#fMsg", "Informe uma quantidade maior que zero");
  acao(
    () => api("/api/estoque/full/envios", { chave: lid, qtd: q }),
    (r) =>
      `Saída ENV-${r.id} registrada: ${q}× ${lid}. Os itens já saíram do depósito e o app espera o ML confirmar o recebimento`,
    "#fMsg",
  );
};
$("#tShip").onclick = (e) => {
  const d = e.target.closest("[data-dsp]"),
    r = e.target.closest("[data-rcv]");
  if (d) acao(() => api(`/api/estoque/full/envios/${d.dataset.dsp}/status`, { status: "transito" }), null);
  if (r) acao(() => api(`/api/estoque/full/envios/${r.dataset.rcv}/status`, { status: "recebido" }), null);
};
