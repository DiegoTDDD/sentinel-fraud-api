// Sentinel fraud desk. No framework, no build step.
// All server text is rendered through text nodes (FR-305).

const CRED_STORE = "sentinel.credential";
const PAGE = 20;
const SVG_NS = "http://www.w3.org/2000/svg";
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
const AUDIT_LABEL = {
  "alert.decided": (e) => `decided alert ${e.target_id} as ${words(e.details.decision || "")}`,
  "alert.investigated": (e) => `investigated alert ${e.target_id}: ${words(e.details.recommended_action || "")}, ${e.details.priority || ""}`,
  "settings.updated": (e) => `changed the alert threshold from ${e.details.alert_threshold?.from} to ${e.details.alert_threshold?.to}`,
  "policy.added": (e) => `added the policy "${e.details.title}"`,
  "policy.deleted": (e) => `deleted the policy "${e.details.title}"`,
  "analyst.created": (e) => `created the ${e.details.role} account "${e.details.name}"`,
  "analyst.deactivated": (e) => `deactivated the account "${e.details.name}"`,
  "analyst.password_reset": (e) => `reset the password of "${e.details.name}"`,
  "auth.login": () => "signed in",
  "auth.login_failed": () => "had a failed sign-in",
  "auth.logout": () => "signed out",
  "auth.password_set": () => "chose a password",
  "sample_data.loaded": (e) => `loaded sample activity (${e.details.transactions} transactions, ${e.details.alerts} alerts)`,
};

const state = { cred: null, status: "open", offset: 0, threshold: 0.7, selected: null, role: null, me: null };
const $ = (id) => document.getElementById(id);
const phone = () => window.matchMedia("(max-width: 999px)").matches;

// ---------------------------------------------------------------- helpers

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

