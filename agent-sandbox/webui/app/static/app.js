"use strict";
const $ = (id) => document.getElementById(id);
let items = [], sel = null, view = null, term, fit, sock;

const api = async (path, opts) => {
  const r = await fetch("/api" + path, opts);
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
};
const post = (p, body) => api(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
const cur = () => items.find((i) => i.name === sel);

async function refresh() {
  try {
    const d = await api("/sandboxes");
    items = d.items; $("ns").textContent = "ns: " + d.namespace;
  } catch (e) { return; }
  const ul = $("list"); ul.innerHTML = "";
  for (const i of items) {
    const li = document.createElement("li");
    li.className = i.name === sel ? "sel" : "";
    const dot = Object.assign(document.createElement("span"), { className: "dot " + (i.paused ? "paused" : i.ready ? "ready" : "") });
    const sm = Object.assign(document.createElement("small"), { textContent: `${i.agent || "?"} · ${i.kind}${i.paused ? " · paused" : ""}` });
    li.append(dot, i.name, sm);
    li.onclick = () => select(i.name);
    ul.appendChild(li);
  }
  syncButtons();
}

function syncButtons() {
  const i = cur();
  $("active").textContent = i ? i.name : "no sandbox selected";
  document.querySelectorAll("[data-view]").forEach((b) => {
    b.disabled = !i || i.paused || !i.ready || (b.dataset.view === "run" && i.agent !== "goose");
    b.classList.toggle("on", b.dataset.view === view);
  });
  $("pause").disabled = !i || i.kind !== "sandbox" || i.paused;
  $("resume").disabled = !i || !i.paused;
  $("delete").disabled = !i;
}

function select(name) { sel = name; closeView(); view = null; refresh(); }

function closeView() {
  if (sock) { sock.close(); sock = null; }
  $("web").src = "about:blank";
  $("terminal").hidden = $("web").hidden = $("runpane").hidden = true;
}

function open(v) {
  closeView(); view = v; syncButtons();
  if (v === "shell" || v === "agent") {
    $("terminal").hidden = false;
    if (!term) {
      term = new Terminal({ cursorBlink: true, fontSize: 13 });
      fit = new FitAddon.FitAddon(); term.loadAddon(fit); term.open($("terminal"));
      window.addEventListener("resize", () => view && fit.fit());
      term.onData((d) => sock && sock.readyState === 1 && sock.send(JSON.stringify({ type: "input", data: d })));
      term.onResize(sendResize);
    }
    term.reset(); fit.fit();
    sock = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/sandboxes/${sel}/pty?mode=${v}`);
    sock.onopen = sendResize;
    sock.onmessage = (e) => term.write(e.data);
    sock.onclose = () => term.write("\r\n[disconnected]\r\n");
    term.focus();
  } else if (v === "web") {
    $("web").hidden = false; $("web").src = `/api/sandboxes/${sel}/web/`;
  } else if (v === "run") {
    $("runpane").hidden = false;
  }
}
function sendResize() { if (sock && sock.readyState === 1) sock.send(JSON.stringify({ type: "resize", rows: term.rows, cols: term.cols })); }

async function create(mode) {
  const btn = $(mode === "warm" ? "claim" : "new"); btn.disabled = true;
  try {
    const r = await post("/sandboxes", { agent: $("agent").value, name: $("name").value.trim() || null, mode });
    $("name").value = ""; sel = r.name; await refresh();
  } catch (e) { alert(e.message); } finally { btn.disabled = false; }
}

async function run() {
  const f = $("runfile").files[0]; if (!f) return;
  const fd = new FormData(); fd.append("file", f);
  const out = $("runout"); out.textContent = ""; $("runbtn").disabled = true;
  try {
    const r = await fetch(`/api/sandboxes/${sel}/run`, { method: "POST", body: fd });
    if (!r.ok) throw new Error((await r.json()).detail);
    const rd = r.body.getReader(), dec = new TextDecoder();
    for (;;) { const { done, value } = await rd.read(); if (done) break; out.textContent += dec.decode(value); out.scrollTop = out.scrollHeight; }
  } catch (e) { out.textContent += "\n[error] " + e.message; } finally { $("runbtn").disabled = false; }
}

const act = (verb) => async () => { try { await post(`/sandboxes/${sel}/${verb}`); } catch (e) { alert(e.message); } closeView(); refresh(); };

$("new").onclick = () => create("persistent");
$("claim").onclick = () => create("warm");
document.querySelectorAll("[data-view]").forEach((b) => (b.onclick = () => open(b.dataset.view)));
$("pause").onclick = act("pause");
$("resume").onclick = act("resume");
$("delete").onclick = async () => {
  if (!confirm(`Delete ${sel}? A persistent sandbox's PVC is deleted too.`)) return;
  try { await api("/sandboxes/" + sel, { method: "DELETE" }); } catch (e) { alert(e.message); }
  closeView(); sel = null; view = null; refresh();
};
$("runbtn").onclick = run;
refresh(); setInterval(refresh, 4000);
