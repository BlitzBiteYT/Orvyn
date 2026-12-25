"use strict";
const names =
  "Overview Tasks Workers Terminals Usage Changes Files Dependencies Checkpoints Analytics Playback Activity Inbox Operations Health Preferences".split(
    " ",
  );
names.splice(1, 0, "Living Hub");
const icons = [
  "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  "M9 12a3 3 0 1 1 6 0 3 3 0 1 1-6 0M5 5l5 5m4 0 5-5M5 19l5-5m4 0 5 5M3 3h3v3H3zM18 3h3v3h-3zM3 18h3v3H3zM18 18h3v3h-3z",
  "M3 6l2 2 4-5M12 6h9M3 16l2 2 4-5M12 16h9",
  "M12 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M1 21v-2q0-5 7-5t7 5v2M16 5q6 4 0 7M18 15q5 2 4 6",
  "M2 4h20v16H2zM6 9l3 3-3 3M12 15h5",
  "M3 18a10 10 0 1 1 18 0M12 14l5-6M8 18h8",
  "M6 3v18M3 6l3-3 3 3M18 21V3m-3 15 3 3 3-3",
  "M2 5h8l3 3h9v12H2z",
  "M2 9h6v6H2zM16 3h6v6h-6zM16 15h6v6h-6zM8 12h4V6h4M12 12v6h4",
  "M2 12h5a5 5 0 1 0 10 0 5 5 0 1 0-10 0M17 12h5",
  "M4 20V9M12 20V3M20 20v-7",
  "M4 4h16v16H4zM10 8l6 4-6 4z",
  "M2 12h5l3-9 4 18 3-9h5",
  "M2 14l4-10h12l4 10v6H2zM2 14h6l2 3h4l2-3h6",
  "M3 5h18v15H3zM3 10h18M8 3v4M16 3v4",
  "M12 21L3 12Q-2 2 8 3l4 3 4-3Q26 2 21 12zM5 12h4l2-3 2 6 2-3h4",
  "M3 6h5m4 0h9M3 18h10m4 0h4M8 4h4v4H8zM13 16h4v4h-4z",
];
let page = "Overview",
  current,
  signature = "",
  generation = 0,
  days = 7,
  listMode = false,
  playTimer,
  activeTask,
  lastLoad = 0;
const E = (t, s = "", c) => element(t, s, c);
function button(text, fn) {
  const b = E("button", text);
  b.onclick = fn;
  return b;
}
function line(...nodes) {
  const d = E("div", "", "line");
  d.append(...nodes);
  return d;
}
function panel(title, ...nodes) {
  const d = E("section", "", "panel");
  if (title) d.append(E("h2", title));
  d.append(...nodes);
  return d;
}
function pack(...nodes) {
  const d = E("div", "", "pack");
  d.append(...nodes);
  return d;
}
function optionList(values, value, fn, label) {
  const sel = E("select");
  sel.setAttribute("aria-label", label);
  for (const [v, l] of values) sel.add(new Option(l, v));
  sel.value = value;
  sel.onchange = () => fn(sel.value);
  return sel;
}
const timeText = (t) => (t ? new Date(t * 1000).toLocaleString() : "Unknown");
const taskName = (t) =>
  "T" + t.id + " · " + (t.name?.replaceAll("-", " ") || "Relay task");
