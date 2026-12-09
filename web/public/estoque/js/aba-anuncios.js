/* Aba Anúncios: importação, composição e disponível de cada anúncio */
function breakdown(l) {
  if (!l.comp.length) return "";
  if (l.loc === "full") return `${fullQ(l)} no Full (informado pelo ML)`;
  return (
    (l.loc === "misto" ? `${fullQ(l)} no Full (ML) + ${depAvail(l)} do depósito:<br>` : "") +
    l.comp
      .map(
        (c) =>
          `${Math.max(0, free(c.sku))} ${esc(c.sku)} ÷ ${c.u} = ${Math.max(0, Math.floor(Math.max(0, free(c.sku)) / c.u))}`,
      )
      .join("<br>")
  );
}
function sugTxt(comp) {
  return comp.length
    ? comp
        .map(
          (c) =>
            `${c.u}× ${esc(c.sku)} <span class="note" style="margin:0">(${Math.max(0, free(c.sku))} livres)</span>`,
        )
        .join(" + ")
    : '<span class="z">nenhum produto reconhecido</span>';
}
const CONF = { alta: "confiança alta", media: "confira", baixa: "sem sugestão" };
function noCanal(l) {
  if (!S.conn.ml) return '<span class="lo">ML desconectado</span>';
  if (l.loc === "full") return (l.qml ?? "–") + " no Full";
  if (l.loc === "misto" && !l.err && l.sent === l.calc)
    return `${l.qml ?? "–"} no Full · ${l.qdep ?? "–"} do depósito`;
  if (l.err) return `<span class="z" title="${esc(l.err)}">recusado pelo ML</span>`;
  if (!S.syncOn)
    return l.loc === "misto"
      ? `${l.qml ?? "–"} no Full · ${l.qdep ?? "–"} do depósito<br><span class="note" style="margin:0">ensaio: enviaria ${depAvail(l)} do depósito</span>`
      : `${l.qml ?? "–"} no ML<br><span class="note" style="margin:0">ensaio: enviaria ${avail(l)}</span>`;
  return l.sent != null
    ? l.sent + " às " + hm(l.sentT)
    : '<span class="note" style="margin:0">enviando…</span>';
}
function renderAnuncios() {
  const pend = S.listings.filter((l) => !l.comp.length && l.status !== "closed");
  $("#impBox").hidden = !pend.length;
  $("#impH").textContent =
    `${pend.length} anúncio${pend.length > 1 ? "s" : ""} sem composição: cadastre os itens que compõem`;
  const qa = qv("#bAnu"),
    pendF = pend.filter((l) => casa(qa, ...txtAnu(l)));
  const pi = pag("imp", [...pendF].sort(porVendas), 8);
  $("#impList").innerHTML =
    pi.rows
      .map((l) => {
        const s = l.sug || [],
          v = s.length ? Math.min(...s.map((c) => Math.floor(Math.max(0, free(c.sku)) / c.u))) : null;
        return `<div class="it"><div class="r">${thumb(l)}${chip(l.ch)}<b>${mlLink(l)}</b><span>${esc(l.tit)}</span>${vendTxt(l)}${temFull(l) ? `<span class="chip full">${l.loc === "misto" ? "Full + depósito" : "Full"}</span>` : ""}<span class="conf ${l.conf || "baixa"}">${CONF[l.conf || "baixa"]}</span>${l.skuMl ? `<span class="note" style="margin:0">SKU no ML: ${esc(l.skuMl)}</span>` : ""}<span class="note" style="margin:0 0 0 auto">${l.novo ? "chegou " + quando(l.T) + " pelo aviso do ML" : "importado"}</span></div>
  <div>Sugestão: ${sugTxt(s)}${v !== null ? ` → disponível <b class="px">${v}</b>` : ""}</div><div class="acts">${s.length ? `<button class="sm" data-acc="${esc(l.id)}">Aceitar sugestão</button>` : ""}<button class="ghost sm" data-ed="${esc(l.id)}">${s.length ? "Ajustar" : "Vincular manualmente"}</button><button class="ghost sm" data-np="${esc(l.id)}">Criar produto novo</button><button class="ghost sm" data-desc="${esc(l.id)}" title="Tira da lista. Ele volta na próxima importação">Descartar</button></div></div>`;
      })
      .join("") + pi.nav;
  const im = S.impact;
  $("#impact").hidden = !(im && im.mudancas && im.mudancas.length);
  if (im && im.mudancas && im.mudancas.length) {
    $("#impact").innerHTML =
      `<h3 style="margin:0">Impacto da última movimentação</h3><p style="margin:6px 0 0">${esc(im.texto || "Movimentação")} às ${hm(min(im.quando))} recalculou ${im.mudancas.length} anúncio(s). ${S.syncOn ? "O novo disponível já foi enviado ao Mercado Livre." : "Modo ensaio: nada foi enviado ao ML."}</p><ul>${im.mudancas.map((c) => `<li>${chip("ml")} ${esc(c.chave)} <s>${c.antes}</s> → <b>${c.depois}</b></li>`).join("")}</ul>`;
  }
  const comComp = S.listings.filter((l) => l.comp.length),
    todas = comComp.filter((l) => casa(qa, ...txtAnu(l))).sort(porVendas);
  nRes("#bAnuN", todas.length + pendF.length, comComp.length + pend.length);
  const pl = pag("list", todas, 10, 1),
    rows = pl.rows;
  $("#tList").innerHTML = rows.length
    ? `${pl.nav}<thead><tr><th>Anúncio</th><th>Origem</th><th>Composição</th><th>Conta</th><th class="n">Disponível</th><th>No Mercado Livre</th><th></th></tr></thead><tbody>${rows
        .map((l) => {
          const v = avail(l);
          return `<tr><td><div class="anc">${thumb(l)}<div><b>${mlLink(l)}</b>${l.status && l.status !== "active" ? ` <span class="lo">${esc(l.status === "paused" ? "pausado" : l.status === "closed" ? "finalizado" : l.status)}</span>` : ""} ${vendTxt(l)}<br><span class="note" style="margin:0">${esc(l.tit)}</span></div></div></td><td>${temFull(l) ? `<span class="chip full">${LOCN[l.loc]}</span>` : "Depósito"}</td><td>${compTxt(l)}</td><td class="note">${breakdown(l)}</td><td class="n"><b class="px ${v === 0 ? "z" : v <= 2 ? "lo" : ""}" style="font-size:20px">${v}</b></td><td>${noCanal(l)}</td><td><button class="ghost sm" data-ed="${esc(l.id)}">Editar</button></td></tr>`;
        })
        .join("")}</tbody>`
    : "<tbody><tr><td>Nenhum anúncio com composição ainda. " +
      (S.listings.length ? "Vincule os anúncios acima." : "Clique em “Importar anúncios do ML”.") +
      "</td></tr></tbody>";
  const rk = S.listings
    .map((l) => ({
      l,
      h: S.orders
        .filter((o) => o.lid === l.id && o.T >= meiaNoite() && o.st !== "cancelada")
        .reduce((t, o) => t + o.qtd, 0),
      s: S.v7[l.id] || 0,
    }))
    .filter((r) => r.s || r.h)
    .sort((a, b) => b.s - a.s || b.h - a.h)
    .slice(0, 15);
  $("#tRank").innerHTML = rk.length
    ? `<thead><tr><th>Anúncio</th><th class="n">Hoje</th><th class="n">7 dias</th></tr></thead><tbody>${rk.map((r) => `<tr><td>${chip(r.l.ch)} ${esc(r.l.id)}<br><span class="note" style="margin:0">${esc(r.l.tit)}</span></td><td class="n">${r.h}</td><td class="n">${r.s}</td></tr>`).join("")}</tbody>`
    : '<tbody><tr><td class="note">Sem vendas nos últimos 7 dias.</td></tr></tbody>';
  preview();
}

