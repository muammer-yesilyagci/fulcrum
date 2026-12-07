"use strict";
/* Fulcrum UI - no dependencies. All text is escaped with esc().
   Language: t("Türkçe metin {degisken}", {degisken}) -> I18N.en dictionary in i18n.js (key = Turkish text).
   Turkish text coming from the server is translated with tx(). */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/* ---------- language ---------- */
// language: the user's choice, otherwise the browser language (English if not Turkish)
let LANG = (localStorage.getItem("fulcrum-lang") || (/^tr/i.test(navigator.language || "") ? "tr" : "en")) === "en" ? "en" : "tr";
const LOC = () => (LANG === "en" ? "en-GB" : "tr-TR");
function t(k, v) {
  let s = (LANG === "en" && I18N.en[k]) || k;
  if (v) s = s.replace(/\{(\w+)\}/g, (m, n) => (n in v ? v[n] : m));
  return s;
}
function tx(s) { // text coming from the server
  if (s == null || LANG !== "en") return s ?? "";
  s = String(s);
  if (I18N.en[s]) return I18N.en[s];
  for (const [re, rep] of I18N.server) if (re.test(s)) return s.replace(re, rep);
  return s;
}
function info(id) { // info text
  const x = I18N.info[id]; if (!x) return null;
  return x[LANG] || x.tr;
}

/* ---------- formatters ---------- */
const num = (n) => (n == null ? "—" : new Intl.NumberFormat(LOC()).format(Math.round(n)));
const dec = (n, d = 1) => (n == null ? "—" : Number(n).toLocaleString(LOC(), { minimumFractionDigits: d, maximumFractionDigits: d }));
const P = (n) => (n == null ? "—" : LANG === "en" ? Math.round(n) + "%" : "%" + Math.round(n));
const tok = (n) => { n = Number(n || 0); if (n >= 1e6) return dec(n / 1e6, n >= 1e7 ? 0 : 1) + "M"; if (n >= 1e3) return dec(n / 1e3, n >= 1e4 ? 0 : 1) + "K"; return String(Math.round(n)); };
const dur = (s) => {
  s = Math.max(0, Math.round(s || 0));
  if (s < 60) return s + " " + t("sn");
  if (s < 3600) return Math.floor(s / 60) + " " + t("dk") + (s % 60 ? " " + (s % 60) + " " + t("sn") : "");
  const h = Math.floor(s / 3600);
  if (h < 48) return h + " " + t("sa") + " " + Math.floor((s % 3600) / 60) + " " + t("dk");
  return Math.floor(h / 24) + " " + t("gün") + " " + (h % 24) + " " + t("sa");
};
const hm = (iso) => new Date(iso).toLocaleString(LOC(), { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });
const dateShort = (iso) => new Date(iso).toLocaleString(LOC(), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const ago = (iso) => {
  if (!iso) return t("hiç");
  const s = (Date.now() - new Date(iso)) / 1000;
  if (s < 60) return t("az önce");
  if (s < 3600) return t("{n} dk önce", { n: Math.floor(s / 60) });
  if (s < 86400) return t("{n} sa önce", { n: Math.floor(s / 3600) });
  const d = new Date(iso);
  return s < 172800 ? t("dün {t}", { t: d.toLocaleTimeString(LOC(), { hour: "2-digit", minute: "2-digit" }) }) : d.toLocaleDateString(LOC(), { day: "numeric", month: "short" });
};
const money = (x) => (x == null ? "—" : "$" + (x < 10 ? dec(x, 2) : num(x)));
const K = (n) => Math.round(n / 1024) + "K";
const weekday = (i) => new Date(2024, 0, 7 + i).toLocaleDateString(LOC(), { weekday: "long" }); // 7 Jan 2024 = Sunday

/* ---------- info cards ---------- */
const ib = (id) => (info(id) ? `<button type="button" class="ib" data-info="${id}" aria-label="${esc(t("Bilgi"))}: ${esc(info(id).title)}" aria-expanded="false">i</button>` : "");
function closeTip() { const x = $(".tip"); if (x) x.remove(); $$(".ib[aria-expanded=true]").forEach((b) => b.setAttribute("aria-expanded", "false")); }
document.addEventListener("click", (e) => {
  const b = e.target.closest(".ib");
  if (!b) { if (!e.target.closest(".tip")) closeTip(); return; }
  e.preventDefault(); e.stopPropagation();
  const open = b.getAttribute("aria-expanded") === "true";
  closeTip(); if (open) return;
  const x = info(b.dataset.info); if (!x) return;
  const tip = document.createElement("div"); tip.className = "tip"; tip.setAttribute("role", "tooltip");
  tip.innerHTML = `<strong class="tt">${esc(x.title)}</strong><div>${x.body}</div>`;
  document.body.appendChild(tip);
  const r = b.getBoundingClientRect(), w = tip.offsetWidth;
  tip.style.left = Math.max(8, Math.min(window.scrollX + r.left - 12, window.scrollX + document.documentElement.clientWidth - w - 8)) + "px";
  tip.style.top = window.scrollY + r.bottom + 8 + "px";
  b.setAttribute("aria-expanded", "true");
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeTip(); });

/* per-page info card: remembered once closed, reopened via "About this page" */
function intro(id) {
  const x = info("page-" + id); if (!x) return "";
  const hidden = localStorage.getItem("fulcrum-intro-" + id) === "0";
  return `<div data-intro="${id}">${hidden ? `<button class="intro-open" type="button" data-intro-open>ⓘ ${esc(t("Bu sayfa hakkında"))}</button>` :
    `<section class="intro" aria-label="${esc(t("Bu sayfa hakkında"))}"><span class="ic" aria-hidden="true">i</span><div class="tx"><strong class="tt">${esc(x.title)}</strong><div>${x.body}</div></div>
      <button class="btn ghost sm" type="button" data-intro-close>${esc(t("Gizle"))}</button></section>`}</div>`;
}
document.addEventListener("click", (e) => {
  const c = e.target.closest("[data-intro-close],[data-intro-open]"); if (!c) return;
  const box = c.closest("[data-intro]"); const id = box.dataset.intro;
  localStorage.setItem("fulcrum-intro-" + id, c.hasAttribute("data-intro-close") ? "0" : "1");
  box.outerHTML = intro(id);
});

/* ---------- theme ---------- */
function applyTheme() {
  const pref = localStorage.getItem("fulcrum-theme");
  const dark = pref ? pref === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  $$("[data-theme-btn]").forEach((b) => {
    b.innerHTML = dark ? '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>'
      : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>';
    b.setAttribute("aria-label", dark ? t("Açık temaya geç") : t("Koyu temaya geç"));
    b.title = b.getAttribute("aria-label");
  });
}
window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { if (!localStorage.getItem("fulcrum-theme")) applyTheme(); });
document.addEventListener("click", (e) => {
  if (e.target.closest("[data-theme-btn]")) { localStorage.setItem("fulcrum-theme", document.documentElement.dataset.theme === "dark" ? "light" : "dark"); applyTheme(); if (!$("#app").hidden) route(); }
  const lb = e.target.closest("[data-lang]");
  if (lb && lb.dataset.lang !== LANG) { LANG = lb.dataset.lang; localStorage.setItem("fulcrum-lang", LANG); applyStatic(); if (!$("#app").hidden) route(); }
});
function applyStatic() {
  document.documentElement.lang = LANG;
  $$("[data-i18n]").forEach((el) => (el.textContent = t(el.dataset.i18n)));
  $$("[data-i18n-label]").forEach((el) => el.setAttribute("aria-label", t(el.dataset.i18nLabel)));
  $$("[data-lang]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.lang === LANG));
  applyTheme();
}

/* ---------- api ---------- */
let timers = [];
const every = (ms, fn) => { fn(); timers.push(setInterval(fn, ms)); };
const clearTimers = () => { timers.forEach(clearInterval); timers = []; };

async function api(method, path, body) {
  const opt = { method, headers: { "X-Panel": "1" }, credentials: "same-origin" };
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  const r = await fetch(path, opt);
  if (r.status === 401 && path !== "/api/login") { showLogin(); throw new Error(t("Oturum süresi doldu")); }
  let data = null;
  try { data = await r.json(); } catch (e) { /* empty body */ }
  if (!r.ok) throw new Error(tx((data && data.detail) || ("Hata " + r.status)));
  return data;
}
const get = (p) => api("GET", p);
const post = (p, b) => api("POST", p, b || {});

function toast(msg, bad) {
  const x = $("#toast"); x.textContent = msg; x.className = "toast" + (bad ? " bad" : ""); x.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => (x.hidden = true), bad ? 6000 : 3000);
}

/* confirm dialog: body is HTML (caller uses esc()); returns the values if there are form fields */
function ask(title, bodyHtml, okLabel, danger = false) {
  const d = $("#dlg");
  $("#dlg-title").textContent = title;
  $("#dlg-body").innerHTML = bodyHtml;
  const ok = $("#dlg-ok"); ok.textContent = okLabel || t("Tamam"); ok.className = "btn " + (danger ? "danger-fill" : "primary");
  return new Promise((res) => {
    d.onclose = () => {
      if (d.returnValue !== "ok") return res(null);
      const vals = {}; $$("input,textarea,select", d).forEach((i) => (vals[i.name] = i.type === "checkbox" ? i.checked : i.value));
      res(vals);
    };
    d.returnValue = ""; d.showModal();
    const first = $("#dlg-body input"); if (first) first.focus();
  });
}
async function act(fn, okMsg) {
  try { const r = await fn(); if (okMsg) toast(okMsg); return r; } catch (e) { toast(e.message, true); return null; }
}

/* model picker (invite, key, user): not shown at all if there is only one model */
let MODELS = [];
function modelChecks(selected, all = MODELS) {
  if (all.length < 2) return "";
  const on = (m) => !selected || allModels(selected) || selected.includes(m);
  return `<fieldset class="mchk"><legend>${esc(t("Kullanabileceği modeller"))}${ib("models-allowed")}</legend>${all.map((m) => `<label class="inline"><input type="checkbox" name="m:${esc(m)}" data-model="${esc(m)}" ${on(m) ? "checked" : ""}>${esc(m)}</label>`).join("")}</fieldset>`;
}
const pickedModels = (v) => (MODELS.length < 2 ? undefined : MODELS.filter((m) => v["m:" + m]));
function needModel(ms) { if (ms && !ms.length) { toast(t("En az bir model seçin"), true); return true; } return false; }

/* ---------- login ---------- */
function showLogin() { clearTimers(); $("#app").hidden = true; $("#login").hidden = false; $("#login-form [name=user]").focus(); }
$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  try { await post("/api/login", { user: f.get("user"), password: f.get("password") }); e.target.reset(); $("#login-err").textContent = ""; boot(); }
  catch (err) { $("#login-err").textContent = err.message; }
});
$("#logout").addEventListener("click", async () => { await post("/api/logout"); showLogin(); });

async function boot() {
  applyStatic();
  try { const me = await get("/api/me"); $("#ver").textContent = "v" + me.version; pageVer = me.version; MODELS = me.models || []; }
  catch (e) { return; }
  $("#login").hidden = true; $("#app").hidden = false;
  route();
}
window.addEventListener("hashchange", route);

const VIEWS = { canli: viewLive, kullanim: viewUsage, kullanicilar: viewUsers, servisler: viewServices, model: viewModel, test: viewTest, rapor: viewReport };
function route() {
  if ($("#app").hidden) return;
  clearTimers(); closeTip();
  const name = (location.hash.slice(1) || "canli").split("/")[0];
  const fn = VIEWS[name] || viewLive;
  $$("#nav a").forEach((a) => a.classList.toggle("on", a.getAttribute("href") === "#" + (name === "model" ? "servisler" : name)));
  $("#view").innerHTML = `<p class="empty">${esc(t("Yükleniyor…"))}</p>`;
  fn($("#view"));
  updateHealth();
}

/* Top-right status: refreshed from the same source every 2 s on the live page, every 5 s on other pages; if data stops, the stale status is not shown */
let liveAt = 0, pageVer = null;
const idleUi = () => !$(".tip") && !$("dialog[open]") && !/^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement || {}).tagName || "");
function showHealth(l) {
  liveAt = Date.now();
  if (l.version && pageVer && l.version !== pageVer && idleUi() && !location.hash.startsWith("#test")) return location.reload(); // screens left open switch to the new version on their own
  const tp = l.gpu && l.gpu.temp, why = [];
  (l.alerts || []).forEach((a) => why.push(t("Slot #{n} takılmış olabilir", { n: a.slot + 1 })));
  (l.remote || []).filter((r) => !r.up).forEach((r) => why.push(t("{m} şu an kapalı", { m: r.name })));
  if (tp && tp >= l.gpu_temp_warn) why.push(t("GPU sıcaklığı yüksek: {n}°C", { n: Math.round(tp) }));
  if (!l.ollama_ok) setHealth("bad", t("Model erişilemiyor"), "");
  else if (why.length) setHealth("warn", t("Dikkat gerekiyor"), why.join(" · "));
  else setHealth("", t("Sistem sağlıklı"), "");
}
function setHealth(cls, text, title) { const h = $("#health"); h.className = "health " + cls; h.lastChild.textContent = text; h.title = title; }
async function updateHealth() {
  try { showHealth(await get("/api/live")); }
  catch (e) { if (Date.now() - liveAt > 15000) setHealth("bad", t("Panele ulaşılamıyor"), e.message); }
}
setInterval(() => { if (!$("#app").hidden && Date.now() - liveAt > 4500) updateHealth(); }, 5000);

/* ================= LIVE STATUS ================= */
function viewLive(root) {
  root.innerHTML = `
    <div id="alerts"></div>
    ${intro("live")}
    <section class="card" id="models-card" aria-label="${esc(t("Modeller"))}" hidden><h2>${esc(t("Modeller"))}${ib("models-live")}</h2><div id="models" role="tablist"></div></section>
    <section class="hero" aria-label="${esc(t("Özet"))}">
      <div style="flex:1 1 360px;display:flex;flex-direction:column;gap:6px">
        <span class="sub" style="font-weight:600">${esc(t("Şu an"))}</span>
        <h1 id="headline">…</h1>
        <span class="sub" id="subline"></span>
      </div>
      <div class="grid4" id="kpis"></div>
    </section>
    <section class="card" aria-label="${esc(t("Son 1 saat"))}">
      <div class="head-row"><h2>${esc(t("Son 1 saat"))}<span class="mute h-sub" id="ch-model"></span>${ib("chart")}</h2>
        <div class="legend" id="ch-legend"></div></div>
      <div id="chart"></div><div class="ch-read" id="ch-read"></div>
    </section>
    <div class="row">
      <section class="card" style="flex:3 1 560px" id="slots-card"><h2><span id="sl-title">${esc(t("Slotlar"))}</span><span class="mute h-sub" id="sl-model"></span><span id="sl-ib">${ib("slots")}</span></h2><div id="slots"></div></section>
      <section class="card" style="flex:2 1 340px" aria-label="${esc(t("Aktif ve servisler"))}">
        <h2>${esc(t("Son 5 dakikada aktif"))}${ib("active")}</h2><div class="chips" id="active"><span class="empty">…</span></div>
        <div id="side-local"><h2 style="margin:14px 0 4px">${esc(t("Servisler"))}</h2><div id="svcs"></div></div><div id="side-remote" hidden></div>
      </section>
    </div>
    <section class="card" aria-label="${esc(t("Son istekler"))}"><div class="head-row"><h2>${esc(t("Son istekler"))}<span class="mute h-sub" id="rc-model"></span>${ib("recent")}</h2><a href="#kullanim">${esc(t("Kullanım"))} →</a></div>
      <div class="scroll"><table><thead><tr><th>${esc(t("Tarih ve saat"))}</th><th>${esc(t("Kullanıcı"))}</th><th>${esc(t("Araç"))}</th><th>${esc(t("Model"))}</th><th class="r">${esc(t("Giriş"))}</th><th class="r">${esc(t("Çıkış"))}</th><th class="r">${esc(t("Süre"))}</th><th>${esc(t("Durum"))}</th></tr></thead><tbody id="recent"></tbody></table></div></section>`;
  every(2000, async () => { try { const l = await get("/api/live"); showHealth(l); renderLive(l); } catch (e) { /* temporary */ } });
  every(10000, async () => { try { await loadExtra(); } catch (e) { /* temporary */ } });
}
async function loadExtra() {
  const m = liveModel, d = await get("/api/live/extra" + (m ? "?model=" + encodeURIComponent(m) : ""));
  if (m === liveModel) renderLiveExtra(d); // if another model was selected in the meantime, don't show the old response
}

