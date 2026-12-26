// Loaded only on the authenticated Develop tab. Never render project markup.
const call = (op, data = {}) =>
    api("develop", { op, revision: model?.revision, ...data }),
  button = (action, label, value = "", cls = "") =>
    `<button data-dev="${action}" data-value="${esc(value)}" class="${cls}">${esc(label)}</button>`,
  sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
  short = (sha) => sha?.slice(0, 9) || "",
  panels = ["Edit", "Preview", "Compare", "Tests", "Terminal", "History"],
  jobs = {},
  settings = { width: 390, height: 844, route: "/" };
let model,
  pane = "History",
  root,
  view,
  file,
  offset = 0,
  filter = "",
  folder = "",
  page = 0,
  cycle = 0,
  term,
  pair,
  selectedFrame,
  inspect = false,
  baseline;
const clean = () =>
  !file?.dirty ||
  confirm("Discard your unsaved buffer? Cancel to save it first.");
const htmlDiff = (rows) =>
  rows
    .map(
      (r) =>
        `<details open><summary>${esc(r.label)}</summary><pre class="dev-diff">${r.patch
          .split("\n")
          .map((line) =>
            line.startsWith("+")
              ? "<b>" + esc(line) + "</b>"
              : line.startsWith("-")
                ? "<i>" + esc(line) + "</i>"
                : esc(line),
          )
          .join("\n")}</pre></details>`,
    )
    .join("") || "<p>Identical trees</p>";