function svg(tag, attrs = {}, text) {
  const n = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (text !== undefined) n.textContent = text;
  return n;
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

const words = (s) => s.replaceAll("_", " ");
const level = (score) => (score >= state.threshold ? "high" : score >= 0.4 ? "medium" : "low");
const levelColour = (score) => ({ high: "var(--danger)", medium: "var(--watch)", low: "var(--safe)" })[level(score)];

// A credential is {type: "session" | "key", value}. It lives in sessionStorage, so it is
// gone when the window closes, and it is never written to the URL or to localStorage.
function storeCred(cred) {
  try { cred ? sessionStorage.setItem(CRED_STORE, JSON.stringify(cred)) : sessionStorage.removeItem(CRED_STORE); } catch { /* storage unavailable */ }
}
function loadCred() {
  try {
    const c = JSON.parse(sessionStorage.getItem(CRED_STORE) || "null");
    return c && (c.type === "session" || c.type === "key") && typeof c.value === "string" ? c : null;
  } catch { return null; }
}
const authHeaders = (cred) => (cred.type === "session" ? { Authorization: `Bearer ${cred.value}` } : { "X-API-Key": cred.value });

class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

async function api(path, { method = "GET", body } = {}) {
  const headers = { ...authHeaders(state.cred) };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  if (res.status === 401 && state.cred) {
    signOut(state.cred.type === "session" ? "Your session ended. Sign in again." : "Your key was not accepted. Sign in again.");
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

function failure(target, what, error) {
  if (error.status === 401) return;
  const reason = error instanceof ApiError ? error.message : "the server did not respond (check your connection)";
  target.replaceChildren(el("p", { class: "error", role: "alert" }, `Could not ${what}: ${reason}.`));
}

// ---------------------------------------------------------------- routing

function show(view) {
  $("view-signin").hidden = view !== "signin";
  $("view-setup").hidden = view !== "setup";
  $("shell").hidden = view === "signin" || view === "setup";
  $("view-queue").hidden = view !== "queue";
  $("view-overview").hidden = view !== "overview";
  for (const a of document.querySelectorAll("[data-nav]")) {
    if (a.dataset.nav === view) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
}

async function route() {
  const hash = location.hash;
  const setupMatch = hash.match(/^#\/setup\/([A-Za-z0-9_-]{10,128})$/);
  if (setupMatch) { showSetup(setupMatch[1]); return; }
  if (!state.cred) { show("signin"); return; }
  const alertMatch = hash.match(/^#\/alert\/(\d+)$/);
  const view = hash === "#/overview" ? "overview" : "queue";
  show(view);
  try {
    if (view === "overview") {
      await renderOverview();
      return;
    }
    if (!$("alerts").children.length || !alertMatch) await loadQueue(true, !alertMatch);
    if (alertMatch) {
      $("view-queue").classList.add("reading");
      await openCase(Number(alertMatch[1]), true);
    } else {
      $("view-queue").classList.remove("reading");
    }
  } catch (e) {
    failure(view === "overview" ? $("figures") : $("queue-count"), `load the ${view}`, e);
  }
}

// ---------------------------------------------------------------- sign in

async function startSession(cred, errorTarget = $("key-error")) {
  state.cred = cred;
  try {
    const res = await fetch("/v1/stats", { headers: authHeaders(cred) });
    if (!res.ok) throw new Error();
    state.threshold = (await res.json()).threshold;
  } catch {
    state.cred = null;
    storeCred(null);
    errorTarget.textContent = cred.type === "key" ? "That key was not accepted. Check it and try again." : "Your session ended. Sign in again.";
    show("signin");
    return;
  }
  storeCred(cred);
  try {
    state.me = await api("/v1/me");
    state.role = state.me.role;
  } catch {
    state.me = null;
    state.role = null;
  }
  const label = !state.me ? "Signed in" : state.me.demo ? "Demo tenant" : `${state.me.actor}, ${state.me.role}`;
  $("who").textContent = label;
  $("sheet-who").textContent = label;
  const admin = state.role === "admin";
  $("seed").hidden = !admin;
  $("seed-overview-row").hidden = !admin;
  if (!location.hash || location.hash === "#/") location.hash = "#/queue";
  else await route();
}

async function signInWithPassword(email, password, button) {
  const error = $("signin-error");
  error.textContent = "";
  button.disabled = true;
  try {
    const res = await fetch("/v1/auth/login", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }),
    });
    if (res.ok) {
      $("password").value = "";
      await startSession({ type: "session", value: (await res.json()).session_token }, error);
      return;
    }
    if (res.status === 429) {
      const minutes = Math.max(1, Math.ceil(Number(res.headers.get("Retry-After") || 900) / 60));
      error.textContent = `Too many failed attempts. Try again in ${minutes} minute${minutes === 1 ? "" : "s"}.`;
    } else if (res.status === 401) {
      error.textContent = "Email or password is incorrect.";
    } else {
      error.textContent = `Sign-in failed (${res.status}). Try again.`;
    }
  } catch {
    error.textContent = "The server did not respond. Check your connection and try again.";
  } finally {
    button.disabled = false;
  }
}

function showSetup(token) {
  show("setup");
  const form = $("setup-form");
  form.onsubmit = async (e) => {
    e.preventDefault();
    const error = $("setup-error");
    const password = $("new-password").value;
    if (password.length < 12) { error.textContent = "Use at least 12 characters."; return; }
    if (password !== $("confirm-password").value) { error.textContent = "The two passwords do not match."; return; }
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    error.textContent = "";
    try {
      const res = await fetch("/v1/auth/setup-password", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token, password }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        error.textContent = typeof data.detail === "string" ? data.detail : `Could not save the password (${res.status}).`;
        return;
      }
      form.reset();
      history.replaceState(null, "", "#/queue"); // drop the one-time token from the address bar
      await startSession({ type: "session", value: data.session_token });
    } catch {
      error.textContent = "The server did not respond. Check your connection and try again.";
    } finally {
      button.disabled = false;
    }
  };
  $("new-password").focus();
}

function signOut(message = "") {
  if (state.cred?.type === "session") {
    fetch("/v1/auth/logout", { method: "POST", headers: authHeaders(state.cred) }).catch(() => {});
  }
  state.cred = null;
  state.selected = null;
  state.me = null;
  storeCred(null);
  $("alerts").replaceChildren();
  $("signin-error").textContent = message;
  $("key-error").textContent = "";
  $("key").value = "";
  $("password").value = "";
  if ($("account-sheet").open) $("account-sheet").close();
  show("signin");
}

async function offerDemoKey() {
  try {
    const res = await fetch("/demo-info");
    if (!res.ok) return;
    const { api_key } = await res.json();
    const button = $("use-demo");
    button.hidden = false;
    button.onclick = () => startSession({ type: "key", value: api_key }, $("signin-error"));
  } catch { /* no demo here */ }
}

// ---------------------------------------------------------------- queue

async function loadQueue(reset, autoOpen = true) {
  if (reset) { state.offset = 0; $("alerts").replaceChildren(); }
  const page = await api(`/v1/alerts?status=${state.status}&limit=${PAGE}&offset=${state.offset}`);
  state.offset += page.items.length;
  for (const alert of page.items) $("alerts").append(alertRow(alert));
  $("queue-count").textContent = page.total
    ? `${page.total} ${state.status} alert${page.total === 1 ? "" : "s"}, highest risk first`
    : "";
  $("more").hidden = state.offset >= page.total;
  $("empty").hidden = page.total > 0;
  const admin = state.role === "admin";
  $("empty-text").textContent = state.status === "decided"
    ? "No decided alerts yet. Decisions you record appear here."
    : admin ? "No open alerts. Load ten days of sample activity, scored by the real model, to see the desk at work."
      : "No open alerts right now.";
  $("seed").hidden = state.status !== "open" || !admin;
  if (reset && autoOpen && page.items.length && !state.selected && !phone()) openCase(page.items[0].id, false);
}

function alertRow(alert) {
  const tx = alert.transaction;
  const node = $("tpl-alert").content.firstElementChild.cloneNode(true);
  const button = node.querySelector("button");
  button.dataset.id = alert.id;
  button.style.setProperty("--level", levelColour(alert.risk_score));
  node.querySelector(".amount").textContent = money(tx.amount, tx.currency);
  node.querySelector(".pill").textContent = alert.risk_score.toFixed(3);
  node.querySelector(".meta").textContent = `${words(tx.merchant_category)}, ${tx.channel === "ecommerce" ? "online" : tx.channel}, ${tx.country}, ${when(tx.timestamp)}`;
  button.setAttribute("aria-label", `${money(tx.amount, tx.currency)} at ${words(tx.merchant_category)}, risk ${alert.risk_score.toFixed(3)}`);
  if (state.selected === alert.id) button.setAttribute("aria-current", "true");
  button.addEventListener("click", () => {
    if (phone()) location.hash = `#/alert/${alert.id}`;
    else openCase(alert.id, true);
  });
  return node;
}

async function seed(button, statusEl) {
  button.disabled = true;
  statusEl.textContent = "Generating and scoring a few hundred transactions. On the free demo server this can take up to a minute.";
  try {
    const r = await api("/v1/demo/seed", { method: "POST", body: { customers: 25, days: 10 } });
    statusEl.textContent = `Added ${r.transactions} transactions, ${r.alerts} became alerts.`;
    state.selected = null;
    $("alerts").replaceChildren();
    await route();
  } catch (e) {
    statusEl.textContent = e.message;
  } finally {
    button.disabled = false;
  }
}

// ---------------------------------------------------------------- case file

function gauge(score) {
  const point = (t, r) => [100 - r * Math.cos(t * Math.PI), 100 - r * Math.sin(t * Math.PI)];
  const [tx1, ty1] = point(state.threshold, 64);
  const [tx2, ty2] = point(state.threshold, 96);
  const grad = svg("linearGradient", { id: "g-risk", x1: "0", x2: "1", y1: "0", y2: "0" });
  grad.append(svg("stop", { offset: "0", "stop-color": "#3DD6B0" }), svg("stop", { offset: "0.55", "stop-color": "#F2B33D" }),
    svg("stop", { offset: "1", "stop-color": "#FF5C6C" }));
  const defs = svg("defs");
  defs.append(grad);
  const needle = svg("g", { class: "needle" });
  needle.append(svg("line", { x1: "100", y1: "100", x2: "100", y2: "34", stroke: "#E8ECF7", "stroke-width": "5", "stroke-linecap": "round" }));
  const pic = svg("svg", { viewBox: "0 0 200 112", "aria-hidden": "true" });
  pic.append(defs,
    svg("path", { d: "M20 100 A80 80 0 0 1 180 100", class: "track", fill: "none", "stroke-width": "16", "stroke-linecap": "round" }),
    svg("path", { d: "M20 100 A80 80 0 0 1 180 100", fill: "none", stroke: "url(#g-risk)", "stroke-width": "16", "stroke-linecap": "round", opacity: "0.95" }),
    svg("line", { x1: tx1, y1: ty1, x2: tx2, y2: ty2, stroke: "#E8ECF7", "stroke-width": "3", "stroke-dasharray": "3 3" }),
    needle,
    svg("circle", { cx: "100", cy: "100", r: "9", fill: "#E8ECF7" }));
  const box = el("div", { class: "gauge", role: "img", "aria-label": `Risk score ${score.toFixed(3)}, alert threshold ${state.threshold.toFixed(2)}` },
    pic,
    el("div", { class: "readout" },
      el("div", { class: "score" }, score.toFixed(3)),
      el("div", { class: "label" }, `${level(score)} risk, threshold ${state.threshold.toFixed(2)}`)));
  box.style.setProperty("--level", levelColour(score));
  // One orchestrated moment: the needle sweeps to the score when the case opens.
  // A timer (not requestAnimationFrame, which pauses in background windows) guarantees
  // the needle always ends at the score; the sweep itself is skipped for reduced motion.
  const angle = `${-90 + Math.max(0, Math.min(1, score)) * 180}deg`;
  setTimeout(() => {
    needle.classList.add("sweep");
    needle.style.setProperty("--angle", angle);
  }, 40);
  return box;
}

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
    box.replaceChildren(backButton());
    const msg = el("div");
    box.append(msg);
    failure(msg, "open this case", e);
    return;
  }
  if (focus) box.querySelector("h1")?.focus();
  if (phone()) window.scrollTo(0, 0);
}

