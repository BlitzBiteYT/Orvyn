"use strict";
const key = location.hash.slice(1);
history.replaceState(null, "", "/");
const get = (s) => document.querySelector(s),
  panes = new Map();
let focused = "",
  actual = window.innerWidth < 550;
if (actual) get("#zoom").textContent = "Fit width";
let pair = [];
const pickers = [...document.querySelectorAll("#pair select")];
get("#split").onclick = () => {
  pair = pair.length
    ? []
    : [...new Set([focused, ...panes.keys()].filter(Boolean))].slice(0, 2);
  focused = "";
  stacked = false;
  arrange();
};
pickers.forEach(
  (select, i) =>
    (select.onchange = () => {
      if (select.value === pair[1 - i]) pair.reverse();
      else pair[i] = select.value;
      arrange();
    }),
);
let stacked = false,
  restored = false;
const preference = "orvyn.layout.v1";
const feedback = get("#layout span");
get("#stack").onclick = () => {
  pair = [];
  focused = "";
  stacked = !stacked;
  arrange();
};
get("#save").onclick = () => {
  try {
    // Never persist frame contents, labels, tokens or project identity.
    localStorage.setItem(
      preference,
      JSON.stringify({
        actual,
        stacked,
        index: [...panes.keys()].indexOf(focused),
      }),
    );
    feedback.textContent = "Saved in this browser";
  } catch {
    feedback.textContent = "Storage unavailable";
  }
};
get("#forget").onclick = () => {
  try {
    localStorage.removeItem(preference);
    feedback.textContent = "Saved view removed";
  } catch {
    feedback.textContent = "Storage unavailable";
  }
};
function restoreLayout() {
  if (restored) return;
  restored = true;
  try {
    const prefs = JSON.parse(localStorage.getItem(preference));
    if (
      prefs &&
      typeof prefs.actual === "boolean" &&
      typeof prefs.stacked === "boolean" &&
      Number.isInteger(prefs.index)
    ) {
      actual = prefs.actual;
      stacked = prefs.stacked;
      focused = [...panes.keys()][prefs.index] || "";
      get("#zoom").textContent = actual ? "Fit width" : "Actual size";
    }
  } catch {
    /* Browser storage is optional. */
  }
}
function arrange() {
  if (!panes.has(focused)) focused = "";
  if (focused || pair.some((id) => !panes.has(id))) pair = [];
  get("#split").hidden = panes.size < 2;
  get("#split").classList.toggle("selected", !!pair.length);
  get("#pair").hidden = !pair.length;
  if (pair.length)
    pickers.forEach((select, i) => {
      const ids = [...panes.keys()];
      if (select.dataset.ids !== ids.join(",")) {
        select.replaceChildren(...ids.map((id) => new Option(id, id)));
        select.dataset.ids = ids.join(",");
      }
      select.value = pair[i];
    });
  get("#stack").textContent = stacked ? "Auto grid" : "Stack panes";
  get("#grid").classList.toggle(
    "single",
    stacked || !!focused || panes.size === 1,
  );
  get("#all").classList.toggle("selected", !focused && !pair.length);
  get("#count").textContent =
    focused ||
    pair.join(" + ") ||
    panes.size + (panes.size === 1 ? " screen" : " screens");
  for (const [name, p] of panes) {
    p.tile.hidden = pair.length
      ? !pair.includes(name)
      : !!focused && focused !== name;
    p.tile.style.order = pair.length ? pair.indexOf(name) : "";
    p.tile.style.gridColumn = pair.length ? "auto" : "";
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
  pair = [];
  stacked = false;
  focused = "";
  arrange();
};
get("#zoom").onclick = () => {
  actual = !actual;
  get("#zoom").textContent = actual ? "Fit width" : "Actual size";
  arrange();
};
window.onresize = arrange;
function create(name) {
  let tile = document.createElement("div");
  tile.className = "tile";
  tile.innerHTML =
    '<summary><strong></strong><span></span><button>Focus</button></summary><div class="window"><div class="screen"></div></div><footer></footer>';
  tile.querySelector("strong").textContent = name;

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
  paneTools(p, name);
  panes.set(name, p);
  return p;
}
function clearScreen(p) {
  p.term?.dispose();
  p.screen.replaceChildren();
  p.term = p.last = p.revision = p.activity = p.observed = null;
}
function prune(data) {
  for (const [id, p] of panes)
    if (!data.some((f) => f.name === id)) {
      clearScreen(p);
      p.tile.remove();
      p.button.remove();
      panes.delete(id);
    }
}
function draw(data, result) {
  const p = panes.get(data.name) || create(data.name);
  const general = result.view === "terminal";
  const task = result.tasks.find(
    (t) => t.worker === data.name && t.group === "active",
  );
  const session = result.context.sessions.find((s) => s.worker === data.name);
  p.tile.querySelector("span").textContent = general
    ? "tmux " + data.source
    : [
        data.source,
        data.name === "M01" ? "Manager" : task && taskName(task),
        task && category(task),
        task?.requested || (task?.model !== "manual" && task?.model),
      ]
        .filter(Boolean)
        .join(" · ");
  if (!data.geo) {
    clearScreen(p);
    p.info.textContent = data.paused
      ? "Paused · sensitive screen"
      : general
        ? "Disconnected · Restart mirror to select another pane"
        : data.source === "Remote"
          ? "Waiting for worker to share Codex CLI"
          : "Codex CLI unavailable · Check the assigned session";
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
      theme: { background: "#090909", foreground: "#e3e9f1" },
      cursorStyle: "underline",
    });
    p.term.open(p.screen);
  }
  const t = p.term;
  if (t.cols !== cols || t.rows !== rows) t.resize(cols, rows);
  if (p.revision !== data.revision) p.changed = Date.now();
  p.revision = data.revision;
  const age = Math.floor((Date.now() - p.changed) / 1000);
  p.info.textContent = [
    result.recording.includes(data.name) && "● REC",
    general ? "TMUX" : "Codex CLI",
    cols + " × " + rows,
    age ? "Unchanged " + age + "s" : "Updated now",
    session?.percent != null && session.percent + "% context",
  ]
    .filter(Boolean)
    .join(" · ");
  if (data.unchanged) return;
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
    const active = tasks.some(
      (t) => t.worker === m.slot && t.group === "active",
    );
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
        " · " +
        m.windows.map(usageLabel).join(" · ") +
        (m.stale ? " · Stale" : "") +
        " · Read " +
        new Date(m.observed * 1000).toLocaleTimeString();
    }
    return card;
  });
  get("#roster").replaceChildren(...cards);
}
function providerLabel(task) {
  const job = task.provider_job;
  if (!job) {
    if (task.source === "cloud" || task.cloud_status)
      return task.group === "reserved"
        ? "Cloud reservation"
        : "Cloud · operator reported";
    return task.source === "ssh" ? "SSH" : task.source;
  }
  const name = job.provider === "cloud" ? "Codex Cloud" : "Codex App Server";
  const stale = Date.now() / 1000 - job.observed > 300;
  return [
    name,
    job.cancel ? "Cancellation pending" : job.state,
    job.observed
      ? new Date(job.observed * 1000).toLocaleTimeString()
      : "Awaiting observation",
    stale && "Stale",
    job.compact && "Compaction " + job.compact,
  ]
    .filter(Boolean)
    .join(" · ");
}

