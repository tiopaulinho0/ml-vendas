/* Aba Configurações: depósitos, conta do ML, limite de envio e alertas sonoros */
function renderConfig() {
  renderAvatares();
  const c = S.mlcfg.conta;
  $("#mkCards").innerHTML =
    `<div class="box"><h3>${chip("ml")} Mercado Livre</h3><p style="margin:0 0 8px">${S.conn.ml ? '<span class="okc">Conectado</span>' + (c ? " · conta " + esc(c.apelido) : "") + " · pedidos, perguntas e anúncios por aviso (webhook)" : '<span class="z">Desconectado</span> · a porta do armazém fica fechada'}</p>
  <p class="note">${S.listings.length} anúncios no app${S.listings.filter((l) => !l.comp.length).length ? " · " + S.listings.filter((l) => !l.comp.length).length + " esperando itens" : ""}. Logística: depósito próprio e Full, com estoque do Full separado por anúncio.</p>
  <a class="btnlink" href="/integracoes">${S.conn.ml ? "Reconectar ou desconectar" : "Conectar"} na tela Integrações</a></div>
  <div class="box"><h3>Envio do disponível</h3><p style="margin:0 0 8px">${S.syncOn ? '<span class="okc">Ligado</span> · o app manda o disponível de cada anúncio ao Mercado Livre sempre que o estoque muda' : '<span class="lo">Modo ensaio</span> · o app calcula, mas não muda nada no Mercado Livre'}</p>
  <p class="note">Anúncios do depósito com composição cadastrada e a parte do depósito dos anúncios Full + depósito. O saldo do Full é do Mercado Livre e o app não mexe nele.</p>
  <div id="prevEnvio"></div>
  <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">${S.syncOn ? '<button class="ghost sm" id="bSyncOff">Desligar envio</button><button class="ghost sm" id="bEnviar">Enviar pendentes agora</button>' : '<button class="ghost sm" id="bPrev">Ver o que seria enviado</button><button class="sm" id="bSyncOn">Ligar envio</button>'}</div></div>`;
  $("#locs").innerHTML =
    S.deps
      .map(
        (d) =>
          `<p style="margin:10px 0 0"><b>${esc(d.nome)}</b> · ${esc(d.end)}</p><div class="addr">${
            S.addrs
              .filter((a) => depOf(a) === d.id)
              .map((a) => `<span>${esc(codeOf(a))} · ${esc(skuAt(a)?.sku || "vazia")}</span>`)
              .join("") || "<span>sem prateleiras</span>"
          }</div>`,
      )
      .join("") +
    `<p style="margin:10px 0 0"><b>Full Mercado Livre</b> · contado por anúncio</p><div class="addr">${
      S.listings
        .filter(temFull)
        .map((l) => `<span>${esc(l.id)}</span>`)
        .join("") || "<span>nenhum anúncio Full</span>"
    }</div>`;
  if (document.activeElement !== $("#cML")) $("#cML").value = S.cutoff.ml || "";
  $("#scoreList").innerHTML = SCORE.map((s) => {
    const v = s.v();
    return `<li class="${v >= 1 ? "done" : ""}"><span class="st">${v >= 1 ? "✓" : ""}</span><span>${esc(s.n)} (${Math.round(s.p * v)}/${s.p})</span>${v < 1 ? `<a href="#${s.go}">resolver</a>` : ""}</li>`;
  }).join("");
}

