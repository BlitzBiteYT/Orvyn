"use strict";
const $ = (s) => document.querySelector(s),
  $$ = (s) => Array.from(document.querySelectorAll(s)),
  app = $("#app"),
  modal = $("dialog"),
  toast = $("output");
let cxChips = [];
let token = location.hash.slice(1),
  csrf = "",
  pin = false,
  D,
  tab = "Manager Chat",
  slot = "W01",
  proposal,
  mode = "Chat",
  depth = "Standard",
  archived = false,
  selected = [],
  typing = "",
  previewDraft = null,
  noticeTimer,
  streaming = false;
history.replaceState(null, "", "/");
const tabs = [
    "Manager Chat",
    "Worker Models",
    "Team Presets",
    "Files",
    "Approvals",
    "Collaboration",
    "Develop",
    "Goals",
    "Usage", "Connect",
  ],
  ids = ["W01", "W02", "W03", "W04", "M01", "R01"],
  name = (s) => avatars.shapes[ids.indexOf(s)],
  avatar = (s, hero = false) =>
    `<div class="avatar ${hero ? "hero" : ""}">${avatars.robot(ids.indexOf(s), {})}</div>`;
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
function btn(action, label, value = "", cls = "") {
  return `<button data-do="${action}" data-v="${esc(value)}" class="${cls}">${esc(label)}</button>`;
}
const tag = (t) => `<span class="tag">${esc(t)}</span>`;
const field = (id, label, value = "", type = "text") =>
  `<label>${esc(label)}<input id="${id}" type="${type}" value="${esc(value)}"></label>`;
const select = (id, label, values, x) =>
  `<label>${esc(label)}<select id="${id}">${values.map((v) => `<option value="${esc(v)}" ${x === v ? "selected" : ""}>${esc(v || "None")}</option>`).join("")}</select></label>`;
const box = (id, label, on) =>
  `<label class="check"><input type="checkbox" id="${id}" ${on ? "checked" : ""}>${esc(label)}</label>`;
const area = (id, label, value) =>
  `<label>${esc(label)}<textarea id="${id}">${esc(value)}</textarea></label>`;
const val = (id) => $("#" + id).value.trim(),
  checked = (id) => $("#" + id).checked;
const active = () => D.chats.find((c) => c.id === D.chat);
const settings = (s) =>
  Object.fromEntries(
    [
      "model",
      "provider",
      "role",
      "enabled",
      "auto",
      "effort",
      "speed",
      "budget",
      "retry",
      "fallback",
      "locked",
      "alternates",
    ].map((k) => [k, D.team[s][k]]),
  );
const current = () =>
  JSON.parse(active()?.profile || "null") || settings("M01");
const describe = (p) =>
  [p.model || "Choose a model", p.effort + " effort", p.speed + " speed"].join(
    " · ",
  );
