"use strict";

// Every server value is rendered via createElement / textContent / setAttribute only
// (never innerHTML), keeping task titles, branch names, and paths safe against XSS.

const REFRESH_MS = 5000;

const MINI_STAGES = [
  ["plan", "1. Plan"],
  ["gate1", "Gate 1"],
  ["develop", "2. Develop & Validate"],
  ["gate2", "Gate 2"],
  ["delivered", "3. Delivered"],
];

const ROAD_STAGES = [
  {
    key: "setup",
    badge: "1",
    role: "Workspace",
    title: "Setup & MCPs",
    desc: "Choose layout, sign into MCPs, register repos & enable safety hooks.",
    isSetup: true,
    matchNodes: [],
    detours: [],
  },
  {
    key: "plan",
    badge: "2",
    role: "Agent Stage",
    title: "Understand & Plan",
    desc: "Prepare isolated worktree, read ticket & docs, run readiness gate, and write spec.md.",
    matchNodes: ["plan"],
    detours: [
      {
        key: "on_hold",
        title: "ON HOLD",
        desc: "Paused waiting on PM / PO answers",
        tone: "tone-warn",
        matchNodes: ["on_hold"],
      },
    ],
  },
  {
    key: "gate1",
    badge: "G1",
    role: "Human Gate",
    title: "Gate 1 · Approve Plan",
    desc: "You review & approve spec.md before any code can be changed.",
    isGate: true,
    matchNodes: ["gate1"],
    detours: [],
  },
  {
    key: "develop",
    badge: "3",
    role: "Agent Stage",
    title: "Develop & Validate",
    desc: "Implement approved spec in worktree, run tests, autonomous fix loop & collect evidence.",
    matchNodes: ["develop", "validate"],
    detours: [
      {
        key: "user_testing",
        title: "Manual User Testing",
        desc: "Waiting for your hands-on check",
        tone: "tone-waiting",
        matchNodes: ["user_testing"],
      },
      {
        key: "fix_loop",
        title: "Root-Cause Fix Loop",
        desc: "Automated retries (up to budget)",
        tone: "tone-bad",
        matchNodes: ["fix_loop"],
      },
    ],
  },
  {
    key: "gate2",
    badge: "G2",
    role: "Human Gate",
    title: "Gate 2 · Approve PR",
    desc: "Selective 9-point docs review, PR spec/findings comment & your approval to open PR.",
    isGate: true,
    matchNodes: ["gate2"],
    detours: [],
  },
  {
    key: "delivered",
    badge: "4",
    role: "Complete",
    title: "Delivered",
    desc: "Pull request opened & issue tracker updated with evidence.",
    matchNodes: ["delivered"],
    detours: [],
  },
];

const LAYOUT_DESCRIPTIONS = {
  inside: "Inside (product repos inside workspace/)",
  alongside: "Alongside (coordinator beside sibling repos)",
  "single-repo": "Single repo (framework inside one product repo)",
  custom: "Custom workspace arrangement",
};

const SERVICE_NAMES = {
  jira: "Jira",
  "azure-boards": "Azure Boards",
  "github-issues": "GitHub Issues",
  github: "GitHub",
  "azure-devops": "Azure DevOps",
  confluence: "Confluence",
  "repo-docs": "Repository docs",
  "azure-wiki": "Azure Wiki",
};

const STATUS_TEXT = {
  done: "Delivered",
  in_progress: "In progress",
  waiting_you: "Waiting on you",
  blocked: "Blocked",
  on_hold: "On hold",
  not_started: "Not started",
};

let paused = false;
let timer = null;
let latestState = null;
let selectedRepo = "ALL";
let selectedRoadNode = "";
const openTasks = new Set();
const openDrawers = new Set();

