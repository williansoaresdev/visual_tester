/* Visual Tester - dashboard (JS puro, sem build). */
"use strict";

// ---------- utilidades ----------
const view = document.getElementById("view");

function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  const late = {};
  for (const [k, v] of Object.entries(props || {})) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value") late.value = v;
    else if (["checked", "disabled", "selected"].includes(k)) el[k] = !!v;
    else if (v !== false && v != null) el.setAttribute(k, v);
  }
  const add = (kid) => {
    if (Array.isArray(kid)) kid.forEach(add);
    else if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  };
  kids.forEach(add);
  if ("value" in late) el.value = late.value;
  return el;
}

async function api(method, url, body) {
  const res = await fetch(url, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : {},
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (res.status === 204) return null;
  let data = null;
  try { data = await res.json(); } catch { /* sem corpo */ }
  if (!res.ok) throw new Error(formatErr(data) || `Erro ${res.status}`);
  return data;
}

function formatErr(data) {
  if (!data) return "";
  const d = data.detail ?? data;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((e) => `${(e.loc || []).join(".")}: ${e.msg}`).join("\n");
  return JSON.stringify(d);
}

function toast(msg, kind = "") {
  const t = h("div", { class: `toast ${kind}` }, msg);
  document.getElementById("toasts").append(t);
  setTimeout(() => t.remove(), kind === "err" ? 7000 : 3500);
}

const fmtDate = (iso) => (iso ? new Date(iso).toLocaleString("pt-BR") : "—");
function fmtDur(s) {
  if (s == null) return "—";
  if (s < 60) return `${s.toFixed(1)}s`;
  const m = Math.floor(s / 60);
  return `${m}m ${String(Math.round(s - m * 60)).padStart(2, "0")}s`;
}
const STATUS_LABEL = { success: "sucesso", failed: "falhou", error: "erro", running: "rodando", stopped: "parado" };
const badge = (status) =>
  h("span", { class: `badge ${status}` }, h("span", { class: "dot" }), STATUS_LABEL[status] || status || "sem execução");

function openShot(slug, name) {
  const modal = document.getElementById("modal");
  modal.replaceChildren(h("img", { src: `/api/projects/${slug}/screenshots/${name}`, alt: "screenshot" }));
  modal.classList.remove("hidden");
  modal.onclick = () => modal.classList.add("hidden");
}
const shotLink = (slug, name) =>
  name ? h("a", { href: "#", onclick: (e) => { e.preventDefault(); openShot(slug, name); } }, "ver screenshot") : null;

// ---------- roteamento ----------
let cleanup = [];
function onLeave(fn) { cleanup.push(fn); }

async function route() {
  cleanup.forEach((fn) => fn());
  cleanup = [];
  const [page, slug] = location.hash.replace(/^#\/?/, "").split("/");
  try {
    if (page === "p" && slug) await projectView(slug);
    else if (page === "new") await editorView(null);
    else if (page === "edit" && slug) await editorView(slug);
    else await homeView();
  } catch (e) {
    view.replaceChildren(h("div", { class: "card" }, h("p", { class: "error-text" }, e.message),
      h("a", { href: "#/" }, "← Voltar aos projetos")));
  }
}
window.addEventListener("hashchange", route);

// ---------- home ----------
async function homeView() {
  const grid = h("div", { class: "grid" });
  view.replaceChildren(
    h("div", { class: "page-head" }, h("h1", {}, "Projetos"), h("span", { class: "spacer" }),
      h("input", { type: "file", id: "import-file", accept: ".json,application/json", style: "display:none", onchange: importProject }),
      h("button", { class: "btn", onclick: () => document.getElementById("import-file").click() }, "Importar JSON"),
      h("a", { class: "btn primary", href: "#/new" }, "+ Novo projeto")),
    grid
  );
  async function load() {
    const projects = await api("GET", "/api/projects");
    const cards = projects.map((p) => projectCard(p));
    cards.push(h("a", { class: "card new-card", href: "#/new" }, "+ Novo projeto"));
    grid.replaceChildren(...(projects.length ? cards : [emptyHome()]));
  }
  await load();
  const timer = setInterval(() => load().catch(() => {}), 4000);
  onLeave(() => clearInterval(timer));
}

async function importProject(e) {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  try {
    const saved = await api("POST", "/api/projects", JSON.parse(await file.text()));
    toast("Projeto importado. Revise senhas e webhook, que não vêm no arquivo exportado.", "ok");
    location.hash = `#/edit/${saved.slug}`;
  } catch (err) { toast(`Importação falhou: ${err.message}`, "err"); }
}

function emptyHome() {
  return h("div", { class: "empty card", style: "grid-column: 1 / -1" },
    h("p", {}, "Nenhum projeto ainda."),
    h("a", { class: "btn primary", href: "#/new" }, "Criar o primeiro projeto"));
}

function projectCard(p) {
  if (p.error) {
    return h("div", { class: "card project-card" }, h("h3", {}, p.slug), h("p", { class: "error-text" }, p.error));
  }
  const last = p.last_run;
  const status = p.running ? "running" : last?.status;
  const card = h("div", { class: "card project-card", onclick: () => (location.hash = `#/p/${p.slug}`) },
    h("div", { class: "row" }, h("h3", {}, p.name), h("span", { class: "spacer" }), badge(status)),
    h("div", { class: "url" }, p.start_url),
    h("div", { class: "stats" },
      h("div", {}, h("b", {}, `${p.tests}`), "testes"),
      h("div", {}, h("b", {}, `${p.steps}`), "passos"),
      h("div", {}, h("b", {}, p.success_rate == null ? "—" : `${p.success_rate}%`), "sucesso"),
      h("div", {}, h("b", {}, last ? fmtDur(last.duration_s) : "—"), "última")),
    h("div", { class: "row" },
      h("span", { class: "muted" }, last ? fmtDate(last.started_at) : "nunca executado"),
      h("span", { class: "spacer" }),
      h("button", { class: "btn small primary", disabled: p.running,
        onclick: async (e) => {
          e.stopPropagation();
          try { await api("POST", `/api/projects/${p.slug}/run`); location.hash = `#/p/${p.slug}`; }
          catch (err) { toast(err.message, "err"); }
        } }, p.running ? "Rodando…" : "▶ Executar")));
  return card;
}

// ---------- projeto: execução ao vivo + histórico ----------
async function projectView(slug) {
  const [proj, history] = await Promise.all([
    api("GET", `/api/projects/${slug}`), api("GET", `/api/projects/${slug}/history`)]);

  const live = {
    status: null, total: proj.tests.reduce((n, t) => n + t.steps.length, 0), done: 0, now: "",
    startedAt: 0, durationS: null,
    states: proj.tests.map((t) => t.steps.map(() => "pending")),
    errors: {}, testStatus: {},
  };
  let es = null, timerId = null;

  const liveBox = h("div", { class: "card live" });
  const histBox = h("div", {});
  const runBtn = h("button", { class: "btn primary", onclick: startRun }, "▶ Executar");
  const stopBtn = h("button", { class: "btn danger", onclick: stopRun }, "■ Parar");

  view.replaceChildren(
    h("div", { class: "page-head" },
      h("a", { href: "#/", class: "btn small" }, "←"),
      h("div", {}, h("h1", {}, proj.name), h("div", { class: "sub" }, proj.start_url)),
      h("span", { class: "spacer" }),
      runBtn, stopBtn,
      h("a", { class: "btn", href: `#/edit/${slug}` }, "Editar"),
      h("a", { class: "btn", href: `/api/projects/${slug}/export`, download: `${slug}.json`,
        title: "Baixa o JSON sem senhas nem URL de webhook" }, "Exportar"),
      h("button", { class: "btn danger", onclick: removeProject }, "Excluir")),
    liveBox,
    h("h2", {}, "Histórico"), histBox);

  onLeave(() => { if (es) es.close(); clearInterval(timerId); });

  function renderHistory(rows) {
    if (!rows.length) { histBox.replaceChildren(h("p", { class: "muted" }, "Nenhuma execução registrada.")); return; }
    histBox.replaceChildren(h("div", { class: "card table-wrap" }, h("table", {},
      h("thead", {}, h("tr", {}, ["Início", "Status", "Duração", "Passos", "Testes", "Falha"].map((c) => h("th", {}, c)))),
      h("tbody", {}, rows.map((r) => {
        const t = r.totals || {};
        const bad = (r.tests || []).find((x) => x.failed_step);
        const f = bad?.failed_step;
        return h("tr", {},
          h("td", {}, fmtDate(r.started_at)),
          h("td", {}, badge(r.status), r.webhook ? h("span", { class: `wh ${r.webhook.ok ? "ok" : "bad"}`,
            title: r.webhook.ok ? "Webhook enviado" : `Webhook falhou: ${r.webhook.error}` }, r.webhook.ok ? " 📣" : " 📣✖") : null),
          h("td", {}, fmtDur(r.duration_s)),
          h("td", {}, `${t.steps_ok ?? 0}/${t.steps_total ?? 0}`), h("td", {}, `${t.tests_ok ?? 0}/${t.tests_total ?? 0}`),
          h("td", {}, f ? h("div", {}, h("b", {}, `${bad.name} › passo ${f.index + 1} (${f.type})`),
            h("div", { class: "muted" }, f.error), shotLink(slug, f.screenshot)) : "—"));
      })))));
  }
  renderHistory(history);

  function renderLive() {
    const pct = live.total ? Math.floor((live.done / live.total) * 100) : 0;
    const running = live.status === "running";
    runBtn.disabled = running; stopBtn.disabled = !running;
    stopBtn.style.display = running ? "" : "none";
    if (!live.status) {
      liveBox.replaceChildren(h("p", { class: "muted" }, "Nenhuma execução em andamento. Clique em Executar para começar."));
      return;
    }
    const elapsed = live.durationS ?? (Date.now() - live.startedAt) / 1000;
    liveBox.replaceChildren(
      h("div", { class: "live-top" },
        h("span", { class: "big" }, `${pct}%`, h("small", {}, `${live.done}/${live.total}`)),
        badge(live.status), h("span", { class: "timer", id: "timer" }, `⏱ ${fmtDur(elapsed)}`)),
      h("div", { class: `bar ${live.status}` }, h("i", { style: `width:${pct}%` })),
      h("div", { class: "now" }, running ? live.now : ""),
      h("div", { class: "live-tests" }, proj.tests.map((t, ti) => testBlock(t, ti))));
  }

  const ICON = { pending: "○", running: "◐", ok: "✔", fail: "✖", skipped: "–" };
  function testBlock(t, ti) {
    const st = live.states[ti];
    const failed = st.includes("fail"), active = st.includes("running");
    const label = live.testStatus[ti] || (failed ? "failed" : active ? "running" : st.every((s) => s === "ok") && st.length ? "success" : null);
    const err = live.errors[ti];
    return h("details", { class: "t-block", open: failed || active }, h("summary", {}, t.name,
      label ? badge(label) : null, h("span", { class: "muted" }, `${st.filter((s) => s === "ok").length}/${st.length}`)),
      h("ul", { class: "steps" }, t.steps.map((s, si) =>
        h("li", { class: `st-${st[si]}` }, h("span", { class: "ico" }, ICON[st[si]]),
          h("span", {}, s.name || `${s.type}${s.selector ? " · " + s.selector : s.url ? " · " + s.url : ""}`)))),
      err ? h("div", { class: "errbox" }, `Passo ${err.step_index + 1} (${err.type}): ${err.error}`, shotLink(slug, err.screenshot)) : null);
  }

  function handle(name, ev) {
    switch (name) {
      case "run_start": live.status = "running"; live.startedAt = Date.now(); live.total = ev.total_steps; live.done = 0; break;
      case "step_start": live.states[ev.test_index][ev.step_index] = "running"; live.done = ev.done;
        live.now = `${proj.tests[ev.test_index]?.name} › passo ${ev.step_index + 1}: ${ev.name}`; break;
      case "step_ok": live.states[ev.test_index][ev.step_index] = "ok"; live.done = ev.done; break;
      case "step_fail": {
        const arr = live.states[ev.test_index];
        arr[ev.step_index] = "fail";
        for (let i = ev.step_index + 1; i < arr.length; i++) arr[i] = "skipped";
        live.errors[ev.test_index] = ev; live.done = ev.done; break;
      }
      case "test_end": live.testStatus[ev.test_index] = ev.status; break;
      case "run_end":
        live.status = ev.run.status; live.durationS = ev.run.duration_s;
        if (ev.run.totals) live.done = ev.run.totals.steps_total === live.total && ev.run.status !== "stopped" ? live.total : live.done;
        live.states.forEach((arr) => arr.forEach((s, i) => { if (s === "pending" && ev.run.status !== "success") arr[i] = "skipped"; }));
        if (ev.run.status === "error") toast(ev.run.tests?.[0]?.failed_step?.error || ev.run.error || "Erro na execução", "err");
        es.close(); clearInterval(timerId);
        api("GET", `/api/projects/${slug}/history`).then(renderHistory).catch(() => {});
        break;
    }
    renderLive();
  }

  function connect() {
    if (es) es.close();
    es = new EventSource(`/api/projects/${slug}/events`);
    ["run_start", "test_start", "step_start", "step_ok", "step_fail", "test_end", "run_end"].forEach((n) =>
      es.addEventListener(n, (e) => handle(n, JSON.parse(e.data))));
    clearInterval(timerId);
    timerId = setInterval(() => {
      const el = document.getElementById("timer");
      if (el && live.status === "running") el.textContent = `⏱ ${fmtDur((Date.now() - live.startedAt) / 1000)}`;
    }, 250);
  }

  async function startRun() {
    try {
      live.states = proj.tests.map((t) => t.steps.map(() => "pending"));
      live.errors = {}; live.testStatus = {}; live.durationS = null; live.done = 0;
      await api("POST", `/api/projects/${slug}/run`);
      connect();
    } catch (e) { toast(e.message, "err"); }
  }
  async function stopRun() {
    try { await api("POST", `/api/projects/${slug}/stop`); toast("Parada solicitada: termina ao fim do passo atual."); }
    catch (e) { toast(e.message, "err"); }
  }
  async function removeProject() {
    if (!confirm(`Excluir o projeto "${proj.name}" e todo o seu histórico? Isso não pode ser desfeito.`)) return;
    try { await api("DELETE", `/api/projects/${slug}`); location.hash = "#/"; } catch (e) { toast(e.message, "err"); }
  }

  renderLive();
  if (proj.running) connect();
}

// ---------- editor ----------
const STEP_TYPES = {
  goto: { label: "Ir para URL", f: ["url"] },
  wait_for: { label: "Esperar elemento", f: ["selector"] },
  fill: { label: "Preencher campo", f: ["selector", "value"] },
  select: { label: "Selecionar opção", f: ["selector", "value"] },
  click: { label: "Clicar", f: ["selector"] },
  check: { label: "Marcar checkbox", f: ["selector"] },
  press: { label: "Pressionar tecla", f: ["selector", "value"] },
  assert_visible: { label: "Validar visível", f: ["selector"] },
  assert_text: { label: "Validar texto", f: ["selector", "value"] },
  assert_url: { label: "Validar URL", f: ["value"] },
  screenshot: { label: "Screenshot", f: [] },
  save_session: { label: "Salvar sessão", f: [] },
};
const PLACEHOLDER = {
  selector: "#id, .classe, text=Entrar",
  url: "{{start_url}} ou https://…",
  value: { fill: "texto ou {{variavel}}", select: "texto ou valor da opção", press: "Enter (selector opcional)",
    assert_text: "texto esperado", assert_url: "trecho da URL" },
};

const blankProject = () => ({
  name: "", start_url: "https://", headless: false, default_timeout_ms: 10000, stop_on_first_failure: false,
  webhook: null, variables: [], tests: [{ name: "Teste 1", reuse_session: false, steps: [{ type: "goto", url: "{{start_url}}" }] }],
});

function fromProject(p) {
  return {
    ...p,
    variables: Object.entries(p.variables || {}).map(([key, v]) =>
      typeof v === "string" ? { key, value: v, secret: false } : { key, value: v.value, secret: !!v.secret }),
    webhook: p.webhook || null,
  };
}
function toProject(d) {
  const variables = {};
  d.variables.forEach((v) => { if (v.key.trim()) variables[v.key.trim()] = { value: v.value, secret: v.secret }; });
  const out = {
    name: d.name, start_url: d.start_url, headless: d.headless, default_timeout_ms: Number(d.default_timeout_ms) || 10000,
    stop_on_first_failure: d.stop_on_first_failure, variables,
    webhook: d.webhook && d.webhook.url.trim() ? d.webhook : null,
    tests: d.tests.map((t) => ({ ...t, steps: t.steps.map(cleanStep) })),
  };
  return out;
}
function cleanStep(s) {
  const keep = new Set(["type", "name", "timeout_ms", ...STEP_TYPES[s.type].f]);
  const o = {};
  for (const [k, v] of Object.entries(s)) if (keep.has(k) && v !== "" && v != null) o[k] = v;
  return o;
}

async function editorView(slug) {
  let draft = slug ? fromProject(await api("GET", `/api/projects/${slug}`)) : blankProject();
  let mode = "visual";
  const errBox = h("div", { class: "error-text" });
  const body = h("div", {});
  const tabs = h("div", { class: "tabs" });

  function setMode(m) {
    if (m === "json" && mode === "visual") {
      jsonText = JSON.stringify(toProject(draft), null, 2);
    } else if (m === "visual" && mode === "json") {
      try { draft = fromProject(JSON.parse(jsonText)); } catch (e) { errBox.textContent = `JSON inválido: ${e.message}`; return; }
    }
    errBox.textContent = ""; mode = m; render();
  }
  let jsonText = "";

  function render() {
    const y = window.scrollY;
    tabs.replaceChildren(
      h("button", { class: mode === "visual" ? "active" : "", onclick: () => setMode("visual") }, "Visual"),
      h("button", { class: mode === "json" ? "active" : "", onclick: () => setMode("json") }, "JSON"));
    body.replaceChildren(mode === "visual" ? visualForm() : h("textarea", { class: "json", spellcheck: "false",
      oninput: (e) => { jsonText = e.target.value; }, value: jsonText }));
    window.scrollTo(0, y);
  }

  const bind = (obj, key, type) => (e) => {
    obj[key] = type === "check" ? e.target.checked : e.target.value;
  };
  const field = (label, input) => h("label", { class: "f" }, label, input);
  const check = (label, obj, key) =>
    h("label", { class: "check" }, h("input", { type: "checkbox", checked: obj[key], onchange: bind(obj, key, "check") }), label);

  function visualForm() {
    const wh = draft.webhook;
    return h("div", {},
      h("div", { class: "section" }, h("div", { class: "card" }, h("div", { class: "form-grid" },
        field("Nome do projeto", h("input", { type: "text", value: draft.name, oninput: bind(draft, "name") })),
        field("URL inicial", h("input", { type: "text", value: draft.start_url, oninput: bind(draft, "start_url") })),
        field("Timeout padrão por passo (ms)", h("input", { type: "number", min: 100, value: draft.default_timeout_ms, oninput: bind(draft, "default_timeout_ms") })),
        h("div", { class: "f" }, "Opções",
          check("Navegador oculto (headless)", draft, "headless"),
          check("Parar tudo na primeira falha", draft, "stop_on_first_failure"))))),

      h("h2", {}, "Webhook (Slack ou Teams)"),
      h("div", { class: "section" }, h("div", { class: "card" }, h("div", { class: "form-grid" },
        field("Tipo", h("select", { value: wh?.type || "", onchange: (e) => {
          const v = e.target.value;
          draft.webhook = v ? { type: v, url: wh?.url || "", notify_on: wh?.notify_on || ["success", "failure"] } : null;
          render();
        } }, h("option", { value: "" }, "— desativado —"), h("option", { value: "slack" }, "Slack"), h("option", { value: "teams" }, "Teams"))),
        wh ? field("URL do webhook", h("input", { type: "text", value: wh.url, oninput: bind(wh, "url"), placeholder: "https://…" })) : null,
        wh ? h("div", { class: "f" }, "Notificar quando",
          ...["success", "failure"].map((k) => h("label", { class: "check" },
            h("input", { type: "checkbox", checked: wh.notify_on.includes(k), onchange: (e) => {
              wh.notify_on = wh.notify_on.filter((x) => x !== k); if (e.target.checked) wh.notify_on.push(k);
            } }), k === "success" ? "Sucesso" : "Falha"))) : null,
        wh ? h("div", { class: "f" }, "Verificar",
          h("button", { class: "btn small", onclick: async (e) => {
            if (!wh.url.trim()) { toast("Preencha a URL do webhook.", "err"); return; }
            const btn = e.currentTarget; btn.disabled = true;
            try {
              const r = await api("POST", "/api/webhook/test", { type: wh.type, url: wh.url });
              toast(r.ok ? `Mensagem de teste enviada (HTTP ${r.status}).` : `Falha: ${r.error}`, r.ok ? "ok" : "err");
            } catch (err) { toast(err.message, "err"); } finally { btn.disabled = false; }
          } }, "Testar webhook")) : null))),

      h("h2", {}, "Variáveis ", h("span", { class: "muted" }, "(use {{nome}} nos passos; secretas ficam mascaradas)")),
      h("div", { class: "section" }, h("div", { class: "card" },
        draft.variables.map((v, i) => h("div", { class: "var-row" },
          h("input", { type: "text", placeholder: "nome", value: v.key, oninput: bind(v, "key") }),
          h("input", { type: v.secret ? "password" : "text", placeholder: "valor", value: v.value, oninput: bind(v, "value") }),
          h("label", { class: "check" }, h("input", { type: "checkbox", checked: v.secret, onchange: (e) => { v.secret = e.target.checked; render(); } }), "secreta"),
          h("button", { class: "btn small icon danger", onclick: () => { draft.variables.splice(i, 1); render(); } }, "✕"))),
        h("button", { class: "btn small", onclick: () => { draft.variables.push({ key: "", value: "", secret: false }); render(); } }, "+ Variável"))),

      h("h2", {}, "Testes"),
      draft.tests.map((t, ti) => testEditor(t, ti)),
      h("button", { class: "btn", onclick: () => { draft.tests.push({ name: `Teste ${draft.tests.length + 1}`, reuse_session: false, steps: [] }); render(); } }, "+ Teste"));
  }

  function testEditor(t, ti) {
    const move = (arr, i, d) => { const j = i + d; if (j < 0 || j >= arr.length) return; [arr[i], arr[j]] = [arr[j], arr[i]]; render(); };
    return h("div", { class: "card test-card" },
      h("div", { class: "test-head" },
        h("input", { type: "text", value: t.name, placeholder: "Nome do teste", oninput: bind(t, "name") }),
        check("Reutilizar sessão salva", t, "reuse_session"),
        h("button", { class: "btn small icon", title: "Subir", onclick: () => move(draft.tests, ti, -1) }, "↑"),
        h("button", { class: "btn small icon", title: "Descer", onclick: () => move(draft.tests, ti, 1) }, "↓"),
        h("button", { class: "btn small icon danger", title: "Remover teste", onclick: () => { if (confirm(`Remover o teste "${t.name}"?`)) { draft.tests.splice(ti, 1); render(); } } }, "✕")),
      t.steps.map((s, si) => stepRow(t, s, si, move)),
      h("button", { class: "btn small", onclick: () => { t.steps.push({ type: "click", selector: "" }); render(); } }, "+ Passo"));
  }

  function stepRow(t, s, si, move) {
    const meta = STEP_TYPES[s.type];
    const slot = (k) => {
      if (!meta.f.includes(k)) return h("span", { class: "na" }, "—");
      const ph = k === "value" ? PLACEHOLDER.value[s.type] || "valor" : PLACEHOLDER[k];
      return h("input", { type: "text", value: s[k] || "", placeholder: ph + (k === "selector" && s.type === "press" ? " (opcional)" : ""), oninput: bind(s, k) });
    };
    const first = meta.f[0], second = meta.f[1];
    return h("div", { class: "step-row" },
      h("span", { class: "n" }, si + 1),
      h("select", { value: s.type, onchange: (e) => { s.type = e.target.value; render(); } },
        Object.entries(STEP_TYPES).map(([k, v]) => h("option", { value: k }, v.label))),
      first ? slot(first) : h("span", { class: "na" }, "—"),
      second ? slot(second) : h("span", { class: "na" }, ""),
      h("input", { type: "number", min: 100, placeholder: "timeout", title: "Timeout deste passo (ms), opcional", value: s.timeout_ms || "",
        oninput: (e) => { s.timeout_ms = e.target.value ? Number(e.target.value) : undefined; } }),
      h("span", {},
        h("button", { class: "btn small icon", title: "Subir", onclick: () => move(t.steps, si, -1) }, "↑"),
        h("button", { class: "btn small icon", title: "Descer", onclick: () => move(t.steps, si, 1) }, "↓"),
        h("button", { class: "btn small icon danger", title: "Remover", onclick: () => { t.steps.splice(si, 1); render(); } }, "✕")));
  }

  async function save() {
    errBox.textContent = "";
    let payload;
    try { payload = mode === "json" ? JSON.parse(jsonText) : toProject(draft); }
    catch (e) { errBox.textContent = `JSON inválido: ${e.message}`; return; }
    try {
      const saved = slug ? await api("PUT", `/api/projects/${slug}`, payload) : await api("POST", "/api/projects", payload);
      toast("Projeto salvo.", "ok");
      location.hash = `#/p/${saved.slug}`;
    } catch (e) { errBox.textContent = e.message; }
  }

  view.replaceChildren(
    h("div", { class: "page-head" },
      h("a", { href: slug ? `#/p/${slug}` : "#/", class: "btn small" }, "←"),
      h("h1", {}, slug ? "Editar projeto" : "Novo projeto"), h("span", { class: "spacer" }), tabs),
    body,
    h("div", { class: "actions-bar" },
      h("button", { class: "btn primary", onclick: save }, "Salvar"),
      h("a", { class: "btn", href: slug ? `#/p/${slug}` : "#/" }, "Cancelar"), errBox));
  render();
}

// ---------- início ----------
fetch("/api/health").then((r) => r.json()).then((d) => {
  const el = document.getElementById("health");
  el.textContent = `API v${d.version}`; el.classList.add("ok");
}).catch(() => {
  const el = document.getElementById("health");
  el.textContent = "API indisponível"; el.classList.add("bad");
});
route();