function notice(text) {
  clearTimeout(noticeTimer);
  (modal.open ? modal : document.body).append(toast);
  toast.textContent = text;
  toast.hidden = false;
  noticeTimer = setTimeout(() => (toast.hidden = true), 4400);
}
function popup(title, body) {
  document.body.append(toast);
  modal.innerHTML = `<div class="stack"><div class="between"><h2>${esc(title)}</h2>${btn("close", "✕", "", "bare")}</div>${body}</div>`;
  modal.showModal();
}
function closeDialog() {
  document.body.append(toast);
  modal.close();
  modal.innerHTML = "";
}
modal.oncancel = (e) => {
  e.preventDefault();
  closeDialog();
};
async function api(action, data = {}, headers = {}, onDelta) {
  const raw = data instanceof Blob;
  const response = await fetch("/api/" + action, {
    method: "POST",
    headers: { Authorization: "Bearer " + token, "X-CSRF": csrf, ...headers },
    body: raw ? data : JSON.stringify(data),
  });
  if (onDelta && response.ok) {
    const reader = response.body
      .pipeThrough(new TextDecoderStream())
      .getReader();
    let pending = "";
    while (true) {
      let { value, done } = await reader.read();
      if (done) break;
      pending += value;
      let lines = pending.split("\n");
      pending = lines.pop();
      for (let line of lines) {
        let msg = JSON.parse(line);
        if (msg.error) throw Error(msg.error);
        if (msg.result) return msg.result;
        onDelta(msg.delta);
      }
    }
    throw Error("Connection interrupted. Check history.");
  }
  const msg = await response.json();
  if (msg.error) throw Error(msg.error);
  return msg.result;
}
async function reload(id = D?.chat) {
  D = await api("state", { id });
  render();
}
function render() {
  const holds = [
    ...D.holds.map((s) => "Emergency stop · " + s),
    D.recovery ? "Recovery hold" : "",
    D.held ? "Waiting for team context refresh" : "",
  ].filter(Boolean);
  app.innerHTML = `<header><div class="logo">Orvyn</div>${tag("OWNER")}<nav>${tabs.map((t) => btn("nav", t, t, tab === t ? "active" : "")).join("")}</nav><div class="row">${btn("stop", "■ Stop all")}${btn("logout", "Sign out", "", "bare")}</div></header>
 <main>${holds.length ? `<div class="notice">${esc(holds.join(" / "))}</div>` : ""}<div class="between top"><div><div class="eyebrow">${esc(D.project)} &nbsp; / &nbsp; ${esc(D.target)} &nbsp; / &nbsp; ${D.mode} ${D.offline ? " · Offline" : ""}</div><h1>${tab}</h1></div><div class="row">${tab === "Manager Chat" ? btn("new", "＋ New chat", "", "primary") + btn("draft", "Write plan") : tab === "Worker Models" ? btn("refresh", "Refresh models") + btn("all", "Apply to workers") : tab === "Files" ? btn("upload", "＋ Upload files", "", "primary") : tab === "Team Presets" ? btn("savePreset", "＋ Save current team", "", "primary") : btn("reload", "↻ Refresh queue")}</div></div>
 ${[chat, models, presets, files, approvals, collaboration, () => '<section id="develop">Opening project…</section>', () => '<section id="goals">Loading goals…</section>', usagePanel, () => '<section id="cx" class="stack">Opening Connect…</section>'][tabs.indexOf(tab)]()}<input hidden id="picker" type="file" multiple></main>`;
  if (tab === "Connect") cxLoad().catch(fail);
  if (tab === "Usage") mountUsage();
  if (tab === "Goals") showGoals().catch(fail);
  if (tab === "Develop")
    import("./develop.js").then((m) => m.mount()).catch(fail);
  $("#picker").onchange = (e) => upload(e.target.files).catch(fail);
  if ($("#thread")) $("#thread").scrollTop = $("#thread").scrollHeight;
}
function controls(p) {
  const remote = ["manual", "ssh"].includes(p.provider),
    models = Object.keys(D.models),
    model = p.model || models[0] || "",
    caps = p.provider === "manual" ? null : D.models[model];
  return `<div class="trio" id="controls">${remote ? field("model", "Model ID", model) : select("model", "Model", models.length ? models : [""], model)}${select("effort", "Thinking effort", caps?.efforts || ["default"], p.effort)}${select("speed", "Speed", caps?.fast ? ["default", "fast"] : ["default"], p.speed)}</div>`;
}
function modelValues() {
  return { model: val("model"), effort: val("effort"), speed: val("speed") };
}
function messageText(m) {
  if (m.role === "Atlas" && m.metadata.mode === "Plan") {
    try {
      const b = JSON.parse(m.body);
      if (Array.isArray(b.tasks))
        return (
          "**" +
          b.objective +
          "**\n" +
          b.tasks.map((t) => t.worker + " · " + t.goal).join("\n")
        );
    } catch {}
  }
  return m.body;
}
function markdown(text) {
  return text
    .split("\x60\x60\x60")
    .map((v, i) =>
      i % 2
        ? `<pre>${v
            .split("\n")
            .map(
              (l) =>
                `<span class="${l.startsWith("+") ? "plus" : l.startsWith("-") ? "minus" : ""}">${esc(l)}</span>`,
            )
            .join("\n")}</pre>`
        : `<p>${esc(v)
            .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
            .replace(/\x60([^\x60\n]+)\x60/g, "<code>$1</code>")}</p>`,
    )
    .join("");
}
function chat() {
  const c = active(),
    p = current(),
    plan = D.plans.find((r) => r.chat === D.chat),
    usage = D.messages.findLast((m) => m.metadata.usage)?.metadata.usage;
  return `<div class="split"><aside class="panel stack"><div class="between"><h3>Conversations</h3><small>${D.chats.length}</small></div><input id="search" placeholder="Search titles…" aria-label="Search conversations">
 ${D.chats
   .filter((i) => !!i.archived === archived)
   .map((i) => btn("chat", i.title, i.id, i === c ? "active" : "bare"))
   .join("")}
 ${btn("archiveList", archived ? "← Recent chats" : "Archived chats", "", "bare")}
 ${c ? `<div class="line row">${btn("rename", "Rename", "", "bare")}${btn("archive", c.archived ? "Restore" : "Archive", "", "bare")}</div>` : ""}
 <div class="line stack"><div class="eyebrow">Manager defaults</div><small>${esc(describe(settings("M01")))}</small>${btn("worker", "Configure Atlas", "M01")}</div></aside>
 <article class="chat"><div class="panel stack"><div class="between"><div class="row">${avatar("M01")}<div><h2>Atlas <small>M01</small></h2><small>${D.offline ? "Ollama · local only" : "Codex · planning only"}${usage ? " · " + usage[0] + " / " + usage[1] + " tokens" : ""}</small></div></div>${btn("refresh", "↻ Refresh models", "", "bare")}</div>
 ${controls(p)}<div class="between"><small>Settings follow this conversation.</small>${btn("defaults", "Set as default", "", "bare")}</div></div>
 <div id="thread">${D.messages.map((m) => `<div class="msg ${m.role === "You" ? "mine" : ""}"><div class="row"><strong>${esc(m.role)}</strong><small>${esc(m.metadata.model ? describe(m.metadata) : m.metadata.mode)} ${m.metadata.verified ? " · model verified" : ""}</small>${btn("copy", "Copy", m.id, "bare")}${m.role === "You" ? btn("edit", "Edit", m.id, "bare") : ""}</div>${(m.metadata.sources || []).map((f) => tag(f.name + " · " + f.kind + " · " + f.digest.slice(0, 12))).join("")}${markdown(messageText(m))}</div>`).join("") || `<div class="stack">${avatar("M01", true)}<h2>What should we build?</h2><p class="muted">Talk through the work, draft a plan, or review a proposal. Only you can approve assignments.</p></div>`}</div>
 ${plan ? `<div class="between task"><div><small>PLAN #${plan.id} · ${plan.state.toUpperCase()}</small><h3>${esc(plan.body.objective)}</h3></div>${btn("plan", "Review plan →", plan.id, "primary")}</div>` : ""}
 <div class="panel composer"><div class="row">${cxChips.map((s,i)=>btn("cx-unpin","× "+s.name+" · "+s.revision,i)).join("")}${selected.map((k) => btn("remove", "× " + D.files.find((f) => f.id === k)?.name, k)).join("")}</div><textarea id="text" placeholder="Message Atlas…  Drop files or paste an image" aria-label="Message">${esc(typing)}</textarea>
 <div class="between"><div class="row">${btn("upload", "＋ Attach")}${btn("cx-open", "＋ Tools")}<select aria-label="Mode" id="mode">${["Chat", "Plan", "Review", "Brainstorm", "Research"].map((t) => `<option ${t === mode ? "selected" : ""}>${t}</option>`).join("")}</select><select aria-label="Planning depth" id="depth">${["Quick", "Standard", "Detailed"].map((t) => `<option ${t === depth ? "selected" : ""}>${t}</option>`).join("")}</select>${btn("template", "Template", "", "bare")}<small>500 MB / file</small></div><div class="row">${D.messages.length ? btn("redo", "Regenerate", "", "bare") : ""}${btn("ask", "Send ↑", "", "primary")}</div></div></div>
 </article></div>`;
}
function models() {
  const p = D.team[slot],
    providers = D.offline
      ? ["ollama"]
      : p.paired
        ? ["ssh"]
        : slot === "M01"
          ? ["codex"]
          : slot === "R01" ? ["codex","manual"] : ["codex", "manual", "managed"];
  return `<div class="split"><aside class="stack">${Object.entries(D.team)
    .map(
      ([s, m]) =>
        `<button data-do="worker" data-v="${s}" class="row ${slot === s ? "selected" : ""}">${avatar(s)}<div class="grow"><h3>${name(s)} <small>${s}</small></h3><small>${esc(m.role)}</small></div>${m.enabled ? "●" : "○"}</button>`,
    )
    .join("")}</aside>
 <article class="panel stack"><div class="between"><div class="row">${avatar(slot, true)}<div><div class="eyebrow">${slot} / ${esc(p.role)}</div><h1>${name(slot)}</h1><small>${esc(p.account)} · ${esc(p.permission.level)} · context refresh ${p.threshold}%</small></div></div>${tag("Requested settings")}</div>
 <div class="grid line">${field("role", "Role", p.role)}${select("provider", "Provider", providers, p.provider)}</div>
 ${slot === "M01" ? "" : btn("co-specialist", "Specialist · " + (D.collaboration.specialists[slot]?.preset || "Configure"), slot)}
 ${controls(p)}<div class="row">${box("enabled", "Enabled", p.enabled)}${slot !== "M01" ? box("auto", "Allow Atlas to suggest this worker", p.auto) : ""}</div>
 <div class="line stack"><h3>Limits & recovery</h3><div class="trio">${field("budget", "Usage cap % · 0 disables", p.budget, "number")}${slot !== "M01" ? field("retry", "Extra attempts · 0–10", p.retry, "number") : ""}${select("fallback", "Fallback suggestion", ["", ...Object.keys(D.models)], p.fallback)}</div>
 ${slot === "M01" ? "" : field("alternates", "Ordered Codex alternatives · comma separated", (p.alternates || []).join(", ")) + box("locked", "Lock model · prevent substitutions", p.locked)}
 <p class="muted">Suggestions require a new plan. Only unlocked, explicitly reviewed alternatives can replace an unavailable Codex model. Usage caps need recent readings.</p>
 <div class="row">${btn("threshold", "Context limit · " + p.threshold + "%", slot)}${btn("stopSlot", "■ Stop " + slot, slot)}</div></div>
 <div class="between line"><small>${p.usage.length ? esc(p.usage.map((w) => w.used + "% used").join(" · ")) : "Usage unavailable"} · ${p.paired ? "Remote settings unverified" : "Verify at launch"}</small><div class="row">${btn("reload", "Reset")}${btn("save", "Save configuration", "", "primary")}</div></div></article></div>`;
}
function presets() {
  return `<div class="stack"><p class="muted">Apply supported settings together. Model IDs stay with each slot unless you load a saved team.</p><div class="trio">${Object.entries(
    { ...D.presets, ...D.custom },
  )
    .map(
      ([n, v]) =>
        `<section class="panel stack"><h2>${esc(n)}</h2><div class="row">${Array.isArray(v) ? tag(v[0] + " effort") + tag(v[1] + " speed") : tag(Object.keys(v).length + " saved slots")}</div><div class="actions">${Array.isArray(v) ? "" : btn("deletePreset", "Delete", n, "bare")}${btn("apply", "Review preset →", n)}</div></section>`,
    )
    .join("")}</div></div>`;
}
function files() {
  return `<div class="stack"><div class="notice">Drop or paste files here · 500 MB each · 2 GB total · private to this project. Select excerpts or supported images to share with Atlas.</div>${D.files.map((f) => `<div class="panel between"><div class="grow"><h3>${esc(f.name)}</h3><small>${f.offset.toLocaleString()} / ${f.size.toLocaleString()} bytes · ${esc(f.kind)} · ${f.digest ? "SHA-256 " + f.digest : "Incomplete"}</small></div><div class="row">${f.digest ? btn("preview", "Preview", f.id) + btn("attach", "Attach to chat", f.id) : btn("resume", "Resume", f.id)}${btn("delete", "Delete", f.id, "bare")}</div></div>`).join("") || "<p>No uploads yet.</p>"}</div>`;
}
function comparison(r) {
  const prior = D.plans.find((t) => t.id === r.parent);
  if (!prior) return "";
  const rows = [];
  function walk(a, b, key) {
    if (JSON.stringify(a) === JSON.stringify(b)) return;
    if (a && b && typeof a === "object" && typeof b === "object") {
      for (const k of new Set([...Object.keys(a), ...Object.keys(b)]))
        walk(a[k], b[k], key ? key + "." + k : k);
    } else
      rows.push(
        `<div>${esc(key)}<div class="minus">− ${esc(JSON.stringify(a) ?? "absent")}</div><div class="plus">+ ${esc(JSON.stringify(b) ?? "absent")}</div></div>`,
      );
  }
  walk(prior.body, r.body, "");
  walk(prior.snapshot, r.snapshot, "settings");
  return `<details><summary>Compare with #${prior.id} · ${rows.length} changes</summary><pre>${rows.join("") || "No content changes"}</pre></details>`;
}
const reviewed = () => D.plans.find((p) => p.id === proposal) || D.plans[0];
function approvals() {
  const r = reviewed();
  if (!r)
    return `<div class="panel stack"><h2>Nothing awaiting review</h2><div class="row">${btn("nav", "Plan with Atlas", "Manager Chat")}${btn("draft", "Write plan")}</div></div>`;
  const b = r.body,
    s = r.snapshot;
  return `<div class="split"><aside class="panel stack"><div class="eyebrow">Revision history</div>${D.plans.map((p) => btn("plan", "#" + p.id + " · " + p.state + "  " + p.body.objective, p.id, p === r ? "active" : "bare")).join("")}</aside>
 <article class="stack"><div class="panel stack"><div class="between"><div class="row">${tag("PLAN #" + r.id)}${tag(r.state.toUpperCase())}${r.parent ? tag("from #" + r.parent) : ""}</div><small>${s.mode} · ${esc(s.target)} @ ${esc(s.base.slice(0, 9))}</small></div><h2>${esc(b.objective)}</h2>${comparison(r)}
 <small>Manager · ${esc(describe(s.conversation ? JSON.parse(s.conversation) : s.manager))} · ${Object.values(s.workers).some((p) => p.speed === "fast") ? "Fast requested. Additional charges may apply." : "Provider pricing unverified."}</small>
 ${s.budgets.length ? `<details><summary>Applied resource budgets</summary><pre>${esc(JSON.stringify(s.budgets, null, 2))}</pre></details>` : ""}
 <div class="grid"><div><small>RISKS</small><p>${esc(b.risks)}</p></div><div><small>ROLLBACK</small><p>${esc(b.rollback)}</p></div></div></div>
 ${b.tasks
   .map((t, i) => {
     const p = s.workers[t.worker],
       q = D.queue.find((a) => a.proposal === r.id && a.name === t.name);
     return `<div class="panel stack"><div class="between"><div class="row">${avatar(t.worker)}<div><h3>${i + 1}. ${esc(t.name)} · ${name(t.worker)} <small>${t.worker}</small></h3><small>${esc(describe(p))} · ${esc(p.provider)}</small></div></div>${tag(q?.state || "unassigned")}</div>
 ${advice(r, t, p)}<p>${esc(t.goal)}</p><small>Role · ${esc(p.role)} · ${p.locked === false ? "Allowed alternatives in order · " + esc(p.alternates.join(", ") || "none") : "Model locked"}</small><div class="grid"><div><small>SCOPE</small><p>${esc(t.paths.join(", ") || "Entire project")}</p></div><div><small>ACCEPTANCE</small><p>${esc(t.acceptance)}</p></div></div>
 <div class="row">${tag(p.permission.level)}${tag("Priority " + t.priority)}${tag("Depends on " + (t.depends.join(", ") || "nothing"))}${tag("Checks · " + (t.checks?.join(", ") || "none"))}${t.files.map((k) => tag(s.files[k].name)).join("")}</div>
 <small>${esc(p.account)} · ${p.threshold}% context · ${p.retry} extra attempts · usage cap ${p.budget ? p.budget + "%" : "off"}</small>
 ${q ? `<div class="between line"><small>T${q.id} · ${esc(q.reason || q.state)} · ${q.model ? "requested " + esc(q.model) + " · unverified" : "no active model"}</small>${["approved", "paused", "changes"].includes(q.state) && !q.reason ? btn("dispatch", p.provider === "ssh" ? "Offer task" : p.provider === "manual" ? "Reserve worker" : p.provider === "ollama" ? "Prepare workspace" : "Start worker", q.id, "primary") : ""}</div>` : ""}</div>`;
   })
   .join("")}
 <div class="between"><small>SHA-256 · ${r.digest.slice(0, 16)}</small><div class="actions">${r.state === "approved" ? btn("reload", "Refresh status") : btn("draft", "Edit as revision", r.id)}${r.state === "pending" ? btn("reject", "Reject") + btn("changes", "Request changes") + btn("confirm", "Approve plan →", "", "primary") : ""}</div></div></article></div>`;
}
function taskForm(t = {}) {
  const workers = ids.filter(
    (s) =>
      s !== "M01" && D.team[s].enabled && (s !== "R01" || D.team[s].paired),
  );
  return `<section class="task stack"><div class="between"><h3>Assignment</h3>${btn("removeTask", "Remove", "", "bare")}</div><div class="grid">${select("worker", "Worker", workers, t.worker)}${field("name", "Task ID", t.name)}</div>
 <div class="grid">${field("required", "Required capabilities", t.required?.join(", "))}${field("preferred", "Preferred capabilities", t.preferred?.join(", "))}</div>
 ${(D.memory || [])
   .filter((m) => !m.stale)
   .map((m) =>
     box(
       "memory" + m.id,
       "Share with assigned worker · " + m.body,
       t.memory?.some((x) => x.id === m.id && x.version === m.version),
     ),
   )
   .join("")}
 ${area("goal", "Goal", t.goal)}${field("acceptance", "Acceptance criteria", t.acceptance)}${field("paths", "Paths · comma separated, blank allows all", t.paths?.join(", "))}<div class="trio">${field("priority", "Priority", t.priority || 0, "number")}${field("checks", "Checks", t.checks?.join(", "))}${field("depends", "Depends on", t.depends?.join(", "))}</div>
 ${D.files
   .filter((f) => f.digest)
   .map((f) =>
     box("file" + f.id, "Share excerpt · " + f.name, t.files?.includes(f.id)),
   )
   .join("")}</section>`.replaceAll('id="', 'data-field="');
}
function draftBody() {
  return {
    objective: val("objective"),
    risks: val("risks"),
    rollback: val("rollback"),
    tasks: $$("dialog section").map((node) => {
      const get = (k) => node.querySelector('[data-field="' + k + '"]'),
        read = (k) => get(k).value.trim(),
        list = (k) =>
          read(k)
            .split(",")
            .map((x) => x.trim())
            .filter(Boolean);
      return {
        worker: read("worker"),
        name: read("name"),
        goal: read("goal"),
        acceptance: read("acceptance"),
        required: list("required"),
        preferred: list("preferred"),
        memory: (D.memory || [])
          .filter((m) => get("memory" + m.id)?.checked)
          .map(({ id, version }) => ({ id, version })),
        paths: list("paths"),
        checks: list("checks"),
        depends: list("depends"),
        priority: Number(read("priority")),
        files: D.files
          .filter((f) => get("file" + f.id)?.checked)
          .map((f) => f.id),
      };
    }),
  };
}
async function confirmation() {
  const r = reviewed();
  const context = r.body.tasks.some(
    (t) => t.memory?.length || r.snapshot.workers[t.worker].specialist,
  )
    ? await co("preview-context", { id: r.id, digest: r.digest })
    : [];
  if (D == null || reviewed()?.digest !== r.digest) return;
  const sharing = context
    .filter((x) => x.memory.length || x.instructions)
    .map(
      (x) =>
        "<h3>" +
        esc(x.task + " · " + x.worker + " · " + x.provider) +
        "</h3>" +
        (x.instructions ? pretty(x.instructions) : "") +
        x.memory
          .map(
            (body) =>
              "<p>" +
              esc(body) +
              "</p><small>" +
              new TextEncoder().encode(body).length +
              " bytes shared with this worker</small>",
          )
          .join(""),
    )
    .join("");
  popup(
    "Approve plan #" + r.id + "?",
    `<p>${esc(r.body.objective)}</p><div class="stack">${r.body.tasks.map((t) => `<div class="row task">${avatar(t.worker)}<div class="grow"><h3>${name(t.worker)} · ${esc(t.name)}</h3><small>${esc(describe(r.snapshot.workers[t.worker]))}</small><p>${esc((t.memory || []).map((m) => "Share memory " + m.id + " v" + m.version).join(", "))} ${esc(t.files.map((k) => "Share · " + r.snapshot.files[k].name).join(", "))}</p></div></div>`).join("")}</div>
 <p>${esc(
   Object.entries(r.snapshot.workers)
     .filter(([, p]) => !p.locked && p.alternates?.length)
     .map(([s, p]) => s + " · allow " + p.alternates.join(" → "))
     .join("\n"),
 )}</p>${sharing}<p class="muted">Approval queues this exact revision. Start eligible workers individually after approval. Merge remains a separate owner decision.</p><small>Digest · ${r.digest.slice(0, 24)}</small>
 ${pin ? field("pin", "Approval PIN", "", "password") : ""}
 <div class="actions">${btn("close", "Cancel")}<button class="primary" id="hold">Hold 2 seconds to approve</button></div><small>Hold with your pointer, Space or Enter. Release early to cancel.</small>`,
  );
  bindHold(r);
}
function bindHold(r) {
  const hold = $("#hold");
  let attempt, timer;
  const cancel = () => {
    attempt = null;
    clearTimeout(timer);
    hold.classList.remove("holding");
  };
  async function start(e) {
    if (!e.isTrusted || e.repeat || attempt) return;
    if (e.pointerId !== undefined) hold.setPointerCapture(e.pointerId);
    const marker = (attempt = {});
    const data = { id: r.id, digest: r.digest, payload: r.payload };
    try {
      const challenge = await api("challenge", data);
      if (r.payload) data.digest = challenge.digest;
      const nonce = r.payload ? challenge.nonce : challenge;
      if (attempt !== marker || !modal.open) return;
      hold.classList.add("holding");
      timer = setTimeout(async () => {
        if (
          attempt !== marker ||
          !modal.open ||
          !hold.isConnected ||
          document.hidden
        )
          return;
        hold.disabled = true;
        try {
          const result = await api("approve", {
            ...data,
            nonce,
            pin: pin ? $("#pin").value : "",
          });
          closeDialog();
          if (r.done) return await r.done(result);
          await reload();
          notice(
            typeof r.id === "string"
              ? "Staged. Repeat checks before merge."
              : "Approved. Eligible assignments are ready.",
          );
        } catch (e) {
          fail(e);
          hold.disabled = false;
          cancel();
        }
      }, 2050);
    } catch (e) {
      cancel();
      fail(e);
    }
  }
  hold.onpointerdown = (e) => {
    if (e.button === 0) start(e);
  };
  hold.onkeydown = (e) => {
    if (["Enter", " "].includes(e.key)) {
      e.preventDefault();
      start(e);
    }
  };
  hold.onpointercancel =
    hold.onlostpointercapture =
    hold.onpointerup =
    hold.onkeyup =
    hold.onblur =
      cancel;
  window.addEventListener("blur", cancel);
  modal.addEventListener(
    "close",
    () => {
      cancel();
      window.removeEventListener("blur", cancel);
    },
    { once: true },
  );
}
async function ensureChat() {
  if (!D.chat) D.chat = await api("conversation");
}
let submitting = false;
async function submitTurn() {
  if (submitting) return;
  submitting = true;
  try {
    await ask();
  } finally {
    submitting = false;
  }
}
async function ask() {
  if (!typing.trim()) return notice("Enter a message.");
  if (cxShortcut(typing.trim())) return;
  const evidence=cxChips.map(({id,kind,revision,excerpt})=>({id,kind,revision,excerpt}));
  if(evidence.length && !confirm("Share these exact excerpts with Atlas via "+(D.offline?"local Ollama":"Codex")+" · "+modelValues().model+"?\nThey enter this conversation and may influence proposed worker tasks. Estimated excerpt tokens ≈ "+Math.ceil(JSON.stringify(evidence).length/4)+". Provider cost unknown.\n"+JSON.stringify(cxChips,null,2)))return;
  if (
    selected.length &&
    !D.offline &&
    !confirm(
      "Send selected file excerpts and supported images (up to 10 MB each) to Codex?",
    )
  )
    return;
  if (previewDraft) {
    const now = await api("develop", { op: "overview" });
    if (
      (now.revision !== previewDraft.revision || now.stale) &&
      !confirm(
        "This preview is historical. Send the original reference for R" +
          previewDraft.revision +
          "?",
      )
    )
      return;
  }
  await ensureChat();
  if (typing.trim() !== "/status")
    await api("conversation", {
      id: D.chat,
      profile: { ...current(), ...modelValues() },
    });
  const t = $("#thread"),
    send = $('[data-do="ask"]');
  streaming = true;
  send.dataset.do = "cancel";
  send.textContent = "Stop";
  $("#text").disabled = true;
  t.insertAdjacentHTML(
    "beforeend",
    `<div class="msg mine">${esc(typing)}</div><div class="msg"><small>ATLAS · THINKING</small><p id="delta"></p></div>`,
  );
  t.scrollTop = t.scrollHeight;
  try {
    const r = await api(
      "ask",
      { id: D.chat, text: typing, mode, depth, files: selected, consent: true, evidence },
      {},
      (part) => {
        $("#delta").textContent += part;
        t.scrollTop = t.scrollHeight;
      },
    );
    typing = "";
    cxChips = [];
    previewDraft = null;
    selected = [];
    if (r.notice) notice(r.notice);
  } finally {
    streaming = false;
    if (token) await reload();
  }
}
let resumeKey;
async function upload(files) {
  if (streaming) return;
  for (const f of files) {
    let r = await api("begin", { name: f.name, size: f.size, id: resumeKey });
    if (resumeKey) {
      const end = r.offset;
      for (let offset = 0; offset < end; offset += 1048576) {
        notice("Checking existing bytes · " + f.name);
        r = await api(
          "prefix",
          f.slice(offset, Math.min(offset + 1048576, end)),
          { "X-File": r.id, "X-Offset": offset },
        );
        if (r.offset !== end) throw Error("Upload changed. Retry resume.");
      }
    }
    resumeKey = null;
    while (r.offset < f.size) {
      notice(
        "Uploading " +
          f.name +
          " · " +
          Math.floor((100 * r.offset) / f.size) +
          "%",
      );
      r = await api("chunk", f.slice(r.offset, r.offset + 1048576), {
        "X-File": r.id,
        "X-Offset": r.offset,
      });
    }
    if (tab === "Manager Chat" && selected.length < 6) selected.push(r.id);
    notice("Stored privately · " + f.name);
  }
  await reload();
}
function fail(e) {
  notice(e.message);
}
async function act(el) {
  const { do: a, v } = el.dataset,
    id = +v;
  if (streaming && !["cancel", "stop", "logout"].includes(a))
    return notice("Stop or finish the current turn first.");
  if (a.startsWith("cx-")) return cxAction(a.slice(3),v);
  if (a.startsWith("meter-")) return meterAction(a.slice(6), v);
  if (a.startsWith("goal-")) return goalAction(a.slice(5), v);
  if (a.startsWith("co-")) return collaborate(a.slice(3), v);
  if (a === "close") return closeDialog();
  if (a === "logout") {
    await api("logout");
    token = csrf = "";
    D = null;
    cx = cxDraft = cxAttachment = null;
    cxQuery = "";
    cxTab = "Discover";
    cxRequest++;
    if (modal.open) closeDialog();
    modal.replaceChildren();
    typing = "";
    cxChips = [];
    previewDraft = null;
    selected = [];
    app.textContent = "Signed out. Restart orvyn workspace to reconnect.";
    return;
  }
  if (a === "cancel" || a === "stop") {
    await api("stop", { all: a === "stop" });
    if (!streaming) await reload();
    return;
  }
  if (a === "nav") {
    tab = v;
    render();
    return;
  }
  if (a === "stopSlot") {
    await api("stop", { slot: v });
    return reload();
  }
  if (a === "threshold") {
    const amount = prompt(
      "Context limit · 1–90%. Flagged sessions still wait for the team.",
      D.team[v].threshold,
    );
    if (amount) {
      await api("threshold", { id: v, threshold: Number(amount) });
      await reload();
    }
    return;
  }
  if (a === "template")
    return popup(
      "Planning templates",
      Object.entries(D.templates)
        .map(
          ([id, t]) =>
            `<div class="task"><p>${esc(t)}</p>${btn("useTemplate", "Insert " + id, id)}</div>`,
        )
        .join(""),
    );
  if (a === "useTemplate") {
    typing = (typing + "\n" + D.templates[v]).trim();
    $("#text").value = typing;
    closeDialog();
    $("#text").focus();
    return;
  }
  if (a === "reload") return reload();
  if (a === "refresh") {
    await api("refresh");
    await reload();
    return notice("Available models refreshed.");
  }
  if (a === "worker") {
    tab = "Worker Models";
    slot = v;
    render();
    return;
  }
  if (a === "defaults") {
    await api("configure", {
      changes: { M01: { ...current(), ...modelValues() } },
    });
    return reload();
  }
  if (a === "save" || a === "all") {
    const changes = {},
      p = {
        ...settings(slot),
        ...modelValues(),
        role: val("role"),
        provider: val("provider"),
        enabled: checked("enabled"),
        budget: +val("budget"),
        fallback: val("fallback"),
      };
    if (slot !== "M01") {
      p.auto = checked("auto");
      p.locked = checked("locked");
      p.alternates = val("alternates")
        .split(",")
        .map((v) => v.trim())
        .filter(Boolean);
      p.retry = +val("retry");
    }
    if (a === "all") {
      if (!confirm("Copy model, effort and speed to W01–W04 and R01?")) return;
      for (const s of ids)
        if (s !== "M01") changes[s] = { ...settings(s), ...modelValues() };
    } else changes[slot] = p;
    await api("configure", { changes });
    await reload();
    return notice("Configuration saved.");
  }
  if (a === "apply") {
    const preset = D.custom[v] || D.presets[v];
    popup(
      v,
      `<p>Update project defaults. Existing approvals keep their settings.</p><pre>${esc(JSON.stringify(preset, null, 2))}</pre><div class="actions">${btn("close", "Cancel")}${btn("applyPreset", "Apply preset", v, "primary")}</div>`,
    );
    return;
  }
  if (["applyPreset", "savePreset", "deletePreset"].includes(a)) {
    const n = v || prompt("Name your preset");
    if (!n || (a === "deletePreset" && !confirm("Delete this preset?"))) return;
    await api("preset", { name: n, action: a.replace("Preset", "") });
    closeDialog();
    await reload();
    return notice("Preset updated.");
  }
  if (a === "new" || a === "chat") {
    selected = [];
    typing = "";
    cxChips = [];
    previewDraft = null;
    if (a === "new") archived = false;
    return reload(id || (await api("conversation")));
  }
  if (a === "rename") {
    const title = prompt("Conversation title", active().title);
    if (title) await api("conversation", { id: D.chat, title });
    return reload();
  }
  if (a === "archive") {
    selected = [];
    typing = "";
    cxChips = [];
    previewDraft = null;
    await api("conversation", { id: D.chat, archived: !active().archived });
    return reload(null);
  }
  if (a === "archiveList") {
    archived = !archived;
    return render();
  }
  if (a === "copy") {
    await navigator.clipboard.writeText(
      D.messages.find((m) => m.id === id).body,
    );
    return notice("Copied");
  }
  if (a === "edit" || a === "redo") {
    const msg = id
      ? D.messages.find((m) => m.id === id)
      : D.messages.findLast((m) => m.role === "You");
    if (!msg) return;
    cxChips=[];
    typing = msg.body;
    selected = (msg.metadata.files || []).filter((k) =>
      D.files.some((f) => f.id === k),
    );
    mode = msg.metadata.mode || "Chat";
    $("#mode").value = mode;
    $("#text").value = typing;
    $("#text").focus();
    depth = msg.metadata.depth || "Standard";
    $("#depth").value = depth;
    if (a === "edit") {
      render();
      $("#text").focus();
      return;
    }
  }
  if (a === "ask" || a === "redo") return submitTurn();
  if (a === "upload" || a === "resume") {
    resumeKey = v || null;
    $("#picker").click();
    return;
  }
  if (a === "preview") {
    const f = D.files.find((f) => f.id === v);
    if (/\.(png|jpe?g|gif|webp)$/i.test(f.name) && f.size <= 10000000) {
      const bytes = Uint8Array.from(atob(await api("image", { id: v })), (c) =>
        c.charCodeAt(0),
      );
      const url = URL.createObjectURL(
        new Blob([bytes], {
          type: "image/" + f.name.split(".").pop().toLowerCase(),
        }),
      );
      popup(f.name, '<div id="preview"><img alt="Local preview"></div>');
      $("#preview img").src = url;
      modal.addEventListener("close", () => URL.revokeObjectURL(url), {
        once: true,
      });
      return;
    }
    const text = await api("preview", { id: v });
    return popup("Shared excerpt", `<pre id="preview">${esc(text)}</pre>`);
  }
  if (a === "delete") {
    if (confirm("Delete this upload?")) {
      await api("delete", { id: v });
      selected = selected.filter((k) => k !== v);
      await reload();
    }
    return;
  }
  if (a === "remove") {
    selected = selected.filter((k) => k !== v);
    render();
    return;
  }
  if (a === "attach") {
    selected = [...new Set([...selected, v])];
    tab = "Manager Chat";
    render();
    return;
  }
  if (a === "plan") {
    proposal = id;
    tab = "Approvals";
    render();
    return;
  }
  if (a === "draft") {
    D.memory = await co("memory");
    const b = id ? reviewed().body : { tasks: [{}] };
    popup(
      id ? "Edit plan #" + id : "Write a plan",
      `${field("objective", "Objective", b.objective)}<div class="grid">${area("risks", "Risks", b.risks)}${area("rollback", "Rollback", b.rollback)}</div><div id="tasks" class="stack">${b.tasks.map(taskForm).join("")}</div><div class="between">${D.mode === "parallel" ? btn("addTask", "＋ Add assignment") : ""}${btn("saveDraft", "Save for review", v, "primary")}</div>`,
    );
    return;
  }
  if (a === "addTask")
    return $("#tasks").insertAdjacentHTML("beforeend", taskForm());
  if (a === "removeTask") return el.closest("section").remove();
  if (a === "saveDraft") {
    await ensureChat();
    proposal = await api("draft", {
      id: id || null,
      chat: id ? reviewed().chat : D.chat,
      body: draftBody(),
    });
    tab = "Approvals";
    closeDialog();
    return reload();
  }
  if (a === "reject" || a === "changes")
    return popup(
      a === "changes" ? "Request changes" : "Reject this plan",
      area("reason", "Feedback for Atlas", "") +
        btn("feedback", "Save feedback", a, "primary"),
    );
  if (a === "feedback") {
    const r = reviewed();
    await api("reject", {
      id: r.id,
      reason: val("reason"),
      revise: v === "changes",
    });
    closeDialog();
    tab = "Manager Chat";
    mode = "Plan";
    return reload(r.chat);
  }
  if (a === "confirm") return confirmation();
  if (a === "dispatch") {
    el.disabled = true;
    try {
      await api("dispatch", { id });
    } finally {
      await reload();
    }
    return;
  }
}
document.onclick = (e) => {
  const el = e.target.closest("[data-do]");
  if (el) act(el).catch(fail);
};
document.oninput = (e) => {
  if (e.target.id === "text") typing = e.target.value;
  if (e.target.id === "search")
    for (const b of $$('[data-do="chat"]'))
      b.hidden = !b.textContent
        .toLowerCase()
        .includes(e.target.value.toLowerCase());
};
document.onchange = async (e) => {
  const k = e.target.id;
  if (k === "mode") mode = e.target.value;
  if (k === "depth") depth = e.target.value;
  if (["model", "provider"].includes(k)) {
    const p = {
      ...modelValues(),
      provider: $("#provider")?.value || current().provider,
    };
    if (
      k === "provider" ||
      e.target.tagName === "SELECT" ||
      p.provider === "ssh"
    )
      $("#controls").outerHTML = controls(p);
  }
  if (
    tab === "Manager Chat" &&
    ["model", "speed", "effort"].includes(k) &&
    val("model")
  ) {
    try {
      await ensureChat();
      await api("conversation", {
        id: D.chat,
        profile: { ...current(), ...modelValues() },
      });
      D = await api("state", { id: D.chat });
    } catch (e) {
      fail(e);
    }
  }
};
document.onkeydown = (e) => {
  if (
    e.target.id === "text" &&
    e.key === "Enter" &&
    !e.shiftKey &&
    !e.isComposing
  ) {
    e.preventDefault();
    if (!streaming) submitTurn().catch(fail);
  }
};
document.ondragover = (e) => e.preventDefault();
document.ondrop = (e) => {
  e.preventDefault();
  resumeKey = null;
  upload(e.dataTransfer.files).catch(fail);
};
document.onpaste = (e) => {
  if (e.clipboardData.files.length) {
    e.preventDefault();
    resumeKey = null;
    upload(e.clipboardData.files).catch(fail);
  }
};
async function start() {
  const login = await api("login");
  token = login.token;
  csrf = login.csrf;
  pin = login.pin;
  await reload();
}
start().catch(
  (e) =>
    (app.textContent = e.message + " Open a fresh link from orvyn workspace."),
);

