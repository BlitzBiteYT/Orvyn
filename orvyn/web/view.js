"use strict";
const key = location.hash.slice(1);
history.replaceState(null, "", "/");
const get = (s) => document.querySelector(s),
  panes = new Map();
let focused = "",
  actual = window.innerWidth < 550;
if (actual) get("#zoom").textContent = "Fit width";
let stacked = false, restored = false;
const preference = "orvyn.layout.v1";
const feedback = get("#layout span");
get("#stack").onclick = () => {
  stacked = !stacked;
  arrange();
};
get("#save").onclick = () => {
  try {
    // Never persist frame contents, labels, tokens or project identity.
    localStorage.setItem(preference, JSON.stringify({actual, stacked, index:[...panes.keys()].indexOf(focused)}));
    feedback.textContent = "Saved in this browser";
  } catch { feedback.textContent = "Storage unavailable"; }
};
get("#forget").onclick = () => {
  try {
    localStorage.removeItem(preference);
    feedback.textContent = "Saved view removed";
  } catch { feedback.textContent = "Storage unavailable"; }
};
function restoreLayout() {
  if (restored) return;
  restored = true;
  try {
    const prefs = JSON.parse(localStorage.getItem(preference));
    if (prefs && typeof prefs.actual === "boolean" && typeof prefs.stacked === "boolean" && Number.isInteger(prefs.index)) {
      actual = prefs.actual;
      stacked = prefs.stacked;
      focused = [...panes.keys()][prefs.index] || "";
      get("#zoom").textContent = actual ? "Fit width" : "Actual size";
    }
  } catch { /* Browser storage is optional. */ }
}
function arrange() {
  get("#stack").textContent = stacked ? "Auto grid" : "Stack panes";
  get("#grid").classList.toggle("single", stacked || !!focused || panes.size === 1);
  get("#all").classList.toggle("selected", !focused);
  get("#count").textContent = focused || panes.size + " panes";
  for (const [name, p] of panes) {
    p.tile.hidden = !!focused && focused !== name;
    p.button.classList.toggle("selected", focused === name);
    p.focus.textContent = focused ? "Show all" : "Focus";
    if (p.tile.hidden || !p.term) continue;
    const scale = actual
      ? 1
      : Math.min(1, p.wrap.clientWidth / (p.screen.offsetWidth || 1));
    p.screen.style.transform = "scale(" + scale + ")";
    p.wrap.style.height = Math.ceil(p.screen.offsetHeight * scale) + "px";
    p.wrap.style.overflow = actual ? "auto" : "hidden";
  }
}
get("#all").onclick = () => {
  focused = "";
  arrange();
};
get("#zoom").onclick = () => {
  actual = !actual;
  get("#zoom").textContent = actual ? "Fit width" : "Actual size";
  arrange();
};
window.onresize = arrange;
function create(name, source) {
  let tile = document.createElement("div");
  tile.className = "tile";
  tile.innerHTML =
    '<summary><strong></strong><span></span><button>Focus</button></summary><div class="window"><div class="screen"></div></div><footer></footer>';
  tile.querySelector("strong").textContent = name;
  tile.querySelector("span").textContent = "tmux " + source;
  get("#grid").append(tile);
  const button = document.createElement("button");
  button.textContent = "›_  " + name;
  button.onclick = () => {
    focused = name;
    arrange();
  };
  get("nav").append(button);
  const focus = tile.querySelector("button");
  focus.onclick = () => {
    focused = focused ? "" : name;
    arrange();
  };
  const p = {
    button,
    focus,
    tile,
    wrap: tile.querySelector(".window"),
    screen: tile.querySelector(".screen"),
    info: tile.querySelector("footer"),
  };
  panes.set(name, p);
  return p;
}
function draw(data) {
  const p = panes.get(data.name) || create(data.name, data.source);
  if (!data.geo) {
    p.info.textContent = "DISCONNECTED · Restart mirror to select another pane";
    p.info.className = "offline";
    p.wrap.hidden = true;
    return;
  }
  p.wrap.hidden = false;
  p.info.className = "";
  const [cols, rows, x, y, cursor] = data.geo;
  if (!p.term) {
    p.term = new Terminal({
      cols,
      rows,
      disableStdin: true,
      scrollback: 0,
      fontSize: 14,
      theme: { background: "#101319", foreground: "#e3e9f1" },
      cursorStyle: "underline",
    });
    p.term.open(p.screen);
  }
  const t = p.term;
  if (t.cols !== cols || t.rows !== rows) t.resize(cols, rows);
  p.info.textContent =
    "TMUX  /  " +
    cols +
    " × " +
    rows +
    "   ·   " +
    new Date().toLocaleTimeString();
  const lines = data.screen.split("\n").slice(0, rows);
  const esc = "\x1b[";
  const frame =
    esc +
    "?25l" +
    esc +
    "0m" +
    esc +
    "2J" +
    lines.map((line, i) => esc + (i + 1) + ";1H" + line).join("") +
    esc +
    "0m" +
    esc +
    (y + 1) +
    ";" +
    (x + 1) +
    "H" +
    (cursor ? esc + "?25h" : "");
  if (p.last !== frame) {
    p.last = frame;
    t.write(frame, arrange);
  }
}
function usageLabel(w) {
  return w.bucket + " " + w.window + " · " + w.used + "% used";
}
function showMembers(members, tasks) {
  get("#members").hidden = !members.length;
  const now = Math.floor(Date.now() / 1000);
  const cards = members.map((m) => {
    const card = document.createElement("div");
    card.className = "account";
    const heading = document.createElement("div");
    const slot = document.createElement("b");
    slot.textContent = m.slot;
    const role = document.createElement("span");
    const active = tasks.some(t => t.worker === m.slot && t.group === "active");
    role.textContent = !m.paired
      ? "Invitation"
      : active
        ? "Running"
        : !m.enabled
          ? "Standby"
          : m.role;
    heading.append(slot, role);
    card.append(heading);
    const label = document.createElement("div");
    label.textContent = m.workspace;
    card.append(label);
    for (const w of m.windows) {
      const row = document.createElement("div");
      row.className = "windowUsage";
      const bar = document.createElement("progress");
      bar.max = 100;
      bar.value = w.used;
      bar.setAttribute("aria-label", usageLabel(w));
      const reset = document.createElement("span");
      const left = w.reset - now;
      reset.textContent =
        w.reset == null
          ? "Reset unknown"
          : left > 0
            ? "Reset in " +
              Math.floor(left / 3600) +
              "h " +
              Math.floor((left % 3600) / 60) +
              "m"
            : "Refresh to verify";
      if (w.reset != null)
        reset.title = new Date(w.reset * 1000).toLocaleString();
      row.append(usageLabel(w), bar, reset);
      card.append(row);
    }
    const stamp = document.createElement("small");
    const updated = m.observed
      ? new Date(m.observed * 1000).toLocaleString()
      : "No reading";
    stamp.textContent =
      (m.error ? m.error + " · " : "") +
      (m.stale && m.observed ? "STALE · " : "") +
      updated;
    card.append(stamp);
    const pane = panes.get(m.slot);
    if (pane && !pane.wrap.hidden && m.windows.length) {
      pane.info.textContent +=
        " · " + usageLabel(m.windows[0]) + " · " + stamp.textContent;
    }
    return card;
  });
  get("#roster").replaceChildren(...cards);
}
function providerLabel(task) {
  const job = task.provider_job;
  if (!job) {
    if (task.source === "cloud")
      return task.group === "reserved" ? "Cloud reservation" : "Cloud · operator reported";
    return task.source === "ssh" ? "SSH" : task.source;
  }
  const name = job.provider === "cloud" ? "Codex Cloud" : "Codex App Server";
  const stale = Date.now() / 1000 - job.observed > 300;
  return [
    name, job.cancel ? "Cancellation pending" : job.state,
    job.observed ? new Date(job.observed * 1000).toLocaleTimeString() : "Awaiting observation",
    stale && "Stale", job.compact && "Compaction " + job.compact,
  ].filter(Boolean).join(" · ");
}

