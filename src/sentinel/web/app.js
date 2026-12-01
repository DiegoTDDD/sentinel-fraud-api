// Sentinel analyst desk. No framework, no build step.
// All server text is rendered through text nodes (FR-305).

const KEY_STORE = "sentinel.apiKey";
const PAGE = 20;
const ACTION_LABEL = {
  block_card: "Block the card",
  hold_and_verify: "Hold and verify",
  manual_review: "Manual review",
  release: "Release",
};
const TYPOLOGY_LABEL = {
  card_testing: "Card testing",
  account_takeover: "Account takeover",
  high_risk_spree: "High-risk merchant spree",
  foreign_new_category: "Cross-border, new category",
  night_ecommerce: "Night-time online",
};

const state = { key: null, status: "open", offset: 0, total: 0, threshold: 0.7, selected: null, role: null };
const AUDIT_LABEL = {
  "alert.decided": (e) => `decided alert ${e.target_id} as ${words(e.details.decision || "")}`,
  "alert.investigated": (e) => `investigated alert ${e.target_id}: ${words(e.details.recommended_action || "")}, ${e.details.priority || ""}`,
  "settings.updated": (e) => `changed the alert threshold from ${e.details.alert_threshold?.from} to ${e.details.alert_threshold?.to}`,
  "policy.added": (e) => `added the policy "${e.details.title}"`,
  "policy.deleted": (e) => `deleted the policy "${e.details.title}"`,
  "analyst.created": (e) => `created the ${e.details.role} account "${e.details.name}"`,
  "analyst.deactivated": (e) => `deactivated the account "${e.details.name}"`,
  "sample_data.loaded": (e) => `loaded sample activity (${e.details.transactions} transactions, ${e.details.alerts} alerts)`,
};
const $ = (id) => document.getElementById(id);

// ---------------------------------------------------------------- helpers

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") node.className = v;
    else if (k === "dataset") Object.assign(node.dataset, v);
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

function money(amount, currency) {
  try {
    return new Intl.NumberFormat("en", { style: "currency", currency }).format(amount);
  } catch {
    return `${amount.toFixed(2)} ${currency}`;
  }
}

function when(iso) {
  const d = new Date(iso.endsWith("Z") ? iso : `${iso}Z`);
  return d.toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC";
}

const pct = (x) => `${Math.max(0, Math.min(1, x)) * 100}%`;
const level = (score) => (score >= state.threshold ? "high" : score >= 0.4 ? "medium" : "low");
const words = (s) => s.replaceAll("_", " ");

function ruler(score) {
  const r = el("span", { class: "ruler", "aria-hidden": "true" }, el("span", { class: "tick" }), el("span", { class: "mark" }));
  r.style.setProperty("--score", pct(score));
  r.style.setProperty("--threshold", pct(state.threshold));
  return r;
}

function storeKey(key) {
  try { key ? sessionStorage.setItem(KEY_STORE, key) : sessionStorage.removeItem(KEY_STORE); } catch { /* storage unavailable */ }
}
function loadKey() {
  try { return sessionStorage.getItem(KEY_STORE); } catch { return null; }
}

class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

async function api(path, { method = "GET", body } = {}) {
  const headers = { "X-API-Key": state.key };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  if (res.status === 401 && state.key) {
    signOut("Your key was not accepted. Sign in again.");
    throw new ApiError(401, "unauthorised");
  }
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") detail = data.detail;
    } catch { /* not JSON */ }
    throw new ApiError(res.status, detail);
  }
  return res.status === 204 ? null : res.json();
}

// ---------------------------------------------------------------- routing