function initPages() {
  const rail = get("#rail");
  names.forEach((name, i) => {
    const group = {
      0: "Workspace",
      6: "Project",
      10: "Monitoring",
      14: "System",
    }[i];
    if (group) rail.append(E("small", group));
    const b = button(name, () => go(name));
    b.dataset.page = name;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    const path = document.createElementNS(svg.namespaceURI, "path");
    path.setAttribute("d", icons[i]);
    svg.append(path);
    b.prepend(svg);
    rail.append(b);
  });
  get("#toggle").onclick = () => {
    document.body.classList.toggle("fold");
    arrange();
  };
  for (const n of ["Overview", "Living Hub", "Terminals", "More"]) {
    const b = button(n, () => (n === "More" ? get("#toggle").click() : go(n)));
    b.dataset.page = n;
    get("#dock").append(b);
  }
  get("#dismiss").onclick = () => get("dialog").close();
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && innerWidth <= 900)
      document.body.classList.remove("fold");
  });
  layouts();
  for (const k of ["large", "compact", "contrast"])
    try {
      document.body.classList.toggle(
        k,
        localStorage.getItem("orvyn." + k) === "1",
      );
    } catch {}
}
function revoke() {
  living.clear();
  current = null;
  generation++;
  clearTimeout(playTimer);
  get("dialog").close();
  get("#inspect").replaceChildren();
  get("#extra").replaceChildren();
  get(".subtitle").textContent = "Workspace";
  get("#mode").textContent = "";
}
function go(name) {
  if (!current) return;
  living.close();
  page = name;
  signature = "";
  clearTimeout(playTimer);
  generation++;
  get("dialog").close();
  get("#extra").replaceChildren();
  if (innerWidth <= 900) document.body.classList.remove("fold");
  updatePages(current);
  scrollTo(0, 0);
  arrange();
}
function inspectTask(id) {
  const t = current.tasks.find((x) => x.id === id);
  if (!t) return;
  activeTask = id;
  const d = get("#inspect");
  d.replaceChildren(E("h2", taskName(t)), E("p", t.reason || category(t)));
  for (const [name, val] of Object.entries({
    State: t.state,
    Approval: t.approval_state,
    Tests: t.tests == null ? null : t.tests ? "Passed" : "Failed",
    Worker: t.worker,
    Model: t.requested || t.model,
    Priority: t.priority,
    Attempts: t.attempt,
    Dependencies: t.deps.map((x) => "T" + x).join(", "),
    Checkpoint: t.checkpoint,
    Provider: providerLabel(t),
    Build: t.build_status
      ? t.build_status.passed
        ? "Passed"
        : "Failed"
      : null,
    CI: t.ci_status ? (t.ci_status.passed ? "Passed" : "Failed") : null,
  })) {
    d.append(line(E("small", name), E("code", val ?? "—")));
  }
  if (
    panes.has(t.worker) &&
    (current.view === "terminal" || t.state === "running")
  )
    d.append(
      button(
        current.view === "terminal" ? "Focus terminal" : "View Codex CLI",
        () => {
          focused = t.worker;
          go("Terminals");
        },
      ),
    );
  if (!get("dialog").open) get("dialog").showModal();
}
async function api(route, params = {}, signal = AbortSignal.timeout(9000)) {
  const res = await fetch(
    route +
      (Object.keys(params).length ? "?" + new URLSearchParams(params) : ""),
    {
      headers: { Authorization: "Bearer " + key },
      signal,
    },
  );
  if (!res.ok) throw Error("Unavailable");
  return res.json();
}
function updatePages(data) {
  if (!current && data.landing) page = "Terminals";
  const liveTitle = data.view === "terminal" ? "Terminals" : "Codex Live";
  document
    .querySelectorAll('[data-page="Terminals"]')
    .forEach((b) => (b.lastChild.nodeValue = liveTitle));
  get("#terminals h2").textContent =
    data.view === "terminal"
      ? "Live terminals"
      : page === "Overview"
        ? "Codex Live"
        : "Worker screens";
  get("#all").textContent = data.view === "terminal" ? "All panes" : "Grid";
  current = data;
  const { tasks, task, members, context, inbox, operations } = data;
  get(".subtitle").textContent = data.project;
  get("h1").textContent = page === "Terminals" ? liveTitle : page;
  const home = page === "Overview";
  living.update(data, page);
  get("#metrics").hidden = !home && page !== "Tasks";
  get(".columns").hidden = !home;
  get("#terminals").hidden =
    !(home || page === "Terminals") || !data.frames.length;
  get("#members").hidden = page !== "Usage" || !members.length;
  get("#notice").hidden = !home && page !== "Terminals";
  document
    .querySelectorAll("[data-page]")
    .forEach((b) => b.classList.toggle("here", b.dataset.page === page));
  if (get("dialog").open) inspectTask(activeTask);
  const sig = JSON.stringify([
    page,
    data.frames.map((f) => f.name),
    tasks,
    members,
    context,
    inbox,
    operations,
    days,
    listMode,
  ]);
  if (
    signature &&
    ["Playback", "Files", "Changes", "Preferences"].includes(page)
  )
    return;
  if (sig === signature && Date.now() - lastLoad < 30000) return;
  lastLoad = Date.now();
  signature = sig;
  const gen = ++generation;
  const extra = get("#extra");
  const write = (...children) => {
    if (gen === generation) extra.replaceChildren(...children);
  };
  const show = async () => {
    switch (page) {
      case "Living Hub":
        return write();
      case "Overview":
        if (data.frames.length || data.view !== "codex") return write();
        return write(
          panel(
            "Codex Live",
            button("View session status", () => go("Terminals")),
          ),
        );
      case "Terminals":
        return write(
          ...(!data.frames.length &&
          (data.view === "status" ||
            !tasks.some(
              (t) =>
                t.worker &&
                data.slots.includes(t.worker) &&
                (t.provider_job || t.cloud_status || t.source === "cloud"),
            ))
            ? [
                panel(
                  data.view === "status"
                    ? "Status only"
                    : "Waiting for interactive Codex",
                  E(
                    "p",
                    data.view === "status"
                      ? "Screen capture is disabled for this viewer."
                      : "Start a local Codex worker or ask a paired worker to share their assigned CLI.",
                  ),
                ),
              ]
            : []),
          ...tasks
            .filter(
              (t) =>
                t.worker &&
                data.slots.includes(t.worker) &&
                !panes.has(t.worker) &&
                (t.provider_job ||
                  t.cloud_status ||
                  t.source === "cloud" ||
                  ["reserved", "active", "uncertain"].includes(t.group)),
            )
            .map((t) =>
              panel(
                t.worker + " · " + taskName(t),
                E(
                  "p",
                  [providerLabel(t), category(t), t.model, "Status only"]
                    .filter(Boolean)
                    .join(" · "),
                ),
                button("Task details", () => inspectTask(t.id)),
              ),
            ),
        );
      case "Tasks": {
        const board = E("div", "", listMode ? "" : "lanes");
        const stages = ["Backlog", "Planning", "Running", "Review", "Done"];
        const buckets = stages.map(() => []);
        for (const t of tasks) {
          const stage = ["done", "closed", "rejected"].includes(t.state)
            ? 4
            : t.state === "draft"
              ? 1
              : ["active", "reserved", "uncertain"].includes(t.group)
                ? 2
                : ["approved", "paused"].includes(t.state)
                  ? 0
                  : 3;
          const b = button("", () => inspectTask(t.id));
          b.className = "ticket";
          b.append(
            E("code", "T" + t.id + "   /   P" + t.priority),
            E("strong", t.name?.replaceAll("-", " ") || "Relay task"),
            E(
              "small",
              [t.worker, category(t), t.reason].filter(Boolean).join(" · "),
            ),
          );
          buckets[stage].push(b);
        }
        stages.forEach((s, i) => {
          const col = E("div", "", "lane");
          col.append(E("b", s + "  ·  " + buckets[i].length), ...buckets[i]);
          board.append(col);
        });
        return write(
          line(
            E("h2", "Task board"),
            button(listMode ? "Board view" : "List view", () => {
              listMode = !listMode;
              updatePages(current);
            }),
          ),
          board,
        );
      }
      case "Workers":
      case "Usage": {
        const cards = [...get("#context").querySelectorAll(".worker")].map(
          (el) => {
            const id = el.querySelector("strong").textContent,
              m = members.find((m) => m.slot === id),
              t = tasks.find((t) => t.worker === id && t.group === "active");
            const content = el.cloneNode(true);
            const session = context.sessions.find((s) => s.worker === id);
            const card = panel("", content);
            if (session?.observed)
              card.append(
                E("p", "Context updated · " + timeText(session.observed)),
              );
            if (m?.observed)
              card.append(E("p", "Account updated · " + timeText(m.observed)));
            if (m?.windows.length)
              for (const w of m.windows) {
                const bar = E("progress");
                bar.max = 100;
                bar.value = w.used;
                bar.setAttribute("aria-label", usageLabel(w));
                const left = w.reset - Math.floor(Date.now() / 1000);
                const reset =
                  w.reset == null
                    ? "Unknown reset"
                    : left <= 0
                      ? "Verify reset"
                      : "Resets in " +
                        Math.floor(left / 3600) +
                        "h " +
                        Math.floor((left % 3600) / 60) +
                        "m";
                card.append(
                  line(E("small", usageLabel(w)), E("small", reset)),
                  bar,
                );
              }
            if (page === "Workers") {
              card.append(
                line(
                  E("small", m?.workspace || "Local session"),
                  E("code", t?.requested || t?.model || m?.role || "—"),
                ),
              );
              if (session)
                card.append(E("small", "Session · " + session.session));
              if (t)
                card.append(line(button(taskName(t), () => inspectTask(t.id))));
            }
            if (panes.has(id))
              card.append(
                button(
                  data.view === "terminal" ? "View terminal" : "View Codex CLI",
                  () => {
                    focused = id;
                    go("Terminals");
                  },
                ),
              );
            return [id, card];
          },
        );
        const manager = cards.find(([id]) => id === "M01");
        if (!manager && members.some((m) => m.slot === "M01"))
          cards.unshift([
            "M01",
            panel(
              "Manager · M01",
              get("#roster").children[
                members.findIndex((m) => m.slot === "M01")
              ].cloneNode(true),
            ),
          ]);
        const sections = [];
        for (const [label, prefix] of [
          ["Manager", "M"],
          ["Workers", "W"],
          ["Reserve", "R"],
          ["Other", ""],
        ]) {
          const group = cards.filter(([id]) =>
            prefix ? id.startsWith(prefix) : !/^M|^W|^R/.test(id),
          );
          if (group.length)
            sections.push(
              E("h2", label + "  /  " + group.length),
              pack(...group.map((x) => x[1])),
            );
        }
        if (!sections.length)
          sections.push(
            panel(
              "No workers yet",
              E("p", "Pair an account or start an assignment in the hub."),
            ),
          );
        if (page === "Workers") return write(...sections);
        return write(...sections, await charts(false));
      }
      case "Analytics":
        return write(await charts(true));
      case "Dependencies": {
        const graph = panel(
          "Prerequisite map",
          E("p", "Select a task to inspect its status and dependencies."),
        );
        for (const t of tasks) {
          const row = line();
          const link = (id) => button("T" + id, () => inspectTask(id));
          if (t.deps.length) row.append(...t.deps.map(link), E("code", "→"));
          row.append(
            button(taskName(t), () => inspectTask(t.id)),
            E("small", t.reason || category(t)),
          );
          graph.append(row);
        }
        return write(graph);
      }
      case "Inbox":
      case "Activity": {
        const activity = page === "Activity";
        const rows = activity ? await api("/activity") : inbox;
        const box = panel(
          activity ? "Recent events" : "Notifications",
          E(
            "p",
            activity
              ? "Latest 250 events · newest first"
              : "Respond through the authenticated hub.",
          ),
        );
        if (!rows.length) box.append(E("p", "No entries yet."));
        for (const r of rows)
          box.append(
            line(
              E("code", activity ? "#" + r.seq : r.ref),
              E("strong", activity ? r.action : r.topic + " ×" + r.count),
              E(
                "small",
                activity
                  ? new Date(r.created).toLocaleString()
                  : timeText(r.created),
              ),
              ...(r.plan
                ? [button("T" + r.plan, () => inspectTask(r.plan))]
                : []),
            ),
          );
        return write(box);
      }
      case "Health": {
        const h = await api("/health");
        return write(
          pack(
            panel(
              "Hub",
              line(
                task.online ? "Online" : "Offline",
                task.recovery ? "Recovery hold" : "No recovery hold",
              ),
              E(
                "p",
                task.offline ? "Offline project" : "Connected project mode",
              ),
            ),
            panel(
              "Storage",
              line("Free", (h.free / 1073741824).toFixed(2) + " GB"),
              line(
                "Database · v" + h.schema,
                Math.ceil(h.database / 1024) + " KB",
              ),
            ),
            panel(
              "Project health",
              line(h.rating, h.score ?? "—"),
              ...Object.entries(h.metrics).map(([n, v]) =>
                line(n, String(v ?? "—")),
              ),
            ),
          ),
          panel(
            "Provider observations",
            ...tasks
              .filter((t) => t.source)
              .map((t) => line(taskName(t), providerLabel(t))),
            ...members.map((m) =>
              line(
                m.slot,
                m.error ||
                  (!m.paired
                    ? "Invitation"
                    : m.stale
                      ? "No fresh reading"
                      : "Current reading"),
              ),
            ),
          ),
        );
      }
      case "Operations": {
        const info = await api("/operations");
        return write(
          panel(
            "Dispatch",
            E("p", get("#holds").textContent || "No reported holds"),
            line("Recovery", task.recovery ? "On hold" : "Clear"),
            line("Emergency stops", operations.stops.join(", ") || "None"),
          ),
          pack(
            ...Object.entries(info).map(([k, rows]) =>
              panel(
                k[0].toUpperCase() + k.slice(1),
                ...(!rows.length
                  ? [E("p", "No records")]
                  : rows.map((r) =>
                      line(
                        ...Object.entries(r)
                          .filter(([, v]) => v != null)
                          .map(([a, v]) => E("code", a + " " + v)),
                      ),
                    )),
              ),
            ),
          ),
        );
      }
      case "Files":
      case "Changes":
      case "Checkpoints":
        return gitPage(write);
      case "Playback":
        return playPage(write, gen);
      case "Preferences": {
        const pref = panel(
          "Display",
          E("p", "Saved on this device. The hub controls the project theme."),
        );
        for (const [k, n] of [
          ["compact", "Compact spacing"],
          ["large", "Larger text"],
          ["contrast", "High contrast"],
        ]) {
          const b = button("", () => {
            const on = document.body.classList.toggle(k);
            b.textContent = on ? "On" : "Off";
            try {
              localStorage.setItem("orvyn." + k, on ? "1" : "0");
            } catch {
              b.textContent += " · temporary";
            }
            arrange();
          });
          b.textContent = document.body.classList.contains(k) ? "On" : "Off";
          pref.append(line(n, b));
        }
        return write(
          pref,
          panel(
            "Living Hub",
            button("Customize workers and motion", () => {
              go("Living Hub");
              get("#lhPrefs").click();
            }),
          ),
          panel(
            "Terminal layouts",
            E(
              "p",
              "Use Layout in " +
                liveTitle +
                " to save or restore a named arrangement.",
            ),
            button("Open " + liveTitle, () => go("Terminals")),
          ),
        );
      }
    }
  };
  show().catch(() =>
    write(
      panel(
        "View unavailable",
        E(
          "p",
          page === "Activity"
            ? "Launch with --share-audit to include sanitized events."
            : "Check the private link and the permissions granted when starting the viewer.",
        ),
      ),
    ),
  );
}
async function charts(full) {
  const data = await api("/history", { days });
  const sel = optionList(
    [
      [1, "24 hours"],
      [7, "7 days"],
      [30, "30 days"],
      [0, "All time"],
    ],
    days,
    (x) => {
      days = Number(x);
      updatePages(current);
    },
    "History range",
  );
  const body = panel(
    "",
    line(E("h2", full ? "Performance" : "Usage history"), sel),
  );
  if (full) {
    const done = current.tasks.filter((t) => t.state === "done").length;
    body.append(
      line("Current project", done + " / " + current.tasks.length + " done"),
    );
    const progress = E("progress");
    progress.max = current.tasks.length || 1;
    progress.value = done;
    body.append(progress);
    const billing = await api("/operations");
    body.append(
      E("p", "Recorded spending"),
      ...(billing.spending.length
        ? billing.spending.map((s) =>
            line(
              s.scope,
              (s.cents / 100).toFixed(2) + " USD",
              timeText(s.observed),
            ),
          )
        : [E("small", "No billing readings")]),
    );
    const cards = [];
    for (const [worker, r] of Object.entries(data.stats)) {
      const c = panel(worker);
      for (const [n, v] of Object.entries({
        Completed: r.done,
        Retries: r.retries,
        "Average active time": r.average == null ? "—" : r.average + " s",
        Blocked: r.blocked + " s",
        "Test pass rate": r.tests
          ? Math.round((100 * r.passed) / r.tests) + "%"
          : "—",
        Utilization: r.utilization == null ? "—" : r.utilization + "%",
        Refreshes: r.refreshes,
      })) {
        c.append(line(E("small", n), String(v)));
      }
      cards.push(c);
    }
    body.append(
      E(
        "p",
        "Time in the selected range since tracking began · " +
          timeText(data.first),
      ),
      pack(...cards),
    );
  }
  const groups = new Map();
  for (const r of data.samples.reverse()) {
    const label = r.slot + " · " + r.kind;
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label).push(r);
  }
  body.append(
    E(
      "p",
      groups.size
        ? "Most recent 2,000 readings · up to 80 per chart · oldest to newest"
        : "No readings in this period.",
    ),
  );
  const charts = [];
  for (const [label, rows] of groups) {
    const plot = E("div", "", "chart");
    for (const r of rows.slice(-80)) {
      const bar = E("i");
      bar.style.height = r.value + "%";
      bar.title = timeText(r.stamp) + " · " + r.value.toFixed(1) + "%";
      plot.append(bar);
    }
    const last = rows.at(-1);
    charts.push(
      panel(
        label,
        plot,
        line(E("small", timeText(last.stamp)), last.value.toFixed(1) + "%"),
      ),
    );
  }
  body.append(pack(...charts));
  return body;
}
async function gitPage(write) {
  const { refs, checkpoints } = await api("/commits");
  if (page === "Checkpoints")
    return write(
      panel(
        "Verified checkpoints",
        ...checkpoints.map((c) =>
          line(
            E("strong", c.worker),
            E("code", c.checkpoint),
            c.state || "",
            c.updated,
          ),
        ),
        ...(!checkpoints.length ? [E("p", "No verified handoffs yet.")] : []),
      ),
      panel(
        "Authorized snapshots",
        ...refs.map((r) => line(E("code", r))),
        E("p", "Use Git & Recovery in the terminal for recovery actions."),
      ),
    );
  const diff = page === "Changes";
  if (refs.length < (diff ? 2 : 1))
    return write(
      panel(
        "Authorize snapshots",
        E(
          "p",
          "Launch the viewer with --files COMMIT for each trusted revision. Comparisons require two commits.",
        ),
      ),
    );
  const choices = refs.map((r) => [r, r.slice(0, 12)]);
  const base = optionList(choices, refs[0], load, "Base commit"),
    ref = optionList(choices, refs.at(-1), load, "Selected commit");
  const list = panel(diff ? "Changed files" : "Source tree"),
    code = panel("Preview"),
    columns = pack(list, code);
  columns.classList.add("explorer");
  write(line(...(diff ? ["From", base, "To"] : ["Commit"]), ref), columns);
  let request = 0;
  async function load() {
    const version = ++request;
    const params = { ref: ref.value, base: base.value };
    code.replaceChildren();
    list.replaceChildren();
    try {
      const paths = await api(diff ? "/changes" : "/tree", params);
      if (version !== request) return;
      list.append(E("h2", paths.length + " files"));
      async function open(path) {
        const id = ++request;
        code.replaceChildren(E("h2", path));
        try {
          const text = await api(diff ? "/diff" : "/blob", { ...params, path });
          if (id !== request) return;
          const pre = E("pre");
          const lines = text.split("\n");
          if (diff) {
            const count = (prefix, label) => {
              const total = lines
                .slice(2)
                .filter((x) => x.startsWith(prefix)).length;
              return total + " " + label + (total === 1 ? "" : "s");
            };
            pre.className = "patch";
            const summary = E("div", "", "delta");
            summary.append(
              E("span", "+ " + count("+", "addition"), "plus"),
              E("span", "− " + count("-", "deletion"), "minus"),
            );
            code.append(summary);
          }
          for (const [index, s] of lines.slice(0, 5000).entries()) {
            const el = E(
              "span",
              s,
              diff && index >= 2
                ? s.startsWith("+")
                  ? "plus"
                  : s.startsWith("-")
                    ? "minus"
                    : ""
                : "",
            );
            if (!diff && s.length < 2000) {
              el.replaceChildren();
              for (const part of s.split(
                /(\b(?:import|from|def|class|const|let|function|return|for|if|else|while|async|await|export)\b|"[^"]*"|'[^']*'|#.*$)/g,
              ))
                el.append(
                  E(
                    /^[A-Za-z]+$/.test(part)
                      ? "b"
                      : /^["'#]/.test(part)
                        ? "em"
                        : "i",
                    part,
                  ),
                );
            }
            pre.append(el);
          }
          code.append(pre);
          if (lines.length > 5000)
            code.append(E("small", "Preview limited to 5,000 lines."));
        } catch {
          if (id === request)
            code.append(E("p", "Content withheld or unavailable."));
        }
      }
      for (const row of paths)
        list.append(
          button(diff ? row.change + " · " + row.path : row, () =>
            open(row.path || row),
          ),
        );
      if (paths.length) open(paths[0].path || paths[0]);
      else code.append(E("p", "No viewable files."));
    } catch {
      list.append(E("p", "Snapshot unavailable."));
    }
  }
  load();
}
async function playPage(write, gen) {
  const items = await api("/playback");
  if (!items.length)
    return write(
      panel(
        "No shared recordings",
        E(
          "p",
          "Use orvyn recordings to find an ID, then start watch with --playback ID.",
        ),
      ),
    );
  const player = panel("Session playback");
  let serial = 0;
  function select(r) {
    clearTimeout(playTimer);
    const slider = E("input");
    slider.type = "range";
    slider.min = 0;
    slider.max = Math.max(r.frames - 1, 0);
    slider.value = 0;
    slider.setAttribute("aria-label", "Frame");
    const view = E("pre"),
      stamp = E("code");
    let playing = false;
    const control = button("Play", () => {
      playing = !playing;
      clearTimeout(playTimer);
      control.textContent = playing ? "Pause" : "Play";
      if (playing) {
        if (slider.value === slider.max) slider.value = 0;
        seek();
      }
    });
    async function seek() {
      clearTimeout(playTimer);
      const id = ++serial;
      try {
        const frame = await api("/playback", { id: r.id, frame: slider.value });
        if (id !== serial || gen !== generation) return;
        view.textContent = frame.screen.replace(/\x1b\[[0-9:;]*m/g, "");
        stamp.textContent =
          timeText(frame.stamp) +
          " · " +
          frame.geo.slice(0, 2).join(" × ") +
          " · " +
          (+slider.value + 1) +
          " / " +
          r.frames;
        if (playing && slider.value !== slider.max)
          playTimer = setTimeout(() => {
            slider.stepUp();
            seek();
          }, 800);
        else {
          playing = false;
          control.textContent = "Play";
        }
      } catch {
        if (id === serial) {
          view.textContent = "Frame unavailable. Verify the recording and key.";
          playing = false;
          control.textContent = "Play";
        }
      }
    }
    slider.oninput = seek;
    player.replaceChildren(
      E("h2", r.slot + " · " + timeText(r.started)),
      view,
      line(control, slider, stamp),
    );
    if (r.frames) seek();
    else {
      control.disabled = true;
      view.textContent = "No captured frames";
    }
  }
  select(items[0]);
  write(
    panel(
      "Encrypted recordings",
      ...items.map((r) =>
        button(r.slot + " · " + timeText(r.started), () => select(r)),
      ),
    ),
    player,
  );
}
let dragPane;
function paneTools(p, name) {
  const tile = p.tile,
    head = tile.querySelector("summary");
  head.draggable = true;
  head.ondragstart = () => (dragPane = tile);
  tile.ondragover = (e) => e.preventDefault();
  tile.ondrop = (e) => {
    e.preventDefault();
    if (!dragPane || dragPane === tile) return;
    const marker = document.createComment("");
    tile.replaceWith(marker);
    dragPane.replaceWith(tile);
    marker.replaceWith(dragPane);
    arrange();
  };
  const pin = button("Pin", () => {
    pin.textContent = tile.classList.toggle("pinned") ? "Unpin" : "Pin";
    if (tile.classList.contains("pinned")) get("#grid").prepend(tile);
    arrange();
  });
  head.append(
    pin,
    button("Expand", async () => {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await tile.requestFullscreen?.();
      arrange();
    }),
  );
  let start;
  head.ontouchstart = (e) => (start = e.touches[0].clientX);
  head.ontouchend = (e) => {
    const d = start - e.changedTouches[0].clientX;
    if (Math.abs(d) < 50) return;
    const ids = [...panes.keys()];
    focused =
      ids[(ids.indexOf(name) + (d > 0 ? 1 : -1) + ids.length) % ids.length];
    arrange();
  };
}
function layouts() {
  const storage = "orvyn.presets.v1";
  const presets = new Map();
  try {
    for (const [k, v] of JSON.parse(localStorage.getItem(storage) || "[]"))
      presets.set(k, v);
  } catch {}
  const input = E("input");
  input.placeholder = "Preset name";
  input.maxLength = 36;
  input.setAttribute("aria-label", "Preset name");
  const sel = optionList([], "", () => {}, "Saved presets");
  const refresh = () => {
    sel.replaceChildren(...[...presets.keys()].map((n) => new Option(n, n)));
  };
  function save() {
    refresh();
    try {
      localStorage.setItem(storage, JSON.stringify([...presets]));
      feedback.textContent = "Saved locally";
    } catch {
      feedback.textContent = "Storage unavailable";
    }
  }
  const list = () => [...panes.values()].map((p) => p.tile);
  refresh();
  get(".popover").append(
    input,
    button("Save preset", () => {
      if (!input.value.trim()) return;
      presets.set(input.value.trim(), {
        actual,
        stacked,
        pair: pair.map((id) => [...panes.keys()].indexOf(id)),
        focus: [...panes.keys()].indexOf(focused),
        tiles: [...get("#grid").children].map((t) => [
          list().indexOf(t),
          t.classList.contains("pinned"),
          t.style.height,
        ]),
      });
      save();
      sel.value = input.value.trim();
    }),
    sel,
    button("Restore preset", () => {
      const preset = presets.get(sel.value);
      if (!preset) return;
      pair = (preset.pair || []).map((i) => [...panes.keys()][i]);
      actual = !!preset.actual;
      stacked = !!preset.stacked;
      focused = [...panes.keys()][preset.focus] || "";
      get("#zoom").textContent = actual ? "Fit width" : "Actual size";
      for (const [i, pin, height] of preset.tiles) {
        const t = list()[i];
        if (!t) continue;
        t.style.height = height;
        t.classList.toggle("pinned", !!pin);
        t.querySelectorAll("button")[1].textContent = pin ? "Unpin" : "Pin";
        get("#grid").append(t);
      }
      arrange();
    }),
    button("Remove preset", () => {
      presets.delete(sel.value);
      save();
    }),
  );
  document.addEventListener("fullscreenchange", arrange);
}