function element(tag, text, cls) {
  const el = document.createElement(tag);
  el.textContent = text;
  if (cls) el.className = cls;
  return el;
}

function showUsage(context, members, tasks) {
  const sessions = new Map(context.sessions.map((s) => [s.worker, s]));
  const accounts = new Map(members.map((m) => [m.slot, m]));
  const assigned = new Map();
  const workers = new Set(sessions.keys());
  for (const m of members) if (m.role !== "manager") workers.add(m.slot);
  for (const task of tasks) {
    if (!task.worker) continue;
    workers.add(task.worker);
    if (["active", "reserved", "uncertain"].includes(task.group)) {
      assigned.set(task.worker, task);
    }
  }
  get("#workers").textContent = workers.size + " total";
  const rows = [...workers]
    .sort(
      (a, b) =>
        Number(assigned.has(b)) - Number(assigned.has(a)) || a.localeCompare(b),
    )
    .map((slot) => {
      const s = sessions.get(slot);
      const m = accounts.get(slot);
      const task = assigned.get(slot);
      const state = task
        ? category(task) + " · T" + task.id
        : slot === "M01"
          ? "Manager"
          : m && !m.paired
            ? "Invitation"
            : m && !m.enabled
              ? "Standby"
              : "Idle";
      const row = element("div", "", "worker");
      const title = element("div", "", "flex");
      title.append(
        element("strong", slot),
        element("small", state),
        element(
          "b",
          s?.percent == null ? "No context data" : s.percent + "% context",
        ),
      );
      row.append(title);
      if (s?.percent != null) {
        const meter = element("div", "", "meter");
        meter.style.setProperty("--level", s.percent + "%");
        meter.style.setProperty("--limit", s.threshold + "%");
        row.append(meter);
      }
      if (s) {
        row.append(
          element(
            "small",
            [
              s.window &&
                s.used.toLocaleString() +
                  " / " +
                  s.window.toLocaleString() +
                  " tokens",
              s.flagged ? "Refresh pending" : s.parent && "Refreshed",
              s.stale && "Stale",
              s.signal,
              s.handoff && "Handoff " + s.handoff,
              s.estimate_seconds != null && "Est. " + s.estimate_seconds + "s",
              "Threshold " + s.threshold + "%",
              s.session.slice(0, 8),
            ]
              .filter(Boolean)
              .join(" · "),
          ),
        );
      }
      const limits = m?.windows.map((w) => {
        const minutes = w.minutes;
        const duration = !minutes
          ? w.window
          : minutes % 1440 === 0
            ? minutes / 1440 + "d"
            : minutes % 60 === 0
              ? minutes / 60 + "h"
              : minutes + "m";
        const expired = w.reset != null && w.reset <= Date.now() / 1000;
        return (
          w.bucket +
          " " +
          duration +
          " · " +
          w.used +
          "% used" +
          (expired ? " (verify reset)" : "")
        );
      });
      row.append(
        element(
          "small",
          limits?.length
            ? (m.stale ? "Stale · " : "") + limits.join("   /   ")
            : "Account usage · " + (m?.error || "No reading"),
          "quota",
        ),
      );
      return row;
    });
  if (!rows.length)
    rows.push(element("p", "Workers appear here when paired or assigned."));
  if (context.hold)
    rows.unshift(
      element(
        "strong",
        "Context hold · " + context.batch.length + " in batch",
        "offline",
      ),
    );
  get("#context").replaceChildren(...rows);
}