function backButton() {
  const b = el("button", { class: "back", type: "button", onclick: () => { location.hash = "#/queue"; } });
  const icon = svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" });
  icon.append(svg("path", { d: "M15 5l-7 7 7 7" }));
  b.append(icon, document.createTextNode("Alerts"));
  return b;
}

function renderCase(alert, investigation) {
  const tx = alert.transaction;
  const box = $("case");
  const top = el("div", { class: "case-top" },
    el("div", {},
      el("h1", { class: "case-amount", tabindex: "-1" }, money(tx.amount, tx.currency)),
      el("p", { class: "case-line" }, `${words(tx.merchant_category)} merchant, ${tx.channel === "ecommerce" ? "online (card not present)" : tx.channel}, ${tx.country}`),
      el("p", { class: "case-line" }, `${when(tx.timestamp)}, customer ${tx.customer_id}`)),
    gauge(alert.risk_score));

  const reasons = el("section", { class: "panel", "aria-labelledby": "h-reasons" },
    el("h2", { id: "h-reasons" }, "Why the model flagged it"),
    el("ul", { class: "reasons" }, tx.reasons.map((r) => el("li", {}, r))));

  const dossier = el("section", { class: "panel", "aria-labelledby": "h-dossier" }, el("h2", { id: "h-dossier" }, "Investigation"));
  if (investigation) dossier.append(...renderDossier(investigation));
  else dossier.append(el("p", { class: "fine" }, "Gathers the evidence, matches known fraud patterns and cites the policies that apply."));
  const run = el("button", { class: `btn ${investigation ? "ghost" : "primary"}`, type: "button" },
    investigation ? "Investigate again" : "Investigate");
  run.addEventListener("click", async () => {
    run.disabled = true;
    run.textContent = "Investigating";
    try {
      const inv = await api(`/v1/alerts/${alert.id}/investigate`, { method: "POST" });
      renderCase(alert, inv);
      $("h-dossier").scrollIntoView({ block: "start", behavior: "auto" });
    } catch (e) {
      run.disabled = false;
      run.textContent = "Investigate";
      dossier.append(el("p", { class: "error", role: "alert" }, e.message));
    }
  });
  dossier.append(el("div", { class: "row spaced" }, run));

  box.replaceChildren(backButton(), top, reasons, dossier, decisionSection(alert));
}

