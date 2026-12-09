/* Aba Estoque: produtos, prateleiras, entrada, transferência, contagem, editar e apagar */
const useChips = (sku) =>
  usedBy(sku)
    .map(
      (l) =>
        `<span class="chip ${l.ch}" title="${esc(l.tit)}">${esc(l.id)}${l.loc === "full" ? " Full" : l.loc === "misto" ? " Full+dep" : ""}</span>`,
    )
    .join("") || '<span class="note" style="margin:0">nenhum anúncio</span>';
function renderEstoque() {
  const vSku = (sku) =>
    usedBy(sku).reduce((t, l) => t + l.vend * (l.comp.find((c) => c.sku === sku)?.u || 1), 0);
  const qs = qv("#bSku"),
    achados = S.skus.filter((s) => casa(qs, s.sku, s.nome, ...usedBy(s.sku).flatMap((l) => [l.id, l.tit])));
  nRes("#bSkuN", achados.length, S.skus.length);
  const pk = pag(
    "skus",
    [...achados].sort(
      (a, b) => vSku(b.sku) - vSku(a.sku) || a.sku.localeCompare(b.sku, "pt-BR", { numeric: true }),
    ),
    12,
    1,
  );
  $("#tSkus").innerHTML = S.skus.length
    ? `${pk.nav}<thead><tr><th>Produto</th><th>Prateleiras</th><th class="n">No depósito</th><th class="n">Reservado</th><th class="n">Livre</th><th class="n">No Full (em anúncios)</th><th>Usado nos anúncios</th><th></th></tr></thead><tbody>${pk.rows
        .map((s) => {
          const tot = qtyIn(s.sku),
            r = reserved(s.sku),
            f = tot - r;
          return `<tr><td><b class="px" style="border-left:6px solid ${s.col};padding-left:6px">${esc(s.sku)}</b><br><span class="note" style="margin:0">${esc(s.nome)}</span></td><td>${
            S.addrs
              .filter((a) => S.saldo[s.sku]?.[a] !== undefined)
              .map((a) => esc(where(a)) + ": " + S.saldo[s.sku][a])
              .join("<br>") || "–"
          }</td><td class="n">${tot}</td><td class="n">${r || ""}</td><td class="n ${f <= 0 ? "z" : f < 6 ? "lo" : ""}">${f}</td><td class="n">${inFull(s.sku) || ""}</td><td><div class="uses">${useChips(s.sku)}</div></td><td><div class="acts" style="display:flex;gap:6px;flex-wrap:wrap"><button class="ghost sm" data-edp="${esc(s.sku)}">Editar</button>${((n) => `<button class="ghost sm" data-del="${esc(s.sku)}"${n ? ` disabled title="Está em ${n} anúncio(s). Tire ele da composição antes de apagar"` : ' title="Apaga o produto e as prateleiras dele"'}>Apagar</button>`)(usedBy(s.sku).length)}</div></td></tr>`;
        })
        .join("")}</tbody>`
    : "<tbody><tr><td>Nenhum produto ainda. " +
      (S.deps.length
        ? "Cadastre o primeiro abaixo."
        : 'Crie um depósito em <a href="#configuracoes">Configurações</a> e depois cadastre os produtos aqui.') +
      "</td></tr></tbody>";
  $("#tShelf").innerHTML =
    `<thead><tr><th>Depósito</th><th>Prateleira</th><th>Produto</th><th class="n">Unidades</th></tr></thead><tbody>${S.addrs
      .map((a) => {
        const k = skuAt(a);
        return `<tr><td>${esc(DEP(depOf(a))?.nome)}</td><td><b class="px">${esc(codeOf(a))}</b></td><td>${k ? `<b style="border-left:6px solid ${k.col};padding-left:6px">${esc(k.sku)}</b> · ${esc(k.nome)}` : '<span class="note" style="margin:0">vazia</span>'}</td><td class="n">${k ? S.saldo[k.sku][a] : ""}</td></tr>`;
      })
      .join("")}</tbody>`;
  const f = $("#hSku").value,
    ms = S.moves.filter((m) => !f || m.sku === f).slice(0, 30);
  $("#tMov").innerHTML =
    `<thead><tr><th>Quando</th><th>Tipo</th><th>SKU</th><th>De</th><th>Para</th><th class="n">Qtd</th><th>Referência</th></tr></thead><tbody>${ms.map((m) => `<tr><td>${quando(m.T)}</td><td>${esc(m.tipo)}</td><td>${esc(m.sku)}</td><td>${esc(where(m.de))}</td><td>${esc(where(m.para))}</td><td class="n">${m.q}</td><td>${esc(m.ref)}</td></tr>`).join("")}</tbody>`;
}

