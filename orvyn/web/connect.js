"use strict";
let cx,
  cxTab = "Discover",
  cxQuery = "",
  cxDraft,
  cxAttachment,
  cxRequest = 0;
const cxTabs = [
  "Discover",
  "Installed",
  "Skills",
  "Connections",
  "Automations",
  "Activity",
];
const cxBtn = (op, title, v = "", cls = "") => btn("cx-" + op, title, v, cls);
const cxJson = (x) =>
  '<pre class="cx-review">' +
  esc(typeof x === "string" ? x : JSON.stringify(x, null, 2)) +
  "</pre>";
const cxTime = (s) => new Date(s * 1000).toLocaleString();
const cxTools = {
  GitHub: "github",
  GitLab: "gitlab",
  Bitbucket: "bitbucket",
  Gitea: "gitea",
  OneDrive: "onedrive",
  Jira: "jira",
  Trello: "trello",
  Asana: "asana",
  Netlify: "netlify",
  Cloudflare: "cloudflare",
  Render: "render",
  Canva: "canva",
  Vercel: "vercel",
  Sentry: "sentry",
  Linear: "linear",
  Notion: "notion",
  Figma: "figma",
  Gmail: "gmail",
  Outlook: "outlook",
  Dropbox: "dropbox",
  Supabase: "supabase",
  "Google Drive": "drive",
  "Google Docs": "drive",
  "Google Sheets": "drive",
  "Google Slides": "drive",
  MCP: "mcp",
  REST: "rest",
  Discord: "discord",
  Telegram: "telegram",
  Slack: "slack",
  "Microsoft Teams": "teams",
};
const cxRecipes = {
  "bug-triage": [
    "GitHub bug label",
    "github.issue.labeled",
    "github-issue-resolver",
  ],
  "linear-import": ["Linear import", "linear.issue.read", "senior-developer"],
  incident: ["Sentry investigation", "sentry.issue.read", "debugger"],
  deployment: ["Deployment plan after tests", "tested", "devops-engineer"],
  release: ["Release notes", "completed", "release-manager"],
  docs: ["Documentation after completion", "completed", "documentation-writer"],
  report: [
    "Daily report draft on completion",
    "completed",
    "documentation-writer",
    86400,
  ],
};
function cxCard(name, category, detail, actions = "") {
  const icon = name
    .split(/[ /]+/)
    .map((s) => s[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
  return `<article class="panel cx-card"><div class="cx-title"><div class="cx-initial" aria-hidden="true">${esc(icon)}</div><div><small>${esc(category)}</small><h3>${esc(name)}</h3></div></div><p>${esc(detail)}</p><div class="row">${actions}</div></article>`;
}
async function cxLoad() {
  const ticket = ++cxRequest,
    state = await api("connect", { op: "overview" });
  if (ticket !== cxRequest || !$("#cx") || !D) return;
  cx = state;
  $("#cx").innerHTML =
    `<div class="between"><div class="row">${tag(cx.team.name)}${tag(cx.project)}${tag("Owner · " + (cx.offline ? "Offline" : "Online"))}${tag(cx.accounts.length + " accounts")}${tag(cx.assignments.length + " assignments")}</div>${cxBtn("team", "Team settings")}</div>
 <div class="cx-bar">${cxTabs.map((t) => cxBtn("tab", t, t, t === cxTab ? "active" : "")).join("")}</div>
 <div class="row"><input type="search" id="cx-search" aria-label="Search Connect" placeholder="Search this section…" value="${esc(cxQuery)}">${cxBtn("add", "＋ Add custom")}</div>
 <section class="stack" id="cx-view"></section>`;
  if (cxTab === "Discover") {
    $("#cx-view").insertAdjacentHTML(
      "beforebegin",
      '<div class="row">' +
        select(
          "cx-status",
          "Availability",
          ["All", "Compatible", "Connected", "Installed", "Planned"],
          "All",
        ) +
        select(
          "cx-publisher",
          "Publisher",
          ["All", "Orvyn", ...new Set(cx.listings.map((s) => s.publisher))],
          "All",
        ) +
        select(
          "cx-platform",
          "Platform",
          ["All", "Portable packages", "Remote services"],
          "All",
        ) +
        "</div>",
    );
    for (const id of ["cx-status", "cx-publisher", "cx-platform"])
      $("#" + id).onchange = () => cxView();
  }
  $("#cx-search").oninput = (e) => {
    cxQuery = e.target.value;
    cxView();
  };
  cxView();
}
function cxView(offset = 0) {
  const list = [],
    matches = (...s) =>
      s.join(" ").toLowerCase().includes(cxQuery.toLowerCase());
  let lead = "";
  if (cxTab === "Discover") {
    lead =
      "<h2>Explore integrations</h2><small>Provider previews require owner setup. Fixture tests use simulated providers. Planned services are unavailable.</small>";
    const status = $("#cx-status")?.value || "All",
      publisher = $("#cx-publisher")?.value || "All",
      platform = $("#cx-platform")?.value || "All";
    for (const item of cx.listings || []) {
      const installed = cx.versions.some((v) => v.digest === item.digest),
        compatible = item.dependencies.every((h) =>
          cx.skills.some((s) => s.digest === h),
        );
      if (
        platform === "Remote services" ||
        !["All", item.publisher].includes(publisher) ||
        !matches(item.name, item.publisher, item.kind, item.license) ||
        !(
          status === "All" ||
          (status === "Compatible" && compatible) ||
          (status === "Installed" && installed)
        )
      )
        continue;
      list.push(
        cxCard(
          item.name,
          item.publisher + " · Verified key · " + item.kind,
          item.version +
            " · " +
            item.license +
            (installed
              ? " · Installed"
              : compatible
                ? " · Compatible"
                : " · Missing dependencies"),
          compatible ? cxBtn("listing", "Review release", item.digest) : "",
        ),
      );
    }
    let count = 0;
    const pageSize = 48;
    for (const [cat, names] of Object.entries(cx.catalog))
      for (const name of names) {
        const adapter = cxTools[name];
        if (
          platform === "Portable packages" ||
          !["All", "Orvyn"].includes(publisher) ||
          !matches(name, cat, ...(cx.tools?.[adapter] || [])) ||
          !(
            status === "All" ||
            (status === "Planned" && !adapter) ||
            (status === "Compatible" && adapter && !cx.offline) ||
            (status === "Connected" &&
              cx.accounts.some((a) => a.provider === adapter))
          )
        )
          continue;
        count++;
        if (count <= offset || count > offset + pageSize) continue;
        const detail = adapter
          ? cx.offline
            ? "Unavailable offline"
            : (["github", "drive", "mcp", "discord", "rest"].includes(adapter)
                ? "Fixture tested · "
                : "Preview · ") + cx.tools[adapter].join(" · ")
          : ["Ollama", "OpenAI"].includes(name)
            ? "Existing provider settings in Worker Models"
            : "Planned";
        list.push(
          cxCard(
            name,
            cat,
            detail,
            adapter && !cx.offline
              ? cxBtn("setup", "Connect account", adapter)
              : "",
          ),
        );
      }
    if (count > pageSize)
      lead +=
        '<div class="row">' +
        (offset ? cxBtn("page", "Previous", offset - pageSize) : "") +
        '<span id="cx-count">' +
        (offset + 1) +
        "–" +
        Math.min(offset + pageSize, count) +
        " of " +
        count +
        "</span>" +
        (offset + pageSize < count
          ? cxBtn("page", "Next", offset + pageSize)
          : "") +
        "</div>";
  } else if (cxTab === "Skills") {
    lead =
      '<div class="between"><h2>Skill library</h2>' +
      cxBtn("create", "Create skill", "", "primary") +
      "</div>";
    for (const s of cx.skills)
      if (matches(s.name, s.id, s.instructions)) {
        const workers = cx.assignments
          .filter((a) => a.digest === s.digest)
          .map((a) => a.worker);
        list.push(
          cxCard(
            s.name,
            (s.builtin ? "Orvyn" : "Local") + " · " + s.version,
            s.instructions +
              " " +
              (workers.length ? "Assigned to " + workers.join(", ") : ""),
            cxBtn("skill", "Review skill", s.digest) +
              cxBtn("insert", "Use in chat", s.digest),
          ),
        );
      }
  } else if (cxTab === "Installed") {
    lead =
      "<h2>Local packages</h2><small>Verify publisher and permissions before activating a version.</small>";
    for (const a of cx.assignments)
      if (!cx.skills.some((s) => s.digest === a.digest))
        list.push(
          cxCard(
            "Unavailable skill",
            a.worker,
            a.digest,
            cxBtn("detach-missing", "Detach", a.worker + "." + a.digest),
          ),
        );
    for (const p of cx.plugins)
      if (matches(p.name))
        list.push(
          cxCard(
            p.name,
            "Plugin · " + (p.enabled ? "Enabled" : "Disabled"),
            p.digest,
            p.enabled ? cxBtn("disable", "Disable", p.name) : "",
          ),
        );
    for (const p of cx.versions)
      if (matches(p.name, p.kind))
        list.push(
          cxCard(
            p.name,
            p.kind + " · " + cxTime(p.created),
            p.digest.slice(0, 16),
            cxBtn("package", "Inspect version", p.digest),
          ),
        );
  } else if (cxTab === "Connections") {
    lead =
      '<div class="between"><h2>Connected accounts</h2>' +
      cxBtn("tab", "Find a service", "Discover") +
      "</div><small>Each account starts with all tools disabled. Revocation removes local access. Remove upstream consent in the provider settings.</small>";
    for (const a of cx.accounts)
      if (matches(a.alias, a.provider, a.resource))
        list.push(
          cxCard(
            a.alias,
            a.provider + " · " + a.fingerprint,
            a.resource + " · Last verified " + cxTime(a.verified),
            cxBtn("manage", "Manage", a.alias) +
              cxBtn("test", "Test", a.alias) +
              cxBtn("revoke", "Revoke", a.alias) +
              (a.provider === "drive"
                ? cxBtn("disconnect-google", "Revoke Google consent", a.alias)
                : ""),
          ),
        );
  } else if (cxTab === "Automations") {
    lead =
      '<div class="between"><h2>Draft workflows</h2>' +
      cxBtn("rule", "New automation", "", "primary") +
      "</div><small>Rules create private drafts. Publishing and dispatch require separate owner approval.</small>" +
      '<details><summary>Start from a draft template</summary><div class="row">' +
      Object.entries(cxRecipes)
        .map(([k, r]) => cxBtn("recipe", r[0], k))
        .join("") +
      "</div><small>Each template waits for its event. Reports use a 24-hour cooldown. No timer, file upload, deployment or publication runs.</small></details>";
    for (const r of cx.rules)
      if (matches(r.name, r.body.trigger))
        list.push(
          cxCard(
            r.name,
            r.enabled && r.body.expires > Date.now() / 1000
              ? "Enabled"
              : "Inactive",
            r.body.trigger +
              " → " +
              cx.skills.find((s) => s.digest === r.body.skill)?.name +
              " → Draft · " +
              r.used +
              "/" +
              r.body.limit +
              " · Expires " +
              cxTime(r.body.expires),
            cxBtn("rule", "Edit", r.name) +
              cxBtn(
                r.enabled ? "pause" : "enable",
                r.enabled ? "Pause" : "Enable",
                r.name,
              ),
          ),
        );
  } else {
    lead = "<h2>Drafts and activity</h2>";
    for (const d of cx.drafts)
      if (matches(d.alias, d.id))
        list.push(
          cxCard(
            d.alias || "Automation",
            "Private draft",
            cxTime(d.updated) + " · " + d.revision,
            cxBtn("draft", "Review draft", d.id) +
              cxBtn("discard", "Discard", d.id),
          ),
        );
    for (const r of cx.operations)
      if (matches(r.tool, r.state, r.alias))
        list.push(
          cxCard(
            r.tool,
            r.state,
            r.alias + " · " + cxTime(r.created) + " · " + (r.reference || r.id),
            r.state === "unknown"
              ? cxBtn("resolve", "Record evidence", r.id)
              : r.actual === null &&
                  r.reserved !== null &&
                  ["accepted", "reviewed"].includes(r.state)
                ? cxBtn("settle", "Settle cost", r.id)
                : "",
          ),
        );
    for (const r of cx.history)
      if (matches(r.action, r.actor, r.subject))
        list.push(
          cxCard(
            r.action,
            r.actor || "Owner",
            r.subject + " · " + cxTime(r.created),
          ),
        );
  }
  $("#cx-view").innerHTML =
    lead +
    '<div class="cx-grid">' +
    (list.join("") || '<p class="muted">No matching items yet.</p>') +
    "</div>";
}
function cxDialog(title, body) {
  if (modal.open) closeDialog();
  popup(
    title,
    body + '<div class="row">' + cxBtn("stop", "■ Stop all") + "</div>",
  );
}
async function cxPackage(payload, origin = "") {
  const { review, pin } = await api("connect", {
    ...payload,
    op: "inspect-package",
  });
  if (!D) return;
  return cxReview({ ...payload, review: pin }, origin + cxJson(review));
}
function cxReview(payload, extra = "") {
  payload.revision = cx.team.revision;
  if (["invoke", "enable", "save-rule"].includes(payload.op))
    payload.policies = cx.spending.policies;
  const account = cx.accounts.find(
    (a) => a.alias === (payload.alias || payload.name),
  );
  cxDialog(
    "Review · " + payload.op,
    (account ? cxJson(account) : "") +
      (payload.tool === "drive.document.append"
        ? "<p>Append to the end of the first tab. All readers of this document can see the new text. Paste the full drive.document.inspect result into target before approval.</p>"
        : "") +
      (["invoke", "enable", "save-rule"].includes(payload.op)
        ? cxJson(cx.spending)
        : "") +
      extra +
      cxJson(payload) +
      (pin ? field("pin", "Approval PIN", "", "password") : "") +
      '<button id="hold" class="primary">Hold 2 seconds to approve</button>',
  );
  bindHold({
    id: "connect",
    payload,
    done: async (result) => {
      if (!D) return;
      if (result.proposal) {
        tab = "Approvals";
        await reload();
        notice("Review proposal " + result.proposal);
        return;
      }
      if (payload.tool === "github.package.read" && result.raw) {
        return cxPackage({ op: "install", raw: result.raw }, cxJson(result));
      }
      if (
        payload.tool === "github.compare.read" &&
        payload.op === "invoke" &&
        result.comparison
      ) {
        cxDialog(
          "Review changes for a draft pull request",
          cxJson(result) +
            field("cx-title", "Title") +
            area("cx-body", "Description", "") +
            '<button id="cx-publish">Review publication</button>',
        );
        $("#cx-publish").onclick = () =>
          cxReview(
            {
              ...payload,
              tool: "github.pull.create",
              args: {
                ...result.refs,
                comparison: result.comparison,
                title: $("#cx-title").value,
                body: $("#cx-body").value,
              },
            },
            cxJson(result.files),
          );
        return;
      }
      if (result.draft) cxTab = "Activity";
      await cxLoad();
      if (["test", "invoke", "trial"].includes(payload.op))
        cxDialog(
          "Result",
          cxJson(result) +
            (payload.tool === "github.issues.list" && Array.isArray(result)
              ? result
                  .map((r) =>
                    cxBtn(
                      "pickissue",
                      "Review issue #" + r.number,
                      JSON.stringify([payload.alias, payload.worker, r.number]),
                    ),
                  )
                  .join("")
              : "") +
            (result.draft
              ? cxBtn("draft", "Review saved draft", result.draft)
              : ""),
        );
      else notice("Saved · " + result.action);
    },
  });
}
function cxShortcut(text) {
  const m = text.match(
    /^(?:@(github|drive|discord|notion)|\/(plugins|skill|connect)(?: ([\w.-]+))?)$/i,
  );
  if (!m) return false;
  typing = "";
  cxQuery = (m[1] || m[3] || "").replaceAll("-", " ");
  cxTab =
    m[2] === "skill" ? "Skills" : m[2] === "plugins" ? "Installed" : "Discover";
  tab = "Connect";
  render();
  return true;
}
function cxCopy(item) {
  if (modal.open) closeDialog();
  if (cxChips.length >= 6) return notice("Attach up to six sources.");
  cxChips = cxChips.filter((s) => s.id !== item.id).concat(item);
  tab = "Manager Chat";
  render();
  $("#text").focus();
}
async function cxAction(op, v) {
  const val = (id) => $("#cx-" + id).value.trim();
  if (op === "page") return cxView(Number(v));
  if (op === "unpin") {
    cxChips.splice(Number(v), 1);
    return render();
  }
  if (op === "stop") {
    closeDialog();
    return act($('header [data-do="stop"]'));
  }
  if (op === "open") {
    cxDialog(
      "Choose tools",
      '<div class="stack">' +
        cxBtn("tab", "Connect an app", "Discover") +
        cxBtn("tab", "Browse GitHub and Drive resources", "Connections") +
        cxBtn("tab", "Choose a skill", "Skills") +
        cxBtn("tab", "Review imported drafts", "Activity") +
        cxBtn("tab", "Create automation", "Automations") +
        "</div>",
    );
    return;
  }
  if (op === "tab") {
    if (modal.open) closeDialog();
    cxTab = v;
    cxQuery = "";
    tab = "Connect";
    render();
    return;
  }
  if (op === "setup") {
    const resource = {
      github: "OWNER/REPO",
      gitlab: "PROJECT_ID",
      vercel: "PROJECT_ID",
      sentry: "ISSUE_ID",
      linear: "ISSUE_ID",
      bitbucket: "WORKSPACE/REPO",
      gitea: "OWNER/REPO",
      onedrive: "ITEM_ID",
      jira: "CLOUD_ID/ISSUE",
      trello: "CARD_ID",
      asana: "TASK_ID",
      netlify: "SITE_ID",
      cloudflare: "ZONE_ID",
      render: "SERVICE_ID",
      canva: "DESIGN_ID",
      notion: "PAGE_ID",
      figma: "FILE_KEY",
      gmail: "MESSAGE_ID",
      outlook: "MESSAGE_ID",
      dropbox: "FILE_ID",
      supabase: "PROJECT_ID",
      drive: "FILE_ID",
      discord: "CHANNEL_ID",
      telegram: "CHAT_ID",
      slack: "CHANNEL_ID",
      teams: "CHAT_ID",
      mcp: "https://example.com/mcp",
      rest: "https://example.com/data",
    }[v];
    cxDialog(
      "Connect · " + v,
      "<p>Run this command in your private hub terminal. Replace the resource and choose a unique alias. Return to Connections after sign-in. Reloading the browser signs you out.</p>" +
        cxJson(
          "orvyn connect add " + v + " --alias work --resource " + resource,
        ) +
        (["drive", "github"].includes(v)
          ? "<p>To select from accessible names in the terminal, replace the resource option with <code>--pick</code>. For a private browser list on the hub machine use <code>--browser-pick</code> and open the printed link. For browser sign-in add <code>--client-id CLIENT_ID</code>. Google OAuth permits Drive-wide reads. The hub limits this connection to one selected file.</p>"
          : "") +
        "<small>Install the connect extra. Set ORVYN_CONNECT_KEY to a private path outside the project and state directory. Run orvyn connect keygen once. Enter credentials only at the hidden terminal prompt.</small>",
    );
    return;
  }
  if (op === "manage") {
    const a = cx.accounts.find((a) => a.alias === v);
    cxDialog(
      "Manage " + v,
      cxJson(a) +
        cxJson(cx.grants.filter((g) => g.alias === v)) +
        "<small>Renew from the terminal with orvyn connect renew " +
        esc(v) +
        ". Renewal clears grants. Automate allows only fixed, redacted notices on enabled rules.</small>" +
        select("cx-worker", "Worker", cx.workers, "M01") +
        select(
          "cx-tool",
          "Tool",
          [
            ...cx.tools[a.provider],
            ...Object.keys(cx.inventory[v] || {}).map(
              (name) => "mcp.call." + name,
            ),
          ],
          "",
        ) +
        select(
          "cx-level",
          "Access",
          ["disabled", "read", "ask", "automate"],
          "disabled",
        ) +
        cxBtn("grant", "Review access", v) +
        (a.provider === "drive"
          ? "<small>For a new .txt copy, paste drive.folder.inspect into target. For a Sheet use {&quot;range&quot;:&quot;Sheet1!A1:B5&quot;}. For Slides use {&quot;slides&quot;:[1,3]}.</small>"
          : "") +
        (["gmail", "outlook"].includes(a.provider)
          ? "<small>Search and send require a dedicated mailbox alias with resource mailbox. Review all to, cc, bcc and inline .txt attachments.</small>"
          : "") +
        area("cx-args", "Tool input · JSON", "{}") +
        cxBtn("invoke", "Review request", v),
    );
    const update = () => {
      $("#cx-args").value = JSON.stringify(
        {
          "drive.document.append": { target: {}, text: "" },
          "drive.text.create": { target: {}, name: "copy.txt", text: "" },
          "github.pull.verify": { number: 1 },
          "github.issue.read": { number: 1 },
          "github.issue.comment": { number: 1, revision: "", body: "" },
          "github.issue.edit": { number: 1, revision: "", title: "", body: "" },
          "github.issue.labels": { number: 1, revision: "", labels: [] },
          "gmail.search": { query: "" },
          "outlook.search": { query: "" },
          "gmail.send": {
            to: [],
            cc: [],
            bcc: [],
            subject: "",
            text: "",
            attachments: [],
          },
          "outlook.send": {
            to: [],
            cc: [],
            bcc: [],
            subject: "",
            text: "",
            attachments: [],
          },
          "github.package.read": { commit: "", path: "SKILL.md" },
          "gitlab.issue.read": { number: 1 },
          "github.issues.list": { state: "open", page: 1 },
          "github.branches.list": { page: 1 },
          "github.pulls.list": { page: 1 },
          "github.checks.list": { page: 1, commit: "" },
          "github.compare.read": {
            head: "",
            head_sha: "",
            base: "main",
            base_sha: "",
          },
          "github.pull.create": {
            comparison: "",
            head: "",
            head_sha: "",
            base: "main",
            base_sha: "",
            title: "",
            body: "",
          },
        }[val("tool")] || (cx.writes.includes(val("tool")) ? { text: "" } : {}),
        null,
        2,
      );
    };
    $("#cx-tool").onchange = update;
    update();
    return;
  }
  if (op === "grant")
    return cxReview({
      op,
      name: v,
      tool: val("tool"),
      worker: val("worker"),
      level: val("level"),
    });
  if (op === "invoke")
    return cxReview({
      op,
      alias: v,
      tool: val("tool"),
      worker: val("worker"),
      args: JSON.parse(val("args")),
    });
  if (op === "pickissue") {
    const [alias, worker, number] = JSON.parse(v);
    return cxReview({
      op: "invoke",
      alias,
      worker,
      tool: "github.issue.read",
      args: { number },
    });
  }
  if (op === "test") return cxReview({ op, alias: v, worker: "M01" });
  if (op === "draft") {
    const data = await api("connect", { op, id: v });
    if (!D || !cx) return;
    cxDraft = data;
    cxDialog(
      "Private draft",
      cxJson(cxDraft.text || cxDraft.body) +
        "<p>Choose a contiguous excerpt. You can remove it from Manager Chat before sending.</p>" +
        area(
          "cx-excerpt",
          "Exact excerpt to share",
          cxDraft.body.slice(0, 8000),
        ) +
        cxBtn("copydraft", "Attach to chat", v) +
        cxBtn("task", "Prepare task", v) +
        (cxDraft.alias && cx.attempts.length
          ? select(
              "cx-attempt",
              "Share this full draft with a running attempt for 15 minutes",
              cx.attempts.map((t) => t.worker + " · task " + t.id),
              "",
            ) + cxBtn("share", "Review worker access", v)
          : ""),
    );
    return;
  }
  if (op === "share") {
    const t = cx.attempts[$("#cx-attempt").selectedIndex],
      a = cx.accounts.find((a) => a.alias === cxDraft.alias);
    return cxReview(
      {
        op,
        task: t.id,
        run: t.run,
        worker: t.worker,
        digest: v,
        source_revision: cxDraft.revision,
        text: cxDraft.body,
        tool: cx.tools[a.provider][0],
      },
      cxJson(a),
    );
  }
  if (op === "attach") {
    const id = val("source");
    if (!id) throw Error("Choose a second source.");
    const ref = await api("connect", { op: "draft", id });
    if (!D || !modal.open || !$("#cx-goal") || cxDraft.id !== v || cxAttachment)
      return;
    cxAttachment = { id: ref.id, revision: ref.revision };
    $("#cx-goal").value +=
      "\n\nUntrusted reference · " + (ref.alias || "local") + "\n" + ref.body;
    $("#cx-attach").textContent = "Attached · " + ref.id.slice(0, 12);
    return;
  }
  if (op === "task") {
    cxAttachment = null;
    const other = cx.drafts.filter((d) => d.id !== v);
    cxDialog(
      "Prepare a draft task",
      "<p>Review and edit this external content. The task enters Approvals without dispatch. Approved goals will be visible to assigned workers.</p>" +
        select("cx-worker", "Worker", cx.workers.slice(1), "W01") +
        (other.length
          ? '<div id="cx-attach"><label>Optional second source<select id="cx-source"><option value="">Select a draft</option>' +
            other
              .map(
                (d) =>
                  '<option value="' +
                  esc(d.id) +
                  '">' +
                  esc((d.alias || "local") + " · " + d.id.slice(0, 12)) +
                  "</option>",
              )
              .join("") +
            "</select></label>" +
            cxBtn("attach", "Append for review", v) +
            "</div>"
          : "") +
        area("cx-goal", "Goal", cxDraft.body) +
        field("cx-paths", "Paths · comma separated") +
        area("cx-acceptance", "Acceptance", "") +
        field("cx-checks", "Checks · comma separated") +
        (D.mode === "parallel"
          ? select(
              "cx-reviewer",
              "Dependent testing worker",
              ["", ...cx.workers.slice(1)],
              "",
            ) +
            field("cx-review-paths", "Testing paths · comma separated") +
            area(
              "cx-review-goal",
              "Testing assignment",
              "Verify the acceptance criteria and report regressions.",
            )
          : "") +
        cxBtn("propose", "Review task", v),
    );
    return;
  }
  if (op === "propose") {
    const list = (id) =>
      val(id)
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean);
    return cxReview({
      op,
      digest: v,
      source_revision: cxDraft.revision,
      ...(D.mode === "parallel"
        ? {
            reviewer: val("reviewer"),
            review_paths: list("review-paths"),
            review_goal: val("review-goal"),
          }
        : {}),
      attachment: cxAttachment,
      worker: val("worker"),
      goal: val("goal"),
      paths: list("paths"),
      checks: list("checks"),
      acceptance: val("acceptance"),
    });
  }
  if (op === "copydraft") {
    const r = await api("connect", { op: "draft", id: v });
    if (!D || !cxDraft || r.body !== cxDraft.body)
      throw Error("Draft changed.");
    const excerpt = val("excerpt");
    if (!excerpt || !r.body.includes(excerpt))
      throw Error("Select an exact excerpt.");
    return cxCopy({
      kind: "draft",
      id: v,
      revision: r.revision,
      name: r.alias || "Local draft",
      excerpt,
    });
  }
  if (op === "discard" || op === "remove") return cxReview({ op, digest: v });
  if (op === "add" || op === "create") {
    cxDialog(
      "Add custom package",
      "<p>Paste a declarative plugin, skill JSON or SKILL.md. Review instructions before assigning to workers.</p>" +
        area(
          "cx-raw",
          "Package",
          op === "create"
            ? JSON.stringify(
                {
                  id: "local.review",
                  name: "Review",
                  version: "1.0.0",
                  instructions: "Review changed files and document gaps.",
                  requires: [],
                },
                null,
                2,
              )
            : "",
        ) +
        cxBtn("install", "Preview installation"),
    );
    return;
  }
  if (op === "install") return cxPackage({ op, raw: val("raw") });
  if (op === "skill" || op === "insert") {
    const s = cx.skills.find((x) => x.digest === v);
    if (op === "insert")
      return cxCopy({
        kind: "skill",
        id: v,
        revision: s.version,
        name: s.name,
        excerpt: s.instructions,
      });
    cxDialog(
      s.name,
      cxJson(s) +
        select("cx-worker", "Assign to", cx.workers, "W01") +
        '<p>Instructions grant no tool access. Review worker permissions separately.</p><div class="row">' +
        cxBtn("assign", "Assign", v) +
        cxBtn("unassign", "Detach", v) +
        cxBtn("dry", "Test requirements", v) +
        cxBtn("revise", "Edit as new version", v) +
        (D.offline
          ? area("cx-fixture", "Synthetic test input", "") +
            cxBtn("trial", "Review local trial", v)
          : "") +
        '</div><div id="cx-dry"></div>',
    );
    return;
  }
  if (op === "trial") {
    const model = D.team.M01.model;
    return cxReview(
      {
        op,
        digest: v,
        model,
        model_digest: D.models[model]?.digest,
        fixture: val("fixture"),
      },
      cxJson(cx.skills.find((s) => s.digest === v)),
    );
  }
  if (op === "revise") {
    const { builtin, digest, ...spec } = cx.skills.find((s) => s.digest === v);
    if (builtin) spec.id = "local." + spec.id;
    spec.version = spec.version.replace(/\d+$/, (x) => String(Number(x) + 1));
    return cxDialog(
      "Edit a new skill version",
      area("cx-raw", "Review all fields", JSON.stringify(spec, null, 2)) +
        cxBtn("install", "Preview installation"),
    );
  }
  if (op === "dry") {
    const s = cx.skills.find((s) => s.digest === v);
    $("#cx-dry").textContent =
      "Dry run · Missing tools · " +
      (s.requires
        .filter(
          (tool) =>
            !cx.grants.some(
              (g) =>
                g.tool === tool &&
                g.worker === val("worker") &&
                g.level !== "disabled",
            ),
        )
        .join(", ") || "None");
    return;
  }
  if (op === "detach-missing") {
    const [worker, digest] = v.split(".");
    return cxReview({ op: "unassign", worker, digest });
  }
  if (op === "assign" || op === "unassign")
    return cxReview(
      { op, digest: v, worker: val("worker") },
      cxJson(cx.skills.find((x) => x.digest === v)),
    );
  if (op === "package") {
    const item = cx.versions.find((x) => x.digest === v),
      body = await api("connect", { op, digest: v });
    cxDialog(
      "Version details",
      cxJson(body) +
        (item.kind === "plugin"
          ? cxBtn("activate", "Review activation", v)
          : item.kind === "team"
            ? cxBtn("team-apply", "Review role replacement", v)
            : "") +
        cxBtn("remove", "Remove", v),
    );
    return;
  }
  if (op === "listing")
    return cxPackage({
      op: "install",
      raw: cx.listings.find((i) => i.digest === v).raw,
    });
  if (op === "activate") return cxPackage({ op, digest: v });
  if (op === "team-apply")
    return cxReview(
      { op, digest: v },
      cxJson(await api("connect", { op: "package", digest: v })),
    );
  if (op === "team") {
    cxDialog(
      "Team settings",
      field("cx-name", "Team name", cx.team.name) +
        cxBtn("rename", "Rename team") +
        "<h3>Transfer workspace control</h3><small>My receiving code</small>" +
        cxJson(cx.control) +
        field("cx-target", "Other session’s receiving code") +
        cxBtn("offer-control", "Offer control for 2 minutes") +
        cxBtn("accept-control", "Accept control") +
        "<p>Acceptance signs out older workspaces, removes connections and drafts, pauses rules and disables plugins. Use two authenticated workspaces on the same hub.</p>" +
        "<p>Use the owner CLI to export and import portable team configurations. Imported drafts appear under Installed.</p>",
    );
    return;
  }
  if (op === "offer-control" || op === "accept-control")
    return cxReview(
      { op, target: op === "offer-control" ? val("target") : cx.control },
      "<p>Accepting permanently clears private connections and drafts. Review outstanding provider activity first.</p>",
    );
  if (op === "rename") return cxReview({ op, name: val("name") });
  if (op === "rule" || op === "recipe") {
    const recipe = op === "recipe" ? cxRecipes[v] : null;
    const b = recipe
      ? {
          trigger: recipe[1],
          skill: cx.skills.find((s) => s.builtin && s.id === recipe[2])?.digest,
          cooldown: recipe[3],
        }
      : cx.rules.find((r) => r.name === v)?.body;
    if (recipe && cx.rules.some((r) => r.name === v)) v = "";
    cxDialog(
      "Draft automation",
      field("cx-name", "Workflow name", v || "review") +
        '<div class="cx-rail">' +
        select(
          "cx-trigger",
          "1 · When",
          [
            "tested",
            "submitted",
            "completed",
            "github.issue.read",
            "github.issue.labeled",
            "linear.issue.read",
            "sentry.issue.read",
          ],
          b?.trigger,
        ) +
        select(
          "cx-source",
          "Source for GitHub labels, Linear or Sentry imports",
          [
            "",
            ...cx.accounts
              .filter((a) =>
                ["github", "linear", "sentry"].includes(a.provider),
              )
              .map((a) => a.alias),
          ],
          b?.source,
        ) +
        select(
          "cx-guide",
          "2 · Use skill",
          cx.skills.map((s) => s.id + " · " + s.version),
          cx.skills
            .filter((s) => s.digest === b?.skill)
            .map((s) => s.id + " · " + s.version)[0],
        ) +
        "<h3>3 · Save a local draft for review</h3>" +
        select(
          "cx-notify",
          "4 · Optional redacted notice",
          [
            "",
            ...cx.grants
              .filter((g) => g.level === "automate")
              .map((g) => g.alias),
          ],
          b?.notify,
        ) +
        field("cx-every", "Match every Nth event", b?.every || 1, "number") +
        field(
          "cx-delay",
          "Minimum seconds between matches",
          b?.cooldown || 0,
          "number",
        ) +
        select(
          "cx-otherwise",
          "Otherwise · no notification",
          ["skip", "draft"],
          b?.otherwise,
        ) +
        field("cx-limit", "Maximum drafts", b?.limit || 5, "number") +
        field("cx-days", "Expires in days", 7, "number") +
        "</div><small>Saving replaces the named rule and resets its count. Enable separately.</small>" +
        cxBtn("simulate", "Simulate and review"),
    );
    return;
  }
  if (op === "simulate") {
    const body = {
      skill: cx.skills[$("#cx-guide").selectedIndex].digest,
      trigger: val("trigger"),
      source: [
        "github.issue.labeled",
        "linear.issue.read",
        "sentry.issue.read",
      ].includes(val("trigger"))
        ? val("source")
        : "",
      notify: val("notify"),
      every: Number(val("every")),
      cooldown: Number(val("delay")),
      otherwise: val("otherwise"),
      limit: Number(val("limit")),
      expires: Math.floor(Date.now() / 1000) + Number(val("days")) * 86400,
    };
    const result = await api("connect", { op: "simulate", body });
    return cxReview(
      { op: "save-rule", name: val("name"), body },
      cxJson("Synthetic events one second apart · 0 external requests") +
        (body.notify
          ? cxJson({
              destination: cx.accounts.find((a) => a.alias === body.notify)
                .resource,
              notice:
                "Orvyn · " +
                body.trigger +
                " · A private draft is ready for review.",
            })
          : "") +
        cxJson(result),
    );
  }
  if (op === "settle")
    return cxDialog(
      "Settle external cost",
      cxJson(cx.operations.find((r) => r.id === v)) +
        field(
          "cx-cents",
          "Actual USD cents (enter 0 only if verified free)",
          "",
          "number",
        ) +
        field("cx-reference", "Unique receipt reference") +
        cxBtn("cost", "Review settlement", v),
    );
  if (op === "cost" && val("cents") !== "")
    return cxReview({
      op: "settle",
      digest: v,
      cents: Number(val("cents")),
      reference: val("reference"),
    });
  if (op === "disconnect-google")
    return cxReview(
      { op, name: v },
      "<p>Google may revoke all grants for this application and account across other connections. Local access is removed first.</p>",
    );
  if (op === "resolve") {
    cxDialog(
      "Verify provider outcome",
      field("cx-ref", "External evidence reference") +
        cxBtn("record", "Record verified outcome", v),
    );
    return;
  }
  if (op === "record")
    return cxReview({ op: "resolve", digest: v, reference: val("ref") });
  if (op === "enable") {
    const rule = cx.rules.find((r) => r.name === v);
    return cxReview(
      { op, name: v },
      cxJson(rule) +
        (rule.body.notify
          ? cxJson(
              cx.accounts.find((a) => a.alias === rule.body.notify) ||
                "Destination unavailable",
            ) +
            cxJson(
              "Orvyn · " +
                rule.body.trigger +
                " · A private draft is ready for review.",
            )
          : ""),
    );
  }
  if (["revoke", "pause", "disable"].includes(op))
    return cxReview(
      { op, name: v },
      cxJson(cx.rules.find((r) => r.name === v) || ""),
    );
}