function renderDossier(inv) {
  const ids = new Set(inv.citations.map((c) => c.section_id));
  const verdict = el("div", { class: "verdict" },
    el("span", { class: `action ${inv.recommended_action}` }, ACTION_LABEL[inv.recommended_action]),
    el("span", { class: `tag ${inv.priority.toLowerCase()}`, title: "Priority" }, inv.priority),
    ...(inv.typologies.length ? inv.typologies : ["none"]).map((t) =>
      el("span", { class: "tag" }, t === "none" ? "No known pattern" : TYPOLOGY_LABEL[t] || words(t))));

  const narrative = el("p", { class: "narrative" });
  for (const part of inv.narrative.split(/(\[[A-Z0-9][A-Z0-9.\-]+\])/)) {
    const m = part.match(/^\[([A-Z0-9][A-Z0-9.\-]+)\]$/);
    if (m && ids.has(m[1])) {
      narrative.append(el("button", { class: "cite", type: "button", "aria-label": `Show policy ${m[1]}`, onclick: () => revealCitation(m[1]) }, m[1]));
    } else {
      narrative.append(document.createTextNode(part));
    }
  }
  const narrator = el("p", { class: "narrator" },
    inv.narrator.startsWith("llm:") ? `Summary written by ${inv.narrator.slice(4)}. Action and priority come from policy rules.`
      : inv.narrator === "template" ? "Summary written from a template. Action and priority come from policy rules."
        : `Summary written from a template (${inv.narrator.replace(/^template \(|\)$/g, "")}).`);

  const evidence = el("div", {}, el("h3", {}, "Evidence"), el("ul", { class: "evidence" }, inv.evidence.map((e) => el("li", {}, e))));
  const citations = el("div", { class: "citations" }, el("h3", {}, "Policies cited"),
    inv.citations.map((c) => el("details", { id: `cite-${c.section_id}` },
      el("summary", {}, el("span", { class: "sid" }, c.section_id), c.title),
      el("p", {}, c.excerpt))));
  return [verdict, narrative, narrator, el("div", { class: "subgrid" }, evidence, citations)];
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
  const section = el("section", { class: "panel decide", "aria-labelledby": "h-decide" }, el("h2", { id: "h-decide" }, "Decision"));
  if (alert.status === "decided") {
    section.append(el("p", { class: "status-line" },
      alert.decision === "confirmed_fraud" ? "Confirmed fraud" : "Legitimate",
      alert.decided_by ? ` by ${alert.decided_by}` : "", ` on ${when(alert.decided_at)}`));
    if (alert.note) section.append(el("p", {}, alert.note));
    return section;
  }
  const note = el("textarea", { id: "note", maxlength: "1000", "aria-describedby": "note-help" });
  const help = el("p", { class: "fine", id: "note-help" }, "Optional. Never include card numbers or one-time codes.");
  const error = el("p", { class: "error", role: "alert" });
  const decide = (decision) => async (event) => {
    event.currentTarget.disabled = true;
    const button = event.currentTarget;
    try {
      await api(`/v1/alerts/${alert.id}/decision`, { method: "POST", body: { decision, note: note.value.trim() || null } });
      state.selected = null;
      if (phone()) {
        $("alerts").replaceChildren();
        location.hash = "#/queue";
        return;
      }
      await loadQueue(true);
      $("case").scrollIntoView({ block: "start" });
      if (!$("alerts").children.length) $("case").replaceChildren(el("p", { class: "placeholder" }, "Decision recorded. The queue is clear."));
    } catch (e) {
      error.textContent = e.message;
      button.disabled = false;
    }
  };
  section.append(el("label", { for: "note" }, "Note for the record"), help, note, error,
    el("div", { class: "row" },
      el("button", { class: "btn danger", type: "button", onclick: decide("confirmed_fraud") }, "Confirm fraud"),
      el("button", { class: "btn ghost", type: "button", onclick: decide("legitimate") }, "Mark legitimate")));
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
    ["Confirmed as fraud", decided ? `${Math.round((s.decisions.confirmed_fraud / decided) * 100)}%` : "None yet"],
  ];
  $("figures").replaceChildren(...figures.map(([k, v]) => el("div", {}, el("dt", {}, k), el("dd", {}, v))));
  drawHistogram(s.score_histogram, s.threshold);
  $("activity").hidden = state.role !== "admin";
  $("team").hidden = state.role !== "admin" || Boolean(state.me?.demo);
  if (!$("team").hidden) await renderTeam();
  if (state.role === "admin") {
    const log = await api("/v1/audit?limit=15");
    $("activity-list").replaceChildren(...(log.items.length ? log.items.map((e) => el("li", {},
      el("time", { datetime: e.created_at }, when(e.created_at)),
      el("span", {}, el("span", { class: "actor" }, e.actor), " ", (AUDIT_LABEL[e.action] || ((x) => words(x.action)))(e))))
      : [el("li", {}, "No activity yet.")]));
  }
}

