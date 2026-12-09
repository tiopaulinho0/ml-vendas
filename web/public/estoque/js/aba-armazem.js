/* Aba Armazém: painel do dia e a cena do jogo */
function renderArmazem() {
  $("#feed").innerHTML =
    S.feed
      .map(
        (f) =>
          `<li><time>${hm(f.T)}</time><span class="chip src">${esc(f.src)}</span><span>${esc(f.txt)}</span></li>`,
      )
      .join("") ||
    '<li><span></span><span></span><span class="note">Nenhum evento ainda. Assim que o Mercado Livre avisar uma venda, pergunta ou anúncio novo, ele aparece aqui.</span></li>';
  const sc = score();
  $("#aScore").textContent = sc;
  $("#aScoreM").style.width = sc + "%";
  const miss = SCORE.filter((s) => s.v() < 1);
  $("#aScoreN").innerHTML = miss.length
    ? "Falta: " + miss.map((s) => `<a href="#${s.go}">${esc(s.n.toLowerCase())}</a>`).join(", ") + "."
    : "Conta 100% configurada.";
  $("#aHealth").textContent = S.health;
  $("#aHealthM").style.width = S.health + "%";
  const eh = S.met.enviados_hoje || 0,
    ah = S.met.atrasados_hoje || 0;
  $("#streaks").innerHTML =
    `<li class="${S.ruptToday ? "" : "done"}"><span class="st">${S.ruptToday ? "!" : "✓"}</span><b class="px">${S.streak} dia${S.streak === 1 ? "" : "s"} sem ruptura</b>${S.ruptToday ? '<span class="lo" style="margin-left:auto">ruptura hoje</span>' : ""}</li><li><span class="st">${ah ? "!" : "✓"}</span>Envios no prazo hoje: ${eh - ah} de ${eh}</li>`;
  const hoje = meiaNoite(),
    vh = S.orders.filter((o) => o.T >= hoje && o.st !== "cancelada"),
    nfw = S.orders.filter((o) => o.st === "nf").length,
    vd = S.met.vendas_dia_sku || {};
  const rr = S.skus
    .filter((s) => vd[s.sku] > 0)
    .map((s) => ({ s, d: Math.floor(Math.max(0, free(s.sku)) / vd[s.sku]) }))
    .sort((a, b) => a.d - b.d)[0];
  $("#resumo").innerHTML =
    `Hoje até agora: <b>${new Set(vh.map((o) => o.id)).size}</b> venda${vh.length === 1 ? "" : "s"} no ML (${vh.filter((o) => o.full).length} no Full), <b>${nfw}</b> NF${nfw === 1 ? "" : "s"} esperando` +
    (rr
      ? ` e o <b>${esc(rr.s.nome)}</b> acaba em ${rr.d <= 0 ? '<span class="z">menos de 1 dia</span>' : "cerca de " + rr.d + " dia" + (rr.d > 1 ? "s" : "")} no ritmo dos últimos 30 dias.`
      : ".");
  $("#missions").innerHTML = MIS.map(
    (m) =>
      `<li class="${m.ok() ? "done" : ""}"><span class="st">${m.ok() ? "✓" : ""}</span><span>${esc(m.n)}</span>${m.ok() ? "" : `<a href="#${m.go}">ir</a>`}</li>`,
  ).join("");
  $("#ach").innerHTML = ACH.map(
    (a) => `<div class="${S.ach.has(a.id) ? "got" : ""}"><b>${esc(a.n)}</b>${esc(a.d)}</div>`,
  ).join("");
  $("#abaScoreV").textContent = sc;
  $("#abaEvV").textContent = S.feed.length || "";
  const vhj = vendasHoje();
  $("#abaResV").textContent = vhj.ml.n ? vhj.ml.n + " hoje" : "";
  const nx = S.orders
    .filter((o) => o.st !== "env" && o.st !== "cancelada" && !o.full && o.dl)
    .sort((a, b) => a.dl - b.dl)[0];
  $("#workSum").innerHTML =
    `<div class="box"><h3>Modo só trabalho</h3><p class="note" style="margin:0">Animação e gamificação pausadas. Alertas e sincronização seguem ligados.</p></div><div class="box"><h3>Próximo a vencer</h3><p class="resumo">${nx ? `<b>${esc(nx.id)}</b> · ${chip(nx.ch)} · limite ${dayLbl(nx.dl)} ${hm(nx.dl)}` : "Nenhum pedido aberto."}</p></div><div class="box"><h3>Fila</h3><p class="resumo"><b>${S.orders.filter(open).length}</b> aguardando NF · <b>${S.orders.filter((o) => o.st === "sep").length}</b> em separação</p></div>`;
}

/* abas dos lados: começam fechadas, abrem para baixo e lembram o que ficou aberto */
(() => {
  const chave = "estoque_abas";
  let aberto = {};
  try {
    aberto = JSON.parse(localStorage.getItem(chave) || "{}");
  } catch {}
  const pintar = () => {
    for (const a of document.querySelectorAll("#arm3 .aba")) {
      const k = a.dataset.aba,
        on = aberto[k] ?? k === "campo"; // o Armazém começa aberto; as outras abas, fechadas
      a.querySelector(".abah").setAttribute("aria-expanded", on);
      a.querySelector(".abac").hidden = !on;
    }
  };
  document.querySelector("#arm3").addEventListener("click", (ev) => {
    const h = ev.target.closest(".abah");
    if (!h) return;
    const k = h.parentElement.dataset.aba;
    aberto[k] = !(aberto[k] ?? k === "campo");
    try {
      localStorage.setItem(chave, JSON.stringify(aberto));
    } catch {}
    pintar();
    if (k === "campo") dispatchEvent(new Event("resize")); // o campo refaz o enquadramento ao reabrir
    if (typeof ajustarAltura === "function") ajustarAltura();
  });
  pintar();
})();