/* model watched on the live page: chosen from the top card when there are multiple models, remembered in the browser */
let liveModel = localStorage.getItem("fulcrum-live-model") || "";
let liveLast = null;
function selectLive(name) {
  liveModel = name; localStorage.setItem("fulcrum-live-model", name); chartHover = null;
  if ($("#active")) { $("#active").innerHTML = '<span class="empty">…</span>'; $("#recent").innerHTML = `<tr><td colspan="8" class="empty">…</td></tr>`; }
  if (liveLast) renderLive(liveLast);
  loadExtra().catch(() => {});
}
function setKpis(key, vals) {
  const box = $("#kpis");
  if (box.dataset.k !== key) { box.dataset.k = key; box.innerHTML = vals.map(([id, a]) => `<div class="kpi"><span class="l">${esc(a)}${ib(id)}</span><span class="v"></span><span class="s"></span></div>`).join(""); closeTip(); }
  $$("#kpis .kpi").forEach((el, i) => { const [, , b, c, bad] = vals[i]; el.querySelector(".v").textContent = b; el.querySelector(".s").textContent = c; el.querySelector(".v").style.color = bad ? "var(--bad)" : ""; });
}

function renderLive(l) {
  if (!$("#kpis")) return;
  liveLast = l;
  const rem = l.remote || [];
  // fall back to local if the selected model was removed from the list or only one model is left
  if (!rem.length) liveModel = "";
  else if (!liveModel || (liveModel !== l.model && !rem.some((r) => r.name === liveModel))) liveModel = l.model;
  const remSel = rem.find((r) => r.name === liveModel);
  const g = l.gpu || {};
  const cfg = l.config || {};
  const nSlots = (l.slots || []).length || cfg.slots || 0;
  const queue = l.queue || 0;
  if (!remSel) {
  let head;
  if (!l.ollama_ok) head = t("Model şu an <em>erişilemiyor.</em>");
  else if (!l.busy) head = esc(t("Sunucu boşta, tüm slotlar hazır."));
  else head = t("{n} istek işleniyor,", { n: l.busy }) + "<br>" + (queue ? `<em>${esc(t("{n} istek sırada.", { n: queue }))}</em>` : esc(t("sırada bekleyen yok.")));
  $("#headline").innerHTML = head;
  $("#subline").textContent = `${l.job && l.job.state === "running" ? "⏳ " + tx(l.job.step) + " · " : ""}${l.model || ""} · ${t("dolu slot")} ${l.busy || 0} / ${nSlots} · ${cfg.slots} × ${K(cfg.ctx || 0)} ${t("bağlam")} · ${new Date(l.ts * 1000).toLocaleTimeString(LOC())}`;
  }
  const tempWarn = g.temp != null && g.temp >= l.gpu_temp_warn;
  // KPIs refresh every 2 s; update only the values so an open info tooltip doesn't disappear
  if (!remSel) setKpis("local", [
    ["gpu", t("GPU"), g.util != null ? P(g.util) : "—", g.power != null ? Math.round(g.power) + " W" : ""],
    ["vram", t("Bellek"), g.mem_used_gb != null ? dec(g.mem_used_gb) : "—", "/ " + (g.mem_total_gb || 48) + " GB"],
    ["temp", t("Sıcaklık"), g.temp != null ? Math.round(g.temp) + "°" : "—", t("uyarı {n}°", { n: l.gpu_temp_warn }), tempWarn],
    ["tps", t("Üretim"), Math.round(l.tok_s || 0), t("tok/sn")],
  ]);

  // alerts
  const al = (l.alerts || []).map((a) => `
    <section class="alert" aria-label="${esc(t("Uyarı"))}">
      <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true"><path d="M11 3 L20 19 H2 Z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M11 9v5M11 16.5v.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
      <div style="flex:1 1 420px"><b>${esc(t("Slot #{n} takılmış olabilir", { n: a.slot + 1 }))}${ib("stuck")}</b>
        <span>${esc(t("{d} süredir bu isteği işliyor, {o} token üretti ({i} token girdi).", { d: dur(a.age_s), o: num(a.decoded), i: num(a.n_prompt) }))}
        ${esc(a.reasons.includes("tokens") ? t("Çok uzun cevap üretiyor; düşünme döngüsüne girmiş olabilir.") : t("Normalden uzun sürüyor."))}</span></div>
      <a class="btn danger-fill" href="#servisler">${esc(t("Ollama'yı yeniden başlat…"))}</a>
      <button class="btn" data-dismiss="${a.slot}|${esc(a.task)}" type="button">${esc(t("Yok say"))}</button>
    </section>`).join("");
  const warnTemp = tempWarn ? `<section class="alert"><div><b>${esc(t("GPU sıcaklığı yüksek: {n}°C", { n: Math.round(g.temp) }))}</b><span>${esc(t("Sunucu odası soğutmasını ve fanları kontrol edin."))}</span></div></section>` : "";
  const err = !l.ollama_ok ? `<section class="alert"><div><b>${esc(t("Modelden veri alınamıyor"))}</b><span>${esc(tx(l.error || ""))}</span></div><a class="btn" href="#servisler">${esc(t("Servisler"))} →</a></section>` : "";
  const down = rem.filter((r) => !r.up).map((r) => `<section class="alert warn"><div><b>${esc(t("{m} şu an kapalı", { m: r.name }))}</b><span>${esc(t("{h} adresindeki model cevap vermiyor; bu modeli kullananlar hata alır. Diğer modeller etkilenmez.", { h: r.host }))}</span></div></section>`).join("");
  const html = err + warnTemp + al + down;
  if ($("#alerts").dataset.h !== html) { $("#alerts").innerHTML = html; $("#alerts").dataset.h = html; }
  $$("[data-dismiss]").forEach((b) => b.onclick = async () => { const [slot, task] = b.dataset.dismiss.split("|"); await act(() => post("/api/live/dismiss", { slot: +slot, task: isNaN(task) ? task : +task })); });

  renderModels(l, rem, nSlots);
  $("#side-local").hidden = !!remSel; $("#side-remote").hidden = !remSel;
  const ttl = remSel ? t("İstekler") : t("Slotlar");
  if ($("#sl-title").textContent !== ttl) { $("#sl-title").textContent = ttl; $("#sl-ib").innerHTML = ib(remSel ? "r-reqs" : "slots"); }
  if (remSel) return renderRemote(remSel);
  drawChart(l.minutes || [], nSlots, false);

  $("#slots").innerHTML = (l.slots || []).map((s) => {
    let who, det, cls, state, fill;
    const ctxPct = s.n_ctx ? Math.min(100, Math.round(100 * (s.n_prompt + s.decoded) / s.n_ctx)) : 0;
    if (!s.busy) { who = t("Boş"); det = t("Yeni istek bekliyor"); cls = ""; state = t("Boşta"); fill = 0; }
    else if (s.stuck) { who = t("{d} · {n} token üretildi", { d: dur(s.age_s), n: num(s.decoded) }); det = t("{n} token girdi · bağlamın {p} kadarı", { n: num(s.n_prompt), p: P(ctxPct) }); cls = "bad"; state = t("Takılmış olabilir"); fill = ctxPct; }
    else if (s.phase === "reading") { who = t("Girdiyi okuyor · {p}", { p: P(s.read_pct) }); det = `${num(Math.round(s.n_prompt * s.read_pct / 100))} / ${num(s.n_prompt)} token`; cls = "warn"; state = t("Okuyor"); fill = s.read_pct; }
    else { who = t("Cevap yazıyor · {n} token üretildi", { n: num(s.decoded) }); det = t("{n} token girdi · bağlamın {p} kadarı", { n: num(s.n_prompt), p: P(ctxPct) }) + " · " + dur(s.age_s || 0); cls = "acc"; state = t("Üretiyor"); fill = ctxPct; }
    const color = cls === "bad" ? "var(--bad)" : cls === "warn" ? "var(--warn)" : "var(--accent)";
    return `<div class="slot"><span class="mono mute">#${s.id + 1}</span><div style="min-width:0"><div class="who">${esc(who)}</div><div class="det">${esc(det)}</div></div>
      <div class="bar"><i style="width:${fill}%;background:${color}"></i></div><span class="pill ${cls}" style="justify-self:end">${esc(state)}</span></div>`;
  }).join("") || `<p class="empty">${esc(t("Slot bilgisi alınamadı."))}</p>`;
}

/* one row per model when there are multiple models */
function renderModels(l, rem, nSlots) {
  const card = $("#models-card"); if (!card) return;
  card.hidden = !rem.length;
  ["ch", "sl", "rc"].forEach((k) => ($(`#${k}-model`).textContent = rem.length ? " · " + liveModel : ""));
  if (!rem.length) return;
  const rows = [{ name: l.model, where: t("bu sunucu"), up: l.ollama_ok, running: l.busy || 0, max: nSlots, queue: l.queue || 0, tok_s: l.tok_s, ctx: (l.config || {}).ctx, metrics: true },
    ...rem.map((r) => ({ ...r, where: r.host }))];
  const html = rows.map((r) => {
    const full = r.max && r.running >= r.max;
    const st = !r.up ? [t("Kapalı"), "bad"] : !r.metrics ? [t("Açık"), "good"] : r.running ? (full ? [t("Dolu"), "warn"] : [t("Çalışıyor"), "acc"]) : [t("Boşta"), "good"];
    const load = !r.up ? "—" : !r.metrics ? t("yük bilgisi yok") : (r.max ? t("{a} / {b} istek", { a: r.running, b: r.max }) : t("{a} istek", { a: r.running })) + (r.queue ? " · " + t("{n} sırada", { n: r.queue }) : "");
    const on = r.name === liveModel;
    return `<button type="button" role="tab" class="mrow${on ? " on" : ""}" aria-selected="${on}" data-lm="${esc(r.name)}"><div class="mn"><div class="who">${esc(r.name)}</div><div class="det">${esc(r.where)}${r.ctx ? " · " + K(r.ctx) + " " + esc(t("bağlam")) : ""}</div></div>
      <div class="bar"><i style="width:${r.up && r.max ? Math.min(100, (100 * r.running) / r.max) : 0}%;background:${full ? "var(--warn)" : "var(--accent)"}"></i></div>
      <span class="ml">${esc(load)}</span><span class="mt mono">${r.up && r.tok_s != null ? Math.round(r.tok_s) + " " + esc(t("tok/sn")) : "—"}</span>
      <span class="pill ${st[1]}">${esc(st[0])}</span></button>`;
  }).join("");
  const box = $("#models");
  if (box.dataset.h === html) return; // leave it alone if unchanged (so focus and clicks aren't lost)
  const foc = document.activeElement && box.contains(document.activeElement) ? document.activeElement.dataset.lm : null;
  box.dataset.h = html; box.innerHTML = html;
  if (foc) { const b = $$("[data-lm]", box).find((x) => x.dataset.lm === foc); if (b) b.focus({ preventScroll: true }); } // don't let the page scroll up when focus is restored
}
document.addEventListener("click", (e) => { const b = e.target.closest("[data-lm]"); if (b && b.dataset.lm !== liveModel) selectLive(b.dataset.lm); });

