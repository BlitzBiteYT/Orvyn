"use strict";
// Each observation is a complete, immutable checkpoint. Neither seeking nor
// playing can reach the terminal, capture API or owner command channel.
const timeline = (() => {
  const el = (id) => document.getElementById("lh" + id);
  let mode = "live",
    generation = 0,
    timer,
    active = false,
    offset = 0,
    session,
    entry,
    cache = [],
    live,
    last,
    follow = 0,
    pending = false,
    latestPoll = 0;
  const message = (text) => {
    el("Notice").textContent = text;
  };
  function describe(item) {
    return item.cues
      .map((c) => {
        const task = item.scene.tasks.find((t) => t.id === c.task);
        const route = [c.sender, c.recipient].filter(Boolean).join(" → ");
        const kind =
          c.kind === "checks.passed"
            ? "All required checks passed"
            : c.kind.replaceAll(".", " ");
        return [
          c.task ? "T" + c.task : "",
          kind,
          c.reviewer || route || c.worker || task?.worker,
          c.result,
        ]
          .filter(Boolean)
          .join(" · ");
      })
      .join(" / ");
  }
  function pause() {
    clearTimeout(timer);
    active = false;
    el("Play").textContent = "Play session";
  }
  function controls() {
    el("Player").hidden = mode === "live";
    el("Return").hidden = mode === "live";
    el("Replay").hidden = mode !== "live" || !live?.timeline?.shared;
    el("Prefs").disabled = mode !== "live";
    el("Play").disabled = !entry || entry.position === session.last;
    el("Seek").disabled = !entry;
    el("Prev").disabled = !entry || entry.position <= session.first;
    el("Next").disabled = !entry || entry.position >= session.last;
    el("Fail").disabled = el("Jump").disabled = el("Next").disabled;
  }
  function reset() {
    pause();
    generation++;
    follow++;
    pending = false;
    cache = [];
    entry = session = last = null;
    mode = "live";
    live = null;
    el("Filter").value = "";
    el("Sessions").onchange = null;
    el("Sessions").replaceChildren();
    for (const id of ["Notice", "Health", "Time", "Facts"])
      el(id).textContent = "";
    controls();
  }
  function facts() {
    if (!entry) return;
    const id = Number(el("Filter").value);
    const rows = entry.scene.tasks.filter((t) => !id || t.id === id);
    el("Facts").textContent =
      rows
        .map((t) =>
          [
            "T" + t.id,
            t.worker || "Unassigned",
            "attempt " + t.attempt,
            t.state,
            ...["tests", "build", "ci"]
              .filter((k) => k in t)
              .map(
                (k) =>
                  k +
                  " " +
                  (t[k] == null ? "pending" : t[k] ? "passed" : "failed"),
              ),
            t.blocked ? "assistance hold" : "",
            t.stale ? "stale" : "",
            t.uncertain ? "uncertain" : "",
          ]
            .filter(Boolean)
            .join(" · "),
        )
        .join("\n") || "No matching assignment";
  }
  function show(item, animate = false) {
    const gap =
      entry && item.stamp < entry.stamp && item.position > entry.position;
    entry = item;
    const s = item.scene;
    el("Seek").value = item.position;
    el("Time").textContent = [
      new Date(item.stamp).toLocaleString(),
      "Event " + (item.position + 1) + " of " + (session.last + 1),
      session.first ? "Earlier history unavailable" : "",
      s.simulation ? "Simulation" : "",
      s.partial ? "Partial task list" : "",
      gap ? "Clock changed" : "",
      item.cues.some((c) => c.kind === "gap") ? "Some events unavailable" : "",
      item.position === session.last &&
      s.online &&
      session.session !== live.timeline.session
        ? "Interrupted session"
        : "",
      s.passed ? "All required checks passed" : "",
    ]
      .filter(Boolean)
      .join(" · ");
    message("Replay · " + describe(item));
    facts();
    controls();
    living.replay(
      {
        historical: true,
        tasks: s.tasks,
        mode: s.mode,
        task: { online: s.online, recovery: s.recovery },
        operations: { stops: s.stops },
        context: {
          batch: [],
          sessions: s.flags.map((worker) => ({ worker, flagged: true })),
        },
        members: [],
        frames: [],
        view: "status",
      },
      animate && !gap ? item : null,
    );
  }
  async function load(pos, g) {
    const found = cache.find((x) => x.position === pos);
    if (found) return found;
    const result = await api("/timeline/events", {
      session: session.session,
      after: pos - 1,
      until: session.last,
    });
    if (g !== generation) return;
    if (
      result.version !== 1 ||
      result.session !== session.session ||
      result.items[0]?.position !== pos
    )
      throw Error();
    cache = result.items;
    return cache[0];
  }
  function failure(g) {
    if (g !== generation) return;
    pause();
    message(
      "Replay gap · History unavailable. Select a session or return to live.",
    );
  }
  async function seek(pos, kind) {
    pause();
    const g = ++generation;
    try {
      while (pos <= session.last && !document.hidden) {
        const item = await load(pos, g);
        if (g !== generation) return;
        const task = Number(el("Filter").value);
        if (
          !kind ||
          item.cues.some(
            (c) =>
              (!task || c.task === task) &&
              (kind === "handoff"
                ? ["assigned", "submitted", "resolution.reviewed"].includes(
                    c.kind,
                  )
                : ["tested", "build.recorded", "ci.recorded"].includes(
                    c.kind,
                  ) &&
                  item.scene.tasks.some(
                    (t) =>
                      t.id === c.task &&
                      t[
                        c.kind === "tested" ? "tests" : c.kind.split(".")[0]
                      ] === false,
                  )),
          )
        ) {
          show(item);
          return;
        }
        pos++;
      }
      message("Replay · No later matching event");
    } catch {
      failure(g);
    }
  }
  async function play() {
    if (!entry || document.hidden || mode !== "replay") return;
    if (entry.position >= session.last) {
      pause();
      return;
    }
    active = true;
    el("Play").textContent = "Pause session";
    const g = ++generation;
    try {
      const next = await load(entry.position + 1, g);
      if (g !== generation || !active) return;
      let wait = Math.max(0, next.stamp - entry.stamp);
      if (el("Skip").checked && wait > 5000) {
        el("Time").textContent += " · Wait compressed";
        wait = 5000;
      }
      timer = setTimeout(
        () => {
          if (g !== generation || !active || document.hidden) return;
          show(next, true);
          play();
        },
        Math.max(50, wait / Number(el("Rate").value)),
      );
    } catch {
      failure(g);
    }
  }
  function choose(row) {
    session = row;
    entry = null;
    cache = [];
    const slider = el("Seek");
    slider.min = row.first;
    slider.max = row.last;
    controls();
    seek(row.first);
  }
  async function sessions(start) {
    pause();
    const g = ++generation;
    try {
      const rows = await api("/timeline/sessions", { offset: start });
      if (g !== generation) return;
      if (!rows.length) {
        message("Replay · No sessions on this page");
        return;
      }
      offset = start;
      el("Older").disabled = rows.length < 30;
      el("Newer").disabled = !offset;
      const list = el("Sessions");
      list.replaceChildren(
        ...rows.map(
          (r) =>
            new Option(
              new Date(r.started).toLocaleString() +
                " · " +
                (r.last - r.first + 1) +
                " events",
              r.session,
            ),
        ),
      );
      list.onchange = () => choose(rows[list.selectedIndex]);
      choose(rows[0]);
    } catch {
      failure(g);
    }
  }
  el("Replay").onclick = () => {
    mode = "replay";
    follow++;
    pending = false;
    el("Health").textContent = live.task.online
      ? "Live hub online"
      : "Live hub offline";
    living.beginReplay();
    message("Loading session…");
    controls();
    sessions(0);
  };
  el("Return").onclick = () => {
    pause();
    generation++;
    mode = "returning";
    entry = null;
    controls();
    latestPoll = performance.now();
    message("Waiting for a fresh live snapshot…");
  };
  el("Older").onclick = () => sessions(offset + 30);
  el("Newer").onclick = () => sessions(offset - 30);
  el("Seek").oninput = () => seek(+el("Seek").value);
  el("Prev").onclick = () => seek(entry.position - 1);
  el("Next").onclick = () => seek(entry.position + 1);
  el("Play").onclick = () => (active ? pause() : play());
  el("Rate").onchange = () => {
    if (active) {
      pause();
      play();
    }
  };
  el("Filter").oninput = facts;
  el("Jump").onclick = () => seek(entry.position + 1, "handoff");
  el("Fail").onclick = () => seek(entry.position + 1, "failure");
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      generation++;
      pause();
      last = null;
      follow++;
      pending = false;
    }
  });
  async function observe(h) {
    if (pending || !h?.session || document.hidden) return;
    if (!last || last.session !== h.session || last.position > h.position) {
      last = h;
      message(
        h.passed && live.task.online
          ? "Live · All required checks passed"
          : "Live · Following this session",
      );
      return;
    }
    if (last.position === h.position) return;
    const g = follow;
    pending = true;
    try {
      const result = await api("/timeline/events", {
        session: h.session,
        after: last.position,
        until: h.position,
      });
      if (
        g !== follow ||
        live.timeline?.session !== h.session ||
        live.timeline.position !== h.position
      )
        return;
      const item = result.items.at(-1);
      if (item.position !== h.position) {
        message("Live · Activity skipped during catch-up");
      } else {
        message("Live · " + describe(item));
        const pass = result.items.findLast((x) =>
          x.cues.some((c) => c.kind === "checks.passed"),
        );
        if (
          pass &&
          item.scene.passed &&
          pass !== item &&
          !result.items.slice(-4).includes(pass)
        )
          living.cue(pass, true);
        for (const x of result.items.slice(-4))
          living.cue(x, x === pass && item.scene.passed);
      }
      last = h;
    } catch {
      if (g === follow) {
        last = h;
        message("Live · History gap");
      }
    } finally {
      if (g === follow) pending = false;
    }
  }
  function update(next, page) {
    live = next;
    if (
      page !== "Living Hub" ||
      (mode === "returning" && next.pollStart > latestPoll)
    ) {
      if (mode !== "live") {
        reset();
        live = next;
        living.endReplay();
      }
      if (page !== "Living Hub") {
        last = null;
        follow++;
        pending = false;
        return false;
      }
    }
    controls();
    if (mode !== "live") {
      el("Health").textContent = next.operations.stops.length
        ? "Live stop"
        : next.task.recovery
          ? "Live recovery hold"
          : next.task.online
            ? "Live hub online"
            : "Live hub offline";
      return true;
    }
    if (next.timeline?.shared) observe(next.timeline);
    else message("Live · Current status only");
    return false;
  }
  function lost() {
    follow++;
    pending = false;
    last = null;
    pause();
    if (mode !== "live") el("Health").textContent = "Live disconnected";
    else message("Disconnected · Last known state");
    return mode !== "live";
  }
  return { update, lost, reset, replaying: () => mode === "replay" };
})();