function show(view) {
  for (const v of ["signin", "queue", "overview"]) $(`view-${v}`).hidden = v !== view;
  $("bar").hidden = view === "signin";
  for (const a of document.querySelectorAll("[data-nav]")) {
    if (a.dataset.nav === view) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
}

function failure(target, what, error) {
  if (error.status === 401) return; // signOut already shows the sign-in screen
  const reason = error instanceof ApiError ? error.message : "the server did not respond";
  target.replaceChildren(el("p", { class: "error", role: "alert" },
    `Could not ${what}: ${reason}. Reload the page to try again.`));
}

async function route() {
  if (!state.key) { show("signin"); return; }
  const view = location.hash === "#/overview" ? "overview" : "queue";
  show(view);
  try {
    if (view === "overview") await renderOverview();
    else await loadQueue(true);
  } catch (e) {
    failure(view === "overview" ? $("figures") : $("queue-count"), `load the ${view}`, e);
  }
}

// ---------------------------------------------------------------- sign in

async function signIn(key) {
  state.key = key;
  try {
    const stats = await fetch("/v1/stats", { headers: { "X-API-Key": key } });
    if (!stats.ok) throw new Error();
    state.threshold = (await stats.json()).threshold;
  } catch {
    state.key = null;
    $("signin-error").textContent = "That key was not accepted. Check it and try again.";
    return;
  }
  storeKey(key);
  try {
    const me = await api("/v1/me");
    state.role = me.role;
    $("who").textContent = me.demo ? "Demo tenant" : `${me.actor}, ${me.role}`;
  } catch {
    state.role = null;
    $("who").textContent = "Signed in";
  }
  const admin = state.role === "admin";
  $("seed").hidden = !admin;
  $("seed-overview-row").hidden = !admin;
  if (!location.hash || location.hash === "#/") location.hash = "#/queue";
  else await route();
}

function signOut(message = "") {
  state.key = null;
  state.selected = null;
  storeKey(null);
  $("signin-error").textContent = message;
  $("key").value = "";
  show("signin");
}

async function offerDemoKey() {
  try {
    const res = await fetch("/demo-info");
    if (!res.ok) return;
    const { api_key } = await res.json();
    const button = $("use-demo");
    button.hidden = false;
    button.onclick = () => { $("key").value = api_key; signIn(api_key); };
  } catch { /* no demo here */ }
}

// ---------------------------------------------------------------- queue

async function loadQueue(reset) {
  if (reset) { state.offset = 0; $("alerts").replaceChildren(); }
  const page = await api(`/v1/alerts?status=${state.status}&limit=${PAGE}&offset=${state.offset}`);
  state.total = page.total;
  state.offset += page.items.length;
  const list = $("alerts");
  for (const alert of page.items) list.append(alertRow(alert));
  $("queue-count").textContent = page.total
    ? `${page.total} ${state.status} alert${page.total === 1 ? "" : "s"}, highest risk first`
    : "";
  $("more").hidden = state.offset >= page.total;
  $("empty").hidden = page.total > 0;
  $("empty-text").textContent = state.status === "open"
    ? "No open alerts. Load a few weeks of sample activity, scored by the real model, to see the queue at work."
    : "No decided alerts yet. Decisions you record appear here.";
  $("seed").hidden = state.status !== "open" || state.role !== "admin";
  if (!page.total && state.status === "open" && state.role !== "admin") {
    $("empty-text").textContent = "No open alerts right now.";
  }
  if (reset && page.items.length && !state.selected) openCase(page.items[0].id, false);
}

function alertRow(alert) {
  const tx = alert.transaction;
  const node = $("tpl-alert").content.firstElementChild.cloneNode(true);
  const button = node.querySelector("button");
  button.dataset.id = alert.id;
  node.querySelector(".amount").textContent = money(tx.amount, tx.currency);
  node.querySelector(".meta").textContent = `${words(tx.merchant_category)}, ${tx.channel}, ${tx.country}, ${when(tx.timestamp)}`;
  const score = node.querySelector(".score");
  score.textContent = alert.risk_score.toFixed(3);
  score.classList.add(level(alert.risk_score));
  const r = node.querySelector(".ruler");
  r.style.setProperty("--score", pct(alert.risk_score));
  r.style.setProperty("--threshold", pct(state.threshold));
  button.setAttribute("aria-label", `${money(tx.amount, tx.currency)} at ${words(tx.merchant_category)}, risk ${alert.risk_score.toFixed(3)}`);
  if (state.selected === alert.id) button.setAttribute("aria-current", "true");
  button.addEventListener("click", () => openCase(alert.id, true));
  return node;
}

async function seed(button, statusEl) {
  button.disabled = true;
  statusEl.textContent = "Generating and scoring a few hundred transactions. On the free demo server this can take up to a minute.";
  try {
    const r = await api("/v1/demo/seed", { method: "POST", body: { customers: 25, days: 10 } });
    statusEl.textContent = `Added ${r.transactions} transactions, ${r.alerts} became alerts.`;
    state.selected = null;
    await route();
  } catch (e) {
    statusEl.textContent = e.message;
  } finally {
    button.disabled = false;
  }
}

// ---------------------------------------------------------------- case file

async function openCase(id, focus) {
  state.selected = id;
  for (const b of document.querySelectorAll(".alert-row")) {
    if (Number(b.dataset.id) === id) b.setAttribute("aria-current", "true");
    else b.removeAttribute("aria-current");
  }
  const box = $("case");
  box.replaceChildren(el("p", { class: "placeholder" }, "Opening the case file."));
  try {
    const alert = await api(`/v1/alerts/${id}`);
    let investigation = null;
    try { investigation = await api(`/v1/alerts/${id}/investigation`); } catch (e) { if (e.status !== 404) throw e; }
    renderCase(alert, investigation);
  } catch (e) {
    failure(box, "open this case", e);
    return;
  }
  if (focus) box.querySelector("h1")?.focus();
}

function renderCase(alert, investigation) {
  const tx = alert.transaction;
  const box = $("case");
  const heading = el("h1", { class: "case-amount", tabindex: "-1" }, money(tx.amount, tx.currency));
  const caseRuler = el("div", { class: "case-ruler" }, ruler(alert.risk_score));
  const legend = el("p", { class: "ruler-legend" },
    el("span", {}, `Score ${alert.risk_score.toFixed(3)} (${level(alert.risk_score)} risk)`),
    el("span", {}, `Alert threshold ${state.threshold.toFixed(2)}`));

  const reasons = el("section", { "aria-labelledby": "h-reasons" },
    el("h2", { id: "h-reasons" }, "Why the model flagged it"),
    el("ul", { class: "reasons" }, tx.reasons.map((r) => el("li", {}, r))));

  const dossier = el("section", { "aria-labelledby": "h-dossier" }, el("h2", { id: "h-dossier" }, "Investigation"));
  if (investigation) dossier.append(...renderDossier(investigation));
  else dossier.append(el("p", { class: "fine" }, "The investigator gathers the evidence, matches fraud patterns and cites the policies that apply."));
  const run = el("button", { class: investigation ? "secondary" : "primary", type: "button" },
    investigation ? "Run the investigation again" : "Investigate");
  run.addEventListener("click", async () => {
    run.disabled = true;
    run.textContent = "Investigating";
    try {
      const inv = await api(`/v1/alerts/${alert.id}/investigate`, { method: "POST" });
      renderCase(alert, inv);
      $("h-dossier").scrollIntoView({ block: "start" });
    } catch (e) {
      run.disabled = false;
      run.textContent = "Investigate";
      dossier.append(el("p", { class: "error", role: "alert" }, e.message));
    }
  });
  dossier.append(el("div", { class: "row spaced" }, run));

  box.replaceChildren(
    heading,
    el("p", { class: "case-line" },
      `${words(tx.merchant_category)} merchant, ${tx.channel === "ecommerce" ? "online (card not present)" : tx.channel}, ${tx.country}, ${when(tx.timestamp)}`),
    el("p", { class: "case-line" }, `Customer ${tx.customer_id}, transaction ${tx.external_id}`),
    caseRuler, legend, reasons, dossier, decisionSection(alert));
}

function renderDossier(inv) {
  const ids = new Set(inv.citations.map((c) => c.section_id));
  const verdict = el("div", { class: "verdict" },
    el("span", { class: `action ${inv.recommended_action}` }, ACTION_LABEL[inv.recommended_action]),
    el("span", { class: "priority", title: "Priority" }, inv.priority),
    el("span", { class: "typologies" },
      inv.typologies.length ? inv.typologies.map((t) => TYPOLOGY_LABEL[t] || words(t)).join(", ") : "No known fraud pattern"));

  const narrative = el("p", { class: "narrative" });
  for (const part of inv.narrative.split(/(\[[A-Z0-9][A-Z0-9.\-]+\])/)) {
    const m = part.match(/^\[([A-Z0-9][A-Z0-9.\-]+)\]$/);
    if (m && ids.has(m[1])) {
      narrative.append(el("button", {
        class: "cite", type: "button", "aria-label": `Show policy ${m[1]}`,
        onclick: () => revealCitation(m[1]),
      }, m[1]));
    } else {
      narrative.append(document.createTextNode(part));
    }
  }
  const narrator = el("p", { class: "narrator" },
    inv.narrator.startsWith("llm:") ? `Summary written by ${inv.narrator.slice(4)}; action and priority set by policy rules.`
      : inv.narrator === "template" ? "Summary written from a template; action and priority set by policy rules."
        : `Summary written from a template (${inv.narrator.replace(/^template \(|\)$/g, "")}).`);

  const evidence = el("div", {}, el("h3", {}, "Evidence"), el("ul", { class: "evidence" }, inv.evidence.map((e) => el("li", {}, e))));
  const citations = el("div", { class: "citations" }, el("h3", {}, "Policies cited"),
    inv.citations.map((c) => el("details", { id: `cite-${c.section_id}` },
      el("summary", {}, el("span", { class: "sid" }, c.section_id), c.title),
      el("p", {}, c.excerpt))));
  return [verdict, narrative, narrator, el("section", {}, evidence), el("section", {}, citations)];
}

function revealCitation(id) {
  const d = document.getElementById(`cite-${id}`);
  if (!d) return;
  d.open = true;
  d.classList.add("flash");
  d.scrollIntoView({ block: "center" });
  d.querySelector("summary").focus();
  setTimeout(() => d.classList.remove("flash"), 1200);
}

function decisionSection(alert) {
  const section = el("section", { class: "decide", "aria-labelledby": "h-decide" }, el("h2", { id: "h-decide" }, "Decision"));
  if (alert.status === "decided") {
    section.append(el("p", { class: "status-line" },
      alert.decision === "confirmed_fraud" ? "Confirmed fraud" : "Legitimate",
      alert.decided_by ? ` by ${alert.decided_by}` : "", ` on ${when(alert.decided_at)}`));
    if (alert.note) section.append(el("p", {}, alert.note));
    return section;
  }
  const note = el("textarea", { id: "note", maxlength: "1000", "aria-describedby": "note-help" });
  const help = el("p", { class: "fine tight", id: "note-help" }, "Optional. Do not include card numbers or one-time codes.");
  const error = el("p", { class: "error", role: "alert" });
  const decide = (decision) => async (event) => {
    event.target.disabled = true;
    try {
      await api(`/v1/alerts/${alert.id}/decision`, { method: "POST", body: { decision, note: note.value.trim() || null } });
      state.selected = null;
      await loadQueue(true);
      $("case").scrollIntoView({ block: "start" });
      $("case").querySelector("h1")?.focus();
      if (!$("alerts").children.length) $("case").replaceChildren(el("p", { class: "placeholder" }, "Decision recorded. The queue is clear."));
    } catch (e) {
      error.textContent = e.message;
      event.target.disabled = false;
    }
  };
  section.append(el("label", { for: "note" }, "Note for the record"), help, note, error,
    el("div", { class: "row" },
      el("button", { class: "danger", type: "button", onclick: decide("confirmed_fraud") }, "Confirm fraud"),
      el("button", { class: "secondary", type: "button", onclick: decide("legitimate") }, "Mark legitimate")));
  return section;
}

// ---------------------------------------------------------------- overview

async function renderOverview() {
  const s = await api("/v1/stats");
  state.threshold = s.threshold;
  const decided = s.decisions.confirmed_fraud + s.decisions.legitimate;
  const figures = [
    ["Transactions scored", s.transactions.toLocaleString("en")],
    ["Open alerts", s.alerts.open.toLocaleString("en")],
    ["Decided alerts", s.alerts.decided.toLocaleString("en")],
    ["Confirmed as fraud", decided ? `${Math.round((s.decisions.confirmed_fraud / decided) * 100)}% of decided` : "No decisions yet"],
  ];
  $("figures").replaceChildren(...figures.map(([k, v]) => el("div", {}, el("dt", {}, k), el("dd", {}, v))));
  drawHistogram(s.score_histogram, s.threshold);
  $("activity").hidden = state.role !== "admin";
  if (state.role === "admin") {
    const log = await api("/v1/audit?limit=15");
    $("activity-list").replaceChildren(...(log.items.length ? log.items.map((e) => el("li", {},
      el("time", { datetime: e.created_at }, when(e.created_at)),
      el("span", {}, el("span", { class: "actor" }, e.actor), " ",
        (AUDIT_LABEL[e.action] || ((x) => words(x.action)))(e)))) : [el("li", {}, "No activity yet.")]));
  }
}

function drawHistogram(bins, threshold) {
  const svg = $("histogram");
  const NS = "http://www.w3.org/2000/svg";
  const W = 640, H = 260, L = 44, R = 16, T = 24, B = 34;
  const max = Math.max(1, ...bins);
  const scale = (v) => (Math.sqrt(v) / Math.sqrt(max)) * (H - T - B);
  const bw = (W - L - R) / bins.length;
  const s = (tag, attrs, text) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const colour = (i) => ((i + 0.5) / bins.length >= threshold ? "#b3261e" : (i + 0.5) / bins.length >= 0.4 ? "#c98a1b" : "#3f7d5b");
  const nodes = [s("line", { x1: L, x2: W - R, y1: H - B, y2: H - B, stroke: "#5b6676" })];
  bins.forEach((v, i) => {
    const h = scale(v);
    const x = L + i * bw + 3;
    nodes.push(s("rect", { x, y: H - B - h, width: bw - 6, height: Math.max(h, v ? 1 : 0), fill: colour(i), rx: 2 }));
    if (v) nodes.push(s("text", { x: x + (bw - 6) / 2, y: H - B - h - 6, "text-anchor": "middle" }, v.toLocaleString("en")));
  });
  for (const t of [0, 0.5, 1]) nodes.push(s("text", { x: L + t * (W - L - R), y: H - 12, "text-anchor": "middle" }, t.toFixed(1)));
  const tx = L + threshold * (W - L - R);
  nodes.push(s("line", { x1: tx, x2: tx, y1: T - 8, y2: H - B, stroke: "#1b2430", "stroke-dasharray": "4 4" }));
  nodes.push(s("text", { x: tx + 6, y: T - 10 }, `threshold ${threshold.toFixed(2)}`));
  svg.replaceChildren(...nodes);
  $("hist-desc").textContent = `Score histogram in ten bins from 0 to 1: ${bins.join(", ")} transactions. Threshold ${threshold.toFixed(2)}. Bar heights use a square-root scale.`;
}

// ---------------------------------------------------------------- start

$("signin-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const key = $("key").value.trim();
  if (!key) { $("signin-error").textContent = "Enter your tenant API key."; return; }
  signIn(key);
});
$("signout").addEventListener("click", () => signOut());
$("more").addEventListener("click", () => loadQueue(false).catch((e) => failure($("queue-count"), "load more alerts", e)));
$("seed").addEventListener("click", (e) => seed(e.currentTarget, $("seed-status")));
$("seed-overview").addEventListener("click", (e) => seed(e.currentTarget, $("seed-overview-status")));
for (const b of document.querySelectorAll("[data-status]")) {
  b.addEventListener("click", () => {
    state.status = b.dataset.status;
    state.selected = null;
    for (const o of document.querySelectorAll("[data-status]")) o.setAttribute("aria-pressed", String(o === b));
    $("case").replaceChildren(el("p", { class: "placeholder" }, "Select an alert to open its case file."));
    loadQueue(true).catch((e) => failure($("queue-count"), "load the queue", e));
  });
}
window.addEventListener("hashchange", () => route().catch(() => {}));

const saved = loadKey();
offerDemoKey();
if (saved) signIn(saved); else show("signin");