/* screen for a model running on another machine */
function renderRemote(r) {
  const busy = r.running || 0, q = r.queue || 0;
  $("#headline").innerHTML = !r.up ? t("Model şu an <em>erişilemiyor.</em>") : !r.metrics ? esc(t("Model açık, yük bilgisi vermiyor.")) : !busy ? esc(t("Model boşta, istek bekliyor."))
    : t("{n} istek işleniyor,", { n: busy }) + "<br>" + (q ? `<em>${esc(t("{n} istek sırada.", { n: q }))}</em>` : esc(t("sırada bekleyen yok.")));
  $("#subline").textContent = [r.name, r.max ? t("{a} / {b} istek", { a: busy, b: r.max }) : "", r.ctx ? K(r.ctx) + " " + t("bağlam") : "", new Date(r.checked * 1000).toLocaleTimeString(LOC())].filter(Boolean).join(" · ");
  setKpis("remote:" + r.name, [
    ["r-kv", t("Bağlam belleği"), r.kv != null ? P(100 * r.kv) : "—", t("dolu"), r.kv >= 0.95],
    ["r-hit", t("Önbellek"), r.hit_pct != null ? P(r.hit_pct) : "—", t("isabet, son 10 dk")],
    ["r-ttft", t("İlk cevap"), r.ttft != null ? dec(r.ttft) + " " + t("sn") : "—", t("ortalama, son 10 dk")],
    ["r-tps", t("Üretim"), r.tok_s != null ? num(r.tok_s) : "—", t("tok/sn")],
  ]);
  drawChart(r.minutes || [], r.max || 0, true);
  // the engine doesn't show requests individually; busy / free slot counts and total throughput
  const n = Math.max(r.max || 0, busy);
  $("#slots").innerHTML = !r.up ? `<p class="empty">${esc(t("Modelden veri alınamıyor"))}</p>` : !r.metrics ? `<p class="empty">${esc(t("yük bilgisi yok"))}</p>` : `
    <div class="cells">${Array.from({ length: n }, (_, i) => `<div class="cell ${i < busy ? "on" : ""}"><span class="mono">#${i + 1}</span><b>${esc(i < busy ? t("İşleniyor") : t("Boş"))}</b></div>`).join("")}${q ? `<div class="cell wait"><span class="mono">+${q}</span><b>${esc(t("Sırada"))}</b></div>` : ""}</div>
    <div class="kv"><span class="mute">${esc(t("Cevap yazma"))}</span><b class="mono">${r.tok_s != null ? num(r.tok_s) + " " + esc(t("tok/sn")) : "—"}</b></div>
    <div class="kv"><span class="mute">${esc(t("Girdi okuma"))}</span><b class="mono">${r.read_s != null ? num(r.read_s) + " " + esc(t("tok/sn")) : "—"}</b></div>`;
  const av = r.uptime_24h == null ? "—" : (LANG === "en" ? dec(r.uptime_24h) + "%" : "%" + dec(r.uptime_24h)) + (r.watched_h < 24 ? " · " + t("{n} saattir izleniyor", { n: dec(r.watched_h) }) : "");
  $("#side-remote").innerHTML = `<h2 style="margin:14px 0 4px">${esc(t("Bağlantı"))}${ib("r-conn")}</h2>
    <div class="kv"><span class="mute">${esc(t("Durum"))}</span><b style="color:${r.up ? "var(--good-ink)" : "var(--bad)"}">${esc(r.up ? t("Açık") : t("Kapalı"))}</b></div>
    <div class="kv"><span class="mute">${esc(t("Makine"))}</span><b class="mono">${esc(r.host)}</b></div>
    <div class="kv"><span class="mute">${esc(t("Motor"))}</span><b>${esc(r.engine || "—")}</b></div>
    <div class="kv"><span class="mute">${esc(t("Aynı anda en fazla"))}</span><b class="mono">${r.max ?? "—"}</b></div>
    <div class="kv"><span class="mute">${esc(t("Erişilebilirlik (24 saat)"))}</span><b class="mono">${esc(av)}</b></div>`;
}

/* last 1 hour: per-minute averages, line chart. Left axis is slot count (busy slots, queue), right axis is GPU %.
   Series are toggled from the legend; hovering shows all values for that minute in the bottom row. */
const CH_SERIES = [
  { id: "slot", label: "Dolu slot", color: "var(--accent)" },
  { id: "queue", label: "Sırada bekleyen", color: "var(--warn)" },
  { id: "gpu", label: "GPU kullanımı", color: "var(--c-gpu)" },
];
const CH_REMOTE = [
  { id: "slot", label: "İşlenen istek", color: "var(--accent)" },
  { id: "queue", label: "Sırada bekleyen", color: "var(--warn)" },
  { id: "gpu", label: "Üretim hızı", color: "var(--c-gpu)" },
];
let chartOn = (() => { try { return Object.assign({ slot: true, queue: true, gpu: true }, JSON.parse(localStorage.getItem("fulcrum-chart") || "{}")); } catch (e) { return { slot: true, queue: true, gpu: true }; } })();
let chartHover = null; // hovered minute (how many minutes ago)
let chartLast = null;
function drawChart(rows, nSlots, remote) {
  const box = $("#chart"); if (!box) return;
  chartLast = [rows, nSlots, remote];
  const lg = $("#ch-legend");
  const kind = remote ? "remote" : "local";
  if (lg && lg.dataset.ok !== kind) {
    lg.dataset.ok = kind;
    lg.innerHTML = (remote ? CH_REMOTE : CH_SERIES).map((x) => `<button type="button" class="lg-btn" data-s="${x.id}" aria-pressed="${!!chartOn[x.id]}"><i style="background:${x.color}"></i>${esc(t(x.label))}</button>`).join("") +
      `<span class="lg-static"><i class="dash"></i>${esc(t("Kapasite"))}</span>`;
    lg.onclick = (e) => { const b = e.target.closest("[data-s]"); if (!b) return; chartOn[b.dataset.s] = !chartOn[b.dataset.s]; b.setAttribute("aria-pressed", chartOn[b.dataset.s]); localStorage.setItem("fulcrum-chart", JSON.stringify(chartOn)); drawChart(...chartLast); };
  }
  const nowM = Math.floor(Date.now() / 60000) * 60;
  const by = new Map(rows.map((r) => [r[0], r]));
  const cols = []; for (let i = 59; i >= 0; i--) { const ts = nowM - i * 60; cols.push({ ts, ago: i, r: by.get(ts) }); }
  const top = Math.max(nSlots || 1, ...rows.map((r) => Math.max(r[1], chartOn.queue ? r[3] : 0)));
  const W = 600, H = 200, X = (i) => (i + 0.5) * (W / 60);
  const rv = (r) => (remote ? r[6] : r[5]) || 0; // right axis: GPU % locally, generation tok/s remotely
  const peakR = Math.max(0, ...rows.map(rv)), pow = 10 ** Math.floor(Math.log10(Math.max(peakR, 10)));
  const topR = remote ? [1, 2, 5, 10].map((k) => k * pow).find((v) => v >= peakR) : 100;
  const yL = (v) => H - (v / top) * (H - 6) - 1, yR = (p) => H - (p / topR) * (H - 6) - 1;
  // grid: whole numbers on the left axis
  const step = top <= 8 ? 1 : top <= 16 ? 2 : 4;
  const ticks = []; for (let v = 0; v <= top; v += step) ticks.push(v);
  let g = ticks.map((v) => `<line x1="0" x2="${W}" y1="${yL(v)}" y2="${yL(v)}" style="stroke:var(--grid)" vector-effect="non-scaling-stroke"/>`).join("");
  if (nSlots) g += `<line x1="0" x2="${W}" y1="${yL(nSlots)}" y2="${yL(nSlots)}" style="stroke:var(--ink2)" stroke-width="1.2" stroke-dasharray="5 4" vector-effect="non-scaling-stroke"/>`;
  // minutes with no data / model offline
  cols.forEach((c, i) => {
    const x0 = i * (W / 60);
    if (!c.r) g += `<rect x="${x0}" y="0" width="${W / 60}" height="${H}" style="fill:var(--line2)" fill-opacity=".7"/>`;
    else if (!c.r[4]) g += `<rect x="${x0}" y="0" width="${W / 60}" height="${H}" style="fill:var(--bad-soft)"/>`;
  });
  // lines broken at data gaps
  const segs = (val, y) => { const out = []; let cur = []; cols.forEach((c, i) => { if (c.r && c.r[4]) cur.push([X(i), y(val(c.r))]); else if (cur.length) { out.push(cur); cur = []; } }); if (cur.length) out.push(cur); return out; };
  const line = (pts, color, w) => pts.map((p) => p.length === 1 ? `<line x1="${p[0][0] - 2}" x2="${p[0][0] + 2}" y1="${p[0][1]}" y2="${p[0][1]}" style="stroke:${color}" stroke-width="${w}" stroke-linecap="round" vector-effect="non-scaling-stroke"/>`
    : `<polyline fill="none" points="${p.map((q) => q[0].toFixed(1) + "," + q[1].toFixed(1)).join(" ")}" style="stroke:${color}" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>`).join("");
  const area = (pts, color) => pts.filter((p) => p.length > 1).map((p) => `<path d="M${p[0][0]},${H} L${p.map((q) => q[0].toFixed(1) + "," + q[1].toFixed(1)).join(" L")} L${p[p.length - 1][0]},${H} Z" style="fill:${color}" fill-opacity=".12"/>`).join("");
  let lines = "";
  if (chartOn.gpu) lines += line(segs(rv, yR), "var(--c-gpu)", 1.8);
  if (chartOn.slot) { const p = segs((r) => r[1], yL); lines += area(p, "var(--accent)") + line(p, "var(--accent)", 2.6); }
  if (chartOn.queue) { // only moments with a queue (plus before/after) are drawn; a constant zero line is noise
    const qs = segs((r) => r[3], yL).map((p) => p.filter((q, k) => q[1] < yL(0) - 0.5 || (p[k - 1] && p[k - 1][1] < yL(0) - 0.5) || (p[k + 1] && p[k + 1][1] < yL(0) - 0.5)))
      .flatMap((p) => { const out = []; let cur = []; p.forEach((q, k) => { if (k && q[0] - p[k - 1][0] > W / 60 + 0.1) { out.push(cur); cur = []; } cur.push(q); }); if (cur.length) out.push(cur); return out; })
      .filter((p) => p.length);
    lines += line(qs, "var(--warn)", 2.4);
  }
  const hov = chartHover != null ? `<div class="ch-cursor" style="left:${(100 * (59 - chartHover + 0.5)) / 60}%"></div>` : "";
  const tm = (ts) => new Date(ts * 1000).toLocaleTimeString(LOC(), { hour: "2-digit", minute: "2-digit" });
  const xl = [0, 10, 20, 30, 40, 50].map((i) => `<span style="left:${(100 * (i + 0.5)) / 60}%">${tm(cols[i].ts)}</span>`).join("") + `<span style="left:100%">${esc(t("şimdi"))}</span>`;
  const ylL = ticks.map((v) => `<span style="top:${(100 * yL(v)) / H}%">${v}</span>`).join("");
  const ylR = chartOn.gpu ? [0, topR / 2, topR].map((p) => `<span style="top:${(100 * yR(p)) / H}%">${remote ? num(p) : P(p)}</span>`).join("") : "";
  box.innerHTML = `<div class="ch"><div class="ch-y" aria-hidden="true">${ylL}</div><div class="ch-plot">
    <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${esc(remote ? t("Son bir saatte dakika başına işlenen istek, sıradaki istek ve üretim hızı") : t("Son bir saatte dakika başına dolu slot, sıradaki istek ve GPU kullanımı"))}">${g}${lines}</svg>${hov}
    <div class="ch-x" aria-hidden="true">${xl}</div></div><div class="ch-y ch-yr" aria-hidden="true">${ylR}</div></div>
    <div class="ch-axes mute"><span>← ${esc(remote ? t("istek") : t("slot"))}</span>${chartOn.gpu ? `<span>${esc(remote ? t("tok/sn") : t("GPU %"))} →</span>` : ""}</div>`;
  // bottom row: summary or the hovered minute
  const el = $("#ch-read");
  if (el) {
    const c = chartHover != null && cols.find((x) => x.ago === chartHover);
    if (c) {
      const r = c.r;
      el.innerHTML = !r ? `<b>${tm(c.ts)}</b> · ${esc(t("veri yok (panel o sırada çalışmıyordu)"))}`
        : !r[4] ? `<b>${tm(c.ts)}</b> · ${esc(t("model erişilemiyordu"))}`
        : `<b>${tm(c.ts)}</b> · ${esc(remote ? t("ortalama {a} istek, en yoğun anda {m}", { a: dec(r[1]), m: r[2] }) : t("ortalama {a} / {n} slot dolu, en yoğun anda {m}", { a: dec(r[1]), n: nSlots, m: r[2] }))} · ${esc(r[3] ? t("sırada en fazla {q} istek", { q: r[3] }) : t("sıra yok"))}${remote ? "" : " · GPU " + P(r[5])} · ${dec(r[6])} ${esc(t("tok/sn"))}`;
    } else {
      const have = rows.filter((r) => r[4]);
      if (!have.length) el.textContent = t("Veri toplanıyor…");
      else {
        const avg = have.reduce((a, r) => a + r[1], 0) / have.length;
        const gavg = have.reduce((a, r) => a + (r[5] || 0), 0) / have.length;
        const peak = have.reduce((a, r) => (r[2] > a[2] ? r : a), have[0]);
        const qmin = have.filter((r) => r[3] > 0);
        const qmax = Math.max(0, ...have.map((r) => r[3]));
        el.innerHTML = (remote ? esc(t("Ortalama {a} istek", { a: dec(avg) })) : esc(t("Ortalama {a} / {n} slot dolu", { a: dec(avg), n: nSlots })) + " · GPU " + esc(t("ortalama {p}", { p: P(gavg) }))) + " · " +
          (peak[2] ? esc(remote ? t("en yoğun an {t}: {m} istek", { t: tm(peak[0]), m: peak[2] }) : t("en yoğun an {t}: {m} slot", { t: tm(peak[0]), m: peak[2] })) : esc(t("hiç istek yok"))) + " · " +
          (qmin.length ? `<span style="color:var(--warn-ink)">${esc(t("{k} dakikada sıra oluştu (en fazla {q} istek)", { k: qmin.length, q: qmax }))}</span>` : esc(t("sıra oluşmadı"))) +
          ` <span class="mute">· ${esc(t("ayrıntı için grafiğin üzerine gelin"))}</span>`;
      }
    }
  }
  const plot = $(".ch-plot", box);
  plot.onmousemove = (e) => { const rc = plot.getBoundingClientRect(); const i = Math.max(0, Math.min(59, Math.floor(((e.clientX - rc.left) / rc.width) * 60))); const ago = 59 - i; if (ago !== chartHover) { chartHover = ago; drawChart(...chartLast); } };
  plot.onmouseleave = () => { chartHover = null; drawChart(...chartLast); };
}

function renderLiveExtra(x) {
  const a = $("#active"); if (!a) return;
  a.innerHTML = x.db_error ? `<span class="err">${esc(tx(x.db_error))}</span>` :
    ((x.active || []).map((p) => `<span class="pill acc">${esc(tx(p.name))} · ${esc(tx(p.tool))}</span>`).join("") || `<span class="empty">${esc(t("Son 5 dakikada istek yok."))}</span>`);
  $("#svcs").innerHTML = (x.services || []).map((s) => {
    const ok = s.status === "running" && (!s.health || s.health === "healthy");
    return `<div class="svc"><span class="dot" style="background:${ok ? "var(--good)" : "var(--bad)"}"></span><div style="flex:1"><div class="nm">${esc(svcName(s.name))}</div><div class="mute" style="font-size:12px">${esc(s.status === "running" ? t("çalışıyor") + " · " + dur(s.uptime_s) : s.status)}</div></div></div>`;
  }).join("");
  $("#recent").innerHTML = (x.recent || []).map((r) => `<tr><td class="mono mute" style="white-space:nowrap">${hm(r.t)}</td><td>${esc(tx(r.name))}${r.ip ? `<div class="rsub">${esc([r.host, r.ip].filter(Boolean).join(" · "))}${r.guess ? ` · ${esc(t("muhtemelen {e}", { e: r.guess }))}` : ""}</div>` : ""}</td><td class="mute">${esc(tx(r.tool))}</td><td class="mute">${esc(r.model || "—")}</td>
    <td class="r mono">${tok(r.pin)}</td><td class="r mono">${tok(r.pout)}</td><td class="r mono">${r.ms != null ? dur(r.ms / 1000) : "—"}</td>
    <td>${r.status === "success" ? `<span class="pill">${esc(t("Tamam"))}</span>` : `<span class="pill ${r.limited ? "warn" : "bad"}" title="${esc(r.err)}">${esc(r.limited ? t("Limit") : t("Hata"))}</span>${r.reason ? `<div class="rsub">${esc(tx(r.reason))}</div>` : ""}`}</td></tr>`).join("") || `<tr><td colspan="8" class="empty">${esc(t("Henüz istek yok."))}</td></tr>`;
}
const svcName = (n) => ({ ollama: t("Ollama (model)"), litellm: t("LiteLLM (API)"), "litellm-db": "PostgreSQL", "open-webui": "Open WebUI" }[n] || n);

/* ================= USAGE ================= */
let usagePeriod = "7d", usageModel = "";
function viewUsage(root) {
  root.innerHTML = `
    <div class="head"><div><h1>${esc(t("Kullanım"))}</h1><span class="sub">${esc(t("Kim, ne zaman, ne kadar kullandı"))}</span></div>
      <div style="display:flex;gap:10px;flex-wrap:wrap">${MODELS.length > 1 ? `<div class="seg" role="group" aria-label="${esc(t("Model"))}" id="umodel">${["", ...MODELS].map((m) => `<button type="button" data-m="${esc(m)}" aria-pressed="${m === usageModel}">${esc(m || t("Tüm modeller"))}</button>`).join("")}</div>` : ""}
      <div class="seg" role="group" aria-label="${esc(t("Dönem"))}" id="period">${[["today", t("Bugün")], ["7d", t("7 gün")], ["30d", t("30 gün")]].map(([k, v]) => `<button type="button" data-p="${k}" aria-pressed="${k === usagePeriod}">${esc(v)}</button>`).join("")}</div></div></div>
    ${intro("usage")}
    <section class="grid4" id="ukpi"></section>
    <section class="card"><div class="head-row"><h2 id="series-title">${esc(t("Günlük istekler"))}</h2>
      <div class="legend"><span><i style="background:var(--accent);height:10px;width:10px;border-radius:3px"></i>${esc(t("API (Claude Code, VS Code…)"))}</span><span><i style="background:var(--accent2);height:10px;width:10px;border-radius:3px"></i>${esc(t("Web sohbet"))}</span></div></div>
      <div id="series"></div></section>
    <section class="card" id="umodels" hidden></section>
    <section class="card"><div class="head-row"><h2>${esc(t("Kişi bazında"))}${ib("people")}</h2><label class="inline">${esc(t("Ara"))} <input type="search" id="q" placeholder="${esc(t("isim veya anahtar"))}" style="width:220px"></label></div>
      <div class="scroll"><table><thead><tr><th>${esc(t("Kullanıcı"))}</th><th class="r">${esc(t("İstek"))}</th><th class="r">${esc(t("Token"))}</th><th style="width:220px">${esc(t("Aylık kota"))}${ib("quota")}</th><th class="r">${esc(t("Hata / limit"))}</th><th>${esc(t("Son kullanım"))}</th></tr></thead><tbody id="people"></tbody></table></div></section>`;
  $$("#umodel button").forEach((b) => b.onclick = () => { usageModel = b.dataset.m; viewUsage(root); });
  $$("#period button").forEach((b) => b.onclick = () => { usagePeriod = b.dataset.p; viewUsage(root); });
  let people = [];
  const draw = () => {
    const q = ($("#q").value || "").toLowerCase();
    $("#people").innerHTML = people.filter((p) => !q || (tx(p.name) + " " + p.keys).toLowerCase().includes(q)).map((p) => `<tr${p.system ? ' style="opacity:.6"' : ""}>
      <td><div style="font-weight:700">${esc(tx(p.name))}${p.system ? ` <span class="mute" style="font-weight:400;font-size:12px">· ${esc(t("sistem / test, kişi sayılmaz"))}</span>` : ""}</div><div class="mute" style="font-size:12px">${esc(p.web ? t("Web sohbet") : (p.keys || "—"))}</div></td>
      <td class="r mono">${num(p.requests)}</td><td class="r mono">${tok(p.tokens)}</td>
      <td>${p.quota_pct == null ? '<span class="mute">—</span>' : `<div style="display:flex;align-items:center;gap:10px"><div class="bar" style="flex:1"><i style="width:${Math.min(100, p.quota_pct)}%;background:${p.quota_pct >= 90 ? "var(--bad)" : p.quota_pct >= 80 ? "var(--warn)" : "var(--accent)"}"></i></div><span class="mono" style="width:44px;text-align:right">${P(p.quota_pct)}</span></div>`}</td>
      <td class="r mono" style="color:${p.fail ? "var(--bad)" : "var(--ink2)"}">${p.fail}${p.limited ? ` <span class="mute">(${esc(t("{n} limit", { n: p.limited }))})</span>` : ""}</td>
      <td class="mute">${esc(ago(p.last))}</td></tr>`).join("") || `<tr><td colspan="6" class="empty">${esc(t("Bu dönemde kullanım yok."))}</td></tr>`;
  };
  $("#q").oninput = draw;
  if (!MODELS.includes(usageModel)) usageModel = "";
  const box = $("#ukpi"); // removed from the DOM when the page/period changes; late responses are ignored
  const load = (first) => get("/api/usage?period=" + usagePeriod + (usageModel ? "&model=" + encodeURIComponent(usageModel) : "")).then((d) => {
    if (!box.isConnected) return;
    const s = d.summary;
    const ch = s.prev_n ? Math.round(100 * (s.n - s.prev_n) / s.prev_n) : null;
    const label = { today: t("düne göre"), "7d": t("önceki 7 güne göre"), "30d": t("önceki 30 güne göre") }[usagePeriod];
    const tot = s.pin + s.pout;
    $("#ukpi").innerHTML = [
      ["req", t("İstek"), num(s.n), ch == null ? t("önceki dönemde veri yok") : `${label} ${ch >= 0 ? "+" : ""}${ch}%`, ch != null && ch >= 0],
      ["tokens", t("Token (giriş + çıkış)"), tok(tot), tot ? t("{a} giriş · {b} çıkış", { a: P(100 * s.pin / tot), b: P(100 * s.pout / tot) }) : "—"],
      ["users", t("Aktif kullanıcı"), num(s.people), t("{a} API · {w} web", { a: s.api_people, w: s.web_people }) + (s.system_n ? " · " + t("{n} sistem/test isteği", { n: num(s.system_n) }) : "")],
      ["errors", t("Hata / limit"), num(s.fail), t("{l} limit · {e} hata", { l: s.limited, e: s.fail - s.limited })],
    ].map(([id, a, b, c, up], i) => `<div class="card kpi"><span class="l">${esc(a)}${ib(id)}</span><span class="v" ${i === 3 && s.fail ? 'style="color:var(--bad)"' : ""}>${b}</span><span class="s ${up ? "up" : ""}">${esc(c)}</span></div>`).join("");
    $("#series-title").textContent = usagePeriod === "today" ? t("Saatlik istekler (bugün)") : t("Günlük istekler");
    $("#series").innerHTML = bars(d.series, usagePeriod);
    const ms = d.models || [], mt = ms.reduce((a, m) => a + m.requests, 0) || 1;
    $("#umodels").hidden = !ms.length || !!usageModel;
    $("#umodels").innerHTML = `<h2>${esc(t("Model bazında"))}${ib("bymodel")}</h2><div class="scroll"><table><thead><tr><th>${esc(t("Model"))}</th><th class="r">${esc(t("İstek"))}</th><th style="width:220px">${esc(t("Pay"))}</th><th class="r">${esc(t("Giriş"))}</th><th class="r">${esc(t("Çıkış"))}</th><th class="r">${esc(t("Kişi"))}</th><th class="r">${esc(t("Hata / limit"))}</th></tr></thead><tbody>${ms.map((m) => `<tr><td style="font-weight:700">${esc(m.name)}</td><td class="r mono">${num(m.requests)}</td>
      <td><div style="display:flex;align-items:center;gap:10px"><div class="bar" style="flex:1"><i style="width:${(100 * m.requests) / mt}%"></i></div><span class="mono" style="width:44px;text-align:right">${P((100 * m.requests) / mt)}</span></div></td>
      <td class="r mono">${tok(m.pin)}</td><td class="r mono">${tok(m.pout)}</td><td class="r mono">${num(m.people)}</td><td class="r mono" style="color:${m.fail ? "var(--bad)" : "var(--ink2)"}">${m.fail}</td></tr>`).join("")}</tbody></table></div>`;
    people = [...d.people.filter((p) => !p.system), ...d.people.filter((p) => p.system)]; draw();
  }).catch((e) => { if (first && box.isConnected) toast(e.message, true); });
  load(true);
  timers.push(setInterval(() => { if (box.isConnected && !$(".tip")) load(); }, 60000));
}

function bars(series, period) {
  const max = Math.max(1, ...series.map((d) => d.api + d.web));
  const n = series.length;
  const lab = (d) => period === "today" ? d.date : new Date(d.date + "T12:00").toLocaleDateString(LOC(), n > 10 ? { day: "numeric" } : { weekday: "short", day: "numeric" });
  const cols = `grid-template-columns:repeat(${n},minmax(0,1fr))`;
  return `<div class="bars" style="${cols}">${series.map((d) => `<div class="col" title="${esc(lab(d))}: ${d.api} API, ${d.web} web">
      <span>${d.api + d.web || ""}</span><div class="w" style="height:${(160 * d.web) / max}px"></div><div class="a" style="height:${(160 * d.api) / max}px"></div></div>`).join("")}</div>
    <div class="bar-labels" style="${cols}">${series.map((d, i) => `<span>${n > 14 && i % 2 ? "" : esc(lab(d))}</span>`).join("")}</div>`;
}

/* ================= USERS ================= */
let selUser = null;
const roleName = (r) => (r === "internal_user" ? t("Kullanıcı") : r === "internal_user_viewer" ? t("Görüntüleyici") : isAdmin(r) ? t("Yönetici") : r);
const isAdmin = (r) => (r || "").startsWith("proxy_admin");
function viewUsers(root) {
  root.innerHTML = `
    <div class="head"><div><h1>${esc(t("Kullanıcılar ve Anahtarlar"))}</h1><span class="sub">${esc(t("API hesapları, anahtarları ve web sohbet kayıtları tek yerde"))}</span></div>
      <button class="btn primary" id="inv" type="button">+ ${esc(t("Kullanıcı davet et"))}</button></div>
    ${intro("users")}
    <div id="attn"></div><div id="pend"></div>
    <div class="row">
      <section class="card" style="flex:3 1 620px"><div class="head-row"><h2>${esc(t("API kullanıcıları"))}${ib("roles")}</h2><span class="sub" id="ucount"></span></div>
        <div class="scroll"><table><thead><tr><th>${esc(t("Kullanıcı"))}</th><th>${esc(t("Rol"))}</th><th>${esc(t("Anahtarlar"))}</th><th>${esc(t("Durum"))}</th></tr></thead><tbody id="ulist"></tbody></table></div></section>
      <section class="card editor" style="flex:2 1 380px" id="edit"><p class="empty">${esc(t("Düzenlemek için listeden bir kullanıcı seçin."))}</p></section>
    </div>
    <section class="card"><h2>${esc(t("Web sohbet kullanıcıları"))}${ib("webui")}</h2><div class="scroll"><table><thead><tr><th>${esc(t("Ad"))}</th><th>${esc(t("E-posta"))}</th><th>${esc(t("Rol"))}</th><th>${esc(t("Son giriş"))}</th></tr></thead><tbody id="wlist"></tbody></table></div></section>`;
  $("#inv").onclick = inviteFlow;
  loadUsers();
  timers.push(setInterval(() => { if (!selUser && idleUi()) loadUsers(true); }, 30000)); // don't wipe what was typed while editing is open
}

async function loadUsers(auto) {
  let d;
  try { d = await get("/api/users"); } catch (e) { return auto === true ? null : toast(e.message, true); }
  if (!$("#ulist") || (auto === true && (selUser || !idleUi()))) return;
  if (d.models) MODELS = d.models;
  const badge = $("#nav-badge"); const nAttn = d.attention.length + d.webui.filter((w) => w.role === "pending").length;
  badge.hidden = !nAttn; badge.textContent = nAttn;
  const tags = { quota: [t("KOTA"), "bad"], unused: [t("KULLANILMIYOR"), ""], invite: [t("DAVET"), "acc"], skill: [t("SKILL"), "warn"] };
  $("#attn").innerHTML = d.attention.length ? `<section class="card"><div class="head-row"><h2>${esc(t("Dikkat gerektirenler"))} <span class="pill warn mono">${d.attention.length}</span>${ib("attention")}</h2></div>
    ${d.attention.map((a, i) => {
      let title, det, btn;
      if (a.type === "quota") { title = t("{u} · {k}: aylık kotanın {p} kadarı kullanıldı", { u: a.user, k: a.alias, p: P(a.pct) }); det = `${a.spend_m}M / ${a.budget_m}M token${a.reset ? " · " + t("yenilenme") + " " + new Date(a.reset).toLocaleDateString(LOC()) : ""}`; btn = t("Kotayı artır"); }
      else if (a.type === "unused") { title = a.never ? t("{u} · {k} anahtarı {d} gündür hiç kullanılmadı", { u: a.user, k: a.alias, d: a.days }) : t("{u} · {k} anahtarı {d} gündür kullanılmadı", { u: a.user, k: a.alias, d: a.days }); det = t("Gereksizse silin; kişi yeni anahtarı kendisi oluşturabilir."); btn = t("Anahtarı sil"); }
      else if (a.type === "skill") { title = t("{u}: {n} skill'i onay bekliyor", { u: a.user, n: a.name }); det = t("LiteLLM Skills Hub'da yönetici onayı gerekiyor.") + " · " + ago(a.created); btn = t("İncele"); }
      else { title = a.expired ? t("{u} davetinin süresi doldu", { u: a.user }) : t("{u} daveti {h} saat içinde doluyor", { u: a.user, h: Math.max(0, Math.round(a.days_left * 24)) }); det = t("Davet linki henüz kullanılmadı."); btn = t("Daveti yenile"); }
      const [tg, c] = tags[a.type];
      return `<div class="attn"><span class="tag pill ${c}">${esc(tg)}${a.type === "quota" ? " " + P(a.pct) : ""}</span><div style="flex:1 1 320px"><div style="font-weight:700">${esc(title)}</div><div class="mute" style="font-size:12px">${esc(det)}</div></div><button class="btn" data-attn="${i}" type="button">${esc(btn)}</button></div>`;
    }).join("")}</section>` : "";
  $$("[data-attn]").forEach((b) => b.onclick = () => attnAction(d.attention[+b.dataset.attn]));
  const pend = d.webui.filter((w) => w.role === "pending");
  $("#pend").innerHTML = pend.length ? `<section class="pending"><h2>${esc(t("Web sohbet için onay bekleyen {n} kayıt", { n: pend.length }))}</h2>${pend.map((p) => `
    <div class="it"><div style="flex:1 1 260px"><div style="font-weight:700">${esc(p.name)}</div><div style="font-size:12px;color:var(--warn-ink)">${esc(p.email)} · ${esc(ago(new Date(p.created_at * 1000).toISOString()))}</div></div>
    <button class="btn dark" data-ok="${esc(p.id)}" type="button">${esc(t("Onayla"))}</button><button class="btn" data-no="${esc(p.id)}" data-name="${esc(p.email)}" type="button">${esc(t("Reddet"))}</button></div>`).join("")}</section>` : "";
  $$("[data-ok]").forEach((b) => b.onclick = async () => { if (await act(() => post(`/api/webui/${b.dataset.ok}/approve`), t("Onaylandı"))) loadUsers(); });
  $$("[data-no]").forEach((b) => b.onclick = async () => { if (await ask(t("Kaydı reddet"), `<p>${t("<b>{e}</b> kaydı silinecek. Kişi isterse tekrar kayıt olabilir.", { e: esc(b.dataset.name) })}</p>`, t("Reddet"), true)) { if (await act(() => post(`/api/webui/${b.dataset.no}/reject`), t("Kayıt silindi"))) loadUsers(); } });
  const keyCount = d.users.reduce((s, u) => s + u.keys.length, 0);
  $("#ucount").textContent = t("{u} kullanıcı · {k} anahtar", { u: d.users.length, k: keyCount });
  $("#ulist").innerHTML = d.users.map((u) => {
    const maxq = Math.max(-1, ...u.keys.map((k) => k.quota_pct ?? -1));
    let st = `<span class="pill good">${esc(t("Aktif"))}</span>`;
    if (u.invite && !u.invite.accepted) st = `<span class="pill warn">${esc(t("Davet bekliyor"))}</span>`;
    else if (u.role === "internal_user_viewer") st = `<span class="pill">${esc(t("Sadece görüntüleme"))}</span>`;
    else if (maxq >= settingsQuota) st = `<span class="pill bad">${esc(t("Kota"))} ${P(maxq)}</span>`;
    else if (u.keys.length && u.keys.every((k) => k.blocked)) st = `<span class="pill bad">${esc(t("Engelli"))}</span>`;
    return `<tr class="click ${selUser === u.id ? "sel" : ""}" data-u="${esc(u.id)}" tabindex="0"><td><div style="font-weight:700">${esc(u.email || u.id)}</div></td>
      <td class="mute">${esc(roleName(u.role))}</td><td class="mono">${u.keys.length}</td><td>${st}</td></tr>`;
  }).join("") || `<tr><td colspan="4" class="empty">${esc(t("Henüz kullanıcı yok. \"Kullanıcı davet et\" ile başlayın."))}</td></tr>`;
  $$("#ulist tr[data-u]").forEach((tr) => { const go = () => { selUser = tr.dataset.u; loadUsers(); }; tr.onclick = go; tr.onkeydown = (e) => { if (e.key === "Enter") go(); }; });
  const u = d.users.find((x) => x.id === selUser);
  if (u) renderEditor(u);
  $("#wlist").innerHTML = d.webui.map((w) => `<tr><td style="font-weight:700">${esc(w.name)}</td><td class="mute">${esc(w.email)}</td>
    <td><span class="pill ${w.role === "admin" ? "acc" : w.role === "pending" ? "warn" : ""}">${esc(w.role === "admin" ? t("Yönetici") : w.role === "pending" ? t("Onay bekliyor") : t("Kullanıcı"))}</span></td>
    <td class="mute">${w.last_active_at ? esc(ago(new Date(w.last_active_at * 1000).toISOString())) : "—"}</td></tr>`).join("") || `<tr><td colspan="4" class="empty">${esc(tx(d.webui_error) || t("Kayıt yok."))}</td></tr>`;
}
const settingsQuota = 80;

function limitFields(p, r, b, named) {
  const n = (x) => (named ? `name="${x}"` : `id="e-${x === "budget_m" ? "bud" : x === "parallel" ? "par" : "rpm"}"`);
  return `<div class="grid4" style="grid-template-columns:repeat(3,minmax(0,1fr));gap:10px">
      <label><span>${esc(t("Aynı anda"))}${ib("lim-par")}</span><input type="number" ${n("parallel")} min="1" max="12" value="${p}"></label>
      <label><span>${esc(t("Dakikada istek"))}${ib("lim-rpm")}</span><input type="number" ${n("rpm")} min="1" max="1000" value="${r}"></label>
      <label><span>${esc(t("Aylık token (M)"))}${ib("lim-bud")}</span><input type="number" ${n("budget_m")} min="1" max="10000" step="1" value="${b ?? 100}" required${b == null ? " disabled" : ""}>
        <span class="inline unl"><input type="checkbox" data-unl ${named ? 'name="unl"' : 'id="e-unl"'}${b == null ? " checked" : ""}> ${esc(t("Sınırsız"))}</span></label></div>`;
}
// quota box is disabled while "Unlimited" is checked; the box is the preceding field in every form
document.addEventListener("change", (e) => { if (e.target.matches("[data-unl]")) { const i = e.target.closest("label").querySelector("input[type=number]"); i.disabled = e.target.checked; } });
const budgetOf = (unl, v) => (unl ? null : +v);
const budgetText = (b) => (b == null ? t("sınırsız") : b + "M");

const allModels = (l) => !l.length || l.includes("all-proxy-models");
const modelSet = (l) => (!allModels(l) ? MODELS.filter((m) => l.includes(m)) : MODELS).join();
const mixedModels = (u) => u.keys.some((k) => modelSet(k.models) !== modelSet(u.models));
function renderEditor(u) {
  const k0 = u.keys[0] || {};
  const box = $("#edit");
  box.innerHTML = `
    <div><span class="mute" style="font-size:12px;font-weight:700">${esc(t("SEÇİLİ KULLANICI"))}</span><h2 style="font-size:20px;font-weight:800">${esc(u.email || u.id)}</h2>
      <span class="sub">${esc(u.role === "internal_user" ? t("Kullanıcı (kendi anahtarını oluşturabilir)") : u.role === "internal_user_viewer" ? t("Görüntüleyici (anahtar oluşturamaz)") : isAdmin(u.role) ? t("Yönetici (LiteLLM'i yönetebilir; rolü ve hesabı buradan değiştirilemez)") : u.role)}</span></div>
    ${u.invite && !u.invite.accepted ? `<div class="alert warn"><div style="flex:1"><b>${esc(t("Davet henüz kabul edilmedi"))}</b><span>${esc(t("Son geçerlilik: {d}", { d: dateShort(u.invite.expires) }))}</span></div><button class="btn" id="e-renew" type="button">${esc(t("Daveti yenile"))}</button></div>` : ""}
    ${u.keys.length ? limitFields(k0.parallel ?? 2, k0.rpm ?? 30, k0.budget_m, false) + `
      <span class="mute" style="font-size:12px">${esc(t("Kaydet, bu değerleri kişinin tüm anahtarlarına uygular."))}</span>` : `<p class="mute">${esc(t("Bu kişinin henüz anahtarı yok. Kendisi panelden oluşturabilir ya da \"Yeni anahtar\" ile siz oluşturun."))}</p>`}
    ${MODELS.length > 1 ? `<div id="e-models">${modelChecks(u.models)}${mixedModels(u) ? `<span style="font-size:12px;color:var(--warn-ink)">${esc(t("Bazı anahtarların izni kişininkinden farklı; kaydedince hepsi aynı olur."))}</span>` : ""}
</div>` : ""}
    <div><b style="font-size:13px">${esc(t("Anahtarlar"))}</b>${u.keys.map((k) => `<div class="keyrow"><div style="flex:1 1 200px"><div style="font-weight:700">${esc(k.alias)}${k.blocked ? ` <span class="pill bad">${esc(t("Engelli"))}</span>` : ""}</div>
      <div class="mono mute" style="font-size:12px">${esc(k.mask)} · ${esc(t("son kullanım"))} ${esc(ago(k.last_used))} · ${k.spend_m}M / ${esc(budgetText(k.budget_m))}${MODELS.length > 1 ? " · " + esc(allModels(k.models) ? t("tüm modeller") : k.models.join(", ")) : ""}</div></div>
      <button class="btn sm" data-blk="${esc(k.token)}" data-b="${k.blocked ? 0 : 1}" type="button">${esc(k.blocked ? t("Engeli kaldır") : t("Engelle"))}</button>
      <button class="btn sm danger" data-del="${esc(k.token)}" data-a="${esc(k.alias)}" type="button">${esc(t("Sil"))}</button></div>`).join("") || '<p class="empty">—</p>'}</div>
    <div style="display:flex;flex-wrap:wrap;gap:10px">
      ${u.keys.length || MODELS.length > 1 ? `<button class="btn dark" id="e-save" type="button">${esc(t("Kaydet"))}</button>` : ""}
      <button class="btn" id="e-key" type="button">${esc(t("Yeni anahtar"))}</button>
      ${isAdmin(u.role) ? "" : `<button class="btn" id="e-role" type="button">${esc(u.role === "internal_user" ? t("Görüntüleyici yap") : t("Kullanıcı yap"))}</button>
      <button class="btn danger" id="e-delu" type="button" style="margin-left:auto">${esc(t("Kullanıcıyı sil"))}</button>`}</div>`;
  const reload = () => loadUsers();
  // Single "Save": saves models if they changed (or the keys differ from the user's), and limits if there is a key
  const picked = () => $$("#e-models [data-model]").filter((i) => i.checked).map((i) => i.dataset.model);
  const m0 = picked().join(",");
  const save = $("#e-save");
  if (save) save.onclick = async () => {
    const sel = picked();
    const modelsChanged = MODELS.length > 1 && (sel.join(",") !== m0 || mixedModels(u));
    if (modelsChanged && needModel(sel)) return;
    save.disabled = true;
    try {
      if (modelsChanged && !(await act(() => post(`/api/users/${u.id}/models`, { models: sel }), u.keys.length ? "" : t("Modeller güncellendi")))) return;
      if (u.keys.length) {
        const b = { parallel: +$("#e-par").value, rpm: +$("#e-rpm").value, budget_m: budgetOf($("#e-unl").checked, $("#e-bud").value) };
        if (!(await act(() => post(`/api/users/${u.id}/limits`, b), modelsChanged ? t("Modeller ve limitler güncellendi") : t("Limitler güncellendi")))) return;
      }
      reload();
    } finally { save.disabled = false; }
  };
  const renew = $("#e-renew"); if (renew) renew.onclick = () => renewInvite(u.id, u.email);
  $("#e-key").onclick = async () => {
    const v = await ask(t("Yeni anahtar"), `<label>${esc(t("Anahtar adı (araç)"))}<input name="alias" placeholder="claude-code" required maxlength="60"></label>${limitFields(2, 30, 100, true)}${modelChecks(u.models)}`, t("Oluştur"));
    if (!v || !v.alias) return;
    const km = pickedModels(v); if (needModel(km)) return;
    const r = await act(() => post(`/api/users/${u.id}/keys`, { alias: v.alias, parallel: +v.parallel, rpm: +v.rpm, budget_m: budgetOf(v.unl, v.budget_m), models: km }));
    if (r) { await ask(t("Anahtar oluşturuldu"), `<p>${t("Bu anahtar <b>bir daha gösterilmeyecek</b>. Kopyalayıp kişiye güvenli bir yoldan iletin.")}</p><div class="secret">${esc(r.key)}</div>`, t("Kopyaladım")); reload(); }
  };
  if (!isAdmin(u.role)) $("#e-role").onclick = async () => {
    const to = u.role === "internal_user" ? "internal_user_viewer" : "internal_user";
    const msg = to === "internal_user" ? t("<b>{e}</b> kendi anahtarını oluşturabilecek.", { e: esc(u.email) }) : t("<b>{e}</b> artık anahtar oluşturamayacak (mevcut anahtarları çalışmaya devam eder).", { e: esc(u.email) });
    if (await ask(t("Rolü değiştir"), `<p>${msg}</p>`, t("Değiştir")))
      if (await act(() => post(`/api/users/${u.id}/role`, { role: to }), t("Rol değişti"))) reload();
  };
  if (!isAdmin(u.role)) $("#e-delu").onclick = async () => {
    if (await ask(t("Kullanıcıyı sil"), `<p>${t("<b>{e}</b> ve <b>{n} anahtarı</b> kalıcı olarak silinecek. Bu anahtarları kullanan araçlar hemen çalışmayı bırakır. Geri alınamaz.", { e: esc(u.email), n: u.keys.length })}</p>`, t("Kalıcı olarak sil"), true))
      if (await act(() => post(`/api/users/${u.id}/delete`), t("Kullanıcı silindi"))) { selUser = null; reload(); }
  };
  $$("[data-blk]").forEach((b) => b.onclick = async () => {
    const block = b.dataset.b === "1";
    if (block && !(await ask(t("Anahtarı engelle"), `<p>${esc(t("Bu anahtarla yapılan istekler reddedilecek. Daha sonra engeli kaldırabilirsiniz."))}</p>`, t("Engelle"), true))) return;
    if (await act(() => post(`/api/keys/${b.dataset.blk}/${block ? "block" : "unblock"}`), block ? t("Engellendi") : t("Engel kaldırıldı"))) reload();
  });
  $$("[data-del]").forEach((b) => b.onclick = () => deleteKey(b.dataset.del, b.dataset.a));
}

async function deleteKey(token, alias) {
  if (await ask(t("Anahtarı sil"), `<p>${t("<b>{a}</b> anahtarı kalıcı olarak silinecek; onu kullanan araç hemen çalışmayı bırakır. Geri alınamaz.", { a: esc(alias) })}</p>`, t("Kalıcı olarak sil"), true))
    if (await act(() => post(`/api/keys/${token}/delete`), t("Anahtar silindi"))) loadUsers();
}

async function renewInvite(userId, email) {
  const r = await act(() => post(`/api/users/${userId}/renew-invite`));
  if (r) { await ask(t("Yeni davet linki"), `<p>${t("<b>{e}</b> için yeni link (7 gün geçerli). Kişiye gönderin:", { e: esc(email) })}</p><div class="secret">${esc(r.link)}</div>`); loadUsers(); }
}

async function attnAction(a) {
  if (a.type === "quota") {
    const v = await ask(t("Kotayı artır"), `<p>${esc(t("{u} · {k}: şu an {s}M / {b}M token.", { u: a.user, k: a.alias, s: a.spend_m, b: a.budget_m }))}</p><label>${esc(t("Yeni aylık kota (M token)"))}<input type="number" name="b" value="${Math.ceil(a.budget_m * 1.5)}" min="1" required>
      <span class="inline unl"><input type="checkbox" data-unl name="unl"> ${esc(t("Sınırsız"))}</span></label>`, t("Kaydet"));
    if (v && (v.unl || +v.b > 0) && (await act(() => post(`/api/keys/${a.key}/budget`, { budget_m: budgetOf(v.unl, v.b) }), t("Kota güncellendi")))) loadUsers();
  } else if (a.type === "unused") deleteKey(a.key, a.alias);
  else if (a.type === "skill") skillReview(a);
  else renewInvite(a.user_id, a.user);
}

async function skillReview(a) {
  let d;
  try { d = await get(`/api/skills/${encodeURIComponent(a.id)}`); } catch (e) { return toast(e.message, true); }
  const notes = { exec: t("çalıştırılabilir"), binary: t("ikili dosya, gösterilmiyor"), large: t("büyük, gösterilmiyor"), bad: t("arşiv açılamadı"), more: "" };
  const files = d.files.map((f, i) => `<details class="sk-file"${i === 0 ? " open" : ""}><summary><span class="mono">${esc(f.name)}</span> <span class="mute">${f.size ? esc(f.size < 1024 ? f.size + " B" : (f.size / 1024).toFixed(1) + " KB") : ""}${f.note && notes[f.note] ? " · " + esc(notes[f.note]) : ""}</span></summary>${f.text != null ? `<pre class="sk-pre">${esc(f.text)}</pre>` : ""}</details>`).join("");
  const scripts = d.files.filter((f) => f.note === "exec" || /\.(sh|py|ps1|js|ts|mjs|cjs|bat|cmd|rb|go|rs)$/i.test(f.name)).length;
  const dlg = $("#dlg"); dlg.classList.add("wide");
  const v = await ask(t("Skill talebi: {n}", { n: d.name }), `
    <p style="margin:0 0 6px"><b>${esc(d.user)}</b> · ${esc(ago(d.created))}${d.version ? " · v" + esc(d.version) : ""} · ${esc(d.operation === "create" ? t("yeni skill") : t("güncelleme"))}</p>
    <p class="mute" style="margin:0 0 10px">${esc(d.description)}</p>
    ${scripts ? `<p class="sk-warn">${esc(t("Bu skill {n} betik dosyası içeriyor. Onaylamadan önce içeriğini okuyun.", { n: scripts }))}</p>` : ""}
    <div class="sk-files">${files || `<p class="mute">${esc(t("Arşivde dosya yok."))}</p>`}</div>
    <label>${esc(t("Karar"))}<select name="d" required><option value="">${esc(t("Seçin…"))}</option><option value="approve">${esc(t("Onayla ve yayınla"))}</option><option value="reject">${esc(t("Reddet"))}</option></select></label>
    <label>${esc(t("Ret gerekçesi (isteğe bağlı, gönderen kişi görür)"))}<textarea name="reason" rows="2" maxlength="500"></textarea></label>
    <p class="mute" style="font-size:12px;margin:6px 0 0"><a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(t("LiteLLM'de aç"))} ↗</a></p>`, t("Kararı uygula"));
  dlg.classList.remove("wide");
  if (!v || !v.d) return;
  const ok = v.d === "approve";
  if (await act(() => post(`/api/skills/${encodeURIComponent(a.id)}/${ok ? "approve" : "reject"}`, { name: d.name, reason: ok ? "" : v.reason }), ok ? t("Skill onaylandı ve yayınlandı") : t("Skill reddedildi"))) loadUsers();
}

async function inviteFlow() {
  const v = await ask(t("Kullanıcı davet et"), `<label>${esc(t("E-posta"))}<input type="email" name="email" placeholder="name@example.com" required></label>
    <label><span>${esc(t("Yetki"))}${ib("roles")}</span><select name="role">
      <option value="internal_user" selected>${esc(t("Kullanıcı: kendi API anahtarını oluşturabilir"))}</option>
      <option value="internal_user_viewer">${esc(t("Görüntüleyici: anahtar oluşturamaz, anahtarı siz verirsiniz"))}</option></select></label>
    ${modelChecks(null)}
    <p class="mute" style="margin:0">${esc(t("Otomatik limitler uygulanır; yetkiyi sonradan kullanıcı detayından değiştirebilirsiniz. Sunucuda e-posta ayarı olmadığı için linki siz göndereceksiniz."))}</p>`, t("Davet oluştur"));
  if (!v || !v.email) return;
  const im = pickedModels(v); if (needModel(im)) return;
  const r = await act(() => post("/api/users/invite", { email: v.email, role: v.role, models: im }));
  if (r) { await ask(t("Davet linki hazır"), `<p>${t("<b>{e}</b> için davet linki (7 gün geçerli). Hoş geldiniz rehberiyle birlikte gönderin:", { e: esc(v.email) })}</p><div class="secret">${esc(r.link)}</div>`); selUser = r.user_id; loadUsers(); }
}

/* ================= SERVICES ================= */
function viewServices(root) {
  root.innerHTML = `<div><h1>${esc(t("Servisler"))}</h1><span class="sub">${esc(t("Sunucudaki konteynerler, model ayarı ve kayıtlar"))}</span></div>
    ${intro("services")}
    <section class="grid4" id="svc-cards"></section>
    <section class="card" id="rem-card" hidden></section>
    <div class="row"><section class="card" id="model-card"></section><section class="card" id="host-card"></section></div>
    <section class="card"><div class="head-row"><h2 id="log-title">${esc(t("Son kayıtlar"))}</h2><div class="seg" id="log-tabs" role="group" aria-label="${esc(t("Servis seç"))}"></div></div><pre class="log" id="logs">…</pre></section>`;
  let logName = "ollama";
  const loadLogs = async () => {
    $$("#log-tabs button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.n === logName));
    const pre = $("#logs"), nm = logName;
    try { const d = await get(`/api/services/${nm}/logs`); if (nm !== logName) return; pre.textContent = d.lines.map((l) => l.replace(/^(\d{4}-\d\d-\d\dT[\d:]+)\.\d+Z /, "$1 ")).join("\n") || t("(boş)"); pre.scrollTop = pre.scrollHeight; } catch (e) { if (nm === logName) pre.textContent = e.message; }
  };
  const ROLE = { ollama: t("Modeli çalıştırır"), litellm: t("API, anahtarlar, limitler"), "litellm-db": t("Kullanıcı ve kullanım kayıtları"), "open-webui": t("Web sohbet arayüzü") };
  const load = async (auto) => {
    let d; try { d = await get("/api/services"); } catch (e) { return auto === true ? null : toast(e.message, true); }
    let cfg = []; try { cfg = (await get("/api/remote")).models; } catch (e) { /* config.yaml not readable: monitor only */ }
    const CFG = Object.fromEntries(cfg.map((m) => [m.name, m]));
    if (!$("#svc-cards") || (auto === true && (!idleUi() || $("[data-rs]:disabled")))) return;
    $("#svc-cards").innerHTML = d.services.map((s) => {
      const ok = s.status === "running" && (!s.health || s.health === "healthy");
      return `<div class="card svc-card"><div style="display:flex;align-items:center;gap:10px"><span class="dot" style="width:10px;height:10px;border-radius:5px;background:${ok ? "var(--good)" : "var(--bad)"}"></span><b style="font-size:16px">${esc(svcName(s.name))}</b>${ib("svc-" + s.name)}</div>
        <span class="mute" style="font-size:13px">${esc(ROLE[s.name] || s.image)}</span>
        <div class="grid4" style="grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;font-size:12px">
          <div><div class="mute">${esc(t("Durum"))}</div><b class="mono">${esc(s.status === "running" ? dur(s.uptime_s) : s.status)}</b></div>
          <div><div class="mute">${esc(t("Bellek"))}</div><b class="mono">${s.mem_mb != null ? (s.mem_mb >= 1024 ? dec(s.mem_mb / 1024) + " GB" : s.mem_mb + " MB") : "—"}</b></div>
          <div><div class="mute">${esc(t("Sürüm"))}</div><b class="mono">${esc(s.name === "ollama" ? d.ollama_version || "—" : s.version || (s.image || "").split(":")[1] || "—")}</b></div>
          <div><div class="mute">${esc(t("Yeniden başlama"))}</div><b class="mono">${s.restarts ?? "—"}</b></div></div>
        <div style="display:flex;gap:8px;margin-top:auto"><button class="btn" style="flex:1" data-rs="${esc(s.name)}" type="button">${esc(t("Yeniden başlat"))}</button><button class="btn" style="flex:1" data-lg="${esc(s.name)}" type="button">${esc(t("Kayıtlar"))}</button></div></div>`;
    }).join("");
    const rem = d.remote || [];
    $("#rem-card").hidden = false;
    $("#rem-card").innerHTML = `<div class="head-row"><h2>${esc(t("Diğer makineler"))}${ib("svc-remote")}</h2><button class="btn sm" type="button" id="rem-add">${esc(t("+ Uzak model ekle"))}</button></div><div id="rem-job">${remJobHtml}</div>${rem.map((r) => `<div class="rem-row">
      <span class="dot" style="width:10px;height:10px;border-radius:5px;background:${r.up ? "var(--good)" : "var(--bad)"}"></span>
      <div class="rn"><b>${esc(r.name)}</b><div class="mute mono" style="font-size:12px">${esc(r.host)}${CFG[r.name] ? " · " + esc(CFG[r.name].model) + (CFG[r.name].key_tail ? " · " + esc(t("anahtar …{k}", { k: CFG[r.name].key_tail })) : "") : ""}</div></div>
      <div><div class="mute">${esc(t("Durum"))}</div><b>${esc(r.up ? t("Açık") : t("Kapalı"))}</b></div>
      <div><div class="mute">${esc(t("Motor"))}</div><b>${esc(r.engine || "—")}</b></div>
      <div><div class="mute">${esc(t("Yük"))}</div><b class="mono">${!r.up || !r.metrics ? "—" : r.running + (r.max ? " / " + r.max : "") + (r.queue ? " +" + r.queue : "")}</b></div>
      <div><div class="mute">${esc(t("Bağlam"))}</div><b class="mono">${r.ctx ? K(r.ctx) : "—"}</b></div>
      <div><div class="mute">${esc(t("Erişilebilirlik (24 saat)"))}</div><b class="mono">${r.uptime_24h == null ? "—" : LANG === "en" ? dec(r.uptime_24h) + "%" : "%" + dec(r.uptime_24h)}</b></div>
      <div style="display:flex;gap:6px;flex-wrap:wrap"><button class="btn sm" type="button" data-rlive="${esc(r.name)}">${esc(t("Canlı izle"))}</button>${CFG[r.name] ? `<button class="btn sm" type="button" data-redit="${esc(r.name)}">${esc(t("Değiştir"))}</button><button class="btn sm" type="button" data-rkey="${esc(r.name)}">${esc(t("Anahtarı yenile"))}</button><button class="btn sm danger" type="button" data-rdel="${esc(r.name)}">${esc(t("Kaldır"))}</button>` : ""}</div></div>`).join("") || `<p class="empty">${esc(t("Başka makinede çalışan model yok."))}</p>`}
      <span class="mute" style="font-size:12px">${esc(t("Bu makinelerin kendisi panelden yönetilmez; buradan yalnızca LiteLLM'deki bağlantı ayarları değiştirilir. Her değişiklikte LiteLLM ~30 sn yeniden başlar ve model denenir; çalışmazsa eski ayara dönülür."))}</span>`;
    const remJob = () => watchJob("#rem-job", () => { remJobHtml = ($("#rem-job") || {}).innerHTML || ""; load(); });
    $("#rem-add").onclick = () => remoteEdit(null, remJob);
    $$("[data-redit]").forEach((b) => b.onclick = () => remoteEdit(CFG[b.dataset.redit], remJob));
    $$("[data-rkey]").forEach((b) => b.onclick = () => remoteKey(CFG[b.dataset.rkey], remJob));
    $$("[data-rdel]").forEach((b) => b.onclick = () => remoteRemove(CFG[b.dataset.rdel], remJob));
    $$("[data-rlive]").forEach((b) => b.onclick = () => { liveModel = b.dataset.rlive; localStorage.setItem("fulcrum-live-model", liveModel); location.hash = "#canli"; });
    $$("[data-rs]").forEach((b) => b.onclick = async () => {
      const n = b.dataset.rs;
      const warn = n === "ollama" ? t("Model yeniden yüklenir (~1–2 dk). Bu sırada <b>tüm istekler kesilir</b>, kullanıcılar hata alır.") : n === "litellm" ? t("API ~30 sn kullanılamaz; devam eden istekler kesilir.") : n === "litellm-db" ? t("Veritabanı yeniden başlar; LiteLLM kısa süre hata verebilir.") : t("Web sohbet kısa süre kullanılamaz.");
      if (await ask(t("{s} yeniden başlatılsın mı?", { s: svcName(n) }), `<p>${warn}</p>`, t("Yeniden başlat"), true)) { b.disabled = true; b.textContent = t("Başlatılıyor…"); await act(() => post(`/api/services/${n}/restart`), t("Yeniden başlatıldı")); load(); }
    });
    $$("[data-lg]").forEach((b) => b.onclick = () => { logName = b.dataset.lg; loadLogs(); $("#logs").scrollIntoView({ behavior: "smooth" }); });
    $("#log-tabs").innerHTML = d.services.map((s) => `<button type="button" data-n="${esc(s.name)}" aria-pressed="${s.name === logName}">${esc(svcName(s.name))}</button>`).join("");
    $$("#log-tabs button").forEach((b) => b.onclick = () => { logName = b.dataset.n; loadLogs(); });
    const m = (d.model || [])[0];
    $("#model-card").innerHTML = `<div class="head-row"><h2>${esc(t("Model"))}</h2><a href="#model">${esc(t("Slot / bağlam ayarını değiştir"))} →</a></div>
      <div class="kv"><span class="mute">${esc(t("Model"))}</span><b>${esc(MODELS[0] || "")} ${m ? "(" + esc(m.name) + ")" : ""}</b></div>
      <div class="kv"><span class="mute">${esc(t("Slot × bağlam"))}${ib("slotctx")}</span><b class="mono">${d.config.slots} × ${num(d.config.ctx)}</b></div>
      <div class="kv"><span class="mute">${esc(t("Yerleşim"))}${ib("placement")}</span><b style="color:${m && m.gpu_pct === 100 ? "var(--good-ink)" : "var(--bad)"}">${m ? P(m.gpu_pct) + " GPU" : esc(tx(d.model_error) || t("yüklü değil"))}</b></div>
      <div class="kv"><span class="mute">${esc(t("Bellekteki boyut"))}</span><b class="mono">${m ? dec(m.size_gb) + " GB" : "—"}</b></div>`;
    const h = d.host || {}, g = d.gpu || {};
    const hb = (name, val, p, c) => `<div style="display:flex;flex-direction:column;gap:6px"><div style="display:flex;justify-content:space-between;font-size:13px"><b>${esc(name)}</b><span class="mono mute">${esc(val)}</span></div><div class="bar"><i style="width:${Math.min(100, p)}%;background:${c || "var(--accent)"}"></i></div></div>`;
    $("#host-card").innerHTML = `<h2>${esc(t("Sunucu"))}${ib("host")}</h2>
      ${hb(t("İşlemci (yük)"), `${h.load1 ?? "—"} / ${h.cpus ?? "—"} ${t("çekirdek")}`, h.cpus ? (100 * h.load1) / h.cpus : 0)}
      ${hb("RAM", `${h.ram_used_gb ?? "—"} / ${h.ram_total_gb ?? "—"} GB`, h.ram_total_gb ? (100 * h.ram_used_gb) / h.ram_total_gb : 0)}
      ${hb(t("Disk"), `${h.disk_used_gb ?? "—"} GB / ${h.disk_total_gb ?? "—"} GB`, h.disk_total_gb ? (100 * h.disk_used_gb) / h.disk_total_gb : 0)}
      ${hb(t("GPU belleği"), `${g.mem_used_gb ?? "—"} / ${g.mem_total_gb ?? "—"} GB`, g.mem_total_gb ? (100 * g.mem_used_gb) / g.mem_total_gb : 0)}
      ${hb(t("GPU sıcaklığı"), `${g.temp ?? "—"}°C · ${t("uyarı {n}°", { n: d.gpu_temp_warn })}C`, g.temp || 0, g.temp >= d.gpu_temp_warn ? "var(--bad)" : "var(--warn)")}`;
    if (auto !== true) loadLogs(); // don't jump around while the logs are being read
  };
  load();
  timers.push(setInterval(() => { if (idleUi() && !$("[data-rs]:disabled")) load(true); }, 10000));
}

/* ================= MODEL CALCULATOR ================= */
function viewModel(root) {
  const st = { slots: 6, ctx: 212992, cur: null };
  root.innerHTML = `<div><a href="#servisler" style="font-weight:700;text-decoration:none">← ${esc(t("Servisler"))}</a><h1>${esc(t("Bağlam ve slot ayarı"))}</h1>
      <span class="sub">${esc(t("Aynı anda kaç istek işleneceğini ve her isteğin ne kadar uzun olabileceğini seçin. Uygulamadan önce GPU belleğine sığıp sığmadığı hesaplanır."))}</span></div>
    ${intro("model")}
    <div class="row">
      <section class="card" style="flex:1 1 420px;gap:22px">
        <div><b>${esc(t("Slot sayısı"))}</b>${ib("m-slots")} <span class="mute">— ${esc(t("aynı anda işlenen istek"))}</span><div class="opts" id="o-slots" role="group" aria-label="${esc(t("Slot sayısı"))}" style="margin-top:10px"></div></div>
        <div><b>${esc(t("Slot başı bağlam"))}</b>${ib("m-ctx")} <span class="mute">— ${esc(t("bir isteğin en fazla uzunluğu"))}</span><div class="opts" id="o-ctx" role="group" aria-label="${esc(t("Bağlam"))}" style="margin-top:10px"></div></div>
        <div class="jobbox" id="cfg-sum"></div>
      </section>
      <section class="card" style="flex:2 1 560px;gap:18px" id="est"></section>
    </div>
    <section class="card"><h2>${esc(t("Ayar geçmişi"))}</h2><div class="scroll"><table><tbody id="hist"></tbody></table></div></section>`;
  const SL = [2, 3, 4, 6, 8, 10, 12], CX = [32768, 65536, 131072, 163840, 196608, 212992, 262144, 327680];
  const opts = () => {
    $("#o-slots").innerHTML = SL.map((v) => `<button type="button" aria-pressed="${v === st.slots}" data-v="${v}">${v}</button>`).join("");
    $("#o-ctx").innerHTML = CX.map((v) => `<button type="button" aria-pressed="${v === st.ctx}" data-v="${v}">${K(v)}</button>`).join("");
    $$("#o-slots button").forEach((b) => b.onclick = () => { st.slots = +b.dataset.v; opts(); est(); });
    $$("#o-ctx button").forEach((b) => b.onclick = () => { st.ctx = +b.dataset.v; opts(); est(); });
  };
  const est = async () => {
    let e; try { e = await get(`/api/model/estimate?slots=${st.slots}&ctx=${st.ctx}`); } catch (er) { return; }
    if (!$("#est")) return;
    const w = (x) => (100 * x / e.total_gb).toFixed(2) + "%";
    const same = st.cur && st.cur.slots === st.slots && st.cur.ctx === st.ctx;
    const V = { fits: [t("Sığar · {n} GB güvenlik payı", { n: dec(e.free_gb) }), t("Model tamamen GPU'da çalışır.")],
      tight: [t("Sınırda · sadece {n} GB pay kalır", { n: dec(e.free_gb) }), t("Ollama modelin bir kısmını işlemciye taşıyabilir; taşarsa panel otomatik eski ayara döner.")],
      no: [t("Sığmaz · {n} GB fazla", { n: dec(-e.free_gb) }), t("Model işlemciye taşar ve çok yavaşlar. Slot sayısını veya bağlamı azaltın.")] }[e.verdict];
    $("#cfg-sum").innerHTML = `<div class="kv"><span class="mute">${esc(t("Şu anki ayar"))}</span><b class="mono">${st.cur ? st.cur.slots + " × " + K(st.cur.ctx) : "—"}</b></div>
      <div class="kv"><span class="mute">${esc(t("Yeni ayar"))}</span><b class="mono">${st.slots} × ${K(st.ctx)}</b></div>
      <div class="kv"><span class="mute">${esc(t("Toplam ayrılan bağlam"))}</span><b class="mono">${num(e.total_tokens)} token</b></div>`;
    const parts = [["Model", e.model_gb, "var(--c-model)", "m-model"], [t("KV önbellek"), e.kv_gb, "var(--accent)", "m-kv"], [t("Kısa pencere"), e.swa_gb, "var(--c-swa)", "m-swa"], [t("Hesaplama"), e.compute_gb, "var(--warn)", "m-compute"], [t("Diğer"), e.other_gb, "var(--c-other)", "m-other"]];
    $("#est").innerHTML = `<div class="head-row"><h2>${esc(t("GPU belleği tahmini"))}${ib("m-est")}</h2><span class="mono" style="font-size:26px;font-weight:600">${dec(e.used_gb)} <span class="mute" style="font-size:15px">/ ${e.total_gb} GB</span></span></div>
      <div class="stack">${parts.map(([, v, c]) => `<div style="width:${w(v)};background:${c}"></div>`).join("")}</div>
      <div class="grid4" style="grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;font-size:12px">${parts.map(([n, v, c, id]) => `<div><b style="display:inline-flex;align-items:center;gap:6px"><span style="width:10px;height:10px;border-radius:3px;background:${c}"></span>${esc(n)}${ib(id)}</b><div class="mono">${dec(v)} GB</div></div>`).join("")}</div>
      <div class="verdict ${e.verdict}"><b>${esc(V[0])}</b><span>${esc(V[1])}</span></div>
      <div id="jobbox"></div>
      <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center"><button class="btn primary" id="apply" type="button" ${e.verdict === "no" || same ? "disabled" : ""}>${esc(t("Uygula ve modeli yeniden yükle"))}</button>
        <span class="mute" style="font-size:13px">${esc(same ? t("Bu zaten şu anki ayar.") : t("Yükleme ~1–2 dk sürer, bu sırada istekler kesilir. Model GPU'ya sığmazsa eski ayara otomatik dönülür."))}</span></div>`;
    $("#apply").onclick = async () => {
      if (!(await ask(t("Ayar uygulansın mı?"), `<p>${t("<b>{c}</b> uygulanacak. Ollama yeniden başlar; devam eden <b>tüm istekler kesilir</b> ve 1–2 dakika model kullanılamaz.", { c: st.slots + " × " + K(st.ctx) })}</p>`, t("Uygula"), true))) return;
      if (await act(() => post("/api/model/apply", { slots: st.slots, ctx: st.ctx }), t("Başladı"))) watchJob("#jobbox", () => load());
    };
  };
  const load = async () => {
    const h = await get("/api/model/history");
    if (!$("#hist")) return;
    st.cur = h.current;
    if (!load.done) { st.slots = h.current.slots; st.ctx = h.current.ctx; load.done = true; }
    opts(); est();
    $("#hist").innerHTML = h.history.map((r) => `<tr><td class="mono mute">${esc(dateShort(r.ts * 1000))}</td><td class="mono" style="font-weight:600">${r.slots} × ${K(r.ctx)}</td>
      <td><span class="pill ${r.result === "applied" ? "good" : "bad"}">${esc(r.result === "applied" ? t("Uygulandı") : t("Geri alındı"))}</span></td><td class="mute">${esc(tx(r.note))}</td></tr>`).join("") || `<tr><td class="empty">${esc(t("Panelden henüz ayar değiştirilmedi."))}</td></tr>`;
  };
  load().catch((e) => toast(e.message, true));
  get("/api/job").then((j) => { if (j.state === "running") watchJob("#jobbox", () => load()); });
}

/* ---------- remote models: add / change / key / remove ---------- */
let remJobHtml = "";  // result of the last change, kept across refreshes of the card
const NAME_RE = "[A-Za-z0-9][A-Za-z0-9._:/\\-]{0,63}";
async function remoteEdit(m, onStart) {
  const v1 = await ask(m ? t("{n}: bağlantıyı değiştir", { n: m.name }) : t("Uzak model ekle"),
    `<p class="mute">${esc(t("Önce sunucuya bağlanılır; model listesi, bağlam, slot sayısı ve özellikler sunucudan okunur. Bu adımda hiçbir şey değişmez."))}</p>
     <label>${esc(t("Sunucu adresi (OpenAI uyumlu)"))}<input name="base" required placeholder="http://10.0.0.5:8000/v1" value="${esc(m ? m.api_base : "")}"></label>
     <label>${esc(t("API anahtarı"))}<input name="key" type="password" autocomplete="new-password" placeholder="${esc(m && m.has_key ? t("Boş bırakırsanız mevcut anahtar kullanılır") : t("Gerekmiyorsa boş bırakın"))}"></label>`, t("Bağlan"));
  if (!v1) return;
  toast(t("Sunucuya bağlanılıyor…"));
  const p = await act(() => post("/api/remote/probe", { api_base: v1.base, key: v1.key || null, name: m ? m.name : null }));
  if (!p) return;
  const model = m && p.models.includes(m.model) ? m.model : p.model;
  const val = (a, b, c) => (a != null ? a : b != null ? b : c);
  const test = p.test || {};
  const row = (k, a, b) => (String(a ?? "—") !== String(b ?? "—") ? `<tr><td class="mute">${esc(k)}</td><td class="mono">${esc(a ?? "—")}</td><td class="mono"><b>${esc(b ?? "—")}</b></td></tr>` : "");
  const diff = m ? row(t("Adres"), m.api_base, p.api_base) + row(t("Model"), m.model, model) + row(t("Bağlam"), m.ctx, p.ctx) + row(t("Aynı anda en fazla"), m.parallel, p.parallel)
    + (v1.key ? `<tr><td class="mute">${esc(t("Anahtar"))}</td><td class="mono">${m.key_tail ? "…" + esc(m.key_tail) : "—"}</td><td><b>${esc(t("yeni"))}</b></td></tr>` : "") : "";
  const v2 = await ask(m ? t("{n}: yeni ayar", { n: m.name }) : t("Uzak model ekle"),
    `<p>${esc(t("Motor"))}: <b>${esc(p.engine || t("bilinmiyor"))}</b> · ${test.ok ? `<span class="pill good">${esc(t("Deneme cevabı geldi"))}</span> <span class="mute">${esc(test.seconds)} ${esc(t("sn"))}${test.thinking ? " · " + esc(t("düşünen model")) : ""}</span>` : `<span class="pill bad">${esc(t("Deneme başarısız"))}</span> <span class="mute">${esc(test.error || "")}</span>`}</p>
     ${diff ? `<table style="font-size:12px;margin:4px 0 8px"><thead><tr><th></th><th>${esc(t("Şimdi"))}</th><th>${esc(t("Sunucudan okunan"))}</th></tr></thead><tbody>${diff}</tbody></table>` : ""}
     <label>${esc(t("Sunucudaki model"))}<select name="model">${p.models.map((x) => `<option ${x === model ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label>
     <label>${esc(t("Kullanıcıların göreceği ad"))}<input name="name" required pattern="${NAME_RE}" value="${esc(m ? m.name : model)}"></label>
     ${m ? `<p class="mute" style="font-size:12px">${esc(t("Adı değiştirirseniz bu modeli kullanabilen herkesin izni yeni ada taşınır; kullanıcılar kendi araçlarında da adı değiştirmeli."))}</p>` : ""}
     <div class="grid4" style="grid-template-columns:repeat(3,minmax(0,1fr));gap:10px">
       <label>${esc(t("Bağlam (token)"))}<input name="ctx" type="number" min="1024" required value="${esc(val(p.ctx, m && m.ctx, 32768))}"></label>
       <label>${esc(t("Aynı anda en fazla"))}<input name="parallel" type="number" min="0" value="${esc(val(p.parallel, m && m.parallel, ""))}"></label>
       <label>${esc(t("En uzun cevap"))}<input name="max_output" type="number" min="256" value="${esc(val(m && m.max_output, null, 32768))}"></label></div>
     <div style="display:flex;gap:16px;flex-wrap:wrap">
       <label class="inline"><input type="checkbox" name="vision" ${val(p.vision, m && m.vision, false) ? "checked" : ""}>${esc(t("Görsel"))}</label>
       <label class="inline"><input type="checkbox" name="tools" ${val(p.tools, m && m.tools, true) ? "checked" : ""}>${esc(t("Araç çağrısı"))}</label>
       <label class="inline"><input type="checkbox" name="reasoning" ${(test.thinking || (m && m.reasoning)) ? "checked" : ""}>${esc(t("Düşünme"))}</label></div>
     <p class="sk-warn">${esc(t("Uygulayınca LiteLLM ~30 sn yeniden başlar; o sırada tüm modellerde devam eden istekler kesilir. Model denenir, cevap vermezse eski ayara dönülür."))}</p>`, t("Uygula"));
  if (!v2) return;
  if (await act(() => post("/api/remote/apply", { name: m ? m.name : null, new_name: v2.name, api_base: p.api_base, model: v2.model, key: v1.key || null,
    ctx: +v2.ctx, parallel: +v2.parallel || 0, max_output: +v2.max_output || 32768, vision: v2.vision, tools: v2.tools, reasoning: v2.reasoning, drop_effort: p.drop_effort }))) onStart();
}
async function remoteKey(m, onStart) {
  const v = await ask(t("{n}: anahtarı yenile", { n: m.name }),
    `<p class="mute">${esc(t("Yeni anahtar önce sunucuda denenir; çalışmazsa hiçbir şey değişmez. Kaydedilen anahtar bir daha gösterilmez."))}</p>
     <label>${esc(t("Yeni API anahtarı"))}<input name="key" type="password" autocomplete="new-password" required></label>
     <p class="sk-warn">${esc(t("LiteLLM ~30 sn yeniden başlar; devam eden istekler kesilir."))}</p>`, t("Anahtarı kaydet"));
  if (v && await act(() => post("/api/remote/key", { name: m.name, key: v.key }))) onStart();
}
async function remoteRemove(m, onStart) {
  const v = await ask(t("{n} kaldırılsın mı?", { n: m.name }),
    `<p>${esc(t("Model LiteLLM'den silinir ve kullanıcıların izin listelerinden çıkarılır. Bu modeli kullanan araçlar hata almaya başlar."))}</p>
     <p class="sk-warn">${esc(t("LiteLLM ~30 sn yeniden başlar; devam eden istekler kesilir."))}</p>`, t("Kaldır"), true);
  if (v && await act(() => post("/api/remote/remove", { name: m.name }))) onStart();
}

