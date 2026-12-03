/* VolunteerConnect live dashboard.
   Method: short polling of /api/state/ every 3 s (FR-04). Chosen over WebSockets/SSE because it
   works on Render's free web service with plain gunicorn and needs no extra infrastructure.
   The page always shows the time of the last successful update and a clear stale state. */
(() => {
  const app = document.getElementById("app");
  if (!app) return;
  const STATE_URL = app.dataset.stateUrl;
  const BASE = app.dataset.shiftsBase;
  const CAN_MANAGE = app.dataset.canManage === "1";
  const csrf = () => document.querySelector('meta[name="csrf-token"]').content;
  const POLL_MS = 3000;
  const CIRC = 2 * Math.PI * 18;

  const $ = (id) => document.getElementById(id);
  const live = $("live"), liveTitle = $("live-title"), liveSub = $("live-sub");
  const shiftsEl = $("shifts"), emptyEl = $("shifts-empty");
  const cards = new Map();
  const seenFeed = new Set();
  let lastOk = null, fails = 0, lastTicker = "", lastOrder = "", busy = false;

  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  };

  /* ---------- connection state ---------- */
  function setLive(state, title, sub) {
    live.dataset.state = state;
    liveTitle.textContent = title;
    liveSub.textContent = sub;
    app.classList.toggle("stale", state === "stale");
    $("vc-retry").hidden = state !== "stale";
  }

  /* ---------- count-up numbers ---------- */
  function countTo(node, to) {
    const from = Number(node.dataset.v || 0);
    if (from === to) return;
    node.dataset.v = to;
    node.classList.remove("pop"); void node.offsetWidth; node.classList.add("pop");
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { node.textContent = to; return; }
    const t0 = performance.now(), dur = 700;
    const step = (t) => {
      const p = Math.min((t - t0) / dur, 1);
      node.textContent = Math.round(from + (to - from) * (1 - Math.pow(1 - p, 3)));
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  /* ---------- shift cards ---------- */
  function buildCard(s) {
    const card = el("article", "shift");
    card.dataset.id = s.id;

    const ring = el("div", "ring");
    ring.innerHTML = '<svg viewBox="0 0 44 44"><circle class="track" cx="22" cy="22" r="18"></circle><circle class="bar" cx="22" cy="22" r="18"></circle></svg>';
    ring.appendChild(el("span", "ring-n"));

    const body = el("div", "shift-body");
    const link = el("a", "shift-title"); link.href = BASE + s.id + "/";
    body.append(link, el("p", "meta"), el("p", "when"), el("div", "pills"), el("p", "conflict"));

    const actions = el("div", "actions");
    const btn = el("button", "btn small", "");
    btn.type = "button";
    btn.addEventListener("click", () => act(card));
    actions.appendChild(btn);

    if (CAN_MANAGE) {
      const form = el("form", "cap");
      const input = el("input"); input.type = "number"; input.min = 1; input.max = 500; input.setAttribute("aria-label", "New capacity");
      const save = el("button", "btn small ghost", "Set seats"); save.type = "submit";
      form.append(input, save);
      form.addEventListener("submit", (e) => { e.preventDefault(); setCapacity(card, input.value); });
      actions.appendChild(form);
    }
    body.appendChild(actions);
    card.append(ring, body);
    card._s = null;
    return card;
  }

  function paint(card, s) {
    const prev = card._s;
    card._s = s;
    const ratio = Math.min(s.confirmed / s.capacity, 1);
    card.querySelector(".bar").style.strokeDashoffset = String(CIRC * (1 - ratio));
    card.querySelector(".ring-n").textContent = s.confirmed + "/" + s.capacity;
    card.querySelector(".shift-title").textContent = s.title;
    card.querySelector(".meta").textContent = s.event + " - " + s.zone;
    card.querySelector(".when").textContent = s.when;

    const pills = card.querySelector(".pills");
    pills.replaceChildren();
    pills.appendChild(el("span", "pill " + (s.vacancies ? "ok" : "full"), s.vacancies ? s.vacancies + " seat" + (s.vacancies > 1 ? "s" : "") + " open" : "Full"));
    if (s.waitlisted) pills.appendChild(el("span", "pill waitlisted", s.waitlisted + " waiting"));
    if (s.my_status) pills.appendChild(el("span", "pill " + s.my_status, "You: " + s.my_status));

    const conflict = card.querySelector(".conflict");
    conflict.textContent = s.conflict ? "Clashes with your shift: " + s.conflict : "";
    conflict.hidden = !s.conflict;

    card.classList.toggle("full", s.vacancies === 0);
    card.classList.toggle("mine", s.my_status === "confirmed");
    card.classList.toggle("clash", !!s.conflict);

    const btn = card.querySelector(".actions > .btn");
    btn.disabled = false;
    btn.className = "btn small";
    if (s.my_status === "confirmed") { btn.textContent = "Withdraw"; btn.classList.add("ghost"); }
    else if (s.my_status === "waitlisted") { btn.textContent = "Leave waitlist"; btn.classList.add("ghost"); }
    else if (s.conflict) { btn.textContent = "Clash - can't join"; btn.classList.add("ghost"); btn.disabled = true; }
    else if (s.vacancies === 0) { btn.textContent = "Join waitlist"; btn.classList.add("amber"); }
    else { btn.textContent = "Sign up"; btn.classList.add("primary"); }

    const input = card.querySelector(".cap input");
    if (input && document.activeElement !== input) input.value = s.capacity;

    if (prev && (prev.confirmed !== s.confirmed || prev.capacity !== s.capacity || prev.waitlisted !== s.waitlisted || prev.my_status !== s.my_status)) {
      card.classList.remove("flash"); void card.offsetWidth; card.classList.add("flash");
    }
  }
/* ---------- dashboard filters ---------- */

  let allShifts = [];
  let selectedZone = "";

  const searchInput = $("vc-search");
  const availableInput = $("vc-available");
  const myShiftsInput = $("vc-my-shifts");
  const zoneFilters = $("vc-zone-filters");
  const resultCount = $("vc-result-count");

  function applyFilters() {
    const query = searchInput.value.trim().toLowerCase();

    const filtered = allShifts.filter((s) => {
      const text = [s.title, s.event, s.zone]
        .join(" ").toLowerCase();

      return (
        (!query || text.includes(query)) &&
        (!selectedZone || s.zone === selectedZone) &&
        (!availableInput.checked || s.vacancies > 0) &&
        (!myShiftsInput.checked ||
          ["confirmed", "waitlisted"].includes(s.my_status))
      );
    });

    renderShifts(filtered);

    resultCount.textContent =
      "Showing " + filtered.length +
      " of " + allShifts.length + " shifts";
  }

  function updateZoneFilters(zones) {
    const names = [...new Set(zones.map(z => z.name))];

    $("vc-zone-count").textContent = names.length;

    if (selectedZone && !names.includes(selectedZone)) {
      selectedZone = "";
    }

    zoneFilters.replaceChildren();

    ["", ...names].forEach((name) => {
      const button = el(
        "button",
        "btn small " +
          (selectedZone === name ? "primary" : "ghost"),
        name || "All zones"
      );

      button.type = "button";
      button.dataset.zone = name;
      button.setAttribute(
        "aria-pressed",
        String(selectedZone === name)
      );

      zoneFilters.appendChild(button);
    });
  }

  zoneFilters.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-zone]");
    if (!button) return;

    selectedZone = button.dataset.zone;

    zoneFilters.querySelectorAll("button").forEach((b) => {
      const active = b.dataset.zone === selectedZone;
      b.classList.toggle("primary", active);
      b.classList.toggle("ghost", !active);
      b.setAttribute("aria-pressed", String(active));
    });

    applyFilters();
  });

  searchInput.addEventListener("input", applyFilters);
  availableInput.addEventListener("change", applyFilters);
  myShiftsInput.addEventListener("change", applyFilters);

  $("vc-clear-filters").addEventListener("click", () => {
    searchInput.value = "";
    availableInput.checked = false;
    myShiftsInput.checked = false;
    selectedZone = "";

    zoneFilters.querySelector('button[data-zone=""]').click();
  });

  $("vc-retry").addEventListener("click", refresh);

  /* ---------- end dashboard filters ---------- */
  function renderShifts(list) {
    const ids = new Set(list.map((s) => s.id));
    cards.forEach((card, id) => {
      if (!ids.has(id)) { card.classList.add("leave"); setTimeout(() => card.remove(), 400); cards.delete(id); }
    });
    list.forEach((s) => {
      let card = cards.get(s.id);
      if (!card) { card = buildCard(s); card.classList.add("enter"); cards.set(s.id, card); shiftsEl.appendChild(card); }
      paint(card, s);
    });
    const order = list.map((s) => s.id).join(",");
    if (order !== lastOrder) { list.forEach((s) => shiftsEl.appendChild(cards.get(s.id))); lastOrder = order; }
    emptyEl.hidden = list.length > 0;
  }

  /* ---------- side panels ---------- */
  function renderZones(zones) {
    const box = $("zones");
    if (!zones.length) { box.replaceChildren(el("p", "muted", "Zones appear when shifts are published.")); return; }
    box.replaceChildren(...zones.map((z) => {
      const pct = z.capacity ? Math.round((z.confirmed / z.capacity) * 100) : 0;
      const row = el("div", "zone");
      const head = el("div", "zone-head"); head.append(el("span", "", z.name), el("b", "", z.confirmed + "/" + z.capacity));
      const bar = el("div", "bar-track"); const fill = el("i"); fill.style.width = pct + "%"; bar.appendChild(fill);
      row.append(head, bar);
      return row;
    }));
  }

  function renderNews(items) {
    const ul = $("news");
    if (!items.length) { ul.replaceChildren(el("li", "muted", "Nothing announced yet.")); return; }
    ul.replaceChildren(...items.map((n) => {
      const li = el("li");
      li.append(el("b", "", n.title), el("span", "muted", (n.zone ? n.zone + " - " : "") + n.time));
      if (n.body) li.appendChild(el("p", "", n.body));
      return li;
    }));
  }

  function renderFeed(items) {
    const ul = $("feed");
    if (!items.length) return;
    if (ul.querySelector(".muted")) ul.replaceChildren();
    const fresh = items.filter((a) => !seenFeed.has(a.id)).reverse();
    fresh.forEach((a) => {
      seenFeed.add(a.id);
      const li = el("li", "feed-item " + a.result);
      li.append(el("time", "", a.time), el("span", "", a.text));
      if (ul.children.length || seenFeed.size > fresh.length) li.classList.add("enter");
      ul.prepend(li);
    });
    while (ul.children.length > 12) ul.lastElementChild.remove();
  }

  function renderTicker(state) {
    const parts = [];
    state.shifts.filter((s) => s.vacancies > 0).slice(0, 6).forEach((s) => parts.push(s.vacancies + " seat" + (s.vacancies > 1 ? "s" : "") + " open: " + s.title + " (" + s.day + ")"));
    state.announcements.slice(0, 2).forEach((n) => parts.push("Notice: " + n.title));
    state.feed.slice(0, 5).forEach((a) => parts.push(a.time + " " + a.text));
    const sig = parts.join("|");
    if (sig === lastTicker) return;
    lastTicker = sig;
    const track = $("ticker");
    const items = parts.length ? parts : ["No live activity yet - sign up for a shift to see it here."];
    track.replaceChildren(...items.concat(items).map((t) => el("span", "", t)));
    track.style.setProperty("--dur", Math.max(28, items.join("").length * 0.16) + "s");
  }

  /* ---------- polling ---------- */
  async function refresh() {
    if (busy) return;
    busy = true;
    try {
      const r = await fetch(STATE_URL, { headers: { "X-Requested-With": "fetch", Accept: "application/json" }, cache: "no-store" });
      if (r.redirected || !(r.headers.get("content-type") || "").includes("json")) { window.location.reload(); return; }
      if (!r.ok) throw new Error("HTTP " + r.status);
      const state = await r.json();
      fails = 0; lastOk = state.server_time;
      setLive("live", "Live", "Last updated " + state.server_time);
      Object.entries(state.stats).forEach(([k, v]) => { const n = document.querySelector('[data-stat="' + k + '"]'); if (n) countTo(n, v); });
      allShifts = state.shifts;
updateZoneFilters(state.zones);
applyFilters();

renderZones(state.zones);
renderNews(state.announcements);
renderFeed(state.feed);
renderTicker(state);
      if (state.pending_roles) $("hero-sub").textContent = state.pending_roles + " role request(s) waiting for your approval.";
    } catch (err) {
      fails += 1;
      if (fails >= 2 || !lastOk) {
        setLive("stale", "Disconnected", lastOk ? "Showing data from " + lastOk + ". Retrying..." : "Can't reach the server. Retrying...");
      }
    } finally { busy = false; }
  }

  /* ---------- actions ---------- */
  async function post(url, body) {
    try {
      const r = await fetch(url, {
        method: "POST",
        headers: { "X-CSRFToken": csrf(), "X-Requested-With": "fetch", Accept: "application/json", "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams(body || {}),
      });
      if (!(r.headers.get("content-type") || "").includes("json")) throw new Error("not json");
      const data = await r.json();
      window.VC.toast(data.message, data.ok ? "success" : "error");
    } catch (e) {
      window.VC.toast("Could not reach the server. Nothing was changed - try again.", "error");
    }
    refresh();
  }
  function act(card) {
    const s = card._s;
    const withdraw = s.my_status === "confirmed" || s.my_status === "waitlisted";
    card.querySelector(".actions > .btn").disabled = true;
    post(BASE + s.id + "/" + (withdraw ? "withdraw" : "signup") + "/");
  }
  function setCapacity(card, value) { post(BASE + card._s.id + "/capacity/", { capacity: value }); }

  refresh();
  setInterval(() => { if (!document.hidden) refresh(); }, POLL_MS);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  window.addEventListener("offline", () => setLive("stale", "Disconnected", "You are offline" + (lastOk ? ". Showing data from " + lastOk + "." : ".")));
  window.addEventListener("online", refresh);
})();