$("#mkCards").onclick = async (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.id === "bSyncOn" && !b.dataset.ok) {
    b.dataset.ok = "1";
    $("#bPrev")?.click();
    b.textContent = "Confirmar: ligar e enviar ao ML";
    toast("Confira a lista do que será enviado e clique de novo para ligar");
    return;
  }
  if (b.id === "bPrev") {
    b.disabled = true;
    try {
      const p = await api("/api/estoque/previa-envio");
      $("#prevEnvio").innerHTML = p.length
        ? `<div class="tw"><table><thead><tr><th>Anúncio</th><th class="n">No ML hoje</th><th class="n">Vai enviar</th></tr></thead><tbody>${p.map((x) => `<tr><td>${esc(x.chave)}<br><span class="note" style="margin:0">${esc(x.titulo)}</span></td><td class="n">${x.no_ml ?? "–"}</td><td class="n"><b class="${x.vai_enviar === 0 ? "z" : ""}">${x.vai_enviar}</b></td></tr>`).join("")}</tbody></table></div><p class="note">Anúncios com 0 ficam pausados por falta de estoque no ML até voltar a ter saldo.</p>`
        : '<p class="note">Nada a enviar: nenhum anúncio do depósito com composição cadastrada.</p>';
    } catch (x) {
      toast(x.message);
    }
    b.disabled = false;
  }
  if (b.id === "bSyncOn") {
    b.disabled = true;
    const r = await acao(() => api("/api/estoque/config", { sync_ativo: true }), null);
    if (r && r.sync)
      toast(
        `Envio ligado: ${r.sync.enviados || 0} anúncio(s) atualizados no ML${r.sync.erros?.length ? ", " + r.sync.erros.length + " com erro" : ""}${r.sync.faltam ? ". Faltam " + r.sync.faltam + ": clique em Enviar pendentes" : ""}`,
      );
  }
  if (b.id === "bSyncOff") {
    b.disabled = true;
    await acao(() => api("/api/estoque/config", { sync_ativo: false }), null);
  }
  if (b.id === "bEnviar") {
    b.disabled = true;
    const r = await acao(() => api("/api/estoque/enviar", {}), null);
    if (r)
      toast(
        `${r.enviados || 0} enviado(s)${r.erros?.length ? ", " + r.erros.length + " com erro" : ""}${r.faltam ? ", faltam " + r.faltam : ""}`,
      );
  }
};
$("#fDep").onsubmit = (e) => {
  e.preventDefault();
  const nome = $("#dNome").value.trim(),
    end = $("#dEnd").value.trim();
  if (!nome) return msg("#aMsg", "Dê um nome ao depósito");
  if (!end) return msg("#aMsg", "Informe o endereço físico");
  acao(
    () => api("/api/estoque/depositos", { nome, endereco: end }),
    (r) => {
      $("#dNome").value = "";
      $("#dEnd").value = "";
      return r.nome + " criado. Cadastre produtos ou transfira para ele ganhar prateleiras";
    },
    "#aMsg",
  );
};
$("#depBar").onclick = (e) => {
  const b = e.target.closest("[data-dep]");
  if (!b) return;
  if (E.on) fecharEdicao();
  S.viewDep = b.dataset.dep;
  resetScene();
  renderDepBar();
};
$("#cML").onchange = (e) => acao(() => api("/api/estoque/config", { corte_ml: e.target.value || "" }), null);
const SN = [
  ["venda", "Nova venda"],
  ["pergunta", "Pergunta nova"],
  ["nf", "NF pendente"],
  ["limite", "Limite de envio chegando"],
  ["baixo", "Estoque baixo ou ruptura"],
];
$("#sRows").innerHTML = SN.map(
  ([k, n]) =>
    `<div class="srow"><input type="checkbox" id="s_${k}" ${S.snd[k].on ? "checked" : ""}><label for="s_${k}" style="margin:0;color:inherit">${n}</label><select data-st="${k}" aria-label="Som para ${n}">${["moeda", "sino", "bip", "alarme"].map((t) => `<option ${S.snd[k].t === t ? "selected" : ""}>${t}</option>`).join("")}</select><button class="ghost sm" data-test="${k}">Testar</button></div>`,
).join("");
$("#sRows").onchange = (e) => {
  const k = e.target.id?.slice(2);
  if (e.target.type === "checkbox") S.snd[k].on = e.target.checked;
  if (e.target.dataset.st) S.snd[e.target.dataset.st].t = e.target.value;
  try {
    localStorage.setItem("ep-snd", JSON.stringify(S.snd));
  } catch (_) {}
  render();
};
$("#sRows").onclick = (e) => {
  const b = e.target.closest("[data-test]");
  if (!b) return;
  const was = S.sound;
  S.sound = true;
  beep(S.snd[b.dataset.test].t);
  S.sound = was;
};
const ro = new ResizeObserver(() =>
  document.documentElement.style.setProperty("--toph", $("#top").offsetHeight + "px"),
);
ro.observe($("#top"));