function approve(payload, title, body, done) {
  popup(
    title,
    body +
      (pin ? field("pin", "Approval PIN", "", "password") : "") +
      `<div class="actions">${btn("close", "Cancel")}<button class="primary" id="hold">Hold 2 seconds to confirm</button></div>`,
  );
  bindHold({
    id: "develop",
    payload: { revision: model.revision, ...payload },
    done,
  });
}
async function refresh(next) {
  const result = await call("overview");
  if (!root?.isConnected) return;
  if (file?.dirty && file.revision !== result.revision)
    notice("Newer draft detected. Your buffer is still open.");
  model = result;
  if (!model.revision) next = "History";
  baseline = baseline || model.source.baseline || model.source.root;
  if (!model.files.some((x) => x.startsWith(folder))) {
    folder = "";
    page = 0;
  }
  await show(next || pane);
}
export async function mount() {
  root = $("#develop");
  if (!root) return;
  root.onclick = (e) => {
    const el = e.target.closest("[data-dev]");
    if (el && !el.disabled) {
      el.disabled = true;
      actDev(el.dataset.dev, el.dataset.value)
        .catch(fail)
        .finally(() => (el.disabled = false));
    }
  };
  await refresh();
}
window.addEventListener("beforeunload", (e) => {
  if (file?.dirty && D) {
    e.preventDefault();
    e.returnValue = "";
  }
});
async function show(next) {
  pane = next;
  const tick = ++cycle;
  $$("#develop img").forEach((i) => URL.revokeObjectURL(i.src));
  term?.dispose();
  term = null;
  const { revision: n, source: s, stale } = model;
  root.innerHTML = `<div class="workbar"><strong>${n ? `Draft R${n} · ${short(s.sha)} · ${esc(s.ref || "detached")} ${s.task ? " · T" + s.task + " " + esc(s.worker) + " #" + s.attempt : ""}` : "Choose a commit to begin"}</strong>${n ? button("checkpoint", "Checkpoint") + button("publish", "Review branch") : ""}${button("sync", "Refresh")}</div>
 ${stale ? '<p class="notice">Source changed or held. Review the latest branch before editing.</p>' : ""}
 <div class="row">${panels.map((x) => button("pane", x, x, pane === x ? "active" : "")).join("")}</div><br><section id="devView" class="stack"></section>`;
  view = $("#devView");
  if (!n && pane !== "History") {
    view.textContent = "Open a commit from History first.";
    return;
  }
  if (pane === "History") return historyView(tick);
  if (pane === "Edit") return editor();
  if (pane === "Tests") return tests(tick);
  if (pane === "Terminal") return terminal(tick);
  if (pane === "Compare") return comparison(tick);
  return preview(tick);
}
async function historyView(tick) {
  const [rows, lanes] = await Promise.all([
    call("graph", { offset }),
    call("lanes", { offset }),
  ]);
  if (tick !== cycle) return;
  view.innerHTML = `<div class="dev-grid"><aside class="panel stack"><h3>Saved revisions</h3><small>Every save is recoverable.</small>${model.history.map((r) => `<div><strong>R${r.id} · ${esc(r.kind)}</strong><br><small>${esc(r.created)} UTC · ${short(r.sha)}${r.parent ? " ← R" + r.parent : ""}</small>${button("compare", "Compare", r.id)}${button("restore", "Restore…", r.id)}${button("revert", "Prepare revert…", r.id)}</div>`).join("")}</aside>
 <article class="panel"><div class="between"><h2>Git history</h2><div class="row">${offset ? button("prev", "Newer") : ""}${rows.length === 60 ? button("next", "Older") : ""}</div></div>
 ${model.goal_docs ? '<details><summary>Proposed changelog patch · review only</summary><pre class="dev-log">'+esc(model.goal_docs.split("\n").map(line=>"+"+line).join("\n"))+'</pre><p>Review the candidate in Goals. To publish text, edit a draft and rerun checks on the revised source.</p></details>' : ""}
 <details open><summary>Branch graph</summary><pre class="dev-log">${esc(lanes)}</pre></details><input id="gitFilter" type="search" aria-label="Filter commit history" placeholder="Filter this page by branch, worker, task, date or commit"><p>Choose a local commit to open an isolated owner draft. Worker checkouts stay untouched.</p><br>
 ${rows.map((r) => `<section class="history"><div class="row"><span class="dev-sha">${short(r.sha)}</span><strong>${esc(r.subject)}</strong>${r.task ? tag("T" + r.task.id + " · " + esc(r.task.worker) + " #" + r.task.attempt) : ""}</div><small>${esc(r.author)} · ${esc(r.date)} · ${r.parents.length > 1 ? "merge " : ""}← ${r.parents.map(short).join(" + ") || "root"}</small><div class="row">${(r.refs.length ? r.refs : [""]).map((ref) => button("open", "Open " + (ref || "detached"), JSON.stringify({ ref, sha: r.sha, offset }))).join("")}</div></section>`).join("")}
 ${model.publications.map((p) => `<p>R${p.revision} · ${esc(p.branch)} · ${esc(p.state)} · ${short(p.sha)} ${p.state === "created" ? button("handoff", "Draft review in Manager Chat", p.revision) : ""}</p>`).join("")}</article></div>`;
  $("#gitFilter").oninput = (e) => {
    const q = e.target.value.trim().toLowerCase();
    $$("#devView .history").forEach((el, index) => {
      el.hidden = !(el.textContent + rows[index].sha).toLowerCase().includes(q);
    });
  };
}
function list() {
  const entries = new Set();
  for (const path of model.files) {
    if (filter) {
      if (path.toLowerCase().includes(filter.toLowerCase())) entries.add(path);
      continue;
    }
    if (!path.startsWith(folder)) continue;
    const index = path.indexOf("/", folder.length);
    entries.add(index === -1 ? path : path.slice(0, index + 1));
  }
  const names = [...entries].sort(
    (a, b) =>
      Number(b.endsWith("/")) - Number(a.endsWith("/")) || a.localeCompare(b),
  );
  if (page >= names.length) page = 0;
  const parent = folder.split("/").slice(0, -2).join("/");
  $("#paths").innerHTML =
    (!filter && folder
      ? button("dir", "↑ " + folder, parent ? parent + "/" : "")
      : "") +
    names
      .slice(page, page + 150)
      .map((x) =>
        x.endsWith("/")
          ? button("dir", "▸ " + x.slice(folder.length), x)
          : button(
              "file",
              filter ? x : x.slice(folder.length),
              x,
              x === file?.path ? "chosen" : "",
            ),
      )
      .join("") +
    (page ? button("page", "← Previous", page - 150) : "") +
    (names.length > page + 150 ? button("page", "Next →", page + 150) : "");
}
async function openFile(path, revision = model.revision) {
  if (!clean()) return;
  const result = await call("read", { path, revision });
  file = { path, revision, ...result, buffer: result.text, dirty: false };
  filter = "";
  folder = path.slice(0, path.lastIndexOf("/") + 1);
  page = 0;
  await show("Edit");
}
function editor() {
  const f = file;
  view.innerHTML = `<div class="dev-grid"><aside class="panel stack"><div class="between"><h3>Project · ${model.files.length}</h3>${button("create", "＋ File")}</div><input type="search" aria-label="Filter files" value="${esc(filter)}" placeholder="Find path…" id="findPath"><div id="paths"></div></aside><article class="panel stack">${
    f
      ? `<div class="row"><strong>${esc(f.path)}</strong>${tag("R" + f.revision)}<small id="fileStatus" role="status"></small></div>
 <div class="row">${f.buffer === null ? "" : button("save", "Save", "", "primary") + button("find", "Find") + button("line", "Go to line")}${button("rename", "Rename")}${button("delete", "Delete…")}</div>
 ${f.buffer === null ? "<p>Binary, oversized or unsupported text · read only</p>" : '<div class="editor"><pre aria-hidden="true" id="numbers"></pre><textarea id="code" aria-label="Code editor" wrap="off" autocapitalize="off" spellcheck="false"></textarea></div>'}
 <details><summary>Syntax view</summary><pre class="dev-log" id="syntax"></pre></details><small>${esc(f.mode)} · ${f.size} bytes · Ctrl / ⌘ S saves to an owner draft</small>`
      : "<h2>Choose a file</h2><p>Open a path or create a new file.</p>"
  }<section id="conflict"></section></article></div>`;
  list();
  $("#findPath").oninput = (e) => {
    page = 0;
    filter = e.target.value;
    list();
  };
  const el = $("#code");
  if (!el) return;
  el.value = f.buffer;
  const status = () => {
    $("#fileStatus").textContent = f.dirty ? "Unsaved changes" : "Saved";
    $("#numbers").textContent = el.value
      .split("\n")
      .map((_, i) => i + 1)
      .join("\n");
  };
  status();
  const syntax = $("#syntax");
  syntax.parentNode.ontoggle = () => {
    if (!syntax.parentNode.open) return;
    const re =
      /("[^"\n]*"|'[^'\n]*'|\b(?:function|async|def|class|return|const|let|var|for|while|if|else|import|from|try|except|true|false|None|await|in|export|new|throw)\b|\b[0-9]+\b)/g;
    syntax.innerHTML = el.value
      .slice(0, 65536)
      .split(re)
      .map((part, i) =>
        i % 2 ? "<span class='dev-sha'>" + esc(part) + "</span>" : esc(part),
      )
      .join("");
  };
  el.selectionStart = el.selectionEnd = f.pos || 0;
  el.scrollTop = f.scroll || 0;
  el.onscroll = () => {
    $("#numbers").scrollTop = f.scroll = el.scrollTop;
  };
  el.onselect = () => (f.pos = el.selectionStart);
  el.oninput = () => {
    syntax.parentNode.open = false;
    f.buffer = el.value;
    f.dirty = true;
    status();
  };
  el.onkeydown = (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      actDev("save").catch(fail);
    }
  };
}
async function save() {
  const f = file,
    original = f.buffer;
  const text = f.text?.includes("\r\n")
    ? original.replace(/\r?\n/g, "\r\n")
    : original;
  try {
    const result = await call("save", {
      path: f.path,
      hash: f.hash,
      text,
      revision: f.revision,
    });
    const value = await call("read", {
      revision: result.revision,
      path: f.path,
    });
    Object.assign(f, value, {
      revision: result.revision,
      dirty: f.buffer !== original,
    });
    await refresh("Edit");
    notice("Saved to owner draft R" + result.revision);
  } catch (error) {
    const latest = await call("overview");
    const newer = latest.files.includes(f.path)
      ? await call("read", { revision: latest.revision, path: f.path })
      : null;
    if ($("#conflict"))
      $("#conflict").innerHTML =
        `<h3>Save blocked · your buffer is preserved</h3>${newer && !latest.stale && latest.source.root === model.source.root && latest.revision !== f.revision ? button("reconcile", "Keep buffer and resolve against R" + latest.revision, latest.revision) : ""}<div class="pair"><section>Original<pre class="dev-log">${esc(f.text)}</pre></section><section>Draft R${latest.revision}<pre class="dev-log">${esc(newer?.text ?? "Unavailable")}</pre></section></div>`;
    throw error;
  }
}
const unavailable = () =>
  '<p class="notice">Execution unavailable. Check the Linux Bubblewrap runtime and enabled features.</p>';