/* ---------- formulário de anúncio ---------- */
let editing = null;
function compRow(c = { sku: S.skus[0]?.sku, u: 1 }) {
  const d = document.createElement("div");
  d.className = "comp";
  d.innerHTML = `<select aria-label="Produto">${S.skus.map((s) => `<option value="${esc(s.sku)}">${esc(s.sku)}</option>`).join("")}</select><input type="number" min="1" value="${c.u}" aria-label="Unidades por venda" inputmode="numeric"><button type="button" class="ghost sm" aria-label="Remover item">×</button>`;
  if (c.sku) d.querySelector("select").value = c.sku;
  $("#lComp").append(d);
}
function readComp() {
  const m = {};
  $$("#lComp .comp").forEach((r) => {
    const s = r.querySelector("select").value,
      u = parseInt(r.querySelector("input").value) || 0;
    if (s && u > 0) m[s] = (m[s] || 0) + u;
  });
  return Object.entries(m).map(([sku, u]) => ({ sku, u }));
}
function preview() {
  if (!editing) {
    $("#lPrev").textContent = "Clique em Editar, Ajustar ou Vincular num anúncio para mexer na composição.";
    return;
  }
  const comp = readComp();
  if (!comp.length) {
    $("#lPrev").textContent = "Adicione ao menos um produto para calcular o disponível.";
    return;
  }
  const le = L(editing);
  if (le && le.loc === "misto") {
    const d = avail({ comp, loc: "dep" });
    $("#lPrev").innerHTML =
      `Full + depósito: <b class="px" style="font-size:18px">${fullQ(le) + d}</b> disponível (${fullQ(le)} no Full, informado pelo ML, + ${d} do depósito). Ao ML o app envia só a parte do depósito.`;
    return;
  }
  if (le && le.loc === "full") {
    $("#lPrev").textContent =
      `Anúncio Full: o disponível é o estoque que o Mercado Livre informa (${fullQ(le)} no Full agora). Aqui só se mexe no estoque do depósito; para o Full use a aba Envio Full.`;
    return;
  }
  $("#lPrev").innerHTML =
    `Disponível calculado agora: <b class="px" style="font-size:18px">${avail({ comp, loc: "dep" })}</b> (${comp.map((c) => `${Math.max(0, free(c.sku))} ${esc(c.sku)} ÷ ${c.u} = ${Math.max(0, Math.floor(Math.max(0, free(c.sku)) / c.u))}`).join(" · ")})`;
}
function newForm() {
  npShow(false);
  editing = null;
  $("#flT").textContent = "Escolha um anúncio para editar";
  $("#lId").value = "";
  $("#lTit").value = "";
  $("#lLoc").value = "";
  $("#lComp").innerHTML = "";
  $("#lMsg").textContent = "";
  preview();
}
function editForm(id) {
  npShow(false);
  const l = L(id);
  if (!l) return;
  editing = id;
  $("#flT").textContent = (l.comp.length ? "Editar " : "Vincular ") + id;
  $("#lLoc").value =
    {
      full: "Full Mercado Livre (estoque do ML)",
      misto: "Full (estoque do ML) + depósito próprio",
      dep: "Depósito próprio",
    }[l.loc] || "Depósito próprio";
  $("#lId").value = l.id;
  $("#lTit").value = l.tit;
  $("#lComp").innerHTML = "";
  const c = l.comp.length
    ? l.comp
    : l.sug?.length
      ? l.sug
      : S.skus.length
        ? [{ sku: S.skus[0].sku, u: 1 }]
        : [];
  c.forEach(compRow);
  $("#lMsg").textContent = l.comp.length
    ? ""
    : l.sug?.length
      ? "Sugestão carregada. Confira e salve."
      : S.skus.length
        ? "Nenhum produto reconhecido. Escolha os produtos ou crie um novo aqui."
        : "Ainda não há produtos. Crie o primeiro aqui mesmo.";
  $("#lMsg").className = "msg";
  preview();
  $("#fList").scrollIntoView({ behavior: "smooth", block: "start" });
}
function refreshComp() {
  $$("#lComp select").forEach((e) => {
    const v = e.value;
    e.innerHTML = S.skus.map((s) => `<option value="${esc(s.sku)}">${esc(s.sku)}</option>`).join("");
    e.value = v;
  });
}
const skuFrom = (t) =>
  norm(t)
    .replace(/[^a-z0-9 ]/g, " ")
    .split(/\s+/)
    .filter((w) => w.length > 2 && !["kit", "com", "para", "unidades", "und"].includes(w))
    .slice(0, 2)
    .join("-")
    .toUpperCase()
    .slice(0, 30);