$("#fProd").onsubmit = (e) => {
  e.preventDefault();
  if (!S.deps.length) return msg("#pMsg", "Crie um depósito em Configurações primeiro");
  acao(
    () =>
      api("/api/estoque/produtos", {
        sku: $("#pSku").value,
        nome: $("#pNome").value,
        deposito_id: int($("#pDep").value),
        qtd: Math.max(0, int($("#pQ").value)),
      }),
    (r) => {
      $("#pSku").value = "";
      $("#pNome").value = "";
      return `${r.sku} ganhou a prateleira ${r.deposito} · ${r.codigo}. Agora vincule aos anúncios que usam esse produto`;
    },
    "#pMsg",
  );
};
$("#fEnt").onsubmit = (e) => {
  e.preventDefault();
  const q = int($("#eQ").value);
  if (!(q > 0)) return msg("#eMsg", "Informe uma quantidade maior que zero");
  const sku = $("#eSku").value;
  if (!sku) return msg("#eMsg", "Cadastre um produto primeiro");
  acao(
    () => api("/api/estoque/entrada", { sku, deposito_id: int($("#eDep").value), qtd: q }),
    (r) => `+${q} ${sku} em ${r.deposito} · ${r.codigo}`,
    "#eMsg",
  );
};
$("#fMov").onsubmit = (e) => {
  e.preventDefault();
  const q = int($("#mQ").value),
    de = $("#mFrom").value,
    para = $("#mTo").value;
  if (!(q > 0)) return msg("#mMsg", "Informe uma quantidade maior que zero");
  if (de === para) return msg("#mMsg", "Escolha depósitos diferentes");
  acao(
    () => api("/api/estoque/transferencia", { sku: $("#mSku").value, de: int(de), para: int(para), qtd: q }),
    `${q} unidades transferidas de ${DEP(de)?.nome} para ${DEP(para)?.nome}`,
    "#mMsg",
  );
};
$("#fAdj").onsubmit = (e) => {
  e.preventDefault();
  const q = Math.max(0, int($("#jQ").value)),
    sku = $("#jSku").value;
  if (!sku) return msg("#jMsg", "Cadastre um produto primeiro");
  acao(
    () => api("/api/estoque/ajuste", { sku, deposito_id: int($("#jDep").value), saldo: q }),
    (r) => (r.dif ? `Saldo de ${sku} acertado (${r.dif > 0 ? "+" : ""}${r.dif})` : "O saldo já estava certo"),
    "#jMsg",
  );
};
$("#hSku").onchange = renderEstoque;
let edSku = null;
function edShow(sku) {
  const p = sku && S.skus.find((x) => x.sku === sku);
  edSku = p ? p.sku : null;
  $("#fEdit").hidden = !p;
  $("#edMsg").textContent = "";
  if (!p) return;
  $("#edH").textContent = "Editar produto " + p.sku;
  $("#edSku").value = p.sku;
  $("#edNome").value = p.nome;
  $("#fEdit").scrollIntoView({ block: "nearest" });
  $("#edNome").focus();
}
$("#edCancel").onclick = () => edShow(null);
$("#fEdit").onsubmit = (e) => {
  e.preventDefault();
  if (!edSku) return;
  const de = edSku,
    novo = $("#edSku").value.trim().toUpperCase();
  acao(
    () => api("/api/estoque/produtos/editar", { sku: de, novo_sku: novo, nome: $("#edNome").value }),
    null,
    "#edMsg",
  ).then((r) => {
    if (r) {
      edShow(null);
      toast(r.sku !== de ? `${de} agora é ${r.sku}` : `${r.sku} atualizado`);
    }
  });
};
$("#tSkus").addEventListener("click", (e) => {
  const ed = e.target.closest("[data-edp]");
  if (ed) return edShow(ed.dataset.edp);
  const b = e.target.closest("[data-del]");
  if (!b || b.disabled) return;
  const sku = b.dataset.del;
  if (!b.dataset.ok) {
    b.dataset.ok = 1;
    b.textContent = "Confirmar: apagar " + sku;
    setTimeout(() => {
      if (b.isConnected) {
        delete b.dataset.ok;
        b.textContent = "Apagar";
      }
    }, 6000);
    return;
  }
  b.disabled = true;
  acao(() => api("/api/estoque/produtos/apagar", { sku }), null).then((r) => {
    if (r) {
      if (edSku === sku) edShow(null);
      toast(sku + " apagado");
    } else b.disabled = false;
  });
});