function watchJob(sel, onDone) {
  const tick = async () => {
    let j; try { j = await get("/api/job"); } catch (e) { return; }
    const box = $(sel); if (!box) return;
    const el = Math.round(Date.now() / 1000 - j.started);
    box.innerHTML = `<div class="jobbox"><b>${j.state === "running" ? "⏳ " : j.state === "error" ? esc(t("Hata")) + " · " : "✓ "}${esc(tx(j.state === "error" ? j.error : j.step))}</b>
      <span class="mute mono" style="font-size:12px">${j.log.map((l) => esc(new Date(l[0] * 1000).toLocaleTimeString(LOC()) + "  " + tx(l[1]))).join("<br>")}</span>
      ${j.state === "done" && j.result && j.result.result ? `<span class="pill ${j.result.result === "applied" ? "good" : "bad"}">${esc(j.result.result === "applied" ? t("Uygulandı") : t("Geri alındı"))} · ${esc(tx(j.result.note))}</span>` : ""}
      ${j.state === "running" ? `<span class="mute" style="font-size:12px">${el} ${esc(t("sn"))}</span>` : ""}</div>`;
    if (j.state !== "running") { clearInterval(iv); timers = timers.filter((x) => x !== iv); if (onDone) onDone(j); }
  };
  const iv = setInterval(tick, 2000); timers.push(iv); tick();
}