const counts = [
  ["Total tasks", "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z"],
  ["Running", "M2 12h5l3-9 4 18 3-9h5"],
  ["Blocked", "M12 2a10 10 0 1 0 .01 0M5 5l14 14"],
  ["Done", "M12 2a10 10 0 1 0 .01 0M7 12l3 3 7-7"],
];
function category(t) {
  if (t.uncertain || t.group === "uncertain") return "Uncertain";
  if (t.group === "blocked") return "Blocked";
  if (t.group === "active") return "Running";
  if (t.state === "done") return "Done";
  return t.group.charAt(0).toUpperCase() + t.group.slice(1);
}

function overview(tasks) {
  get("#metrics").hidden = false;
  get("#metrics").replaceChildren(
    ...counts.map(([label, path], i) => {
      const count = i
        ? tasks.filter((t) => category(t) === label).length
        : tasks.length;
      const cell = element("div", "", "stat");
      const icon = document.createElementNS(
        "http://www.w3.org/2000/svg",
        "svg",
      );
      icon.setAttribute("viewBox", "0 0 24 24");
      const shape = document.createElementNS(icon.namespaceURI, "path");
      shape.setAttribute("d", path);
      icon.append(shape);
      cell.append(
        icon,
        element("span", label),
        element("strong", String(count).padStart(2, "0")),
      );
      return cell;
    }),
  );
}

function filterQueue() {
  const filter = get("#filter").value;
  let visible = 0;
  for (const row of document.querySelectorAll(".job")) {
    row.hidden = !!filter && row.dataset.status !== filter;
    if (!row.hidden) visible++;
  }
  get("#empty").hidden = !!visible;
}
get("#filter").onchange = filterQueue;