function drawHistogram(bins, threshold) {
  const W = 640, H = 260, L = 36, R = 16, T = 28, B = 34;
  const max = Math.max(1, ...bins);
  const scale = (v) => (Math.sqrt(v) / Math.sqrt(max)) * (H - T - B);
  const bw = (W - L - R) / bins.length;
  const colour = (i) => ((i + 0.5) / bins.length >= threshold ? "#FF5C6C" : (i + 0.5) / bins.length >= 0.4 ? "#F2B33D" : "#3DD6B0");
  const nodes = [svg("line", { x1: L, x2: W - R, y1: H - B, y2: H - B, stroke: "#263052" })];
  bins.forEach((v, i) => {
    const h = scale(v);
    const x = L + i * bw + 4;
    nodes.push(svg("rect", { x, y: H - B - h, width: bw - 8, height: Math.max(h, v ? 2 : 0), fill: colour(i), rx: 4 }));
    if (v) nodes.push(svg("text", { x: x + (bw - 8) / 2, y: H - B - h - 7, "text-anchor": "middle" }, v.toLocaleString("en")));
  });
  for (const t of [0, 0.5, 1]) nodes.push(svg("text", { x: L + t * (W - L - R), y: H - 12, "text-anchor": "middle" }, t.toFixed(1)));
  const tx = L + threshold * (W - L - R);
  nodes.push(svg("line", { x1: tx, x2: tx, y1: T - 10, y2: H - B, stroke: "#E8ECF7", "stroke-dasharray": "4 4" }));
  nodes.push(svg("text", { x: tx + 6, y: T - 12 }, `threshold ${threshold.toFixed(2)}`));
  $("histogram").replaceChildren(...nodes);
  $("hist-desc").textContent = `Score histogram in ten bins from 0 to 1: ${bins.join(", ")} transactions. Threshold ${threshold.toFixed(2)}. Bar heights use a square-root scale.`;
}