/* ================= TEST ================= */
function viewTest(root) {
  root.innerHTML = `<div><h1>${esc(t("Test"))}</h1><span class="sub">${esc(t("Modelin hızını ölçün, panelden soru sorup ayarları deneyin"))}</span></div>
    ${intro("test")}
    <section class="card"><div class="head-row"><div><h2>${esc(t("Hız testi"))}</h2><span class="sub">${esc(t("Kısa, 20K ve 60K token girdiyle ölçer · 2–4 dk sürer, slot kullanır"))}${MODELS.length > 1 ? " · " + esc(t("yalnızca {m}", { m: MODELS[0] })) : ""}</span></div>
      <div style="display:flex;gap:12px;flex-wrap:wrap;align-items:center"><label class="inline"><input type="checkbox" id="b-par" checked style="width:18px;height:18px;min-height:0">${esc(t("Eşzamanlı yük testi de yap"))}</label><button class="btn primary" id="b-run" type="button">${esc(t("Testi başlat"))}</button></div></div>
      <div id="b-job"></div>
      <div class="scroll"><table><thead><tr><th>${esc(t("Tarih"))}</th><th>${esc(t("Ayar"))}</th><th class="r">${esc(t("Cevap hızı"))}${ib("b-gen")}</th><th class="r">${esc(t("Girdi okuma (20K)"))}${ib("b-prefill")}</th><th class="r">${esc(t("Girdi okuma (60K)"))}</th><th class="r">${esc(t("Eşzamanlı, kişi başı"))}${ib("b-par")}</th></tr></thead><tbody id="b-list"></tbody></table></div></section>
    <section class="card" style="flex-direction:row;flex-wrap:wrap;gap:24px">
      <div style="flex:1 1 340px;display:flex;flex-direction:column;gap:14px"><h2>${esc(t("Deneme alanı"))}</h2>
        ${MODELS.length > 1 ? `<label>${esc(t("Model"))}<select id="p-model">${MODELS.map((m) => `<option>${esc(m)}</option>`).join("")}</select></label>` : ""}
        <label>${esc(t("Soru"))}<textarea id="p-q" rows="6">${esc(t("Bir Docker Compose dosyasında healthcheck nasıl yazılır? Kısa bir örnek ver."))}</textarea></label>
        <div><b style="font-size:13px;color:var(--ink2)">${esc(t("Düşünme seviyesi"))}</b>${ib("think")}<div class="seg" id="p-think" role="group" aria-label="${esc(t("Düşünme seviyesi"))}" style="margin-top:6px;width:max-content">${["none", "low", "medium", "high"].map((x) => `<button type="button" data-t="${x}" aria-pressed="${x === "low"}">${x}</button>`).join("")}</div></div>
        <label>${esc(t("En fazla token"))}<input type="number" id="p-max" value="2000" min="64" max="16384" style="width:160px"></label>
        <button class="btn dark" id="p-go" type="button" style="align-self:flex-start">${esc(t("Gönder"))}</button>
        <span class="mute" style="font-size:12px">${esc(t("Doğrudan modele gider; kullanım kayıtlarına ve kotalara yazılmaz."))}</span></div>
      <div style="flex:2 1 520px;min-width:0;display:flex;flex-direction:column;gap:12px" id="p-out"><p class="empty">${esc(t("Cevap burada görünecek."))}</p></div></section>`;
  let think = "low";
  $$("#p-think button").forEach((b) => b.onclick = () => { think = b.dataset.t; $$("#p-think button").forEach((x) => x.setAttribute("aria-pressed", x === b)); });
  $("#p-go").onclick = async () => {
    const btn = $("#p-go"); btn.disabled = true; btn.textContent = t("Bekleniyor…");
    $("#p-out").innerHTML = `<p class="empty">${esc(t("Model düşünüyor…"))}</p>`;
    const r = await act(() => post("/api/playground", { prompt: $("#p-q").value, think, max_tokens: +$("#p-max").value, model: $("#p-model")?.value }));
    btn.disabled = false; btn.textContent = t("Gönder");
    if (!$("#p-out")) return;
    if (!r) { $("#p-out").innerHTML = `<p class="err">${esc(t("Cevap alınamadı."))}</p>`; return; }
    $("#p-out").innerHTML = `<div class="chips">${r.first_s == null ? "" : `<span class="pill acc">${esc(t("İlk token {n} sn", { n: dec(r.first_s) }))}</span>`}<span class="pill acc">${esc(t("Toplam {n} sn", { n: dec(r.total_s) }))}</span><span class="pill acc">${r.tps ?? "—"} ${esc(t("tok/sn"))}</span><span class="pill">${num(r.eval_count)} token${r.done_reason === "length" ? " · " + esc(t("sınıra ulaştı")) : ""}</span></div>
      ${r.thinking ? `<details><summary>${esc(t("Düşünme"))}</summary><pre></pre></details>` : ""}
      <div class="answer"></div>${!r.content && r.done_reason === "length" ? `<p class="err">${esc(t("Cevap boş: token sınırı düşünme aşamasında doldu. Sınırı artırın veya düşünme seviyesini düşürün."))}</p>` : ""}`;
    if (r.thinking) $("#p-out details pre").textContent = r.thinking;
    $("#p-out .answer").textContent = r.content || t("(boş)");
  };
  const list = async () => {
    let d; try { d = await get("/api/bench"); } catch (e) { return; }
    if (!$("#b-list")) return;
    $("#b-list").innerHTML = d.runs.map((r, i) => { const x = r.data; return `<tr class="${i === 0 ? "sel" : ""}"><td class="mono mute">${esc(dateShort(r.ts * 1000))}</td><td class="mono" style="font-weight:600">${esc(r.cfg)}${x.others_busy ? ` <span class="pill warn" title="${esc(t("Test sırasında başka kullanıcıların isteği çalışıyordu; sonuçlar normalden düşük çıkar."))}">${esc(t("başka istek vardı"))}</span>` : ""}</td>
      <td class="r mono" style="font-weight:600">${x.short?.gen_tps ?? "—"} ${esc(t("tok/sn"))}</td><td class="r mono">${num(x.p20?.prefill_tps)} ${esc(t("tok/sn"))}</td><td class="r mono">${num(x.p60?.prefill_tps)} ${esc(t("tok/sn"))}</td>
      <td class="r mono">${x.parallel ? esc(t("{v} tok/sn ({n} istek)", { v: x.parallel.per_req_tps, n: x.parallel.n })) : "—"}</td></tr>`; }).join("") || `<tr><td colspan="6" class="empty">${esc(t("Henüz test yapılmadı."))}</td></tr>`;
  };
  $("#b-run").onclick = async () => {
    let busyNow = 0; try { busyNow = (await get("/api/live")).busy || 0; } catch (e) { /* ignore */ }
    const warnBusy = busyNow ? `<div class="alert warn"><div><b>${esc(t("Şu an {n} slot dolu", { n: busyNow }))}</b><span>${esc(t("Başka kullanıcıların isteği çalışırken ölçülen hızlar normalden çok düşük çıkar ve test onları da yavaşlatır. Sunucu boşken denemeniz önerilir."))}</span></div></div>` : "";
    if (!(await ask(t("Hız testi başlatılsın mı?"), `${warnBusy}<p>${esc(t("Test 2–4 dakika sürer ve slotları kullanır; bu sırada kullanıcılar biraz yavaşlık görebilir."))}</p>`, t("Başlat")))) return;
    if (await act(() => post("/api/bench", { parallel: $("#b-par").checked }), t("Test başladı"))) watchJob("#b-job", list);
  };
  list();
  get("/api/job").then((j) => { if (j.state === "running" && j.kind === "bench") watchJob("#b-job", list); });
}

