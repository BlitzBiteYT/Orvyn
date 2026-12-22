"use strict";
const key = location.hash.slice(1);
history.replaceState(null, "", "/");
const get = (s) => document.querySelector(s),
  panes = new Map();
let focused = "",
  actual = window.innerWidth < 550;
if (actual) get("#zoom").textContent = "Fit width";
function arrange() {
  get("#grid").classList.toggle("single", !!focused || panes.size === 1);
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
      get("#health").textContent = "Access denied";
      get("#notice").textContent =
        "Open the private link printed by orvyn watch.";
      return;
    }
    if (!response.ok) throw Error();
    const { task, tasks, mode, members, frames: data } = await response.json();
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
    if (task.source)
      info.push(
        task.source === "cloud"
          ? task.group === "reserved" ? "Cloud reservation" : "Cloud · operator reported"
          : task.source === "ssh"
            ? "Shared Relay"
            : task.source,
      );
    if (task.checkpoint) info.push("Commit " + task.checkpoint.slice(0, 9));
    get("#summary").replaceChildren(
      ...info.map((text) => {
        const item = document.createElement("span");
        item.textContent = text;
        return item;
      }),
    );
    const rows = mode === "parallel" ? tasks.map(t => {
      const row = document.createElement("div");
      row.className = "job";
      const title = document.createElement("strong");
      title.textContent = "T" + t.id + "  " + t.name;
      const group = document.createElement("b");
      group.textContent = t.group;
      if (t.reason || t.uncertain) group.className = "offline";
      const details = document.createElement("span");
      details.textContent = [
        t.worker, t.attempt ? "Attempt " + t.attempt : "", "Priority " + t.priority,
        t.source === "cloud" ? (t.group === "reserved" ? "Cloud reservation" : "Cloud · operator reported") : t.source,
        t.checkpoint?.slice(0, 9), t.reason
      ].filter(Boolean).join(" · ");
      row.append(title, group, details);
      return row;
    }) : [];
    get("#queue").replaceChildren(...rows);
    if (!data.length) {
      get("#health").textContent = "Status only";
      get("h1").textContent = mode === "parallel" ? "Task queue" : "Relay task";
      get("#zoom").hidden = true;
      get("aside").hidden = true;
      get("main").style.display = "block";
      get("#notice").textContent =
        "No terminal feed selected. Cloud progress must be confirmed with the provider.";
    } else {
      data.forEach(draw);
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