// ---------------------------------------------------------------- team (admins)

const setupLink = (token) => `${location.origin}/app/#/setup/${token}`;

function handoff(text, token) {
  $("handoff").hidden = false;
  $("handoff-text").textContent = text;
  $("handoff-link").value = setupLink(token);
  $("handoff-copy").textContent = "Copy link";
}

async function renderTeam() {
  const people = await api("/v1/analysts");
  const rows = people.map((p) => {
    const status = !p.active ? ["off", "Deactivated"] : !p.email ? ["off", "Key only"] : p.has_password ? ["ready", "Can sign in"] : ["pending", "Invite pending"];
    const acts = el("div", { class: "acts" });
    if (p.active && p.email) {
      acts.append(el("button", { class: "btn ghost small", type: "button", onclick: (e) => resetPassword(p, e.currentTarget) },
        p.has_password ? "Reset password" : "New invite link"));
    }
    if (p.active) {
      acts.append(el("button", { class: "btn ghost small", type: "button", onclick: (e) => deactivate(p, e.currentTarget) }, "Deactivate"));
    }
    return el("li", {},
      el("div", {},
        el("span", { class: "name" }, p.name), el("span", { class: `state ${status[0]}` }, status[1]),
        el("p", { class: "meta" }, `${p.role === "admin" ? "Admin" : "Analyst"}${p.email ? `, ${p.email}` : ""}`)),
      acts);
  });
  $("members").replaceChildren(...(rows.length ? rows : [el("li", {}, el("p", { class: "meta" }, "No one yet. Invite your first analyst below."))]));
}