function showContext(context) {
  const panel = get("#context");
  const rows = context.sessions.map(s => {
    const row = document.createElement("div");
    const title = document.createElement("b");
    title.textContent = s.worker + " · " + s.session.slice(0, 8);
    const detail = document.createElement("span");
    const percent = s.percent == null ? "unknown" : s.percent + "%";
    detail.textContent = [
      "Context " + percent, "threshold " + s.threshold + "%",
      s.signal, s.stale && "stale",
      s.handoff && "handoff " + s.handoff,
      s.estimate_seconds != null && "est. " + s.estimate_seconds + "s to threshold",
      s.flagged ? "refresh pending" : s.parent && "refreshed",
    ].filter(Boolean).join(" · ");
    if (s.flagged) detail.className = "offline";
    row.append(title, detail);
    return row;
  });
  if (context.hold) {
    const hold = document.createElement("strong");
    hold.className = "offline";
    hold.textContent = "Context hold · " + context.batch.length + " in batch";
    rows.unshift(hold);
  }
  panel.replaceChildren(...rows);
}

let graphState = "";
function dependencies(tasks) {
  const panel = get("#dependencies");
  panel.hidden = !tasks.some(t => t.deps?.length);
  const signature = JSON.stringify(tasks.map(t => [t.id,t.deps,t.state,t.group]));
  if (signature === graphState) return;
  graphState = signature;
  const nodes = new Map(tasks.map(t => [t.id,t]));
  function link(id, label) {
    const button = document.createElement("button");
    button.textContent = label;
    button.onclick = () => get("#task-" + id)?.focus();
    return button;
  }
  const graph = tasks.filter(t => t.deps?.length).map(t => {
    const row = document.createElement("div");
    for (const id of t.deps) {
      const node = link(id, "T" + id + " · " + (nodes.get(id)?.state || "unknown"));
      if (nodes.get(id)?.state !== "done") node.className = "offline";
      row.append(node);
    }
    row.append(link(t.id, "→ T" + t.id + " · " + t.group));
    return row;
  });
  panel.querySelector("div").replaceChildren(...graph);
}