function co(op, data = {}) {
  return api("collab", { op, ...data });
}
function pretty(data) {
  return "<pre>" + esc(JSON.stringify(data, null, 2)) + "</pre>";
}
function advice(r, t, p) {
  const a = r.advice[t.name];
  return (
    (p.specialist ? pretty(p.specialist) : "") +
    (a
      ? `<details><summary>Suggested · ${esc(a.options[0]?.slot || "None")} · Compare workers</summary>${a.options.map((x) => `<p>${esc(x.slot)} · ${esc(x.wait || "Available for scheduling")} · ${esc(x.matches.join(", ") || "No preferred tags")} · ${x.success}/${x.samples} first-pass completions ${x.use_history ? "" : "(history excluded)"}</p>`).join("")}${pretty(a.excluded)}<p>Edit as revision to override.</p></details>`
      : "") +
    (t.memory || [])
      .map((m) =>
        btn(
          "co-source",
          "Memory · " + m.id.slice(0, 8) + " v" + m.version,
          m.id + ":" + m.version,
        ),
      )
      .join("")
  );
}
function bBlock(q) {
  const overdue = Date.now() / 1000 - q.created > 86400;
  return btn(
    "co-thread",
    "T" +
      q.task +
      " · Q" +
      q.id +
      " · " +
      q.state +
      " · " +
      q.recipient +
      (overdue ? " · overdue" : ""),
    q.task,
  );
}
function collaboration() {
  const c = D.collaboration;
  return `<div class="split"><aside class="stack"><div class="panel stack"><h2>Task threads</h2>${c.blocking.map((q) => bBlock(q)).join("")}${c.tasks.map((t) => btn("co-thread", "T" + t.id + " · " + (t.name || t.state), t.id)).join("") || "Approve a plan to open threads."}</div>
 <div class="panel stack"><h2>Resolutions</h2>${btn(c.resolutions_disabled ? "co-enable-resolutions" : "co-disable-resolutions", c.resolutions_disabled ? "Enable resolutions" : "Pause resolutions")}${btn(c.application_enabled ? "co-disable-application" : "co-enable-application", c.application_enabled ? "Disable candidate staging" : "Enable candidate staging")}${c.resolutions.map((r) => btn("co-resolution", "T" + r.task + " · v" + r.version + " · " + r.state, r.id)).join("") || "Inspect a submitted task for conflicts."}</div></aside>
 <article class="stack"><div class="between"><h2>Whiteboard</h2><div class="row">${btn("co-memory", "Project memory")}${btn("co-entry", "New entry", "", "primary")}</div></div>
 ${field("filterBoard", "Filter decisions and discoveries")}
 ${c.board.map((b) => `<section class="panel stack" data-entry><div class="row">${tag(b.category)}${tag(b.state)}${b.checkpoint ? tag("T" + b.checkpoint.task + " @ " + b.checkpoint.sha.slice(0, 10)) : ""}<small>#${b.id} · v${b.version} · ${esc(b.author)}</small></div><p>${esc(b.body)}</p><div class="row">${btn("co-entry", "Edit", b.id)}${btn("co-history", "History", b.id)}${b.source ? btn("co-post", "Source #" + b.source, b.source) : ""}${b.state === "confirmed" ? btn("co-promote", "Promote", b.id) : ""}</div></section>`).join("") || "<p>Record a decision here or cite an answer from a task thread.</p>"}</article></div>`;
}
document.addEventListener("input", (e) => {
  if (e.target.id === "filterBoard")
    for (const card of $$("[data-entry]"))
      card.hidden = !card.textContent
        .toLowerCase()
        .includes(e.target.value.toLowerCase());
});
async function collaborate(action, v) {
  const id = Number(v),
    c = D.collaboration,
    entry = c.board.find((b) => b.id === id),
    b = (a, label, x = v) => btn("co-" + a, label, x),
    text = (s = "") => area("coText", "Details", s),
    save = (a, x = v) => btn("co-" + a, "Save", x, "primary");
  const finish = async () => {
    closeDialog();
    await reload();
    notice("Saved.");
  };
  const list = (id) =>
    val(id)
      .split(",")
      .map((x) => x.trim())
      .filter(Boolean);
  if (
    [
      "disable-application",
      "enable-application",
      "disable-resolutions",
      "enable-resolutions",
      "revoke-memory",
      "revoke-inbox",
    ].includes(action)
  ) {
    if (!confirm(action.replaceAll("-", " ") + "?")) return;
    await co(action, { task: id });
    return finish();
  }
  if (action === "specialist") {
    const p = c.specialists[v] || {},
      preset = p.preset || "Developer",
      [caps, inst] = c.presets[preset];
    popup(
      "Specialist · " + v,
      select("specialty", "Preset", Object.keys(c.presets), preset) +
        field("displayName", "Name", p.name || v) +
        field("caps", "Capabilities", (p.capabilities || caps).join(", ")) +
        area("instructions", "Role instructions", p.instructions || inst) +
        field("comm", "Communication", p.communication) +
        "<small>Changing this profile requires fresh approval for affected work. Permissions remain unchanged.</small>" +
        "<details><summary>Current settings and affected plans</summary>" +
        pretty(p) +
        pretty(
          D.plans
            .filter((r) => r.snapshot.workers[v] && r.state === "pending")
            .map((r) => r.id),
        ) +
        "</details>" +
        save("saveSpec"),
    );
    $("#specialty").onchange = () => {
      const [tags, body] = c.presets[val("specialty")];
      $("#caps").value = tags.join(", ");
      $("#instructions").value = body;
    };
    return;
  }
  if (action === "saveSpec")
    await co("specialist", {
      slot: v,
      preset: val("specialty"),
      name: val("displayName"),
      capabilities: list("caps"),
      instructions: val("instructions"),
      communication: val("comm"),
      version: c.specialists[v]?.version || 0,
    });
  else if (action === "thread" || action === "post") {
    const [task, after] = v.split(":").map(Number),
      rows = await co(
        "thread",
        action === "post" ? { after: id - 1 } : { task, after: after || 0 },
      );
    if (action === "post")
      return popup(
        "Source message",
        pretty(rows.find((x) => x.id === id) || "Unavailable"),
      );
    return popup(
      "T" + task + " · Assistance",
      `<div class="row">${b("ask", "Ask a teammate", task)}${b("inspect", "Inspect overlaps", task)}${b("revoke-memory", "Revoke memory", task)}${b("revoke-inbox", "Revoke inbox", task)}</div>` +
        rows
          .map(
            (p) =>
              `<div class="panel stack"><small>#${p.id} · ${esc(p.actor)} → ${esc(p.recipient)} · ${esc(p.action)} · ${esc(p.state)} · Q${p.question}${p.blocking ? " · blocking" : ""}${p.overdue ? " · overdue" : ""}${p.acknowledged ? " · seen" : ""} · ${esc(new Date(p.stamp * 1000).toLocaleString())}</small><p>${esc(p.body)}</p><div class="row">${b("cite", "Cite", p.id)}${["resolved", "cancelled"].includes(p.state) ? "" : b("answer", "Respond", p.question + ":" + p.version)}</div></div>`,
          )
          .join("") +
        (rows.length === 10
          ? b("thread", "Next page", task + ":" + rows.at(-1).id)
          : ""),
    );
  } else if (action === "ask")
    return popup(
      "Ask about T" + id,
      select("recipient", "Recipient", ids, "W01") +
        field("related", "Related task number", "", "number") +
        box("blocking", "Block submission", true) +
        text() +
        save("sendAsk"),
    );
  else if (action === "answer")
    return popup(
      "Respond as owner",
      select(
        "response",
        "Action",
        ["reply", "resolve", "reopen", "escalate", "cancel"],
        "reply",
      ) +
        text() +
        save("sendAnswer"),
    );
  else if (action === "sendAsk")
    await co("ask", {
      task: id,
      recipient: val("recipient"),
      related: +val("related") || null,
      blocking: checked("blocking"),
      body: val("coText"),
    });
  else if (action === "sendAnswer") {
    const [n, version] = v.split(":").map(Number);
    await co(val("response"), { id: n, version, body: val("coText") });
  } else if (action === "entry" || action === "cite") {
    const r = action === "entry" ? entry : null;
    return popup(
      "Whiteboard",
      select(
        "category",
        "Category",
        ["Decision", "Discovery", "Architecture"],
        r?.category,
      ) +
        select(
          "entryState",
          "State",
          ["pending", "confirmed", "archived"],
          r?.state,
        ) +
        field(
          "source",
          "Source message",
          r?.source || (action === "cite" ? id : ""),
          "number",
        ) +
        select(
          "checkpoint",
          "Additional source · verified checkpoint",
          [
            "",
            ...new Set([
              ...(r?.checkpoint
                ? ["T" + r.checkpoint.task + " " + r.checkpoint.sha]
                : []),
              ...c.tasks
                .filter((t) => t.checkpoint)
                .map((t) => "T" + t.id + " " + t.checkpoint),
            ]),
          ],
          r?.checkpoint ? "T" + r.checkpoint.task + " " + r.checkpoint.sha : "",
        ) +
        text(r?.body) +
        save("saveEntry", r?.id || ""),
    );
  } else if (action === "saveEntry")
    await co("board", {
      id: id || null,
      version: entry?.version || 0,
      category: val("category"),
      state: val("entryState"),
      source: +val("source") || null,
      checkpoint: val("checkpoint")
        ? {
            task: Number(val("checkpoint").split(" ")[0].slice(1)),
            sha: val("checkpoint").split(" ")[1],
          }
        : null,
      body: val("coText"),
    });
  else if (action === "history")
    return popup("Revision history", pretty(await co("history", { id })));
  else if (action === "source") {
    const [key, version] = v.split(":");
    const m = await co("lesson", { id: key, version: +version });
    return popup(
      "Exact memory excerpt",
      pretty(m) + b("history", "Source #" + m.entry, m.entry),
    );
  } else if (
    action === "memory" ||
    action === "search" ||
    action === "nextMemory"
  ) {
    const query = action === "memory" ? "" : val("query");
    const offset = action === "nextMemory" ? id : 0;
    D.memory = await co("memory", { query, offset });
    return popup(
      "Private project memory",
      field("query", "Search", query) +
        b("search", "Search") +
        (D.memory.length === 100
          ? b("nextMemory", "Next page", offset + 100)
          : "") +
        D.memory
          .map(
            (m) =>
              `<div class="panel stack"><small>${esc(m.kind)} · v${m.version} ${m.pinned ? "· pinned" : ""} ${m.stale ? "· source changed" : ""}</small><p>${esc(m.body)}</p><div class="row">${b("history", "Source #" + m.entry, m.entry)}${b("editMemory", "Edit", m.id)}${b("forget", "Delete", m.id)}</div></div>`,
          )
          .join(""),
    );
  } else if (action === "promote" || action === "editMemory") {
    const m = D.memory?.find((x) => x.id === v);
    return popup(
      "Save private memory",
      select("kind", "Kind", ["Lesson", "Preference", "Decision"], m?.kind) +
        text(m?.body || entry?.body) +
        box("pinned", "Pin", m?.pinned) +
        field(
          "expires",
          "Optional expiry · Unix seconds",
          m?.expires,
          "number",
        ) +
        save("remember"),
    );
  } else if (action === "remember" || action === "forget") {
    const m = D.memory?.find((x) => x.id === v);
    if (action === "forget") {
      if (
        !confirm(
          "Delete this lesson? Original messages and previous backups can retain text.",
        )
      )
        return;
      await co("forget", { id: v, version: m.version });
    } else
      await co("remember", {
        id: m?.id,
        version: m?.version,
        entry: entry?.id,
        revision: entry?.version,
        body: val("coText"),
        pinned: checked("pinned"),
        kind: val("kind"),
        expires: +val("expires") || null,
      });
    D.memory = [];
  } else if (action === "inspect") {
    const info = await co("inspect", { task: id });
    D.inspected = [info.target.source, info.target.target];
    D.paths = Object.keys(info.target.files);
    return popup(
      "Checkpoint overlaps",
      pretty(info) +
        (Object.keys(info.target.files).length
          ? select(
              "reviewer",
              "Independent AI reviewer",
              ids.filter((x) => x !== "M01"),
            ) +
            b("propose", "Send conflicting files to M01 for a proposal") +
            "<details><summary>Write a resolution locally</summary>" +
            D.paths
              .map((path, i) =>
                area(
                  "resolutionFile" + i,
                  path,
                  info.target.files[path].target,
                ),
              )
              .join("") +
            field("rationale", "Why this resolves the conflict") +
            b("manualProposal", "Preview my changes") +
            "</details>"
          : "No unresolved target conflict."),
    );
  } else if (action === "propose" || action === "manualProposal") {
    const r = await co("propose", {
      ...(action === "manualProposal"
        ? {
            files: Object.fromEntries(
              D.paths.map((path, i) => [path, $("#resolutionFile" + i).value]),
            ),
            rationale: val("rationale"),
          }
        : {}),
      task: id,
      reviewer: val("reviewer"),
      heads: D.inspected,
    });
    await reload();
    return collaborate("resolution", String(r.id));
  } else if (action === "resolution") {
    const r = await co("resolution", { id });
    popup(
      "Resolution #" + id + " · " + r.state,
      "<p>" +
        esc(r.preview.rationale) +
        "</p>" +
        pretty({
          tests: r.preview.tests,
          reviewer: r.inputs.reviewer,
          model: r.inputs.binding.model,
          digest: r.digest,
        }) +
        "<details><summary>Revision and reviewer binding</summary>" +
        pretty(r.inputs) +
        "</details>" +
        "<details><summary>Original files and merge base</summary>" +
        pretty({ base: r.preview.base, files: r.preview.files }) +
        "</details>" +
        (r.candidate ? pretty({ candidate: r.candidate }) : "") +
        "<pre>" +
        r.preview.diff
          .split("\n")
          .map(
            (line) =>
              '<span class="' +
              (line.startsWith("+")
                ? "added"
                : line.startsWith("-")
                  ? "removed"
                  : "context") +
              '">' +
              esc(line) +
              "</span>",
          )
          .join("\n") +
        "</pre>" +
        pretty(r.findings) +
        (r.state === "proposed"
          ? b("review-resolution", "Request AI review", id + ":" + r.digest)
          : "") +
        (["rejected", "applied"].includes(r.state)
          ? ""
          : b("reject-resolution", "Reject", id + ":" + r.digest)) +
        (c.application_enabled &&
        !c.resolutions_disabled &&
        ["reviewed", "applying"].includes(r.state)
          ? (pin ? field("pin", "Approval PIN", "", "password") : "") +
            '<button id="hold">Hold 2 seconds to accept findings and stage candidate</button>'
          : ""),
    );
    if ($("#hold")) bindHold({ id: "apply-" + id, digest: r.digest });
    return;
  } else if (action.endsWith("-resolution")) {
    const [n, digest] = v.split(":");
    await co(action, { id: +n, digest });
    await reload();
    return collaborate("resolution", n);
  }
  return finish();
}