async function invite(e) {
  e.preventDefault();
  const form = e.currentTarget;
  const error = $("team-error");
  const name = $("inv-name").value.trim();
  const email = $("inv-email").value.trim();
  if (!name || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) { error.textContent = "Enter a name and a valid email."; return; }
  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  error.textContent = "";
  try {
    const created = await api("/v1/analysts", { method: "POST", body: { name, email, role: $("inv-role").value } });
    form.reset();
    handoff(`Invited ${created.name}. Send this link so they can choose a password:`, created.setup_token);
    await renderTeam();
  } catch (err) {
    if (err.status !== 401) error.textContent = err.message;
  } finally {
    button.disabled = false;
  }
}

async function resetPassword(person, button) {
  if (person.has_password && button.dataset.armed !== "1") {
    button.dataset.armed = "1";
    button.textContent = "Confirm reset";
    return;
  }
  button.disabled = true;
  try {
    const { setup_token } = await api(`/v1/analysts/${person.id}/reset-password`, { method: "POST" });
    handoff(`${person.name} is signed out everywhere and the old password no longer works. Send this link:`, setup_token);
    await renderTeam();
  } catch (err) {
    if (err.status !== 401) $("team-error").textContent = err.message;
    button.disabled = false;
  }
}

async function deactivate(person, button) {
  if (button.dataset.armed !== "1") {
    button.dataset.armed = "1";
    button.textContent = `Confirm: remove ${person.name}`;
    button.classList.add("danger");
    return;
  }
  button.disabled = true;
  try {
    await api(`/v1/analysts/${person.id}`, { method: "DELETE" });
    await renderTeam();
  } catch (err) {
    if (err.status !== 401) $("team-error").textContent = err.message;
    button.disabled = false;
  }
}

// ---------------------------------------------------------------- install (PWA)

let installPrompt = null;
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  installPrompt = e;
  $("install").hidden = false;
  $("sheet-install").hidden = false;
});
async function install() {
  if (!installPrompt) return;
  installPrompt.prompt();
  await installPrompt.userChoice;
  installPrompt = null;
  $("install").hidden = true;
  $("sheet-install").hidden = true;
}
window.addEventListener("appinstalled", () => { $("install").hidden = true; $("sheet-install").hidden = true; });
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => navigator.serviceWorker.register("sw.js").catch(() => {}));
}

// ---------------------------------------------------------------- start

$("signin-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const email = $("email").value.trim();
  const password = $("password").value;
  if (!email || !password) { $("signin-error").textContent = "Enter your email and password."; return; }
  signInWithPassword(email, password, e.submitter || e.currentTarget.querySelector("button[type=submit]"));
});
$("key-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const key = $("key").value.trim();
  if (!key) { $("key-error").textContent = "Enter your API key."; return; }
  startSession({ type: "key", value: key });
});
$("toggle-key").addEventListener("click", (e) => {
  const open = $("key-form").hidden;
  $("key-form").hidden = !open;
  e.currentTarget.setAttribute("aria-expanded", String(open));
  e.currentTarget.textContent = open ? "Hide API key sign-in" : "Sign in with an API key instead";
  if (open) $("key").focus();
});
$("invite-form").addEventListener("submit", invite);
$("handoff-copy").addEventListener("click", async () => {
  const input = $("handoff-link");
  try { await navigator.clipboard.writeText(input.value); $("handoff-copy").textContent = "Copied"; }
  catch { input.select(); $("handoff-copy").textContent = "Press Ctrl+C"; }
});
$("signout").addEventListener("click", () => signOut());
$("sheet-signout").addEventListener("click", () => signOut());
$("install").addEventListener("click", install);
$("sheet-install").addEventListener("click", install);
$("account-tab").addEventListener("click", () => $("account-sheet").showModal());
$("sheet-close").addEventListener("click", () => $("account-sheet").close());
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
window.addEventListener("hashchange", () => route());

const saved = loadCred();
offerDemoKey();
if (location.hash.startsWith("#/setup/")) route();
else if (saved) startSession(saved, $("signin-error"));
else show("signin");