async function poll() {
  try {
    const response = await fetch("/frames", {
      headers: { Authorization: "Bearer " + key },
      signal: AbortSignal.timeout(8000),
    });
    if (response.status === 403) {
      get("#grid").replaceChildren();
      get("#summary").replaceChildren();
      get("#roster").replaceChildren();
      get("#queue").replaceChildren();
      dependencies([]);
      get("#context").replaceChildren();
      get("#holds").replaceChildren();
      get("#inbox").hidden = true;
      get("#inbox ul").replaceChildren();
      get("#health").textContent = "Access denied";
      get("#notice").textContent =
        "Open the private link printed by orvyn watch.";
      return;
    }
    if (!response.ok) throw Error();
    const { task, tasks, mode, context, members, frames: data, theme, inbox, operations } = await response.json();
    for (const prop of ["accent", "background", "foreground"]) {
      document.documentElement.style.setProperty("--" + prop, theme[prop]);
    }
    get("#logo").textContent = theme.logo;
    get("#holds").textContent = [
      task.offline && "OFFLINE PROJECT",
      ...operations.stops.map(scope => "Emergency stop · " + scope),
      ...operations.controls.map(c => "T" + c.task + " · " + c.worker + " · " + c.status),
      ...operations.limits,
      ...operations.scheduled_waits.map(w => "T" + w.task + " · " + w.worker + " · " + w.status),
      ...operations.duration_limit.map(d => d.scope + " duration cap · " + d.seconds + "s"),
      mode === "relay" && tasks[0]?.reason
    ].filter(Boolean).join("  /  ");
    get("#inbox").hidden = !inbox.length;
    get("#inbox summary").textContent = "Inbox (" + inbox.length + ")";
    get("#inbox ul").replaceChildren(...inbox.map(n => {
      const item = document.createElement("li");
      item.textContent = n.topic + " · " + n.ref + " ×" + n.count +
        " · " + new Date(n.created * 1000).toLocaleString();
      return item;
    }));
    showContext(context);
    const state = task.recovery
      ? "Recovery hold"
      : task.online
        ? "Hub online"
        : "Hub offline";
    const info = [
      state,
      mode === "parallel" ? "Parallel · " + tasks.length + " tasks" : task.id
        ? "T" + task.id + " · " + task.state
        : "Relay · waiting for a plan",
    ];
    if (task.worker) info.push(task.worker + " · " + task.model);
    if (task.source) info.push(providerLabel(task));
    if (task.checkpoint) info.push("Commit " + task.checkpoint.slice(0, 9));
    get("#summary").replaceChildren(
      ...info.map((text) => {
        const item = document.createElement("span");
        item.textContent = text;
        return item;
      }),
    );
    dependencies(tasks);
    const rows = mode === "parallel" ? tasks.map(t => {
      const row = document.createElement("div");
      row.className = "job";
      row.id = "task-" + t.id;
      row.tabIndex = -1;
      const title = document.createElement("strong");
      title.textContent = "T" + t.id + "  " + t.name;
      const group = document.createElement("b");
      group.textContent = t.group;
      if (t.reason || t.uncertain) group.className = "offline";
      const details = document.createElement("span");
      details.textContent = [
        t.worker, t.attempt ? "Attempt " + t.attempt : "", "Priority " + t.priority,
        providerLabel(t),
        t.deps.length && "Requires " + t.deps.map(id => "T" + id).join(", "),
        ...["ci","build"].map(kind => {
          const status = t[kind + "_status"];
          return status && kind.toUpperCase() + " " + (status.passed ? "pass" : "fail") + " (" + status.source + ")";
        }),
        t.checkpoint?.slice(0, 9), t.reason
      ].filter(Boolean).join(" · ");
      row.append(title, group, details);
      return row;
    }) : [];
    const highlighted = document.activeElement?.classList.contains("job") && document.activeElement.id;
    get("#queue").replaceChildren(...rows);
    if (highlighted) document.getElementById(highlighted)?.focus({preventScroll:true});
    if (!data.length) {
      get("#health").textContent = "Status only";
      get("h1").textContent = mode === "parallel" ? "Task queue" : "Relay task";
      get("#zoom").hidden = true;
      get("aside").hidden = true;
      get("main").style.display = "block";
      get("#notice").textContent =
        "Status only · Provider observations and terminal screens are separate.";
    } else {
      data.forEach(draw);
      get("#layout").hidden = false;
      restoreLayout();
      arrange();
      get("#health").textContent =
        data.filter((x) => x.geo).length + "/" + data.length + " connected";
      get("#notice").textContent =
        "Read-only terminal snapshots · Use the hub CLI for commands. Select Focus or Actual size to inspect a pane.";
    }
    showMembers(members, tasks);
  } catch {
    get("#health").textContent = "Offline";
    get("#notice").textContent =
      "Connection interrupted. Visible frames are stale. Reconnecting…";
  }
  setTimeout(poll, document.hidden ? 4000 : 800);
}
poll();