function goalRequirement(key) {
  return {
    "Scope and source": "Verify and sync the exact assigned checkpoint",
    BUILD: "Build the current candidate",
    CI: "Record passing CI for this candidate and target",
    Review: "Resolve open decisions and obtain a passing review",
    Documentation: "Review the proposal for this candidate",
    "Owner merge approval": "Approve the exact source, target and candidate",
  }[key] || "Check the gate result and current source in the report";
}
let goalReview;
async function showGoals(result) {
  const panel = $("#goals");
  const r = result || (await api("goal", { op: "status" }));
  if (!panel || panel !== $("#goals")) return;
  goalReview = r;
  const plan = r.review?.plan || r.template;
  const buttons = {
    draft: ["approve", "disarm"],
    approved: ["arm", "disarm"],
    armed: ["pause", "disarm"],
    running: ["pause", "disarm"],
    paused: ["resume", "disarm"],
  };
  const json = (value) => esc(JSON.stringify(value, null, 2));
  panel.innerHTML = `
    <div class="between"><h2>Live run · ${esc(r.state)}</h2>
      <div class="actions">${(buttons[r.state] || []).map((op) => btn("goal-" + op, { approve: "Approve plan", arm: "Arm window", pause: "Pause", resume: "Resume", disarm: "Disarm" }[op])).join("")}</div></div>
    <p>Managed turns require publication and sync before review or repair. Verification-only windows check stopped handoffs. The hub never merges.</p>
    ${(r.warnings || []).map((w) => '<p class="notice">' + esc(w) + "</p>").join("")}
    ${r.reason ? '<div class="notice">' + esc(r.reason) + "</div>" : ""}
    ${
      r.id
        ? `<p>${r.calls_left} calls left · ${r.seconds_left}s to deadline · ${r.committed_cents}¢ committed · ${r.remaining_cents == null ? "No spending cap" : r.remaining_cents + "¢ left (estimate)"}</p>
      ${r.progress.map((m) => `<p><strong>T${m.task} · ${esc(m.worker)} · ${esc(m.state)}</strong> · ${esc(m.outcome)}<br><small>${m.depends.length ? "Requires " + m.depends.map((n) => "T" + n).join(", ") + " · " : ""}${esc(m.decision)}</small></p>`).join("")}
      <p>${r.unknown_charges} unconfirmed charges · ${r.actual_cents === null ? "Actual spending unknown" : r.actual_cents + "¢ settled"}</p>
      ${r.quality
        .map(
          (
            q,
            i,
          ) => `<details open><summary>T${q.task} · ${esc(q.run)} · evidence</summary>
      <table><thead><tr><th>Requirement</th><th>Evidence</th></tr></thead><tbody>${Object.entries(
        q.checks,
      )
        .map(
          ([k, v]) =>
            `<tr><td>${esc(k)}</td><td>${v ? "Verified" : goalRequirement(k)}</td></tr>`,
        )
        .join("")}</tbody></table>
      ${q.candidate && !q.checks.Documentation ? btn("goal-document", "Review documentation", String(i)) : ""}</details>`,
        )
        .join("")}
      <details open><summary>Run preview · revision ${r.id}</summary><pre>${json(r.review)}</pre></details>
      <details><summary>Revision changes</summary><pre>${esc(r.diff.join("\n"))}</pre></details>
      <details><summary>Report and documentation proposal</summary><pre>${esc(r.documentation)}\n${json(r.gates)}\n${json(r.actions)}</pre></details>`
        : ""
    }
    <h2>Goal Mode</h2>
    <p>Start with approved tasks from Manager Chat or a manual plan. Set the workspace, model, local window, limits and gate arguments. Saving replaces the active approval.</p>
    <label>Milestones and limits (JSON)<textarea rows="18" id="goal-plan">${json(plan)}</textarea></label>
    <div class="actions">${btn("goal-template", "Load current tasks")}${btn("goal-draft", "Save new revision", "", "primary")}</div>`;
}
async function goalAction(op, value) {
  const r = goalReview;
  if (op === "document") {
    const q = r.quality[Number(value)];
    const payload = { op, run: q.run, candidate: q.candidate };
    popup(
      "Review documentation for T" + q.task,
      `<p>${esc(q.candidate)}</p><pre>${esc(r.documentation)}</pre>
      <p>This records review only. Editing the source requires new checks.</p>
      ${pin ? field("pin", "Approval PIN", "", "password") : ""}
      <div class="actions">${btn("close", "Cancel")}<button class="primary" id="hold">Hold 2 seconds to record review</button></div>`,
    );
    bindHold({ id: "goal", payload, done: showGoals });
    return;
  }
  if (op === "template") {
    $("#goal-plan").value = JSON.stringify(await api("goal", { op }), null, 2);
    return;
  }
  if (op === "draft")
    return showGoals(
      await api("goal", { op, plan: JSON.parse($("#goal-plan").value) }),
    );
  const payload = { op, digest: r.digest };
  if (op === "pause" || op === "disarm")
    return showGoals(await api("goal", payload));
  if (
    JSON.stringify(JSON.parse($("#goal-plan").value)) !==
    JSON.stringify(r.review.plan)
  )
    return notice("Save your changes and review the new revision first.");
  popup(
    op === "approve" ? "Approve this exact plan?" : "Enable scheduled work?",
    `<p>${esc(r.review.plan.objective)}</p><pre>${esc(JSON.stringify(r.review, null, 2))}</pre>
     <small>${esc(r.digest)}</small>
     ${pin ? field("pin", "Approval PIN", "", "password") : ""}
     <div class="actions">${btn("close", "Cancel")}<button class="primary" id="hold">Hold 2 seconds to ${op}</button></div>`,
  );
  bindHold({ id: "goal", payload, done: showGoals });
}
let meterTimer,
  meterTicket = 0,
  meterOffset = 0;