let graphState = "";
function dependencies(tasks) {
  const panel = get("#dependencies");
  panel.hidden = !tasks.some((t) => t.deps?.length);
  const signature = JSON.stringify(
    tasks.map((t) => [t.id, t.deps, t.state, t.group]),
  );
  if (signature === graphState) return;
  graphState = signature;
  const nodes = new Map(tasks.map((t) => [t.id, t]));
  function link(id, label) {
    const button = document.createElement("button");
    button.textContent = label;
    button.onclick = () => {
      get("#filter").value = "";
      filterQueue();
      get("#task-" + id)?.focus();
    };
    return button;
  }
  const graph = tasks
    .filter((t) => t.deps?.length)
    .map((t) => {
      const row = document.createElement("div");
      for (const id of t.deps) {
        const node = link(
          id,
          "T" + id + " · " + (nodes.get(id)?.state || "unknown"),
        );
        if (nodes.get(id)?.state !== "done") node.className = "offline";
        row.append(node);
      }
      row.append(link(t.id, "→ T" + t.id + " · " + t.group));
      return row;
    });
  panel.querySelector("div").replaceChildren(...graph);
}

let staleScreens;
function expireScreens() {
  prune([]);
  if (current) current.frames = [];
  living.disconnect();
  get("#terminals").hidden = true;
  get("#health").textContent = "Disconnected · screens cleared";
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    clearTimeout(staleScreens);
    if (!timeline.replaying()) expireScreens();
  }
});
async function poll() {
  const started = performance.now();
  try {
    const response = await fetch("/frames", {
      headers: {
        Authorization: "Bearer " + key,
        "X-Orvyn-Replay": timeline.replaying() ? "1" : "0",
        "X-Orvyn-Seen": [...panes.values()]
          .map((p) => p.revision)
          .filter(Boolean)
          .join(","),
      },
      signal: AbortSignal.timeout(4500),
    });
    if (response.status === 403) {
      clearTimeout(staleScreens);
      prune([]);
      revoke();
      get("#grid").replaceChildren();
      get("#summary").replaceChildren();
      get("#roster").replaceChildren();
      get("#queue").replaceChildren();
      dependencies([]);
      get("#context").replaceChildren();
      get("#workers").textContent = "";
      get("#holds").replaceChildren();
      get("#inbox").hidden = true;
      get("#inbox ul").replaceChildren();
      get("#metrics").hidden = true;
      get("#health").textContent = "Access denied";
      get("#notice").textContent =
        "Open the private link printed by orvyn watch.";
      return;
    }
    if (!response.ok) throw Error();
    const result = await response.json();
    result.pollStart = started;
    if (result.replayHealth || timeline.replaying()) {
      if (timeline.replaying())
        timeline.health(
          result.replayHealth || {
            ...result.task,
            stopped: result.operations.stops.length > 0,
          },
        );
      setTimeout(poll, document.hidden ? 4000 : 800);
      return;
    }
    clearTimeout(staleScreens);
    if (document.hidden) {
      setTimeout(poll, 4000);
      return;
    }
    staleScreens = setTimeout(expireScreens, 5000);
    const {
      task,
      tasks,
      mode,
      context,
      members,
      frames: data,
      theme,
      inbox,
      operations,
    } = result;
    for (const prop of ["accent", "background", "foreground"]) {
      document.documentElement.style.setProperty("--" + prop, theme[prop]);
    }
    get("#logo").textContent = theme.logo === "ORVYN" ? "Orvyn" : theme.logo;
    get("#mode").textContent =
      mode === "parallel" ? "Parallel mode" : "Relay mode";
    overview(tasks);
    get("#holds").textContent = [
      ...result.recording.map((slot) => "Recording · " + slot),
      ...Object.entries(result.alerts).map(([k, v]) => k + " · " + v),
      context.hold && "Context hold · waiting for the team before refresh",
      task.offline && "OFFLINE PROJECT",
      ...operations.stops.map((scope) => "Emergency stop · " + scope),
      ...operations.controls.map(
        (c) => "T" + c.task + " · " + c.worker + " · " + c.status,
      ),
      ...operations.limits.map((x) =>
        x.replace(/^\* budget/, "Project budget"),
      ),
      ...operations.scheduled_waits.map(
        (w) => "T" + w.task + " · " + w.worker + " · " + w.status,
      ),
      ...operations.duration_limit.map(
        (d) =>
          (d.scope === "*" ? "Project" : d.scope) +
          " duration cap · " +
          d.seconds +
          "s",
      ),
      mode === "relay" && tasks[0]?.reason,
    ]
      .filter(Boolean)
      .join("  /  ");
    get("#inbox").hidden = !inbox.length;
    get("#inbox summary").textContent = "Inbox (" + inbox.length + ")";
    get("#inbox ul").replaceChildren(
      ...inbox.map((n) => {
        const item = document.createElement("li");
        item.textContent =
          n.topic +
          " · " +
          n.ref +
          " ×" +
          n.count +
          " · " +
          new Date(n.created * 1000).toLocaleString();
        return item;
      }),
    );
    showUsage(context, members, tasks);
    const state = task.recovery
      ? "Recovery hold"
      : task.online
        ? "Hub online"
        : "Hub offline";
    const info = [
      state,
      mode === "parallel"
        ? "Parallel · " + tasks.length + " tasks"
        : task.id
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
    const rows = tasks.map((t) => {
      const row = document.createElement("div");
      row.className = "job";
      row.id = "task-" + t.id;
      row.tabIndex = 0;
      row.setAttribute("role", "button");
      row.onclick = () => inspectTask(t.id);
      row.onkeydown = (e) => {
        if (e.key === "Enter") row.click();
      };
      const title = document.createElement("strong");
      title.textContent = t.name ? t.name.replaceAll("-", " ") : "Relay task";
      row.dataset.status = category(t);
      const group = document.createElement("b");
      group.textContent = category(t);
      if (t.reason || t.uncertain) group.className = "offline";
      const details = document.createElement("span");
      const required = t.deps.map((id) => "T" + id).join(", ");
      details.textContent = [
        t.attempt ? "Attempt " + t.attempt : "",
        "Priority " + t.priority,
        providerLabel(t),
        required &&
          t.reason !== "Depends on " + required &&
          "Requires " + required,
        ...["ci", "build"].map((kind) => {
          const status = t[kind + "_status"];
          return (
            status &&
            kind.toUpperCase() +
              " " +
              (status.passed ? "pass" : "fail") +
              " (" +
              status.source +
              ")"
          );
        }),
        t.checkpoint?.slice(0, 9),
        t.reason,
      ]
        .filter(Boolean)
        .join(" · ");
      row.append(
        element("code", "T" + t.id),
        title,
        element("code", t.worker || "—"),
        group,
        details,
      );
      return row;
    });
    const highlighted =
      document.activeElement?.classList.contains("job") &&
      document.activeElement.id;
    const empty = element(
      "p",
      tasks.length
        ? "No tasks match this filter."
        : "No tasks yet. Create a plan in the hub.",
    );
    empty.id = "empty";
    get("#queue").replaceChildren(...rows, empty);
    filterQueue();
    if (highlighted)
      document.getElementById(highlighted)?.focus({ preventScroll: true });
    prune(data);
    get("#terminals").hidden = !data.length;
    if (!data.length) {
      get("#health").textContent = "Status only";
      get("#notice").textContent =
        "Status only · Provider observations and terminal screens are separate.";
    } else {
      data.forEach((d) => draw(d, result));
      get("#layout").hidden = false;
      restoreLayout();
      arrange();
      get("#health").textContent =
        data.filter((x) => x.geo).length + "/" + data.length + " connected";
      get("#notice").textContent =
        result.view === "terminal"
          ? "Read-only terminal snapshots · Use the hub CLI for commands."
          : "Read only · Live Codex CLI screens. Use the assigned session for input.";
    }
    showMembers(members, tasks);
    for (const frame of data) {
      frame.activity = living.activity(frame, panes.get(frame.name));
      delete frame.screen;
    }
    updatePages(result);
  } catch {
    clearTimeout(staleScreens);
    expireScreens();
    get("#summary").textContent = "Disconnected · Last known state";
    get("#health").textContent = "Offline";
    get("#notice").textContent =
      "Connection interrupted. Screens cleared. Reconnecting…";
  }
  setTimeout(poll, document.hidden ? 4000 : 800);
}
initPages();
poll();