function h(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else if (typeof value === "function" && key.startsWith("on")) {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else {
      node.setAttribute(key, value === true ? "" : String(value));
    }
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function prettyService(raw) {
  return SERVICE_NAMES[raw] || raw || "Not configured";
}

function link(url, label) {
  if (typeof url !== "string" || !/^https?:\/\//i.test(url)) return null;
  return h("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, label);
}

function chip(cls, text) {
  return h("span", { class: "chip " + cls }, text || STATUS_TEXT[cls] || cls);
}

function duration(seconds) {
  if (seconds === null || seconds === undefined) return "";
  if (seconds < 60) return seconds + "s";
  if (seconds < 3600) return Math.round(seconds / 60) + " min";
  if (seconds < 172800) return (seconds / 3600).toFixed(1) + " h";
  return (seconds / 86400).toFixed(1) + " d";
}

function when(iso) {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? String(iso || "") : date.toLocaleString();
}

async function copyText(text, button, defaultLabel) {
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    button.textContent = "Copied ✓";
    setTimeout(() => {
      button.textContent = defaultLabel;
    }, 1600);
  } catch (_err) {
    button.textContent = "Select & copy";
  }
}

function copyPromptBox(promptText) {
  if (!promptText) return null;
  const btn = h("button", { class: "btn btn-sm", type: "button" }, "Copy prompt");
  btn.addEventListener("click", (event) => {
    event.stopPropagation();
    copyText(promptText, btn, "Copy prompt");
  });
  return h("div", { class: "prompt-box" },
    h("code", { class: "prompt-text", title: promptText }, promptText),
    btn
  );
}

function jumpToTask(taskId) {
  openTasks.add(taskId);
  if (latestState) render(latestState);
  const target = document.getElementById("task-" + taskId);
  if (target) {
    target.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

/* 1. Workspace, Services & Active Repository Brief */
function briefSection(state) {
  const setup = state.setup || {};
  const tools = state.tools || {};
  const limits = state.limits || {};
  const repos = state.repos || [];
  const activeNames = state.active_repos || [];

  const isSetupReady = setup.status === "complete" || setup.status === "completed";
  const isSetupInProgress = setup.status === "incomplete" || setup.status === "in_progress";
  const setupTone = isSetupReady
    ? "ok"
    : isSetupInProgress
      ? "warn"
      : setup.prepared
        ? "info"
        : "warn";
  const setupLabel = isSetupReady
    ? "Framework Ready"
    : isSetupInProgress
      ? "Setup in progress" + (setup.next_question ? " · next " + setup.next_question : "")
      : setup.prepared
        ? "Workspace prepared"
        : "Not prepared yet";

  const hooksInstalled = (setup.hooks || []).filter((hk) => hk.installed).length;
  const hooksTotal = (setup.hooks || []).length;
  const missingHooks = (setup.hooks || []).filter((hk) => !hk.installed);
  const invalidMcps = (setup.mcp_configs || []).filter((cfg) => !cfg.valid);

  const trackerVal = tools.issue_tracker
    ? prettyService(tools.issue_tracker) + (tools.project_key ? " · " + tools.project_key : "")
    : "Not configured";
  const gitVal = tools.git_host
    ? prettyService(tools.git_host)
      + (tools.git_org ? " · " + tools.git_org : "")
      + (tools.pr_draft_default ? " (draft PRs)" : " (ready PRs)")
    : "Not configured";
  const docsList = (tools.docs_sources || []).map((d) =>
    prettyService(d.type) + (d.space_key ? " (" + d.space_key + ")" : "")
  );
  const mcpServers = Array.from(
    new Set((setup.mcp_configs || []).flatMap((cfg) => cfg.servers || []))
  );

  // Active repository spotlight
  const activeRepoObjs = activeNames
    .map((name) => repos.find((r) => r.name === name))
    .filter(Boolean);
  const primaryActive = activeRepoObjs[0] || null;

  const wsCard = h("article", { class: "brief-card" },
    h("div", { class: "brief-head" },
      h("h2", {}, "Workspace Setup"),
      chip(setupTone, setupLabel)
    ),
    h("div", { class: "kv-list" },
      h("div", { class: "kv-row" },
        h("span", { class: "kv-key" }, "Folder"),
        h("span", { class: "kv-val" }, state.workspace_name || "—")
      ),
      h("div", { class: "kv-row" },
        h("span", { class: "kv-key" }, "Layout"),
        h("span", { class: "kv-val" }, LAYOUT_DESCRIPTIONS[setup.layout] || setup.layout || "Not chosen yet")
      ),
      h("div", { class: "kv-row" },
        h("span", { class: "kv-key" }, "AI Runtimes"),
        h("span", { class: "kv-val" }, (setup.runtimes || []).join(", ") || "Not recorded")
      ),
      h("div", { class: "kv-row" },
        h("span", { class: "kv-key" }, "Git Hooks"),
        h("span", { class: "kv-val" }, hooksTotal ? hooksInstalled + "/" + hooksTotal + " active" : "None recorded")
      )
    ),
    h("div", { class: "tag-wrap" },
      limits.gate1_required ? chip("ok", "Gate 1: Plan approval") : null,
      limits.gate2_required ? chip("ok", "Gate 2: PR approval") : null,
      limits.protect_default_branch ? chip("ok", "Protected default branch") : null,
      chip("info", "Fix budget: " + (limits.fix_loop_max_attempts || 5) + " tries")
    ),
    missingHooks.length
      ? h("div", { class: "flag" },
          "⚠ Hook shim missing or modified: "
          + missingHooks.map((hk) => (hk.repo ? hk.repo + "/" : "") + hk.hook).join(", "))
      : null
  );

  const servicesCard = h("article", { class: "brief-card" },
    h("div", { class: "brief-head" },
      h("h2", {}, "Connected Services & MCPs"),
      invalidMcps.length
        ? chip("bad", invalidMcps.length + " invalid MCP JSON")
        : (setup.pending_mcps || []).length
          ? chip("warn", setup.pending_mcps.length + " MCP pending")
          : mcpServers.length
            ? chip("ok", mcpServers.length + " MCP configured")
            : chip("warn", "No MCP config")
    ),
    h("div", { class: "kv-list" },
      h("div", { class: "kv-row" },
        h("span", { class: "kv-key" }, "Issue Tracker"),
        h("span", { class: "kv-val" }, trackerVal)
      ),
      h("div", { class: "kv-row" },
        h("span", { class: "kv-key" }, "Git & PR Host"),
        h("span", { class: "kv-val" }, gitVal)
      ),
      h("div", { class: "kv-row" },
        h("span", { class: "kv-key" }, "Documentation"),
        h("span", { class: "kv-val" }, docsList.length ? docsList.join(" · ") : "None configured")
      ),
      h("div", { class: "kv-row" },
        h("span", { class: "kv-key" }, "MCP Servers"),
        h("span", { class: "kv-val" }, mcpServers.length ? mcpServers.join(", ") : "None")
      )
    ),
    (setup.pending_mcps || []).length
      ? h("div", { class: "flag" },
          "Pending MCP sign-in: " + setup.pending_mcps.join(", ") + " (re-run setup to connect)")
      : null,
    invalidMcps.length
      ? h("div", { class: "flag" },
          "⚠ Invalid MCP config JSON: " + invalidMcps.map((cfg) => cfg.file).join(", "))
      : null
  );

  const s = state.summary;
  const activeCard = h("article", { class: "brief-card" + (primaryActive ? " brief-card-active" : "") },
    h("div", { class: "brief-head" },
      h("h2", {}, repos.length > 1 ? "Active Repository (" + repos.length + " registered)" : "Repository & Activity"),
      primaryActive ? h("span", { class: "chip chip-active" }, "Working on now") : chip("info", repos.length + " repo(s)")
    ),
    primaryActive
      ? h("div", { class: "active-spotlight" },
          h("div", { class: "active-repo-name" },
            primaryActive.name,
            activeRepoObjs.length > 1 ? " (+" + (activeRepoObjs.length - 1) + " more active)" : ""
          ),
          h("div", { class: "muted-sm" }, (primaryActive.active_reasons || []).join(" · ")),
          activeRepoObjs.length > 1
            ? h("div", { class: "muted-sm" },
                "Also active: " + activeRepoObjs.slice(1).map((r) => r.name).join(", "))
            : null
        )
      : h("div", { class: "active-spotlight active-spotlight-idle" },
          h("div", { class: "active-repo-name" },
            repos.length ? "All repositories idle on default branch" : "No repositories registered yet"
          ),
          h("div", { class: "muted-sm" },
            repos.length
              ? "Registered: " + repos.map((r) => r.name).join(", ")
              : "Run the setup skill to register your product repository."
          )
        ),
    h("div", { class: "kpi-strip" },
      h("div", { class: "kpi" }, h("b", {}, s.total), h("span", {}, "Total tasks")),
      h("div", { class: "kpi" }, h("b", {}, s.waiting_you), h("span", {}, "Need you")),
      h("div", { class: "kpi" }, h("b", {}, s.in_progress), h("span", {}, "In progress")),
      h("div", { class: "kpi" }, h("b", {}, s.blocked + s.on_hold), h("span", {}, "Paused / blocked")),
      h("div", { class: "kpi" }, h("b", {}, s.done), h("span", {}, "Delivered"))
    )
  );

  return h("div", { class: "brief-grid" }, wsCard, servicesCard, activeCard);
}

/* 2. Interactive Repository & Stage Filter Bar */
function filterBarSection(state) {
  const repos = state.repos || [];
  if (repos.length <= 1 && !selectedRoadNode) return null;

  const repoButtons = [
    h("button", {
      class: "filter-pill",
      type: "button",
      "aria-pressed": String(selectedRepo === "ALL"),
      onClick: () => {
        selectedRepo = "ALL";
        render(latestState);
      },
    }, "All repositories (" + state.tasks.length + ")"),
    ...repos.map((repo) => {
      const count = state.tasks.filter((t) => t.repo === repo.name).length;
      const label = repo.name + (repo.is_active ? " ★ Working on" : "") + " (" + count + ")";
      return h("button", {
        class: "filter-pill",
        type: "button",
        "aria-pressed": String(selectedRepo === repo.name),
        onClick: () => {
          selectedRepo = selectedRepo === repo.name ? "ALL" : repo.name;
          render(latestState);
        },
      }, label);
    }),
  ];

  return h("div", { class: "filter-bar", role: "region", "aria-label": "Dashboard filters" },
    h("div", { class: "filter-group" },
      h("span", { class: "watch-label" }, "Focus repository:"),
      repoButtons
    ),
    selectedRoadNode || selectedRepo !== "ALL"
      ? h("button", {
          class: "btn btn-sm",
          type: "button",
          onClick: () => {
            selectedRepo = "ALL";
            selectedRoadNode = "";
            render(latestState);
          },
        }, "Reset filters")
      : null
  );
}

/* 3. Action-First Needs Your Attention Queue */
function attentionSection(tasks) {
  const items = tasks.filter((t) => ["waiting_you", "blocked", "on_hold"].includes(t.status));
  if (!items.length) {
    return h("div", { class: "all-clear", role: "status" },
      "✓ All clear — no approvals, manual user tests, or blockers are waiting on you right now."
    );
  }

  return h("section", { class: "panel" },
    h("div", { class: "panel-head" },
      h("h2", {}, "Needs Your Attention (" + items.length + ")"),
      h("p", { class: "panel-sub" }, "Click a task ID to inspect its full card, or copy the ready-made prompt into your AI chat.")
    ),
    h("div", { class: "attn-grid" },
      items.map((task) =>
        h("div", { class: "attn-card " + (task.attention_kind || "") },
          h("div", { class: "attn-title-row" },
            h("button", {
              class: "task-jump",
              type: "button",
              onClick: () => jumpToTask(task.id),
            }, task.id),
            chip(task.status, task.waiting_on === "pm" ? "Waiting on PM / PO" : "Action needed from you"),
            task.repo ? chip("info", task.repo) : null,
            task.branch ? h("code", {}, task.branch) : null
          ),
          task.title ? h("div", { class: "task-title" }, task.title) : null,
          h("div", { class: "muted-sm" }, task.next_action || task.status_label),
          task.questions && task.questions.length
            ? h("ol", { class: "attn-questions" }, task.questions.map((q) => h("li", {}, q)))
            : null,
          copyPromptBox(task.suggested_prompt)
        )
      )
    )
  );
}

/* 4. Visual Workflow Road Map (Connected Stepper + Checkpoints + Detours) */
function roadTaskRows(tasks) {
  if (!tasks.length) return null;
  return h("div", { class: "road-task-stack" },
    tasks.map((task) =>
      h("button", {
        class: "road-task-item",
        type: "button",
        title: (task.id + (task.title ? " — " + task.title : "")),
        onClick: (event) => {
          event.stopPropagation();
          jumpToTask(task.id);
        },
      },
        h("span", { class: "road-task-id" }, task.id),
        task.title ? h("span", { class: "road-task-title" }, task.title) : null
      )
    )
  );
}

function toggleRoadFilter(filterKey) {
  selectedRoadNode = selectedRoadNode === filterKey ? "" : filterKey;
  render(latestState);
}

function workflowRoadSection(state, scopedTasks) {
  const setupState = state.setup || {};
  const tasksForNodes = (nodes) =>
    scopedTasks.filter((t) => nodes.includes(t.road_node || t.stage || "plan"));

  const selectedStageObj = ROAD_STAGES
    .flatMap((s) => [s, ...s.detours])
    .find((s) => s.key === selectedRoadNode);

  return h("section", { class: "panel" },
    h("div", { class: "panel-head" },
      h("div", { class: "panel-head-title" },
        h("h2", {}, "The DevOps Road — End-to-End Stage Map"),
        h("p", { class: "panel-sub" },
          selectedStageObj
            ? "Showing tasks at '" + selectedStageObj.title + "' — click that stage again to clear."
            : "Follow the numbered road from Setup to Delivered. Click any stage to filter, or click a ticket to open its card."
        )
      ),
      h("div", { class: "road-legend", "aria-label": "Road legend" },
        h("span", { class: "legend-item" }, h("span", { class: "legend-dot" }), "Agent stage"),
        h("span", { class: "legend-item" }, h("span", { class: "legend-dot gate" }), "Your approval gate"),
        h("span", { class: "legend-item" }, h("span", { class: "legend-dot detour" }), "Detour / pause")
      )
    ),
    h("div", { class: "road-grid" },
      ROAD_STAGES.map((stage) => {
        const stageTasks = tasksForNodes(stage.matchNodes);
        let tone = "";
        let countText = String(stageTasks.length);
        let badgeText = stage.badge;

        if (stage.isSetup) {
          const ready = setupState.status === "complete" || setupState.status === "completed";
          tone = ready ? "tone-done" : setupState.prepared ? "tone-active" : "";
          countText = ready ? "Ready" : (setupState.next_question || "Setup");
          badgeText = ready ? "✓" : "1";
        } else if (stageTasks.length) {
          if (stage.key === "delivered") tone = "tone-done";
          else if (stage.isGate || stageTasks.some((t) => t.status === "waiting_you")) tone = "tone-waiting";
          else tone = "tone-active";
        }

        const isSelected = selectedRoadNode === stage.key;

        return h("div", { class: "road-col " + tone },
          h("div", { class: "road-marker-bar" },
            h("span", { class: "road-badge" + (stage.isGate ? " is-gate" : "") }, badgeText),
            h("span", { class: "road-role" + (stage.isGate ? " is-gate" : "") }, stage.role)
          ),
          h("div", {
            class: [
              "road-card",
              stage.isGate ? "is-gate" : "",
              tone,
              isSelected ? "is-selected" : "",
            ].filter(Boolean).join(" "),
            role: stage.isSetup ? null : "button",
            tabindex: stage.isSetup ? null : "0",
            "aria-pressed": stage.isSetup ? null : String(isSelected),
            onClick: stage.isSetup ? null : () => toggleRoadFilter(stage.key),
            onKeydown: stage.isSetup ? null : (e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                toggleRoadFilter(stage.key);
              }
            },
          },
            h("div", { class: "road-card-head" },
              h("span", { class: "road-card-title" }, stage.title),
              h("span", { class: "road-count" }, countText)
            ),
            h("div", { class: "road-card-desc" }, stage.desc),
            stage.isSetup
              ? h("div", { class: "muted-sm" },
                  (setupState.status === "complete" || setupState.status === "completed")
                    ? ((state.repos || []).length + " repo(s) · layout: " + (setupState.layout || "configured"))
                    : "Run the setup skill to complete workspace configuration."
                )
              : roadTaskRows(stageTasks)
          ),
          stage.detours.length
            ? h("div", { class: "detour-branch" },
                stage.detours.map((detour) => {
                  const dTasks = tasksForNodes(detour.matchNodes);
                  const dSelected = selectedRoadNode === detour.key;
                  const dTone = dTasks.length ? detour.tone : "";
                  return h("div", {
                    class: ["detour-card", dTone, dSelected ? "is-selected" : ""].filter(Boolean).join(" "),
                    role: "button",
                    tabindex: "0",
                    "aria-pressed": String(dSelected),
                    onClick: () => toggleRoadFilter(detour.key),
                    onKeydown: (e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        toggleRoadFilter(detour.key);
                      }
                    },
                  },
                    h("div", { class: "road-card-head" },
                      h("span", { class: "road-card-title" }, detour.title),
                      h("span", { class: "road-count" }, String(dTasks.length))
                    ),
                    h("div", { class: "road-card-desc" }, detour.desc),
                    roadTaskRows(dTasks)
                  );
                })
              )
            : null
        );
      })
    )
  );
}

/* 5. Visual Workspace & Git Worktree Tree */
function worktreeTreeSection(state) {
  const allRepos = state.repos || [];
  const repos = selectedRepo === "ALL"
    ? allRepos
    : allRepos.filter((r) => r.name === selectedRepo);

  const setup = state.setup || {};
  return h("section", { class: "panel" },
    h("div", { class: "panel-head" },
      h("h2", {}, "Workspace & Git Worktree Map"),
      h("p", { class: "panel-sub" },
        "How your watched workspace folder connects to registered repositories, checked-out branches, linked Git worktrees, and tasks."
      )
    ),
    h("div", { class: "tree-root" },
      h("div", { class: "tree-ws-box" },
        h("b", {}, state.workspace_name || "Workspace"),
        h("code", { class: "path-code" }, state.workspace_path || ""),
        setup.layout ? chip("info", "layout: " + setup.layout) : null
      ),
      repos.length
        ? h("ul", { class: "tree-children" },
            repos.map((repo) => repoTreeNode(repo, state.tasks || []))
          )
        : h("div", { class: "empty-state" },
            "No repositories registered in config/repos.yaml yet. Run the setup skill to add your product repo(s)."
          )
    )
  );
}

function repoTreeNode(repo, allTasks) {
  const repoTasks = allTasks.filter((t) => t.repo === repo.name);
  const worktrees = (repo.worktree_details && repo.worktree_details.length)
    ? repo.worktree_details
    : repo.exists
      ? [{ path: repo.path, name: repo.name, branch: repo.branch || "unknown", head: "", is_main: true }]
      : [];

  const shownBranches = new Set(worktrees.map((wt) => wt.branch).filter(Boolean));
  const extraTaskBranches = [];
  for (const task of repoTasks) {
    if (task.branch && !shownBranches.has(task.branch)) {
      shownBranches.add(task.branch);
      extraTaskBranches.push(task.branch);
    }
  }
  const unbranchedTasks = repoTasks.filter((t) => !t.branch);

  return h("li", { class: "tree-item" },
    h("div", { class: "tree-node-card" + (repo.is_active ? " is-active-repo" : "") },
      h("div", { class: "attn-title-row" },
        h("b", {}, repo.name),
        h("code", {}, repo.path),
        repo.is_active ? h("span", { class: "chip chip-active" }, "★ Working on now") : null,
        repo.default_branch ? chip("info", "default: " + repo.default_branch) : null,
        !repo.exists
          ? chip("bad", "folder / Git repo not found")
          : repo.dirty_files
            ? chip("warn", repo.dirty_files + " uncommitted file(s)")
            : chip("ok", "working tree clean"),
        repo.worktrees > 0 ? chip("info", repo.worktrees + " linked worktree(s)") : null
      ),
      repo.resolved_path ? h("div", { class: "muted-sm" }, "Path: ", h("code", { class: "path-code" }, repo.resolved_path)) : null
    ),
    (worktrees.length || extraTaskBranches.length || unbranchedTasks.length)
      ? h("ul", { class: "tree-children" },
          worktrees.map((wt) => {
            const attached = repoTasks.filter((t) => t.branch && t.branch === wt.branch);
            return h("li", { class: "tree-item" },
              h("div", { class: "tree-branch-row" },
                chip(wt.is_main ? "ok" : "info", wt.is_main ? "Primary checkout" : "Linked worktree"),
                h("code", {}, wt.branch || "detached"),
                !wt.is_main ? h("code", { class: "path-code", title: wt.path }, wt.name || wt.path) : null,
                wt.branch && wt.branch === repo.default_branch ? chip("done", "default branch") : null,
                attached.map((t) => [
                  h("button", { class: "task-jump", type: "button", onClick: () => jumpToTask(t.id) }, t.id),
                  chip(t.status),
                  t.pr_url ? link(t.pr_url, "PR ↗") : null,
                ])
              )
            );
          }),
          extraTaskBranches.map((branchName) => {
            const attached = repoTasks.filter((t) => t.branch === branchName);
            const allDone = attached.every((t) => t.status === "done");
            return h("li", { class: "tree-item" },
              h("div", { class: "tree-branch-row" },
                chip(allDone ? "done" : "warn", allDone ? "Delivered branch" : "Planned task branch"),
                h("code", {}, branchName),
                attached.map((t) => [
                  h("button", { class: "task-jump", type: "button", onClick: () => jumpToTask(t.id) }, t.id),
                  chip(t.status),
                  t.pr_url ? link(t.pr_url, "PR ↗") : null,
                ])
              )
            );
          }),
          unbranchedTasks.length
            ? h("li", { class: "tree-item" },
                h("div", { class: "tree-branch-row" },
                  chip("warn", "No branch yet (planning / on hold)"),
                  unbranchedTasks.map((t) => [
                    h("button", { class: "task-jump", type: "button", onClick: () => jumpToTask(t.id) }, t.id),
                    chip(t.status),
                  ])
                )
              )
            : null
        )
      : null
  );
}

/* 6. User-Friendly Task Journey Cards */
function miniRoad(task) {
  return h("ol", { class: "mini-road", "aria-label": "Task progress steps" },
    MINI_STAGES.map(([_key, label], index) => {
      let cls = "";
      if (task.status === "done" || index < task.stage_index) cls = "done";
      else if (index === task.stage_index && task.status !== "not_started") cls = "current " + task.status;
      const prefix = cls === "done" ? "✓ " : cls.startsWith("current") ? "● " : "";
      return h("li", { class: cls }, prefix + label);
    })
  );
}

function checkList(items) {
  if (!items.length) return h("p", { class: "muted-sm" }, "None configured.");
  return h("ul", { class: "checks" },
    items.map((item) =>
      h("li", {},
        h("span", { class: "mark " + (item.ok ? "ok" : "bad") }, item.ok ? "✓" : "✗"),
        item.name
      )
    )
  );
}

function meterBox(title, current, total, toneClass, helperText) {
  const safeTotal = total > 0 ? total : 1;
  const safeVal = Math.min(Math.max(current, 0), safeTotal);
  return h("div", { class: "meter-box" },
    h("div", { class: "meter-head" },
      h("span", {}, title),
      h("span", {}, total > 0 ? current + " / " + total : "—")
    ),
    h("progress", { class: toneClass || "", value: total > 0 ? safeVal : 0, max: safeTotal }),
    helperText ? h("span", { class: "muted-sm" }, helperText) : null
  );
}

function sessionChip(taskId, activeSession) {
  if (!activeSession) return null;
  if (activeSession.active_task === taskId) {
    return h("span", { class: "chip chip-active" }, "★ Active task");
  }
  if ((activeSession.parallel_tasks || []).includes(taskId)) {
    return chip("info", "Parallel task");
  }
  if ((activeSession.parked_tasks || []).includes(taskId)) {
    return chip("warn", "Parked");
  }
  return null;
}

function taskCard(task, activeSession) {
  const req = task.evidence.required || [];
  const reqPassed = req.filter((e) => e.ok).length;
  const ac = task.acceptance.context || { checked: 0, total: 0 };
  const table = task.acceptance.evidence_table || { pass: 0, fail: 0, pending: 0 };
  const fixLog = task.fix_loop.entries || [];
  const fixBypassed = Boolean(task.fix_loop.bypassed);

  const details = h("details", {
    id: "task-" + task.id,
    class: "task-card",
    open: openTasks.has(task.id),
  },
    h("summary", {},
      h("div", { class: "task-top" },
        h("div", { class: "task-title-group" },
          h("span", { class: "task-id-badge" }, task.id),
          task.title ? h("span", { class: "task-title" }, task.title) : null,
          sessionChip(task.id, activeSession),
          chip(task.status),
          task.repo ? chip("info", task.repo) : null,
          task.branch ? h("code", {}, task.branch) : null
        ),
        h("div", { class: "tag-wrap" },
          task.tracker_url ? link(task.tracker_url, "Ticket ↗") : null,
          task.pr_url ? link(task.pr_url, "Pull Request ↗") : null,
          task.head_commit_sha ? h("code", { class: "muted-sm" }, "@" + task.head_commit_sha.slice(0, 8)) : null
        )
      ),
      miniRoad(task),
      h("div", { class: "next-step-bar" },
        h("span", {}, h("b", {}, "Next step: "), task.next_action || task.status_label),
        task.last_activity ? h("span", { class: "muted-sm" }, "Updated " + when(task.last_activity)) : null
      )
    ),
    h("div", { class: "task-body" },
      copyPromptBox(task.suggested_prompt),
      h("div", { class: "meter-grid" },
        meterBox(
          "Required Evidence",
          reqPassed,
          req.length,
          req.length && reqPassed === req.length ? "meter-ok" : "",
          task.evidence.missing.length ? "Missing: " + task.evidence.missing.join(", ") : "All required checks recorded"
        ),
        meterBox(
          "Acceptance Criteria",
          ac.checked,
          ac.total,
          ac.total && ac.checked === ac.total ? "meter-ok" : "",
          (table.pass + table.fail + table.pending)
            ? "Evidence map: " + table.pass + " pass, " + table.fail + " fail, " + table.pending + " pending"
            : ac.total ? "From context.md checklist" : "No checklist items yet"
        ),
        meterBox(
          "Fix-Loop Budget Used",
          task.fix_loop.attempts,
          task.fix_loop.max,
          task.fix_loop.attempts >= task.fix_loop.max && !fixBypassed ? "meter-bad" : "",
          fixBypassed
            ? "Attempt cap bypassed with your approval (" + task.fix_loop.attempts + " attempt(s) logged)"
            : task.fix_loop.attempts >= task.fix_loop.max
              ? "Retry limit reached — waiting for your guidance"
              : (task.fix_loop.max - task.fix_loop.attempts) + " automated retry attempt(s) remaining"
        )
      ),
      h("div", { class: "detail-cols" },
        h("div", {},
          h("h3", {}, "Road Ahead (Left to Do)"),
          task.remaining.length
            ? h("ul", { class: "checks" }, task.remaining.map((r) => h("li", {}, "• " + r)))
            : h("p", { class: "muted-sm" }, "✓ Nothing left — task delivered."),
          task.questions && task.questions.length
            ? [
                h("h3", {}, "Open Questions"),
                h("ol", { class: "attn-questions" }, task.questions.map((q) => h("li", {}, q))),
              ]
            : null,
          h("h3", {}, "Approval Gates & Manual Check"),
          h("ul", { class: "checks" },
            h("li", {},
              h("span", { class: "mark " + (task.gate1.approved ? "ok" : "bad") }, task.gate1.approved ? "✓" : "✗"),
              "Approval Gate 1 (Plan)" + (task.gate1.approved && task.gate1.by ? " — approved by " + task.gate1.by : "")
            ),
            h("li", {},
              h("span", { class: "mark " + (task.gate2.approved ? "ok" : "bad") }, task.gate2.approved ? "✓" : "✗"),
              "Approval Gate 2 (PR)" + (task.gate2.approved && task.gate2.by ? " — approved by " + task.gate2.by : "")
            ),
            h("li", {},
              h("span", {
                class: "mark " + (!task.user_testing.required || task.user_testing.status === "PASSED" ? "ok" : "bad"),
              }, !task.user_testing.required || task.user_testing.status === "PASSED" ? "✓" : "✗"),
              task.user_testing.required
                ? "Manual user testing: " + (task.user_testing.status || "PENDING")
                : "Manual user testing not required"
            )
          )
        ),
        h("div", {},
          h("h3", {}, "Required Validation Evidence"),
          checkList(req),
          task.evidence.optional.length
            ? [h("h3", {}, "Optional Evidence"), checkList(task.evidence.optional)]
            : null,
          task.worktree_path
            ? h("p", { class: "muted-sm" }, "Worktree path: ", h("code", {}, task.worktree_path))
            : null
        )
      ),
      task.flags.length
        ? h("div", {},
            h("h3", {}, "Health & Consistency Flags"),
            task.flags.map((f) => h("div", { class: "flag" }, "⚠ " + f.text))
          )
        : null,
      (task.timeline.length || task.audit.length || fixLog.length)
        ? historyDrawer(task)
        : null
    )
  );

  details.addEventListener("toggle", () => {
    if (details.open) openTasks.add(task.id);
    else openTasks.delete(task.id);
  });
  return details;
}

function historyDrawer(task) {
  const drawerKey = "hist-" + task.id;
  const fixLog = task.fix_loop.entries || [];
  const drawer = h("details", {
    class: "history-drawer",
    open: openDrawers.has(drawerKey),
  },
    h("summary", {},
      "Timeline, Fix Log & Approval Audit Trail ("
      + task.timeline.length + " milestone(s), "
      + fixLog.length + " fix attempt(s), "
      + task.audit.length + " log row(s))"
    ),
    fixLog.length
      ? h("div", { class: "table-wrap" },
          h("table", {},
            h("thead", {}, h("tr", {}, h("th", {}, "Attempt"), h("th", {}, "Failure"), h("th", {}, "Root Cause"), h("th", {}, "Fix Applied"), h("th", {}, "Re-test"))),
            h("tbody", {},
              fixLog.map((row) =>
                h("tr", {},
                  h("td", {}, row.attempt),
                  h("td", {}, row.failure),
                  h("td", {}, row.cause),
                  h("td", {}, row.fix),
                  h("td", {}, row.retest)
                )
              )
            )
          )
        )
      : null,
    task.timeline.length
      ? h("div", { class: "table-wrap" },
          h("table", {},
            h("thead", {}, h("tr", {}, h("th", {}, "When"), h("th", {}, "Milestone"), h("th", {}, "Elapsed"))),
            h("tbody", {},
              task.timeline.map((e) =>
                h("tr", {},
                  h("td", {}, when(e.when)),
                  h("td", {}, e.event),
                  h("td", {}, duration(e.since_previous_seconds) || "—")
                )
              )
            )
          )
        )
      : null,
    task.audit.length
      ? h("div", { class: "table-wrap" },
          h("table", {},
            h("thead", {}, h("tr", {}, h("th", {}, "Timestamp"), h("th", {}, "Event"), h("th", {}, "Actor"), h("th", {}, "Notes"))),
            h("tbody", {},
              task.audit.map((a) =>
                h("tr", {}, h("td", {}, a.timestamp), h("td", {}, a.event), h("td", {}, a.actor), h("td", {}, a.notes))
              )
            )
          )
        )
      : null
  );
  drawer.addEventListener("toggle", () => {
    if (drawer.open) openDrawers.add(drawerKey);
    else openDrawers.delete(drawerKey);
  });
  return drawer;
}

function tasksSection(tasks, activeSession) {
  return h("section", { class: "panel" },
    h("div", { class: "panel-head" },
      h("h2", {}, "Task Journeys (" + tasks.length + ")"),
      h("p", { class: "panel-sub" }, "Click any task card to inspect evidence progress bars, remaining steps, and its audit trail.")
    ),
    tasks.length
      ? h("div", { class: "tasks-list" }, tasks.map((t) => taskCard(t, activeSession)))
      : h("div", { class: "empty-state" },
          selectedRepo !== "ALL" || selectedRoadNode
            ? "No tasks match the active filter."
            : "No tasks recorded yet. Start your first ticket in Claude Code or Copilot Chat with: Use orchestration to work on <TASK-ID>"
        )
  );
}

function flagsSection(state, tasks) {
  const visibleIds = new Set(tasks.map((t) => t.id));
  const flags = (state.flags || [])
    .filter((f) => selectedRepo === "ALL" || visibleIds.has(f.task_id))
    .map((f) => f.task_id + ": " + f.text)
    .concat(state.warnings || []);
  if (!flags.length) return null;
  return h("section", { class: "panel" },
    h("div", { class: "panel-head" },
      h("h2", {}, "Stale & Consistency Alerts (" + flags.length + ")"),
      h("p", { class: "panel-sub" }, "Read-only diagnostics detected from task files and timestamps.")
    ),
    h("div", { class: "tasks-list" }, flags.map((text) => h("div", { class: "flag" }, "⚠ " + text)))
  );
}

function render(state) {
  latestState = state;
  const wsPath = state.workspace_path || state.workspace_name || "";
  document.getElementById("workspace-path").textContent = wsPath;
  document.getElementById("updated").textContent = "Updated " + when(state.generated_at);

  const repoNames = new Set((state.repos || []).map((r) => r.name));
  if (selectedRepo !== "ALL" && !repoNames.has(selectedRepo)) {
    selectedRepo = "ALL";
  }

  const repoScopedTasks = selectedRepo === "ALL"
    ? (state.tasks || [])
    : (state.tasks || []).filter((t) => t.repo === selectedRepo);

  const matchedStage = selectedRoadNode
    ? ROAD_STAGES.flatMap((s) => [s, ...s.detours]).find((s) => s.key === selectedRoadNode)
    : null;
  const allowedNodes = matchedStage ? matchedStage.matchNodes : null;
  const fullyFilteredTasks = allowedNodes
    ? repoScopedTasks.filter((t) => allowedNodes.includes(t.road_node || t.stage || "plan"))
    : repoScopedTasks;

  document.getElementById("app").replaceChildren(
    briefSection(state),
    filterBarSection(state),
    attentionSection(repoScopedTasks),
    workflowRoadSection(state, repoScopedTasks),
    worktreeTreeSection(state),
    tasksSection(fullyFilteredTasks, state.active_session),
    flagsSection(state, fullyFilteredTasks)
  );
}

async function load() {
  const banner = document.getElementById("banner");
  try {
    const response = await fetch("/api/state", { cache: "no-store" });
    if (!response.ok) throw new Error("HTTP " + response.status);
    render(await response.json());
    banner.hidden = true;
  } catch (error) {
    banner.textContent = "Cannot reach the local dashboard server (" + error.message + "). Is serve.py still running?";
    banner.hidden = false;
  }
}

function schedule() {
  clearInterval(timer);
  if (!paused) timer = setInterval(load, REFRESH_MS);
}

document.getElementById("copy-path").addEventListener("click", (event) => {
  const text = latestState ? (latestState.workspace_path || latestState.workspace_name) : "";
  copyText(text, event.currentTarget, "Copy path");
});

document.getElementById("refresh").addEventListener("click", load);
document.getElementById("pause").addEventListener("click", (event) => {
  paused = !paused;
  const pill = document.getElementById("live-pill");
  event.currentTarget.textContent = paused ? "Resume" : "Pause";
  event.currentTarget.setAttribute("aria-pressed", String(paused));
  pill.textContent = paused ? "Paused" : "Live · 5s";
  pill.className = paused ? "pill pill-paused" : "pill pill-live";
  schedule();
});

load();
schedule();