const profiles = (kind) => model.profiles.filter((p) => p.kind === kind);
function chooser(kind) {
  return `<div class="row"><select aria-label="Approved command" id="profile">${profiles(
    kind,
  )
    .map((p) => `<option value="${p.id}">${esc(p.argv)}</option>`)
    .join(
      "",
    )}</select>${button("profile", "Approve command…", kind)}${profiles(kind).length ? button("revoke", "Revoke…") : ""}</div>`;
}
function profile() {
  const p = model.profiles.find((p) => p.id === Number($("#profile").value));
  if (!p) throw Error("Approve a command first.");
  return { profile: p.id, digest: p.digest };
}
function tests(tick) {
  view.innerHTML = `<article class="panel stack"><h2>Test Centre</h2>${model.runner.run && model.flags.includes("run") ? chooser("test") + button("run", "Run on R" + model.revision, "", "primary") : unavailable()}<section id="testOutput" aria-live="polite"></section>
 <h3>Recent results</h3>${model.runs
   .filter((r) => r.kind === "test")
   .map(
     (r) =>
       `<div class="row">${tag(r.state)}${button("output", "R" + r.revision + " · #" + r.id, r.id)}<small>${esc(r.created)} UTC · ${r.elapsed?.toFixed(2) ?? "…"} s · exit ${r.code ?? "–"} ${r.revision !== model.revision ? "· historical" : ""}</small>${r.profile ? button("rerun", "Rerun", r.id) : " · command approval cleared"}</div>`,
   )
   .join("")}</article>`;
  if (jobs.test) followTest(tick, jobs.test).catch(fail);
}
async function followTest(tick, j) {
  while (tick === cycle && view.isConnected) {
    const r = await call("output", j);
    if (tick !== cycle || !view.isConnected) return;
    if (r.state !== "running") {
      delete jobs.test;
      await refresh("Tests");
      return output(r);
    }
    const p = await call("poll", j).catch(() => null);
    if (tick !== cycle) return;
    $("#testOutput").innerHTML =
      button("stopJob", "Cancel", "test") +
      `<pre class="dev-log">${esc(p?.output || "Running…")}</pre>`;
    await sleep(600);
  }
}
function output(r) {
  const p = model.profiles.find((x) => x.id === r.profile);
  $("#testOutput").innerHTML =
    `<h3>${esc(r.state)} · R${r.revision} · ${r.elapsed?.toFixed(2)} s · exit ${r.code ?? "–"}</h3><small>${esc(p?.argv)}</small><pre class="dev-log">${esc(r.output)}</pre>${(r.links || []).map(([path, line]) => button("trace", path + ":" + line, JSON.stringify([path, line, r.revision]))).join("")}`;
}
function controls() {
  return `${chooser("preview")}<div class="row"><label>Route <input id="route" value="${esc(settings.route)}"></label><label>W <input id="width" type="number" value="${settings.width}"></label><label>H <input id="height" type="number" value="${settings.height}"></label></div><small>Private port 8000 · 1× · input values masked · use fixture data</small>`;
}
function options() {
  Object.assign(settings, {
    width: +$("#width").value,
    height: +$("#height").value,
    route: $("#route").value,
  });
  return { ...settings, ...profile() };
}
function src(frame) {
  const data = Uint8Array.from(atob(frame), (x) => x.charCodeAt(0));
  return URL.createObjectURL(new Blob([data], { type: "image/png" }));
}
function putImage(img, data) {
  if (img.src) URL.revokeObjectURL(img.src);
  img.src = src(data);
}
function preview(tick) {
  const j = jobs.preview;
  view.innerHTML = `<article class="panel stack"><h2>Live preview</h2>${model.runner.preview && model.flags.includes("preview") ? controls() + button("launch", "Start R" + model.revision, "", "primary") : unavailable()}${j ? `<div class="row">${tag("R" + j.revision + (j.revision !== model.revision ? " · stale" : ""))}${button("inspect", "Inspect element")}${button("frame", "Update frame")}<label><input type="checkbox" id="watchFrames"> Refresh each second</label>${button("stopJob", "Stop", "preview")}</div><small id="previewState">Starting…</small><img hidden id="screen" alt="Interactive project preview" tabindex="0"><section id="annotation"></section>` : ""}</article>`;
  if (j) watchPreview(j, tick).catch(fail);
}
async function watchPreview(j, tick) {
  const img = $("#screen");
  let maskCorner = null;
  let seq,
    selection = j.seen || 0,
    waiting = false;
  const queue = [];
  let lastRefresh = Date.now();
  async function send(input) {
    if (waiting) {
      if (input.type === "key" && queue.length < 32) queue.push(input);
      else notice("Wait for the updated frame.");
      return;
    }
    waiting = true;
    try {
      await call("input", { ...j, input: { seq, ...input } });
    } catch (e) {
      waiting = false;
      queue.length = 0;
      fail(e);
    }
  }
  img.onclick = (e) => {
    const b = img.getBoundingClientRect();
    if (maskCorner) {
      const x = ((e.clientX - b.left) * img.naturalWidth) / b.width,
        y = ((e.clientY - b.top) * img.naturalHeight) / b.height;
      if (!maskCorner.length) {
        maskCorner = [x, y];
        $("#maskHint").textContent = "Select the opposite corner.";
        return;
      }
      const [left, top] = maskCorner;
      const canvas = document.createElement("canvas");
      canvas.width = img.naturalWidth;
      canvas.height = img.naturalHeight;
      const ctx = canvas.getContext("2d");
      ctx.drawImage(img, 0, 0);
      ctx.fillStyle = "#000";
      ctx.fillRect(
        Math.floor(Math.min(left, x)),
        Math.floor(Math.min(top, y)),
        Math.ceil(Math.abs(left - x)) + 1,
        Math.ceil(Math.abs(top - y)) + 1,
      );
      const original = img.src;
      canvas.toBlob((b) => {
        if (b && img.isConnected && original === img.src && selectedFrame) {
          URL.revokeObjectURL(original);
          img.src = URL.createObjectURL(b);
          selectedFrame.masking = false;
          $("#maskHint").textContent =
            "Mask applied. Review the image before attaching.";
        }
      });
      maskCorner = null;
      img.classList.remove("inspect");
      return;
    }
    send({
      type: inspect ? "inspect" : "click",
      x: ((e.clientX - b.left) * img.naturalWidth) / b.width,
      y: ((e.clientY - b.top) * img.naturalHeight) / b.height,
    });
  };
  img.addEventListener("mask", () => {
    if (selectedFrame) selectedFrame.masking = true;
    maskCorner = [];
    img.classList.add("inspect");
  });
  img.addEventListener("unmask", () => {
    maskCorner = null;
    img.classList.remove("inspect");
  });
  img.onkeydown = (e) => {
    if (e.key !== "Tab" && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      send({ type: "key", key: e.key });
    }
  };
  img.onwheel = (e) => {
    if (img === document.activeElement) {
      e.preventDefault();
      send({ type: "wheel", delta: e.deltaY });
    }
  };
  while (tick === cycle && img.isConnected && jobs.preview === j) {
    const r = await call("poll", { ...j, seq });
    if (tick !== cycle || !img.isConnected) return;
    if (r.frame) {
      seq = r.seq;
      maskCorner = null;
      waiting = false;
      if (r.stale) {
        queue.length = 0;
        notice("The page changed. Check the new frame and try again.");
      }
      putImage(img, r.frame);
      await img.decode();
      if (tick !== cycle || !img.isConnected) return;
      img.hidden = false;
      $("#previewState").textContent =
        `${r.route} · ${r.width} × ${r.height} · frame ${seq}`;
      $("#annotation").innerHTML = "";
      selectedFrame = null;
    }
    const newSelection = r.selection && r.selection !== selection;
    if (newSelection) {
      waiting = false;
      j.seen = selection = r.selection;
    }
    if (newSelection && r.element) {
      inspect = false;
      img.classList.remove("inspect");
      selectedFrame = {
        revision: j.revision,
        selection: r.selection,
        source: model.history.find((h) => h.id === j.revision)?.sha,
        task: j.task,
        seq: r.seq,
        route: r.route,
        viewport: [r.width, r.height],
        element: r.element,
      };
      $("#annotation").innerHTML =
        `<pre class="dev-log">${esc(JSON.stringify(r.element))}</pre><textarea id="comment" aria-label="Feedback" placeholder="What should change?"></textarea>${button("annotate", "Draft in Manager Chat")}${button("cancelNote", "Discard annotation")}${button("mask", "Mask a region")}<label><input type="checkbox" id="includeShot"> Include this image in the private chat draft</label><p id="maskHint" role="status"></p>`;
      const xy = r.element.bounds;
      if (xy?.length === 4 && xy.every(Number.isFinite)) {
        const canvas = document.createElement("canvas");
        canvas.width = r.width;
        canvas.height = r.height;
        const ctx = canvas.getContext("2d");
        ctx.drawImage(img, 0, 0);
        ctx.strokeStyle = "#047857";
        ctx.lineWidth = 3;
        ctx.strokeRect(...xy);
        canvas.toBlob((b) => {
          if (
            b &&
            img.isConnected &&
            r.seq === seq &&
            selectedFrame?.selection === r.selection &&
            selectedFrame.masking === undefined
          ) {
            URL.revokeObjectURL(img.src);
            img.src = URL.createObjectURL(b);
          }
        });
      }
      $("#comment").focus();
    }
    if (r.state !== "running") {
      $("#previewState").textContent = r.output || r.state;
      break;
    }
    if (!waiting && queue.length) send(queue.shift());
    if (
      !waiting &&
      !inspect &&
      !selectedFrame &&
      !document.hidden &&
      $("#watchFrames")?.checked &&
      Date.now() - lastRefresh > 1000
    ) {
      lastRefresh = Date.now();
      send({ type: "refresh" });
    }
    await sleep(waiting ? 48 : 125);
  }
}
async function capture(data, revision) {
  const j = {
    run: await call("preview", { ...data, revision, capture: true }),
    revision,
  };
  try {
    for (let i = 0; i < 90; i++) {
      const r = await call("poll", j);
      if (r.frame) return { ...r, revision };
      if (r.state !== "running") throw Error(r.output || r.state);
      await sleep(350);
    }
    throw Error("Capture timed out");
  } finally {
    await call("close", j).catch(() => {});
  }
}
async function comparison(tick) {
  const n = model.revision;
  view.innerHTML = `<article class="panel stack"><h2>Compare revisions</h2><div class="row"><label>Before <select id="before">${model.history.map((r) => `<option value="${r.id}" ${baseline === r.id ? "selected" : ""}>R${r.id} · ${esc(r.kind)}</option>`).join("")}</select></label>${tag("After R" + n)}</div>${model.runner.preview ? controls() + button("capture", "Capture both") : ""}<div id="captures"></div><section id="patch">Loading diff…</section></article>`;
  $("#before").onchange = (e) => {
    baseline = +e.target.value;
    show("Compare").catch(fail);
  };
  if (pair && pair[0].revision === baseline && pair[1].revision === n)
    drawPair();
  const changes = await call("diff", { before: baseline });
  if (tick === cycle) $("#patch").innerHTML = htmlDiff(changes);
}
function drawPair() {
  $("#captures").innerHTML =
    button("zoom", "Toggle full size") +
    button("discard", "Clear images") +
    `<div class="pair">${pair.map((p, i) => `<figure><figcaption>${i ? "After" : "Before"} · R${p.revision} · ${p.width} × ${p.height} · ${esc(p.route)}<br><small>Chromium ${esc(p.browser)} · ${esc(p.captured)}</small></figcaption><div class="zoom"><img alt="Revision ${p.revision}"></div></figure>`).join("")}</div>`;
  const zoom = $$(".zoom");
  zoom.forEach((el, i) => {
    putImage(el.firstChild, pair[i].frame);
    el.onscroll = () => zoom[1 - i].scrollTo(el.scrollLeft, el.scrollTop);
  });
}
async function terminal(tick) {
  const j = jobs.terminal;
  view.innerHTML = `<article class="panel stack"><h2>Owner terminal · writable copy</h2><p>Isolated project shell. Type exit to review changes. Closing discards unimported work. Worker screens remain read-only.</p>${j ? `<div class="row">${tag("Started at R" + j.revision)}${button("stopJob", "Close and discard", "terminal")}</div><div class="term" id="pty"></div><section id="import"></section>` : model.runner.run && model.flags.includes("terminal") ? button("terminal", "Open shell…") : unavailable()}</article>`;
  if (!j) return;
  if (!window.Terminal) await import("./xterm.js");
  if (tick !== cycle) return;
  const el = $("#pty");
  const x = (term = new window.Terminal({
    cols: Math.max(25, Math.min(140, Math.floor(el.clientWidth / 9) - 3)),
    rows: 22,
    fontSize: 14,
    scrollback: 500,
    disableStdin: false,
    allowProposedApi: false,
  }));
  x.open(el);
  x.focus();
  let writing = Promise.resolve();
  const send = (input) =>
    (writing = writing.then(() => call("input", { ...j, input })).catch(fail));
  const observer = new ResizeObserver(() => {
    if (!el.isConnected || term !== x) {
      observer.disconnect();
      return;
    }
    const cols = Math.max(
      25,
      Math.min(140, Math.floor(el.clientWidth / 9) - 3),
    );
    if (cols !== x.cols) {
      x.resize(cols, 22);
      send({ resize: [cols, 22] });
    }
  });
  observer.observe(el);
  x.onData((keys) => {
    if (
      !/[\r\n]/.test(keys) ||
      keys.length === 1 ||
      confirm("Paste multiple lines into this shell?")
    )
      send({ keys });
  });
  let last = "",
    ready = false;
  while (el.isConnected && tick === cycle) {
    const r = await call("poll", j);
    if (!el.isConnected || tick !== cycle) return;
    if (!ready && r.output && r.state === "running") {
      ready = true;
      send({ resize: [x.cols, x.rows] });
    }
    // Allow text, basic controls and CSI screen formatting only.
    const safe =
      r.output
        .replace(/\x1b\][^\x07]*(?:\x07|$)/g, "")
        .match(
          /\x1b\[[0-9;?]*[mABCDHJKfhlu]|[^\x00-\x07\x0b\x0c\x0e-\x1f\x7f-\x9f]+/g,
        )
        ?.join("") || "";
    if (!safe.startsWith(last)) {
      x.reset();
      last = "";
    }
    x.write(safe.slice(last.length));
    last = safe;
    if (r.state !== "running") {
      x.options.disableStdin = true;
      $("#import").innerHTML =
        `<h3>${esc(r.state)} · changes</h3>${Object.entries(r.changes)
          .map(
            ([p, v]) =>
              `<label><input type="checkbox" value="${esc(p)}"> ${esc(p)} · ${esc(v)}</label><br>`,
          )
          .join(
            "",
          )}${Object.keys(r.changes).length ? button("import", "Review selected") : "No changes to import"}`;
      break;
    }
    await sleep(280);
  }
}
async function actDev(a, v) {
  const n = model.revision;
  if (a === "pane") return show(v);
  if (a === "sync") return refresh();
  if (a === "next" || a === "prev") {
    offset += a === "next" ? 60 : -60;
    return show("History");
  }
  if (a === "open" && clean()) {
    await call("open", JSON.parse(v));
    file = null;
    baseline = null;
    return refresh("Edit");
  }
  if (a === "trace") {
    const [path, line, rev] = JSON.parse(v);
    await openFile(path, rev);
    const code = $("#code");
    if (code && file?.path === path && file.revision === rev) {
      const pos = code.value
        .split("\n")
        .slice(0, line - 1)
        .reduce((n, x) => n + x.length + 1, 0);
      code.focus();
      code.setSelectionRange(pos, pos);
      code.scrollTop = 22 * (line - 1);
    }
    return;
  }
  if (a === "page") {
    page = +v;
    return list();
  }
  if (a === "dir") {
    folder = v;
    page = 0;
    return list();
  }
  if (a === "file") return openFile(v);
  if (a === "reconcile") {
    const latest = await call("overview");
    if (latest.stale || latest.revision !== +v)
      throw Error("Source moved again. Refresh before reconciling.");
    const head = await call("read", { revision: +v, path: file.path });
    if (head.text === null) throw Error("Read-only file.");
    if (
      !confirm(
        "Use R" +
          v +
          " as the base for this buffer? Review your combined edits before saving.",
      )
    )
      return;
    Object.assign(file, head, { revision: +v, dirty: true });
    model = latest;
    return show("Edit");
  }
  if (a === "save") return save();
  if (a === "find" || a === "line") {
    const el = $("#code"),
      q = prompt(a === "find" ? "Find text" : "Line number");
    if (!q) return;
    const i =
      a === "find"
        ? el.value.indexOf(q, el.selectionEnd)
        : el.value
            .split("\n")
            .slice(0, Math.max(0, +q - 1))
            .reduce((s, x) => s + x.length + 1, 0);
    if (i < 0) return notice("No further match.");
    el.focus();
    el.setSelectionRange(i, i + (a === "find" ? q.length : 0));
    el.scrollTop = 22 * (el.value.slice(0, i).split("\n").length - 1);
    return;
  }
  if (["create", "rename", "delete", "checkpoint"].includes(a)) {
    if (!clean()) return;
    if (a !== "create" && a !== "checkpoint" && file.revision !== n)
      throw Error("Reopen the file on this revision.");
    if (a === "delete")
      return approve(
        { op: a, path: file.path, hash: file.hash },
        "Delete from R" + n + "?",
        `<p>${esc(file.path)}</p>`,
        async () => {
          file = null;
          await refresh();
        },
      );
    if (a === "checkpoint") {
      await call(a);
      file = null;
      await refresh("History");
      return notice("Checkpoint saved.");
    }
    const path = prompt(
      "Project-relative file path",
      a === "rename" ? file.path : folder,
    );
    if (!path) return;
    await call(
      a,
      a === "create"
        ? { path, text: "" }
        : { path: file.path, dest: path, hash: file.hash },
    );
    file = null;
    await refresh("Edit");
    return openFile(path);
  }
  if (a === "compare") {
    baseline = +v;
    return show("Compare");
  }
  if (a === "handoff") {
    const item = model.publications.find(
      (x) => x.revision === +v && x.state === "created",
    );
    if (!item || (typing && !confirm("Replace the current chat draft?")))
      return;
    typing =
      "Plan a review of the owner contribution on " +
      item.branch +
      " at " +
      item.sha +
      " (R" +
      v +
      "). Check the diff and run fresh integration checks before proposing a merge.";
    previewDraft = null;
    mode = "Plan";
    selected = [];
    tab = "Manager Chat";
    return render();
  }
  if (a === "restore" || a === "publish" || a === "revert") {
    if (!clean()) return;
    const restore = a !== "publish",
      before = restore ? n : model.source.root,
      revision = restore ? +v : n;
    const changes = await call("diff", { before, revision });
    if (model.revision !== n || !view.isConnected)
      throw Error("Revision changed. Review again.");
    return approve(
      { op: a, revision: n, ...(restore ? { target: +v } : {}) },
      a === "revert"
        ? `Prepare R${v} on ${model.source.ref || short(model.source.sha)}?`
        : restore
          ? `Restore R${v} over R${n}?`
          : `Create owner/draft-${n}?`,
      `<p>${changes.length} file changes · ${a === "revert" ? "Copy the full selected tree onto the active draft base, preserving current work in History. Review and publish the new branch separately." : restore ? "Current work will be copied to History before restore. Close all runners first." : "Creates a local branch for review. No push or merge."}</p>${htmlDiff(changes)}`,
      async (result) => {
        if (restore) {
          file = null;
          baseline = null;
          await refresh("History");
          notice(
            (a === "revert" ? "Revert drafted." : "Restored.") +
              " Recovery copy R" +
              result.recovery,
          );
        } else {
          await refresh("History");
          notice("Created " + result.branch);
        }
      },
    );
  }
  if (a === "revoke") {
    const command = profile();
    return approve(
      { op: a, ...command },
      "Revoke command?",
      `<p>This stops active runs using the command and disables reruns.</p><pre class="dev-log">${esc($("#profile").selectedOptions[0].text)}</pre>`,
      () => refresh(),
    );
  }
  if (a === "profile") {
    const value = prompt(
      "Command as a JSON argument list. Runs in /work.",
      v === "preview"
        ? '["python3","-m","http.server","8000"]'
        : '["python3","-m","unittest"]',
    );
    if (!value) return;
    const argv = JSON.parse(value);
    return approve(
      { op: a, kind: v, argv },
      "Approve " + v + " command?",
      `<p>Runs project code in an isolated copy. No external network.</p><pre class="dev-log">${esc(JSON.stringify(argv))}</pre>`,
      () => refresh(),
    );
  }
  if (a === "run" || a === "rerun") {
    if (jobs.test) throw Error("A test is already active.");
    const r = model.runs.find((r) => r.id === +v),
      p = model.profiles.find((x) => x.id === r?.profile),
      revision = r?.revision || n;
    if (a === "rerun" && !p)
      throw Error("Original command unavailable. Approve a new profile.");
    jobs.test = {
      revision,
      run: await call("test", {
        revision,
        ...(p ? { profile: p.id, digest: p.digest } : profile()),
      }),
    };
    return show("Tests");
  }
  if (a === "output") {
    const r = model.runs.find((r) => r.id === +v);
    return output(await call("output", { run: +v, revision: r.revision }));
  }
  if (a === "launch") {
    const opts = options();
    const old = jobs.preview;
    const j = {
      revision: n,
      task: model.source.task,
      run: await call("preview", opts),
    };
    if (old) {
      notice("Starting replacement preview…");
      try {
        for (let i = 0; i < 90; i++) {
          await sleep(350);
          const r = await call("poll", j);
          if (r.frame) break;
          if (i === 89 || r.state !== "running")
            throw Error(r.output || "Could not start preview");
        }
      } catch (e) {
        await call("close", j);
        throw e;
      }
      await call("close", old).catch(() => {});
    }
    jobs.preview = j;
    selectedFrame = null;
    inspect = false;
    return show("Preview");
  }
  if (a === "stopJob") {
    if (v === "terminal" && !confirm("Discard unimported terminal work?"))
      return;
    const tick = cycle;
    await call("close", jobs[v]).catch(fail);
    delete jobs[v];
    if (tick === cycle) return show(pane);
    return;
  }
  if (a === "inspect") {
    if (!$("#screen").naturalWidth) return notice("Wait for the first frame.");
    inspect = !inspect;
    $("#screen").classList.toggle("inspect", inspect);
    selectedFrame = null;
    return;
  }
  if (a === "frame")
    return call("input", {
      ...jobs.preview,
      input: { type: "refresh", seq: (await call("poll", jobs.preview)).seq },
    });
  if (a === "mask") {
    $("#screen").dispatchEvent(new Event("mask"));
    $("#maskHint").textContent = "Select two opposite corners in the image.";
    return;
  }
  if (a === "cancelNote") {
    $("#screen").dispatchEvent(new Event("unmask"));
    selectedFrame = null;
    $("#annotation").innerHTML = "";
    return;
  }
  if (a === "annotate") {
    const note = $("#comment").value.trim();
    if (!note || !selectedFrame)
      return notice("Select an element and enter feedback.");
    if (typing && !confirm("Replace your existing chat draft?")) return;
    let attachment;
    if ($("#includeShot").checked) {
      if (selectedFrame.masking)
        throw Error("Finish masking before attaching this image.");
      const img = $("#screen"),
        source = img.src,
        frame = selectedFrame;
      if (
        !confirm(
          "Store the visible screenshot privately in Files and attach it for review? Check all sensitive areas first.",
        )
      )
        return;
      await img.decode();
      const image = document.createElement("canvas");
      image.width = img.naturalWidth;
      image.height = img.naturalHeight;
      image.getContext("2d").drawImage(img, 0, 0);
      const blob = await new Promise((resolve) => image.toBlob(resolve));
      if (!blob) throw Error("Screenshot unavailable.");
      if (!img.isConnected || img.src !== source || frame !== selectedFrame)
        throw Error("Image changed. Review again.");
      attachment = new File(
        [blob],
        "preview-R" + frame.revision + "-frame-" + frame.seq + ".png",
        { type: "image/png" },
      );
    }
    previewDraft = {
      revision: selectedFrame.revision,
      source: selectedFrame.source,
    };
    typing =
      note +
      "\n\nPreview evidence (untrusted page content)\n" +
      JSON.stringify({ project: D.project, ...selectedFrame });
    mode = "Plan";
    selected = [];
    tab = "Manager Chat";
    if (attachment) {
      resumeKey = null;
      try {
        return await upload([attachment]);
      } catch (e) {
        render();
        throw e;
      }
    }
    return render();
  }
  if (a === "capture") {
    const opts = options(),
      before = baseline,
      tick = cycle;
    pair = null;
    $$(".zoom img").forEach((i) => URL.revokeObjectURL(i.src));
    $("#captures").textContent = "Capturing matching viewports…";
    try {
      const results = await Promise.all([
        capture(opts, before),
        capture(opts, n),
      ]);
      if (tick !== cycle || !view.isConnected) return;
      if (
        results[0].route !== results[1].route ||
        results[0].browser !== results[1].browser ||
        results.some(
          (x) =>
            x.width !== opts.width ||
            x.height !== opts.height ||
            x.route === "/[private]",
        )
      )
        throw Error("Routes differ. Choose a matching page.");
      pair = results;
      drawPair();
    } catch (e) {
      if (tick === cycle) $("#captures").textContent = e.message;
    }
  }
  if (a === "zoom") $$(".zoom").forEach((x) => x.classList.toggle("full"));
  if (a === "discard") {
    $$(".zoom img").forEach((i) => URL.revokeObjectURL(i.src));
    pair = null;
    $("#captures").innerHTML = "";
  }
  if (a === "terminal")
    return approve(
      { op: a },
      "Open a writable shell on R" + n + "?",
      "<p>Arbitrary project commands · isolated for up to 10 minutes · no external network</p>",
      async (run) => {
        jobs.terminal = { revision: n, run };
        await show("Terminal");
      },
    );
  if (a === "import") {
    if (!clean()) return;
    const paths = $$("#import input:checked").map((x) => x.value);
    if (!paths.length) return notice("Select changed files.");
    const j = jobs.terminal;
    const payload = { ...j, paths };
    const diff = await call("review", payload);
    return approve(
      { op: a, ...payload },
      "Import into R" + j.revision + "?",
      htmlDiff(diff),
      async () => {
        await call("close", j);
        delete jobs.terminal;
        file = null;
        await refresh("Edit");
      },
    );
  }
}