function usagePanel() {
  return `<section id="usage" class="stack">
<div class="panel"><div class="between"><h2>Usage and costs</h2><small>Private · Local history · Refreshes every 10 seconds</small></div>
<div class="meter-controls"><label>Period<select id="meter-period"><option>month</option><option>week</option><option>day</option><option>all</option></select></label>
${field("meter-date", "Date", "", "date")}${field("meter-zone", "Time zone", "UTC")}${["worker", "model", "account", "source", "family"].map((k) => field("meter-" + k, k[0].toUpperCase() + k.slice(1))).join("")}</div>
<div class="actions">${btn("meter-refresh", "Apply filters", "", "primary")}${btn("meter-export", "Export page")}${btn("meter-budget", "Review limit")}${btn("meter-rates", "Add price")}</div></div>
<div class="stack" id="meter-body">Reading local history…</div></section>`;
}
function mountUsage() {
  meterOffset = 0;
  clearInterval(meterTimer);
  const panel = $("#usage");
  const tick = () => {
    if (panel !== $("#usage")) return clearInterval(meterTimer);
    if (
      !document.hidden &&
      !modal.open &&
      !panel.contains(document.activeElement)
    )
      refreshUsage().catch(fail);
  };
  meterTimer = setInterval(tick, 10000);
  refreshUsage().catch(fail);
}
function meterRequest() {
  const q = { op: "summary", offset: meterOffset };
  for (const k of [
    "worker",
    "model",
    "account",
    "source",
    "family",
    "zone",
    "period",
  ])
    q[k] = $("#meter-" + k).value.trim();
  const date = $("#meter-date").value;
  if (date) q.date = date;
  return q;
}
async function refreshUsage() {
  const ticket = ++meterTicket,
    body = $("#meter-body"),
    r = await api("insights", meterRequest());
  if (body !== $("#meter-body") || ticket !== meterTicket) return;
  const t = r.total,
    fmt = (n) => (n == null ? "Unavailable" : n.toLocaleString()),
    money = (n) => (n == null ? "Unavailable" : "USD " + (n / 100).toFixed(2));
  const prices = (g) =>
    Object.entries(g.estimates)
      .map(([k, v]) => esc(k + " " + v))
      .join(" · ") || "Unavailable";
  const high = Math.max(1, ...Object.values(r.history));
  const details = (name, list) =>
    `<details class="panel"><summary>${esc(name)}</summary><pre>${esc(JSON.stringify(list, null, 2))}</pre></details>`;
  const expanded = Array.from(body.querySelectorAll("details"), node=>node.open);
  const when = stamp=>stamp ? esc(new Date(stamp*1000).toLocaleString(undefined,{timeZone:r.zone,timeZoneName:"short"})):"Unavailable";
  const span = seconds=>seconds.map(x=>fmt(Math.round(x))+"s").join(" / ");
  body.innerHTML = `<div class="meter-cards">${[
    ["Known tokens", fmt(t.tokens)],
    ["Estimated cost", prices(t)],
    ["Owner attested", money(t.attested_cents)],
    ["Outstanding estimates", t.unquantified ? (t.reserved_cents ? money(t.reserved_cents)+" + " : "")+t.unquantified+" unknown" : money(t.reserved_cents)],
  ]
    .map(
      ([k, v]) =>
        `<article class="panel"><small>${k}</small><h2>${v}</h2></article>`,
    )
    .join("")}</div>
 <article class="panel"><h2>Token consumption · ${esc(r.zone)}</h2>
 <p>${t.operations} operations · ${t.missing} without readings · ${t.unpriced} partly or fully unpriced · ${t.unsettled} unconfirmed charges</p>
 <p>${esc(
   Object.entries(t.by_origin)
     .map(([k, v]) => k + " " + fmt(v))
     .join(" · "),
 )}</p>
 ${
   Object.entries(r.history)
     .map(
       ([k, v]) =>
         `<div class="meter-chart"><small>${esc(k)}</small><progress max="${high}" value="${v}" aria-label="${esc(k)}"></progress><strong>${fmt(v)}</strong></div>`,
     )
     .join("") || "<p>No token readings in this period.</p>"
 }
 <small>Only observed periods appear. Missing measurements are excluded from totals.</small>
 <div class="meter-table"><table><thead><tr><th>Worker</th><th>Tokens</th><th>Uncached</th><th>Cached</th><th>Output</th><th>Estimate</th><th>Attested</th><th>Missing</th><th>Latest interval</th></tr></thead><tbody>${Object.entries(
   r.workers,
 )
   .map(
     ([w, g]) =>
       `<tr><td>${esc(w)}</td><td>${fmt(g.tokens)}</td><td>${fmt(g.categories.uncached)}</td><td>${fmt(g.categories.cached)}</td><td>${fmt(g.categories.output)}</td><td>${prices(g)}</td><td>${money(g.attested_cents)}</td><td>${g.missing}</td><td>${when(g.last_bucket)}</td></tr>`,
   )
   .join("")}</tbody></table></div></article>
 <article class="panel"><h2>Current limits · All assignments</h2>${r.budgets.map((b) => b.error ? esc(b.error) : `<p>${esc(b.scope)} · ${esc(b.mode)} · ${b.unquantified ? b.unquantified+" unknown charges · "+money(b.available)+" before those charges" : money(b.available)+" left"} · ${money(b.pending)} reserved · ${esc(b.zone)}</p>`).join("") || "<p>No Phase 12 spending policy. Existing project caps still apply.</p>"}
 ${r.alerts.filter(a=>!a.acknowledged).map(a=>`<p>Warning · ${esc(a.threshold)}% committed · ${when(a.created)}</p>`).join("")}
 <small>Hard limits block external turns without an enforceable maximum.</small></article>
 <article class="panel"><h2>Account windows</h2>${r.quota.map(q=>`<h3>${esc(q.worker)} · ${esc(q.workspace)}</h3><small>${esc(q.status)} · ${when(q.observed)}</small>${(q.windows||[]).map(w=>`<p>${esc(w.bucket)} · ${esc(w.window)} · ${esc(w.used)}% used · Reset ${when(w.reset)}</p>`).join("")}`).join("") || "<p>No paired account readings.</p>"}</article>
 <article class="panel"><h2>Forecasts</h2><p>${r.completion.reason?esc(r.completion.reason):"Next wave · "+span(r.completion.seconds)+" · "+Math.round(r.completion.deadline_risk*100)+"% risk of missing the deadline"}</p>
 ${r.context.map(c=>`<p>${esc(c.worker)} · Time to ${c.threshold}% context · ${span(c.seconds)}</p>`).join("") || "<small>Context forecast unavailable. Check the active session and recent readings.</small>"}</article>
 <article class="panel"><h2>Model comparisons</h2>${r.models.map((g) => `<p>${esc(g.family)} · ${esc(g.model)} · ${esc(g.source)} · ${g.tasks} tasks · ${g.priced} priced · ${Math.round(100 * g.success)}% passed · ${money(g.attested_cents_per_success)} per success</p>`).join("") || "<p>Classify tasks before dispatch to compare similar work.</p>"}
 <p>${esc(r.recommendations.join(" ") || "No supported model change.")}</p><small>${esc(r.forecast_note)}</small></article>
 ${details("Account windows · On-demand readings", r.quota)}${details("Forecasts and sample sizes", { context: r.context, models: r.models, completion: r.completion })}${details("Cost by measurement source", t.cost_by_origin)}${details("Worker history", r.workers)}${details("Rates and warning history", { rates: r.rates, alerts: r.alerts })}${details("Operations and price evidence", r.operations)}
 <div class="actions">${r.offset ? btn("meter-page", "Previous", r.offset - 50) : ""}${r.offset + 50 < t.operations ? btn("meter-page", "Next", r.offset + 50) : ""}</div>`;
  body.querySelectorAll("details").forEach((node,i)=>{node.open=!!expanded[i]});
}
async function meterAction(op, value) {
  if (op === "refresh" || op === "page") {
    meterOffset = Number(value || 0);
    return refreshUsage();
  }
  if (op === "export") {
    const r = await api("insights", meterRequest()),
      a = document.createElement("a");
    a.href = URL.createObjectURL(
      new Blob([JSON.stringify(r, null, 2)], { type: "application/json" }),
    );
    a.download = "orvyn-usage.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    return;
  }
  if (op === "preview") {
    const r = await api("insights", {
      op,
      kind: value,
      proposal: JSON.parse($("#meter-proposal").value),
    });
    popup(
      "Confirm " + value,
      `<pre>${esc(JSON.stringify(r, null, 2))}</pre>${pin ? field("pin", "Approval PIN", "", "password") : ""}<button class="primary" id="hold">Hold 2 seconds to approve</button>`,
    );
    bindHold({
      id: "insights",
      payload: { op: value, digest: r.digest },
      done: refreshUsage,
    });
    return;
  }
  const p =
    op === "budget"
      ? {
          scope: "project",
          mode: "warn",
          cents: 500,
          reserve: 50,
          period: "month",
          zone: "UTC",
          currency: "USD",
          warnings: [50, 80, 95, 100],
        }
      : {
          model: "",
          source: "managed",
          currency: "USD",
          start: Math.floor(Date.now() / 1000),
          end: 0,
          input: 0,
          cached: 0,
          output: 0,
          reference: "",
        };
  popup(
    "Review " + op,
    `<p>${op === "budget" ? "Use warn, estimate, hard or off. Amounts are USD cents." : "Use UTC epoch seconds and microcurrency per million tokens. Supply a source label."}</p><textarea id="meter-proposal" rows="16">${esc(JSON.stringify(p, null, 2))}</textarea>${btn("meter-preview", "Preview", op)}`,
  );
}