function npShow(on, tit, sku) {
  $("#np").hidden = !on;
  $("#npOpen").setAttribute("aria-expanded", on);
  $("#npMsg").textContent = "";
  if (on) {
    if (tit !== undefined) {
      $("#npNome").value = tit;
      $("#npSku").value = sku || skuFrom(tit);
    }
    $("#npSku").focus();
  }
}

$("#npOpen").onclick = () => {
  const l = L(editing);
  npShow($("#np").hidden, $("#npNome").value ? undefined : l ? l.tit : "", l?.skuMl);
};
$("#npCancel").onclick = () => npShow(false);
$("#npSave").onclick = async () => {
  if (!S.deps.length) return msg("#npMsg", "Crie um depósito em Configurações primeiro");
  const u = Math.max(1, int($("#npU").value));
  try {
    const r = await api("/api/estoque/produtos", {
      sku: $("#npSku").value,
      nome: $("#npNome").value,
      deposito_id: int($("#npDep").value),
      qtd: Math.max(0, int($("#npQ").value)),
    });
    await tick();
    compRow({ sku: r.sku, u });
    preview();
    $("#npSku").value = "";
    $("#npNome").value = "";
    $("#npQ").value = 0;
    $("#npU").value = 1;
    npShow(false);
    msg(
      "#lMsg",
      `${r.sku} criado em ${r.deposito} · ${r.codigo} e adicionado à composição. Confira e salve`,
      1,
    );
  } catch (e) {
    msg("#npMsg", e.message);
  }
};
$("#v-anuncios").addEventListener("click", (e) => {
  const ed = e.target.closest("[data-ed]");
  if (ed) return editForm(ed.dataset.ed);
  const np = e.target.closest("[data-np]");
  if (np) {
    const l = L(np.dataset.np);
    editForm(l.id);
    if (!l.sug?.length) {
      $("#lComp").innerHTML = "";
      $("#lMsg").textContent = "";
    }
    preview();
    return npShow(true, l.tit, l.skuMl);
  }
  const ds = e.target.closest("[data-desc]");
  if (ds) {
    ds.disabled = true;
    if (editing === ds.dataset.desc) newForm();
    return acao(() => api("/api/estoque/anuncios/descartar", { chave: ds.dataset.desc }), null).then((r) => {
      if (r) {
        S.listings = S.listings.filter((l) => l.id !== ds.dataset.desc);
        render();
        toast(ds.dataset.desc + " descartado. Ele volta na próxima importação");
      }
    });
  }
  const ac = e.target.closest("[data-acc]");
  if (ac) {
    const l = L(ac.dataset.acc);
    ac.disabled = true;
    acao(() => api("/api/estoque/anuncios/vincular", { chave: l.id, comp: l.sug }), null);
  }
});
$("#impDescAll").onclick = (e) => {
  const b = e.currentTarget,
    n = S.listings.filter((l) => !l.comp.length).length;
  if (!b.dataset.ok) {
    b.dataset.ok = 1;
    b.textContent = `Confirmar: descartar ${n} anúncio${n > 1 ? "s" : ""}`;
    setTimeout(() => {
      delete b.dataset.ok;
      b.textContent = "Descartar o restante";
    }, 6000);
    return;
  }
  delete b.dataset.ok;
  b.textContent = "Descartar o restante";
  b.disabled = true;
  if (editing && !L(editing)?.comp.length) newForm();
  acao(() => api("/api/estoque/anuncios/descartar-pendentes", {}), null).then((r) => {
    b.disabled = false;
    if (r) {
      S.listings = S.listings.filter((l) => l.comp.length);
      render();
      toast(r.descartados + " anúncio(s) descartados. Eles voltam na próxima importação");
    }
  });
};
$("#impAll").onclick = () =>
  acao(() => api("/api/estoque/anuncios/aceitar-sugestoes", {}), null).then(
    (r) =>
      r &&
      toast(
        r.vinculados
          ? r.vinculados + " anúncio(s) vinculados"
          : "Nenhuma sugestão de confiança alta pendente",
      ),
  );
$("#lComp").oninput = preview;
$("#lComp").onclick = (e) => {
  if (e.target.closest("button")) {
    e.target.closest(".comp").remove();
    preview();
  }
};
$("#lAdd").onclick = () => {
  if (!S.skus.length) return msg("#lMsg", "Ainda não há produtos. Use “Criar produto novo aqui”.");
  compRow();
  preview();
};
$("#lNew").onclick = newForm;
$("#fList").onsubmit = (e) => {
  e.preventDefault();
  if (!editing) return msg("#lMsg", "Escolha um anúncio na lista acima");
  const comp = readComp();
  if (!comp.length) return msg("#lMsg", "A composição precisa de ao menos um produto");
  const id = editing;
  acao(
    () => api("/api/estoque/anuncios/vincular", { chave: id, comp }),
    () => {
      const t = `${id} salvo`;
      newForm();
      return t;
    },
    "#lMsg",
  );
};