/* ================= REPORT ================= */
let repPeriod = "month";
function viewReport(root) {
  root.innerHTML = `<div class="head"><div><h1>${esc(t("Yönetim raporu"))}</h1><span class="sub" id="r-range"></span></div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center"><div class="seg" id="r-per" role="group" aria-label="${esc(t("Dönem"))}">${[["week", t("Bu hafta")], ["month", t("Bu ay")], ["30d", t("Son 30 gün")]].map(([k, v]) => `<button type="button" data-p="${k}" aria-pressed="${k === repPeriod}">${esc(v)}</button>`).join("")}</div>
      <button class="btn primary" id="r-pdf" type="button">${esc(t("PDF indir"))}</button></div></div>
    ${intro("report")}
    <div id="r-body"><p class="empty">${esc(t("Hazırlanıyor…"))}</p></div>`;
  $$("#r-per button").forEach((b) => b.onclick = () => { repPeriod = b.dataset.p; viewReport(root); });
  $("#r-pdf").onclick = () => window.print();
  const box = $("#r-body");
  const load = (first) => get("/api/report?period=" + repPeriod).then((d) => {
    if (!box.isConnected) return;
    const s = d.summary;
    const ms = d.models || [], cost = d.cost;
    const pf = Math.max(0, ...ms.map((m) => (m.price && m.price.in != null && m.price.fetched) || 0));
    const stale = ms.some((m) => m.price && m.price.stale);
    const approx = ms.filter((m) => m.price && m.price.approx && m.price.in != null);
    const label = { week: t("Bu hafta"), month: t("Bu ay"), "30d": t("Son 30 günde") }[repPeriod];
    $("#r-range").textContent = new Date(d.start + "Z").toLocaleDateString(LOC(), { day: "numeric", month: "long" }) + " – " + new Date(d.end + "Z").toLocaleDateString(LOC(), { day: "numeric", month: "long", year: "numeric" });
    const maxW = Math.max(1, ...d.weeks.map((w) => w.requests));
    $("#r-body").innerHTML = `
      <section class="dark-hero"><div style="flex:1 1 380px;display:flex;flex-direction:column;gap:8px"><span class="tag">${esc(t("{p} ÖZET", { p: label.toLocaleUpperCase(LOC()) }))}</span>
        <span class="big">${t("{p} {n} kişi şirket içi yapay zekayı {r} kez kullandı. Aynı kullanım OpenRouter'da yaklaşık <em>{c}</em> tutardı.", { p: esc(label), n: num(s.people), r: num(s.n), c: money(cost) })}</span></div>
        <div class="grid4" style="flex:1 1 380px;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px">
          <div class="kpi"><span class="v">${num(s.people)}</span><span class="s">${esc(t("aktif kullanıcı"))}</span></div>
          <div class="kpi"><span class="v">${tok(s.pin + s.pout)}</span><span class="s">token</span></div>
          <div class="kpi"><span class="v">${d.uptime_pct == null ? "—" : (LANG === "en" ? dec(d.uptime_pct) + "%" : "%" + dec(d.uptime_pct))}</span><span class="s">${esc(t("erişilebilirlik"))}${ms.length > 1 ? " · " + esc(MODELS[0] || "") : ""}</span></div></div></section>
      <div class="row" style="margin-top:24px">
        <section class="card" style="flex:3 1 560px"><h2>${esc(t("Haftalık kullanım"))}</h2>
          <div class="bars" style="grid-template-columns:repeat(${Math.max(1, d.weeks.length)},minmax(0,1fr));height:180px;gap:40px">${d.weeks.map((w) => `<div class="col"><span>${num(w.requests)}</span><div class="a" style="height:${(150 * w.requests) / maxW}px;border-radius:6px"></div></div>`).join("")}</div>
          <div class="bar-labels" style="grid-template-columns:repeat(${Math.max(1, d.weeks.length)},minmax(0,1fr));gap:40px">${d.weeks.map((w) => `<span>${esc(t("{d} haftası", { d: new Date(w.week + "T12:00").toLocaleDateString(LOC(), { day: "numeric", month: "short" }) }))}</span>`).join("")}</div></section>
        <section class="card" style="flex:2 1 380px"><h2>${esc(t("Bulut karşılığı"))}${ib("cloud")}</h2>
          ${ms.map((m) => { const pr = m.price || {}; return `<div class="mcost"><div class="kv"><b>${esc(m.name)}</b><span class="mono">${money(m.cost)}</span></div>
            <div class="kv"><span class="mute">${esc(t("Giriş token"))}</span><span class="mono">${tok(m.pin)} × ${pr.in == null ? "—" : "$" + pr.in} / 1M</span></div>
            <div class="kv"><span class="mute">${esc(t("Çıkış token"))}</span><span class="mono">${tok(m.pout)} × ${pr.out == null ? "—" : "$" + pr.out} / 1M</span></div></div>`; }).join("")}
          <div class="kv"><b>${esc(t("Tahmini bulut maliyeti"))}</b><b class="mono">${money(cost)}</b></div>
          <span class="mute" style="font-size:12px">${esc(t("Kaynak: OpenRouter · {m}", { m: ms.filter((m) => m.price && m.price.in != null).map((m) => m.price.name).join(", ") || "—" }))}${pf ? " · " + esc(t("{d} itibarıyla", { d: dateShort(pf * 1000) })) : ""}${stale ? `<br><span style="color:var(--warn-ink)">${esc(pf ? t("OpenRouter'a ulaşılamadı; son alınan fiyat gösteriliyor.") : t("OpenRouter'a ulaşılamadı, fiyat alınamadı."))}</span>` : ""}${approx.map((m) => `<br>${esc(t("{m} OpenRouter'da yok; en yakın model {p} fiyatı kullanıldı.", { m: m.name, p: m.price.name }))}`).join("")}${(d.unpriced || []).length && !stale ? `<br><span style="color:var(--warn-ink)">${esc(t("Fiyatı bilinmediği için toplama girmeyen: {m}", { m: d.unpriced.join(", ") }))}</span>` : ""}<br>${esc(t("Sunucunun elektrik ve donanım maliyeti dahil değildir."))}</span></section></div>
      ${ms.length > 1 ? `<section class="card" style="margin-top:24px"><h2>${esc(t("Model bazında"))}${ib("bymodel")}</h2><div class="scroll"><table><thead><tr><th>${esc(t("Model"))}</th><th class="r">${esc(t("İstek"))}</th><th class="r">${esc(t("Token"))}</th><th class="r">${esc(t("Kişi"))}</th><th class="r">${esc(t("Erişilebilirlik"))}</th><th class="r">${esc(t("Bulut karşılığı"))}</th></tr></thead><tbody>${ms.map((m) => `<tr><td style="font-weight:700">${esc(m.name)}</td><td class="r mono">${num(m.requests)}</td><td class="r mono">${tok(m.pin + m.pout)}</td><td class="r mono">${num(m.people)}</td><td class="r mono">${m.uptime_pct == null ? "—" : LANG === "en" ? dec(m.uptime_pct) + "%" : "%" + dec(m.uptime_pct)}</td><td class="r mono">${money(m.cost)}</td></tr>`).join("")}</tbody></table></div></section>` : ""}
      <div class="row" style="margin-top:24px">
        <section class="card"><h2>${esc(t("En aktif kullanıcılar"))}${ib("people")}</h2>${d.top.map((x, i) => `<div style="display:grid;grid-template-columns:24px minmax(0,1fr) 80px;gap:12px;align-items:center;padding:8px 0;border-top:1px solid var(--line2)"><span class="mono mute">${i + 1}</span><div><b>${esc(tx(x.name))}</b><div class="bar" style="height:6px;margin-top:4px"><i style="width:${(100 * x.requests) / (d.top[0].requests || 1)}%"></i></div></div><span class="mono" style="text-align:right">${num(x.requests)}</span></div>`).join("") || `<p class="empty">${esc(t("Veri yok."))}</p>`}</section>
        <section class="card"><h2>${esc(t("Nasıl kullanılıyor"))}${ib("mix")}</h2>${d.mix.map((m, i) => `<div style="display:flex;flex-direction:column;gap:6px"><div style="display:flex;justify-content:space-between"><b>${esc(tx(m.label))}</b><span class="mono mute">${P(m.pct)}</span></div><div class="bar" style="height:10px"><i style="width:${m.pct}%;background:${["var(--accent)", "#5b9be0", "#8cbcec", "#bcd6f2"][i] || "#bcd6f2"}"></i></div></div>`).join("") || `<p class="empty">${esc(t("Veri yok."))}</p>`}
          <span class="mute" style="font-size:12px">${d.avg_busy_pct != null ? esc(t("Sunucu doluluğu: ortalama {p}", { p: P(d.avg_busy_pct) })) : ""}${d.peak ? esc(t(", en yoğun saat {d} {h}:00 ({p}).", { d: weekday(d.peak.weekday), h: String(d.peak.hour).padStart(2, "0"), p: P(d.peak.busy_pct) })) : ""}</span></section></div>`;
  }).catch((e) => { if (first && box.isConnected) toast(e.message, true); });
  load(true);
  timers.push(setInterval(() => { if (box.isConnected && !$(".tip")) load(); }, 60000));
}

boot().then(() => { if ($("#app").hidden) showLogin(); });
