/* Aba Perguntas: responder perguntas do ML */
function renderPerguntas() {
  const ae = document.activeElement;
  if (ae && ae.closest && ae.closest("#qList") && ae.tagName === "TEXTAREA") {
    qDirty = true;
    return;
  }
  const f = $("#qF").value,
    qs = S.questions
      .filter((q) => f === "all" || (!q.a && !q.fechada))
      .sort((a, b) => !!a.a - !!b.a || b.T - a.T);
  $("#qList").innerHTML = qs.length
    ? qs
        .map((q) => {
          const l = LI(q.lid);
          return `<div class="box qc"><div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">${chip(q.ch)}<b>${l ? mlLink(l) : esc(q.lid)}</b><span class="note" style="margin:0">${esc(l?.tit)} · ${quando(q.T)}</span></div>${l?.comp.length ? `<p class="note" style="margin:0">Produtos do anúncio: ${compTxt(l)} · disponível ${avail(l)}</p>` : ""}<q>${esc(q.q)}</q>${q.a ? `<p class="ans">${q.via ? "Respondida fora do app, " + esc(q.via) + ", " : "Respondida pelo app "}${quando(q.aT)}: ${esc(q.a)}</p>` : q.fechada ? '<p class="ans">Encerrada sem resposta</p>' : `<label for="qa${esc(q.id)}">Resposta</label><textarea id="qa${esc(q.id)}" data-q="${esc(q.id)}" maxlength="2000">${esc(S.drafts[q.id] || "")}</textarea><button data-ans="${esc(q.id)}" style="justify-self:start">Responder no Mercado Livre</button>`}</div>`;
        })
        .join("")
    : '<div class="box"><p class="resumo">Nenhuma pergunta sem resposta. Boa!</p></div>';
}
let qDirty = false;

$("#qF").onchange = renderPerguntas;
$("#qList").oninput = (e) => {
  if (e.target.dataset.q) S.drafts[e.target.dataset.q] = e.target.value;
};
$("#qList").addEventListener("focusout", () =>
  setTimeout(() => {
    if (qDirty && view === "perguntas") {
      qDirty = false;
      renderPerguntas();
    }
  }, 150),
);
$("#qList").onclick = (e) => {
  const b = e.target.closest("[data-ans]");
  if (!b) return;
  const id = b.dataset.ans,
    t = (S.drafts[id] || "").trim();
  if (!t) {
    toast("Escreva a resposta antes de enviar");
    return;
  }
  b.disabled = true;
  b.blur();
  acao(() => api(`/api/estoque/perguntas/${encodeURIComponent(id)}/responder`, { texto: t }), null).then(
    (r) => {
      if (r) delete S.drafts[id];
      else b.disabled = false;
      renderPerguntas();
    },
  );
};
