"use strict";
// No external assets or command channel. All observations come from the read-only viewer.
const living = (() => {
  const $ = (id) => document.getElementById("lh" + id),
    root = document.getElementById("living");
  const slots = ["W01", "W02", "W03", "W04", "M01", "R01"];
  const { shapes, accessories, robot } = avatars;
  const defaults = {
    speed: "1",
    density: "2",
    motion: "Auto",
    wire: "Curved",
    core: "Orbit",
    profiles: {},
    positions: {},
  };
  let storage, savedView;
  function validated(input) {
    const result = structuredClone(defaults);
    for (const [name, choices] of Object.entries({
      speed: ["0.5", "1", "1.5", "2"],
      density: ["0", "1", "2", "3"],
      motion: ["Auto", "Full", "Battery", "Reduced"],
      wire: ["Curved", "Straight"],
      core: ["Minimal", "Orbit"],
    })) {
      if (choices.includes(input?.[name])) result[name] = input[name];
    }
    for (const id of slots) {
      const pos = input?.positions?.[id];
      if (Array.isArray(pos) && pos.length === 2 && pos.every(Number.isFinite))
        result.positions[id] = pos.map((n, i) =>
          Math.max(i ? 0.12 : 0.13, Math.min(i ? 0.82 : 0.87, n)),
        );
      const p = input?.profiles?.[id];
      if (p) {
        const profile = (result.profiles[id] = {});
        if (typeof p.name === "string") profile.name = p.name.slice(0, 14);
        if (shapes.includes(p.shape)) profile.shape = p.shape;
        if (accessories.includes(p.hat)) profile.hat = p.hat;
        if (["Auto", "Round", "Bars", "Happy", "Sharp"].includes(p.eyes))
          profile.eyes = p.eyes;
      }
    }
    return result;
  }
  let settings = validated();
  function preferences(project) {
    const name = "orvyn.living.v2." + project;
    if (name === storage) return;
    storage = name;
    settings = validated();
    try {
      const legacy = "orvyn.living.v1";
      const old = localStorage.getItem(legacy);
      settings = validated(JSON.parse(localStorage.getItem(name) ?? old));
      if (old && !localStorage.getItem(name)) {
        localStorage.setItem(name, JSON.stringify(settings));
        const presets = localStorage.getItem("orvyn.living.layouts");
        if (presets) localStorage.setItem(name + ".layouts", presets);
        localStorage.removeItem(legacy);
      }
    } catch {}
  }
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const nodes = new Map();
  let data,
    selected,
    paused = false,
    offline = false,
    zoom = 1,
    pan = [0, 0],
    animation = 0,
    last = 0,
    clock = 0,
    preview,
    signature,
    refreshUntil = 0;
  function activity(frame, p) {
    if (!frame.geo) return;
    if (frame.unchanged)
      return performance.now() - p.observed < 5000 ? p.activity : undefined;
    p.observed = performance.now();
    // Only a live CLI progress line with a timer and interrupt hint indicates activity.
    const match = frame.screen
      ?.replace(/\x1b\[[0-9:;]*m/g, "")
      .match(
        /^\s*[•◦⠁-⣿]\s+(Thinking|Reading|Editing|Coding|Testing|Reviewing)\b[^\n]*\d+s[^\n]*esc to interrupt/im,
      );
    const value = match?.[1].toLowerCase();
    return (p.activity = value === "editing" ? "coding" : value);
  }
  function state(id) {
    const tasks = data.tasks.filter(
        (t) =>
          (t.offered_to || t.worker || t.planned_slot) === id ||
          (t.offered_to && (t.last_owner || t.worker) === id),
      ),
      t =
        tasks.find((t) =>
          ["running", "launching", "reporting", "offered"].includes(t.state),
        ) || tasks.at(-1);
    const s = data.context.sessions.find((s) => s.worker === id),
      m = data.members.find((m) => m.slot === id),
      f = data.view === "codex" && data.frames.find((f) => f.name === id);
    const running = t?.state === "running",
      stop = data.operations.stops.some(
        (scope) => scope === "all" || scope === id,
      );
    const job = t?.provider_job;
    function describe() {
      if (offline) return "Disconnected";
      if (stop) return "Stop requested";
      if (data.task.recovery) return "Recovery hold";
      if (!data.task.online) return "Hub offline";
      if (t?.uncertain) return "Uncertain";
      if (t?.offered_to)
        return t.offered_to === id ? "Offer pending" : "Awaiting handoff";
      if (t?.stale) return "Target changed";
      if (t?.pausing) return "Pause requested";
      if (t?.decision) return "Owner decision";
      if (
        job?.state === "failed" ||
        t?.state === "changes" ||
        t?.tests === false ||
        t?.ci === false ||
        t?.build === false ||
        t?.ci_status?.passed === 0 ||
        t?.build_status?.passed === 0
      )
        return "Failed";
      if (
        running &&
        f &&
        !f.geo &&
        !f.paused &&
        (f.source === "Local" || nodes.get(id).seen)
      )
        return "Disconnected";
      if (t?.blocked && !running) return "Assistance hold";
      if (
        running &&
        job &&
        (!job.observed || Date.now() / 1000 - job.observed > 300)
      )
        return "Unknown";
      if (running && f?.activity)
        return f.activity[0].toUpperCase() + f.activity.slice(1);
      if (running) return "Working";
      if (s?.flagged) return "Waiting for team";
      if (!t && id === "R01" && !m?.enabled) return "Reserve";
      if (!t && m && !m.paired) return "Unpaired";
      if (id === "M01") return "Manager";
      return (
        {
          approved: "Approved",
          done: "Completed",
          submitted: "Awaiting review",
          reporting: "Reporting",
          launching: "Starting",
          offered: "Waiting",
          paused: "Paused",
          reviewed: "Reviewed",
          authorized: "Merge approved",
          closed: "Closed",
        }[t?.state] || "Idle"
      );
    }
    const status = describe();
    return { t, tasks, s, m, f, running, status, stop };
  }
  function add(id, i) {
    const wire = document.createElementNS("http://www.w3.org/2000/svg", "g");
    wire.innerHTML =
      '<path class="lhTube"/><path class="lhLine"/>' +
      '<circle r="3.3"/>'.repeat(3);
    $("Wires").append(wire);
    const el = button("", () => {
      if (!dragged) inspect(id);
    });
    el.className = "lhBot";
    el.title = "Select to inspect · Alt + arrows to move";
    el.onkeydown = (e) => {
      if (!e.altKey || !e.key.startsWith("Arrow") || savedView) return;
      e.preventDefault();
      const x = el.offsetLeft / field.clientWidth,
        y = el.offsetTop / field.clientHeight;
      settings.positions[id] = [
        Math.max(
          0.13,
          Math.min(
            0.87,
            x +
              (e.key === "ArrowRight"
                ? 0.03
                : e.key === "ArrowLeft"
                  ? -0.03
                  : 0),
          ),
        ),
        Math.max(
          0.12,
          Math.min(
            0.82,
            y +
              (e.key === "ArrowDown" ? 0.03 : e.key === "ArrowUp" ? -0.03 : 0),
          ),
        ),
      ];
      save();
      layout();
    };
    const item = button(id, () => inspect(id));
    $("List").append(item);
    el.dataset.slot = id;
    el.innerHTML =
      '<div class="lhFace"><div class="lhDrawing"></div><span class="lhMark"></span></div><div class="lhLabel"><b></b><span></span></div><div class="lhTask"></div><div class="lhMeters"></div>';
    el.style.setProperty("--delay", -(i * 0.53) + "s");
    $("World").append(el);
    nodes.set(id, {
      el,
      item,
      wire,
      i,
      id,
      path: wire.children[1],
      dots: [...wire.querySelectorAll("circle")],
    });
  }
  function paint(n) {
    const { el, wire, i, id } = n,
      profile = settings.profiles[id] || {};
    const { s, t, m, f, status, running, stop } = state(id);
    if (!f || n.attempt !== t?.attempt) n.seen = false;
    n.attempt = t?.attempt;
    if (f?.geo) n.seen = true;
    const blocked =
      offline ||
      stop ||
      data.task.recovery ||
      !data.task.online ||
      t?.uncertain ||
      t?.pausing;
    if (
      !savedView &&
      n.session &&
      s?.parent === n.session &&
      s.session !== n.session
    ) {
      n.refresh = clock + 2400;
      refreshUntil = n.refresh;
    }
    // A change in attempt can be observed between polls without an idle frame.
    const assignment = t && t.id + "-" + t.attempt;
    if (
      !savedView &&
      !data.timeline?.shared &&
      n.status &&
      (n.running !== running || (running && assignment !== n.assignment)) &&
      !blocked
    ) {
      n.pulse = clock + 1700;
      n.incoming = !running;
    }

    if (blocked) {
      n.pulse = 0;
      n.refresh = 0;
    }
    Object.assign(n, {
      running,
      status,
      assignment,
      session: s?.session,
      blocked,
    });
    const art = JSON.stringify(profile);
    if (art !== n.art) {
      el.querySelector(".lhDrawing").innerHTML = robot(i, profile);
      n.art = art;
    }
    const label = profile.name || shapes[i];
    el.querySelector("b").textContent = id + " · " + label;
    el.querySelector(".lhLabel span").textContent = status;
    const description = [
      id,
      label,
      status,
      t && "T" + t.id,
      t?.blocked && "Assistance hold",
      t?.offered_to && "Offer to " + t.offered_to,
      f?.activity && "CLI hint",
    ]
      .filter(Boolean)
      .join(" · ");
    if (n.item.textContent !== description) n.item.textContent = description;
    el.setAttribute("aria-label", description);
    el.querySelector(".lhTask").textContent = t
      ? t.blocked
        ? "T" + t.id + " · Assistance hold"
        : data.historical
          ? "T" + t.id + " · Attempt " + t.attempt
          : taskName(t)
      : id === "M01"
        ? "Team coordination"
        : status === "Reserve"
          ? "On standby"
          : m?.workspace || "No assignment";
    const metrics = [
      s?.percent != null && "CTX " + s.percent + "%",
      ...(m?.windows || [])
        .slice(0, 2)
        .map(
          (w) =>
            (w.minutes === 300 ? "5h" : w.minutes === 10080 ? "7d" : w.window) +
            " " +
            w.used +
            "%",
        ),
    ].filter(Boolean);
    el.querySelector(".lhMeters").textContent =
      metrics.join(" · ") +
      (metrics.length && (s?.stale || (m?.stale && m?.windows.length))
        ? " · stale"
        : "");
    el.querySelector(".lhMeters").dataset.short =
      s?.percent != null
        ? "CTX " + s.percent + "%" + (s.stale ? " · stale" : "")
        : "";
    el.dataset.state = status;
    el.classList.toggle("flag", !!s?.flagged && !blocked);
    el.classList.toggle("locked", blocked);
    el.classList.toggle(
      "busy",
      running &&
        !blocked &&
        !["Disconnected", "Unknown", "Failed", "Uncertain"].includes(status),
    );
    el.querySelector(".lhMark").textContent = blocked
      ? "Ⅱ"
      : s?.flagged
        ? "↻"
        : status === "Reserve"
          ? "z Z"
          : status === "Failed"
            ? "!"
            : status === "Completed"
              ? "✓"
              : status === "Coding"
                ? "</>"
                : ["Thinking", "Working"].includes(status)
                  ? "•••"
                  : "";
    wire.classList.toggle("flow", el.classList.contains("busy"));
    wire.classList.toggle(
      "broken",
      blocked || ["Disconnected", "Reserve", "Unpaired"].includes(status),
    );
  }
  const wide = [
    [0.19, 0.23],
    [0.81, 0.23],
    [0.19, 0.72],
    [0.81, 0.72],
    [0.5, 0.45],
    [0.5, 0.8],
  ];
  const narrow = [
    [0.21, 0.16],
    [0.79, 0.16],
    [0.21, 0.68],
    [0.79, 0.68],
    [0.5, 0.435],
    [0.5, 0.84],
  ];
  function layout() {
    const w = $("World").clientWidth,
      h = $("World").clientHeight;
    if (!w || !h) return;
    const small = w < 680;
    const [mx, my] = settings.positions.M01 || (small ? narrow : wide)[4];
    $("Core").style.left = mx * 100 + "%";
    $("Core").style.top = my * 100 + "%";
    for (const n of nodes.values()) {
      const [a, b] = settings.positions[n.id] || (small ? narrow : wide)[n.i];
      const x = a * w,
        y = b * h,
        cx = w * mx,
        cy = h * my,
        dx = x - cx,
        dy = y - cy;
      n.el.style.left = x + "px";
      n.el.style.top = y + "px";
      const d =
        settings.wire === "Straight"
          ? `M${cx},${cy} L${x},${y}`
          : Math.abs(dx) < w * 0.12
            ? `M${cx},${cy} C${cx - 50},${cy + dy * 0.55} ${x + 50},${y - dy * 0.6} ${x},${y}`
            : `M${cx},${cy} C${cx + dx * 0.73},${cy} ${x - dx * 0.68},${y} ${x},${y}`;
      for (const p of n.wire.querySelectorAll("path")) p.setAttribute("d", d);
      if (
        typeof n.path.getTotalLength !== "function" ||
        typeof n.path.getPointAtLength !== "function"
      ) {
        setList(true);
        setMap(false);
        return;
      }
      n.length = n.path.getTotalLength();
    }
    transform();
  }
  function transform() {
    $("World").style.transform =
      `translate(${pan[0]}px,${pan[1]}px) scale(${zoom})`;
    $("Field").classList.toggle("panning", zoom > 1);
    $("Field").querySelectorAll(".lhZoom button")[1].textContent =
      Math.round(zoom * 100) + "%";
  }
  function scale(value) {
    zoom = Math.max(1, Math.min(value, 2.8));
    pan = pan.map((p, i) => {
      const lim =
        ((zoom - 1) * (i ? $("Field").clientHeight : $("Field").clientWidth)) /
        2;
      return Math.max(-lim, Math.min(lim, p));
    });
    transform();
  }
  const pointers = new Map();
  let dragged = false,
    origin;
  const field = $("Field");
  const distance = () => {
    const [a, b] = pointers.values();
    return Math.hypot(a[0] - b[0], a[1] - b[1]);
  };
  field.onpointerdown = (e) => {
    if (e.target.closest(".lhZoom") || e.button !== 0) return;
    dragged = false;
    pointers.set(e.pointerId, [e.clientX, e.clientY]);
    const el = e.target.closest(".lhBot");
    origin = {
      el,
      x: e.clientX,
      y: e.clientY,
      pan,
      zoom,
      gap: pointers.size === 2 ? distance() : 0,
    };
    if (el) {
      origin.left = el.offsetLeft;
      origin.top = el.offsetTop;
    }
  };
  field.onpointermove = (e) => {
    if (!pointers.has(e.pointerId) || !origin) return;
    pointers.set(e.pointerId, [e.clientX, e.clientY]);
    const dx = e.clientX - origin.x,
      dy = e.clientY - origin.y;
    if (!dragged && Math.hypot(dx, dy) < 7) return;
    dragged = true;
    field.setPointerCapture(e.pointerId);
    if (pointers.size === 2 && origin.gap) {
      scale((origin.zoom * distance()) / origin.gap);
      return;
    }
    if (origin.gap) return;
    if (origin.el) {
      if (savedView) return;
      const userPos = [
        (origin.left + dx / zoom) / field.clientWidth,
        (origin.top + dy / zoom) / field.clientHeight,
      ];
      settings.positions[origin.el.dataset.slot] = userPos.map((v, i) =>
        Math.min(i ? 0.8 : 0.87, Math.max(i ? 0.12 : 0.13, v)),
      );
      layout();
    } else {
      pan = [origin.pan[0] + dx, origin.pan[1] + dy];
      scale(zoom);
    }
  };
  field.onpointerup = field.onpointercancel = (e) => {
    pointers.delete(e.pointerId);
    if (!pointers.size) {
      origin = null;
      if (dragged) {
        save();
        setTimeout(() => (dragged = false), 100);
      }
    }
  };
  field
    .querySelectorAll(".lhZoom button")
    .forEach(
      (el, i) =>
        (el.onclick = () => scale(i === 1 ? 1 : zoom + (i - 1) * 0.25)),
    );
  function frame(time) {
    animation = requestAnimationFrame(frame);
    const dt = time - last;
    if (dt < (settings.motion === "Battery" ? 80 : 33)) return;
    last = time;
    clock += Math.min(dt, 100) * Number(settings.speed);
    for (const n of nodes.values()) {
      const pulse = n.pulse > clock;
      n.el.classList.toggle("refresh", n.refresh > clock);

      n.wire.classList.toggle("pulse", pulse);
      n.dots.forEach((dot, i) => {
        const moving =
          !n.blocked &&
          n.length &&
          pulse &&
          i === 0 &&
          Number(settings.density) > 0;
        if (!moving) {
          dot.style.display = "none";
          return;
        }
        const phase =
          pulse && i === 0
            ? 1 - (n.pulse - clock) / 1700
            : (clock / 3100 + n.i * 0.23 + i / Number(settings.density || 1)) %
              1;
        const reverse = pulse ? n.incoming : false;
        const pos = n.path.getPointAtLength(
          (reverse ? 1 - phase : phase) * n.length,
        );
        dot.style.display = "";
        dot.setAttribute("cx", pos.x);
        dot.setAttribute("cy", pos.y);
        dot.setAttribute("r", pulse ? 5 : 2.9);
      });
    }
  }
  function motion() {
    const still =
      !inView ||
      field.hidden ||
      paused ||
      document.hidden ||
      offline ||
      root.hidden ||
      settings.motion === "Reduced" ||
      (settings.motion === "Auto" && reduced.matches) ||
      !data?.task.online ||
      data.task.recovery ||
      data.operations.stops.includes("all");
    root.classList.toggle("still", !!still);
    root.classList.toggle("battery", settings.motion === "Battery");
    root.classList.toggle("simple", settings.core === "Minimal");
    root.style.setProperty("--speed", settings.speed);
    $("Motion").textContent = paused ? "Resume" : "Pause";
    if (still) {
      clearEffects();
      cancelAnimationFrame(animation);
      animation = 0;
    } else if (!animation) animation = requestAnimationFrame(frame);
  }
  function save() {
    if (savedView) return;
    try {
      localStorage.setItem(storage, JSON.stringify(settings));
    } catch {
      $("Sync").textContent = "Preferences are temporary";
    }
  }
  function row(...parts) {
    return line(
      ...parts
        .filter(Boolean)
        .map((v) => (typeof v === "string" ? E("span", v) : v)),
    );
  }
  function customize(id = "W01") {
    close();
    const d = $("Details");
    const profile = settings.profiles[id] || {},
      i = slots.indexOf(id);
    const input = E("input");
    input.maxLength = 14;
    input.placeholder = shapes[i];
    input.value = profile.name || "";
    input.setAttribute("aria-label", "Nickname");
    const refresh = () => {
      settings.profiles[id] = profile;
      save();
      paint(nodes.get(id));
      layout();
      motion();
      $("Sample").innerHTML = robot(i, profile);
    };
    input.oninput = () => {
      profile.name = input.value.trim();
      refresh();
    };
    function pick(key, label, values, obj = settings, initial = obj[key]) {
      return row(
        label,
        optionList(
          values.map((v) => [v, v]),
          initial,
          (v) => {
            obj[key] = v;
            refresh();
          },
          label,
        ),
      );
    }
    const sample = E("div");
    sample.id = "lhSample";
    sample.innerHTML = robot(i, profile);
    const presets = storage + ".layouts";
    let layouts = {};
    try {
      layouts = JSON.parse(localStorage.getItem(presets)) || {};
    } catch {}
    const preset = optionList(
      ["A", "B", "C"].map((v) => [v, "Layout " + v]),
      "A",
      () => {},
      "Layout slot",
    );
    d.replaceChildren(
      E("h2", "Customize hub"),
      sample,
      row(
        "Worker",
        optionList(
          slots.map((v) => [v, v]),
          id,
          customize,
          "Worker",
        ),
      ),
      row("Nickname", input),
      pick("shape", "Robot", shapes, profile, profile.shape || shapes[i]),
      pick(
        "eyes",
        "Eyes",
        ["Auto", "Round", "Bars", "Happy", "Sharp"],
        profile,
        profile.eyes || "Auto",
      ),
      pick(
        "hat",
        "Accessory",
        accessories,
        profile,
        profile.hat || accessories[i],
      ),
      E("h3", "Scene"),
      pick("motion", "Motion", ["Auto", "Reduced", "Battery", "Full"]),
      pick("speed", "Speed", ["0.5", "1", "1.5", "2"]),
      pick("density", "Particles", ["0", "1", "2", "3"]),
      pick("wire", "Cables", ["Curved", "Straight"]),
      pick("core", "Hub", ["Orbit", "Minimal"]),
      row(
        preset,
        button("Save", () => {
          try {
            layouts[preset.value] = structuredClone(settings);
            localStorage.setItem(presets, JSON.stringify(layouts));
            note.textContent = "Layout saved on this device.";
          } catch {
            note.textContent = "Storage unavailable.";
          }
        }),
        button("Load", () => {
          if (layouts[preset.value]) {
            settings = validated(layouts[preset.value]);
            layout();
            save();
            render();
            customize(id);
          } else note.textContent = "Empty layout.";
        }),
      ),
      button("Reset appearance", () => {
        settings.profiles = {};
        save();
        render();
        customize(id);
      }),
      button("Reset positions", () => {
        settings.positions = {};
        save();
        layout();
        scale(1);
      }),
    );
    const note = E(
      "p",
      "Drag robots to arrange them. Names and layouts stay in this browser.",
    );
    d.append(note);
    $("Dialog").showModal();
  }
  function close() {
    if ($("Dialog").open) $("Dialog").close();
    selected = null;
    signature = null;
    preview?.dispose();
    preview = null;
    $("Details").replaceChildren();
  }
  function inspect(id) {
    close();
    selected = id;
    const d = $("Details");
    const content = E("div");
    content.id = "lhInfo";
    const screen = E("div");
    screen.id = "lhScreen";
    const history = E("div");
    d.append(
      E(
        "h2",
        id + " · " + (settings.profiles[id]?.name || shapes[slots.indexOf(id)]),
      ),
      content,
      screen,
      history,
    );
    $("Dialog").showModal();
    detail();
    if (savedView) return;
    api("/commits")
      .then(({ checkpoints, refs, sessions }) => {
        if (!history.isConnected) return;
        const rows = checkpoints.filter((r) => r.worker === id).slice(0, 6);
        const past =
          sessions?.filter((r) => r.worker === id && r.archived).slice(0, 6) ||
          [];
        if (past.length)
          history.append(
            E("h3", "Previous sessions"),
            ...past.map((r) =>
              row(r.label, r.created + " UTC", r.archived + " UTC"),
            ),
          );
        history.append(E("h3", "Session checkpoints"));
        for (const r of rows)
          history.append(
            row(r.checkpoint.slice(0, 10), r.state, r.updated + " UTC"),
          );
        if (!rows.length) history.append(E("p", "No checkpoints recorded."));
        history.append(
          button("Files", () => go("Files")),
          button("Git diffs", () => go("Changes")),
          E("small", refs.length + " authorized snapshots"),
        );
        const checkpoint = rows[0]?.checkpoint;
        if (refs.includes(checkpoint) && refs.length > 1)
          compare(history, checkpoint, refs);
      })
      .catch(() => {
        history.textContent = "Checkpoint history unavailable.";
      });
  }
  function compare(history, ref, refs) {
    const options = refs
      .filter((r) => r !== ref)
      .map((r) => [r, r.slice(0, 10)]);
    const paths = E("div"),
      diff = E("pre", "", "patch");
    let request = 0;
    const base = optionList(
      options,
      options[0][0],
      load,
      "Compare checkpoint against",
    );
    history.append(row("Compare latest checkpoint against", base), paths, diff);
    async function load() {
      const version = ++request;
      const params = { base: base.value, ref };
      paths.replaceChildren();
      diff.replaceChildren();
      try {
        const rows = await api("/changes", params);
        if (version !== request) return;
        if (!rows.length) paths.append(E("p", "No changes in shared files."));
        for (const row of rows)
          paths.append(
            button(row.change + " · " + row.path, async () => {
              const ticket = ++request;
              diff.textContent = "Loading…";
              try {
                const text = await api("/diff", { ...params, path: row.path });
                if (ticket !== request) return;
                diff.replaceChildren(
                  ...text
                    .split("\n")
                    .slice(0, 5000)
                    .map((s, i) =>
                      E(
                        "span",
                        s + "\n",
                        i < 2
                          ? ""
                          : s.startsWith("+")
                            ? "plus"
                            : s.startsWith("-")
                              ? "minus"
                              : "",
                      ),
                    ),
                );
              } catch {
                if (ticket === request) diff.textContent = "Diff unavailable.";
              }
            }),
          );
      } catch {
        if (version === request) paths.textContent = "Comparison unavailable.";
      }
    }
    load();
  }
  function detail() {
    const { t, tasks, s, m, f, status } = state(selected);
    if (savedView) {
      $("Info").replaceChildren(
        E("p", "Recorded state · " + status),
        ...tasks.map((t) =>
          E("p", "T" + t.id + " · " + t.state + " · Attempt " + t.attempt),
        ),
        E("p", "Return to live to inspect an authorized screen."),
      );
      return;
    }
    const p = f?.geo && panes.get(selected);
    const sig = JSON.stringify([
      status,
      tasks,
      s,
      m,
      !!p,
      f?.paused,
      f?.source,
      !!f?.activity,
    ]);
    if (sig !== signature) {
      signature = sig;
      const info = $("Info");
      info.replaceChildren(
        row(
          status + (f?.activity ? " · Observed CLI hint" : ""),
          t?.requested || t?.model || m?.role || "",
          p
            ? f.source + " CLI"
            : f?.paused
              ? "Sensitive screen hidden"
              : f && !f.geo
                ? "Stale or unavailable · screen cleared"
                : data.view === "status"
                  ? "Status only · screen not shared"
                  : t?.cloud_status
                    ? "Cloud · no CLI"
                    : t
                      ? providerLabel(t)
                      : "No CLI",
        ),
        row(
          "Context",
          s?.percent != null
            ? s.percent +
                "% · " +
                s.used +
                " / " +
                s.window +
                (s.stale ? " · stale" : "")
            : "No reading",
          s?.flagged ? "Refresh pending" : "",
        ),
      );
      if (s)
        info.append(
          row(
            "Session",
            s.session.slice(0, 10),
            s.parent ? "Refreshed" : "",
            s.handoff || "",
          ),
        );
      for (const w of m?.windows || [])
        info.append(
          row(
            usageLabel(w),
            m.stale ? "Stale" : "",
            "Reset " + timeText(w.reset),
          ),
        );
      if (t?.blocked)
        info.append(E("p", "Blocking assistance · submission held"));
      if (t?.offered_to)
        info.append(E("p", "Offer to " + t.offered_to + " · Awaiting claim"));
      if (t)
        info.append(
          button(taskName(t), () => {
            close();
            exitFull();
            inspectTask(t.id);
          }),
        );
      if (p)
        info.append(
          button("Focus CLI", () => {
            focused = selected;
            go("Terminals");
          }),
        );
      info.append(button("Customize", () => customize(selected)));
      if (tasks.length > 1)
        info.append(E("p", "Assignments · " + tasks.map(taskName).join(" / ")));
    }
    if (!p) {
      preview?.dispose();
      preview = null;
      $("Screen").replaceChildren();
      return;
    }
    const [cols, rows] = f.geo;
    if (!preview) {
      preview = new Terminal({
        cols,
        rows,
        disableStdin: true,
        scrollback: 0,
        fontSize: 14,
      });
      preview.open($("Screen"));
    }
    if (preview.cols !== cols || preview.rows !== rows)
      preview.resize(cols, rows);
    if (preview.revision !== p.revision) {
      preview.write(p.last);
      preview.revision = p.revision;
    }
  }
  $("Dialog").oncancel = close;
  $("Dialog").ontouchstart = (e) => {
    $("Dialog").swipe = e.touches[0].clientX;
  };
  $("Dialog").ontouchend = (e) => {
    const dx = e.changedTouches[0].clientX - $("Dialog").swipe;
    if (selected && Math.abs(dx) > 75 && !e.target.closest("#lhScreen"))
      inspect(slots[(slots.indexOf(selected) + (dx < 0 ? 1 : 5)) % 6]);
  };
  $("Motion").onclick = () => {
    paused = !paused;
    motion();
  };
  $("Close").onclick = close;
  $("Prefs").onclick = () => customize();
  $("Open").onclick = () => go("Living Hub");
  $("Full").onclick = async () => {
    if (document.fullscreenElement) await document.exitFullscreen();
    else if (root.requestFullscreen) await root.requestFullscreen();
    else root.classList.toggle("expanded");
  };
  function render() {
    if (!data || root.hidden) return;
    if (!nodes.size) {
      slots.forEach(add);
      layout();
    }
    for (const n of nodes.values()) paint(n);
    const count = [...nodes.values()].filter((n) => n.running).length;
    const { task, tasks, context, operations } = data;
    const batch = context.batch;
    const done = tasks.filter((t) => t.state === "done").length;
    const waiting = batch.filter((t) =>
      ["running", "launching", "reporting"].includes(t.state),
    ).length;
    $("Online").textContent = offline
      ? "Disconnected"
      : operations.stops.includes("all")
        ? "Emergency stop"
        : task.recovery
          ? "Recovery hold"
          : !task.online
            ? "Hub offline"
            : count + " active";
    $("Mode").textContent = data.mode;
    $("Core").title = $("Online").textContent + " · " + data.mode;
    $("Progress").textContent = done + " / " + tasks.length + " done";
    root.querySelector("progress").value = done / (tasks.length || 1);
    $("Sync").textContent = operations.stops.length
      ? "Stop · " + operations.stops.join(", ")
      : task.recovery
        ? "Recovery hold"
        : context.hold
          ? "Context hold · " +
            waiting +
            " of " +
            batch.length +
            " still active"
          : clock < refreshUntil
            ? "Session refreshed"
            : "Select a worker to inspect";
    if (selected) detail();
    motion();
  }
  function update(next, page) {
    preferences(next.timeline?.project || "local");
    if (timeline.update(next, page)) return;
    if (
      !next.timeline?.passed ||
      !next.task.online ||
      next.operations.stops.length ||
      next.task.recovery
    ) {
      root.querySelector(".lhCelebration")?.remove();
    }
    if (page === "Overview" && field.hidden) setMap(true);
    root.classList.toggle("overview", page === "Overview");
    if (page !== "Living Hub" && page !== "Overview") exitFull();
    if (next !== data) offline = false;
    data = next;
    root.hidden = !["Overview", "Living Hub"].includes(page);
    $("Open").hidden = page !== "Overview";
    $("Title").textContent =
      page === "Overview" ? "Living Hub" : "Team network";
    render();
    motion();
  }
  function disconnect() {
    if (timeline.lost()) return;
    offline = true;
    close();
    render();
    motion();
  }
  function exitFull() {
    if (document.fullscreenElement === root)
      document.exitFullscreen().catch(() => {});
    root.classList.remove("expanded");
  }
  function clear() {
    timeline.reset();
    endReplay();
    clearEffects();
    $("List").replaceChildren();
    exitFull();
    close();
    root.hidden = true;
    data = null;
    nodes.forEach((n) => {
      n.el.remove();
      n.wire.remove();
    });
    nodes.clear();
    motion();
  }
  let inView = true;
  new IntersectionObserver(([entry]) => {
    inView = entry.isIntersecting;
    motion();
  }).observe(root);
  document.addEventListener("visibilitychange", motion);
  reduced.addEventListener("change", motion);
  new ResizeObserver(layout).observe($("World"));
  function setMap(visible) {
    field.hidden = !visible;
    $("MapToggle").textContent = visible ? "Hide map" : "Show map";
    $("MapToggle").setAttribute("aria-expanded", String(visible));
    if (visible) layout();
    motion();
  }
  function setList(visible) {
    $("List").hidden = $("MapToggle").hidden = !visible;
    $("ListToggle").setAttribute("aria-expanded", String(visible));
    if (!visible && field.hidden) setMap(true);
  }
  $("ListToggle").onclick = () => setList($("List").hidden);
  $("MapToggle").onclick = () => setMap(field.hidden);
  function clearEffects() {
    for (const el of root.querySelectorAll(".lhBurst")) el.remove();
    for (const n of nodes.values()) {
      n.pulse = 0;
      n.refresh = 0;
    }
  }
  function cue(item, latest) {
    if (
      root.classList.contains("still") ||
      root.hidden ||
      !data.task.online ||
      document.hidden ||
      data.operations.stops.length ||
      data.task.recovery
    )
      return;
    for (const c of item.cues) {
      if (
        c.kind === "checks.passed" &&
        latest &&
        !savedView &&
        item.scene.passed
      ) {
        const badge = E(
          "strong",
          "✓ All required checks passed",
          "lhBurst lhCelebration",
        );
        field.append(badge);
        badge.animate(
          [
            { opacity: 0, transform: "translateY(8px)" },
            { opacity: 1, offset: 0.15 },
            { opacity: 1, offset: 0.8 },
            { opacity: 0 },
          ],
          2400,
        ).onfinish = () => badge.remove();
        continue;
      }
      const task = item.scene.tasks.find((t) => t.id === c.task);
      const handoff = c.kind === "assigned";
      const source = nodes.get(
        handoff
          ? c.from && c.from !== task?.worker
            ? c.from
            : "M01"
          : c.sender,
      )?.el;
      const dest = nodes.get(handoff ? task?.worker : c.recipient)?.el;
      if (
        !source ||
        !dest ||
        source === dest ||
        ![
          "assigned",
          "assistance.ask",
          "assistance.reply",
          "assistance.escalate",
        ].includes(c.kind)
      )
        continue;
      const count = handoff ? 1 : Number(settings.density);
      if (!handoff && root.querySelectorAll(".lhBubble").length < 2) {
        const bubble = E(
          "span",
          "T" +
            c.task +
            " · " +
            {
              "assistance.ask": "Question",
              "assistance.reply": "Reply",
              "assistance.escalate": "Escalated",
            }[c.kind],
          "lhBurst lhBubble",
        );
        source.append(bubble);
        bubble.animate(
          [
            { opacity: 0 },
            { opacity: 1, offset: 0.12 },
            { opacity: 1, offset: 0.8 },
            { opacity: 0 },
          ],
          1800,
        ).onfinish = () => bubble.remove();
      }
      for (
        let i = 0;
        i < count && root.querySelectorAll(".lhBurst").length < 12;
        i++
      ) {
        const el = E("span", handoff ? "T" + c.task : "", "lhBurst lhParticle");
        $("World").append(el);
        const point = (node) =>
          "translate(" + node.offsetLeft + "px," + node.offsetTop + "px)";
        el.animate(
          [
            { transform: point(source), opacity: 0 },
            { opacity: 1, offset: 0.2 },
            { opacity: 1, offset: 0.8 },
            { transform: point(dest), opacity: 0 },
          ],
          { duration: 1100, delay: i * 130 },
        ).onfinish = () => el.remove();
      }
    }
  }
  function beginReplay() {
    close();
    clearEffects();
    savedView = { pan, zoom };
    clearTimeout(staleScreens);
    if (current) current.frames = [];
    prune([]);
    document.body.classList.add("lhHistory");
    replay({
      historical: true,
      tasks: [],
      operations: { stops: [] },
      context: { batch: [], sessions: [] },
      mode: "Replay",
      members: [],
      frames: [],
      task: { online: false },
    });
  }
  function replay(next, item) {
    offline = false;
    if (!item) clearEffects();
    data = next;
    render();
    if (item) cue(item, false);
  }
  function endReplay() {
    if (!savedView) return;
    close();
    clearEffects();
    document.body.classList.remove("lhHistory");
    ({ pan, zoom } = savedView);
    savedView = null;
    for (const n of nodes.values()) {
      n.status = null;
      n.session = null;
      n.seen = false;
    }
    layout();
  }
  return {
    update,
    close,
    clear,
    disconnect,
    activity,
    cue,
    beginReplay,
    replay,
    endReplay,
  };
})();
