"use strict";

const $ = (id) => document.getElementById(id);
const number = new Intl.NumberFormat("en-US");
const state = {
  list: null, page: 1, view: "all", listRequest: 0, problemRequest: 0,
  problem: null, solved: new Set(), solvedRevision: 0,
  coach: null, tab: "statement", pendingAction: null,
  reviews: new Map(), reviewing: new Set(), saving: false,
};

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

async function request(path, body) {
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The practice room couldn’t complete the request.");
  return data;
}

function readLocal(kind, id) {
  try {
    return localStorage.getItem(`astral-coder:${kind}:${id}`) || "";
  } catch {
    return "";
  }
}

function writeLocal(kind, id, text) {
  try {
    localStorage.setItem(`astral-coder:${kind}:${id}`, text);
  } catch {
    $("workspace-status").textContent = "Browser storage is unavailable. Keep a copy of your text.";
  }
}

function libraryParams() {
  return new URLSearchParams({
    q: $("search").value.trim(), rating: $("rating").value, page: String(state.page), view: state.view,
  });
}

function renderLibrary() {
  const list = $("problem-list");
  list.replaceChildren();
  const data = state.list;
  if (!data) return;
  for (const problem of data.problems) {
    const button = element("button", "problem-row");
    button.type = "button";
    button.dataset.problem = problem.id;
    button.setAttribute("aria-current", String(problem.id === state.problem?.id));
    const title = element("span");
    title.append(element("span", "row-title", problem.title), element("span", "row-id", problem.id));
    const meta = element("span", "row-meta");
    if (state.solved.has(problem.id)) {
      const tick = element("span", "row-solved", "✓");
      tick.setAttribute("aria-label", "Solved");
      meta.append(tick);
    }
    if (problem.rating) meta.append(element("span", "badge row-rating", problem.rating));
    button.append(title, meta);
    button.addEventListener("click", () => {
      selectProblem(problem.id, { metadata: problem });
      if (matchMedia("(max-width: 620px)").matches) $("page-title").scrollIntoView();
    });
    list.append(button);
  }
  if (!data.count) {
    const text = state.view === "solved" && !state.solved.size ?
      "Problems you mark as solved will appear here." : "No problems match these filters.";
    list.append(element("p", "empty-list", text));
  }
  const start = data.offset + 1;
  const end = start + data.problems.length - 1;
  $("list-count").textContent = data.count ? `${number.format(start)}–${number.format(end)} of ${number.format(data.count)}` : "0 problems";
  $("catalog-size").textContent = `${number.format(data.total)} Codeforces problems`;
  $("previous").disabled = data.page <= 1;
  $("next").disabled = data.page >= data.pages;
  $("shuffle").disabled = data.count === 0;
}

async function loadLibrary() {
  const token = ++state.listRequest;
  const solvedRevision = state.solvedRevision;
  $("problem-list").setAttribute("aria-busy", "true");
  try {
    const data = await request(`/api/catalog?${libraryParams()}`);
    if (token !== state.listRequest) return;
    state.list = data;
    state.page = data.page;
    if (solvedRevision === state.solvedRevision) state.solved = new Set(data.solved);
    renderLibrary();
    renderSolved();
  } catch (error) {
    if (token === state.listRequest) {
      $("list-count").textContent = "Library unavailable";
      $("workspace-status").textContent = error.message;
    }
  } finally {
    if (token === state.listRequest) $("problem-list").setAttribute("aria-busy", "false");
  }
}

function setView(view) {
  state.page = 1;
  state.view = view;
  $("view-all").setAttribute("aria-pressed", String(view === "all"));
  $("view-solved").setAttribute("aria-pressed", String(view === "solved"));
  loadLibrary();
}

function withPastedStatement(problem) {
  const pasted = readLocal("statement", problem.id);
  return pasted && !problem.statement ?
    { ...problem, statement: pasted, source: "pasted", notice: "" } : problem;
}

async function selectProblem(reference, { metadata, refresh = false } = {}) {
  const token = ++state.problemRequest;
  const keepDraft = refresh || metadata?.id === state.problem?.id;
  const previous = state.problem;
  if (!refresh) state.tab = "statement";
  $("workspace-status").textContent = "";
  if (metadata) {
    state.problem = withPastedStatement({ ...metadata, source: "loading" });
    if (!keepDraft) $("approach").value = readLocal("draft", metadata.id);
    renderProblem();
  }
  try {
    const params = new URLSearchParams({ id: reference, refresh: refresh ? "1" : "0" });
    const problem = await request(`/api/problem?${params}`);
    if (token !== state.problemRequest) return false;
    state.problem = withPastedStatement(problem);
    if (!keepDraft && !metadata && previous?.id !== problem.id) {
      $("approach").value = readLocal("draft", problem.id);
    }
    renderProblem();
    return true;
  } catch (error) {
    if (token !== state.problemRequest) return false;
    if (!metadata) throw error;
    state.problem = withPastedStatement({ ...metadata, source: "unavailable", notice: error.message });
    renderProblem();
    return true;
  }
}

function addInline(container, text) {
  const parts = text.split(/(\$\$[^$]+\$\$|\$[^$\n]+\$|`[^`\n]+`)/g);
  const symbols = new Map([
    ["\\le", "≤"], ["\\leq", "≤"], ["\\ge", "≥"], ["\\geq", "≥"], ["\\cdot", "·"],
    ["\\times", "×"], ["\\neq", "≠"], ["\\in", "∈"], ["\\ldots", "…"], ["\\dots", "…"],
  ]);
  for (const [index, part] of parts.entries()) {
    if (index % 2 === 0) {
      container.append(part);
    } else {
      const readable = part.replace(/^(\$\$?|\`)|(\$\$?|\`)$/g, "")
        .replace(/\\text(?:tt|bf)?\{([^{}]+)\}/g, "$1")
        .replace(/\\[A-Za-z]+/g, (name) => symbols.get(name) || name);
      container.append(element("code", "", readable));
    }
  }
}

function addParagraphs(target, text) {
  for (const paragraph of String(text || "").trim().split(/\n\s*\n/).filter(Boolean)) {
    const node = element("p");
    addInline(node, paragraph);
    target.append(node);
  }
}

function textButton(text, handler) {
  const button = element("button", "text-button", text);
  button.type = "button";
  button.addEventListener("click", handler);
  return button;
}

function renderProblem() {
  const problem = state.problem;
  if (!problem) return;
  const statement = $("statement-panel");
  const examples = $("examples-panel");
  const samples = problem.samples || [];
  $("problem-title").textContent = problem.title;
  $("problem-id").textContent = problem.id;
  $("problem-rating").hidden = !problem.rating;
  $("problem-rating").textContent = problem.rating || "";
  $("source-link").href = problem.url;
  $("example-count").textContent = samples.length;
  $("tab-examples").disabled = samples.length === 0;
  if (!samples.length) state.tab = "statement";
  $("limits").replaceChildren();
  if (problem.time_limit) $("limits").append(element("span", "time", problem.time_limit.replace(/^time limit per test\s*/i, "")));
  if (problem.memory_limit) $("limits").append(element("span", "memory", problem.memory_limit.replace(/^memory limit per test\s*/i, "").replace(/megabytes/i, "MB")));
  statement.replaceChildren();
  examples.replaceChildren();
  if (problem.notice) statement.append(element("p", "statement-notice", problem.notice));
  const body = element("div", "statement-body");
  if (problem.statement) {
    addParagraphs(body, problem.statement);
    for (const [label, text] of [["Input", problem.input_spec], ["Output", problem.output_spec]]) {
      if (text) {
        body.append(element("h3", "", label));
        addParagraphs(body, text);
      }
    }
  } else {
    body.append(element("p", "", problem.source === "loading" ?
      "Loading statement from Codeforces…" : "Open the original problem or paste its statement here."));
  }
  statement.append(body);
  for (const [index, sample] of samples.entries()) {
    const example = element("div", "example");
    example.append(element("h3", "", `Example ${index + 1}`));
    const pair = element("div", "example-grid");
    for (const [label, text] of [["Input", sample.input], ["Output", sample.output]]) {
      const block = element("div");
      block.append(element("span", "", label), element("pre", "", text.trimEnd()));
      pair.append(block);
    }
    example.append(pair);
    examples.append(example);
  }
  if (problem.note) {
    const note = element("div", "statement-body");
    note.append(element("h3", "", "Note"));
    addParagraphs(note, problem.note);
    examples.append(note);
  }
  const actions = $("statement-actions");
  actions.replaceChildren();
  if (problem.source === "preview") {
    actions.append(textButton("Load full statement ↗", refreshStatement));
  } else if (problem.source === "unavailable" || problem.source === "pasted") {
    actions.append(textButton(problem.source === "pasted" ? "Edit pasted statement" : "Paste statement", openPaste),
      textButton("Retry fetch", refreshStatement));
  }
  renderTab();
  renderSolved();
  for (const row of $("problem-list").querySelectorAll(".problem-row")) {
    row.setAttribute("aria-current", String(row.dataset.problem === problem.id));
  }
  renderDraft();
  renderFeedback();
}

function renderTab() {
  const examples = state.tab === "examples";
  $("tab-statement").setAttribute("aria-pressed", String(!examples));
  $("tab-examples").setAttribute("aria-pressed", String(examples));
  $("statement-panel").hidden = examples;
  $("examples-panel").hidden = !examples;
}

function renderDraft() {
  $("approach").setCustomValidity("");
  $("character-count").textContent = `${$("approach").value.length} / 6000`;
  const working = state.reviewing.has(state.problem?.id);
  const hasStatement = Boolean(state.problem?.statement);
  $("review").disabled = !hasStatement || working;
  $("hint").disabled = !hasStatement || working;
  $("solution").disabled = !hasStatement || working;
}

function renderSolved() {
  const done = state.solved.has(state.problem?.id);
  $("solved-count").textContent = state.solved.size;
  $("mark-label").textContent = done ? "Solved" : "Mark solved";
  $("mark-solved").setAttribute("aria-pressed", String(done));
  $("mark-solved").disabled = !state.problem || state.saving;
  $("mark-solved").title = done ? "Remove solved status" : "Mark as solved";
}

async function refreshStatement(event) {
  const button = event.currentTarget;
  button.disabled = true;
  button.textContent = "Fetching statement…";
  try {
    await selectProblem(state.problem.id, { refresh: true });
  } catch (error) {
    $("workspace-status").textContent = error.message;
    button.textContent = "Retry fetch";
    button.disabled = false;
  }
}

function openPaste() {
  $("pasted-statement").value = readLocal("statement", state.problem.id);
  $("paste-dialog").showModal();
}

function renderFeedback() {
  const id = state.problem?.id;
  const response = state.reviews.get(id);
  const display = $("feedback");
  display.replaceChildren();
  display.hidden = !response && !state.reviewing.has(id);
  if (state.reviewing.has(id)) {
    display.append(element("p", "", "The coach is working on your request…"));
    return;
  }
  if (!response) return;
  if (response.error) {
    display.append(element("h3", "", "Coach unavailable"), element("p", "", response.error));
    display.append(textButton("Open coach setup", () => openCoach(response.action, response.approach)));
    return;
  }
  const [first, ...rest] = response.answer.split("\n");
  const stance = first.trim().replace(/^[#*\s]+|[*:.\s]+$/g, "");
  const isReview = ["review", "explain"].includes(response.action);
  const namedStance = /^(Correct & Complete|Correct but Incomplete|Wrong|Implementation Check)$/i.test(stance);
  const label = { hint: "Hint", solution: "Solution", review: "Coach feedback", explain: "Coach feedback" };
  display.append(element("h3", "", isReview && namedStance ? stance : label[response.action]));
  const text = isReview && namedStance ? rest.join("\n") : response.answer;
  for (const [index, part] of text.split(/```[^\n]*\n([\s\S]*?)```/g).entries()) {
    if (index % 2) display.append(element("pre", "", part.trimEnd()));
    else addParagraphs(display, part.replace(/^#{1,4}\s+|\*\*/gm, ""));
  }
  if (/^wrong$/i.test(stance) && response.action === "review") {
    display.append(textButton("Explain why", () => runCoach("explain", response.approach)));
  }
}

function openCoach(action = null, approach = "") {
  state.pendingAction = action ? { action, approach } : null;
  $("coach-dialog-status").textContent = state.coach?.provider ?
    `Configured to use ${state.coach.provider} with ${state.coach.model}.` : "No model is configured for this session.";
  $("copy-coach-row").hidden = !action;
  $("copy-fallback").hidden = true;
  $("coach-dialog-error").textContent = "";
  $("coach-dialog").showModal();
}

function coachPayload(action, approach) {
  const p = state.problem;
  const parts = [p.statement];
  for (const [label, text] of [["Time limit", p.time_limit], ["Memory limit", p.memory_limit],
    ["Input", p.input_spec], ["Output", p.output_spec], ["Note", p.note]]) {
    if (text) parts.push(`${label}\n${text}`);
  }
  for (const [index, sample] of (p.samples || []).entries()) {
    parts.push(`Sample ${index + 1}\nInput\n${sample.input}\nOutput\n${sample.output}`);
  }
  return { action, problem: p.id, title: p.title, statement: parts.join("\n\n"), approach };
}

async function runCoach(action, approach = $("approach").value.trim()) {
  if (!state.problem?.statement || state.reviewing.has(state.problem.id)) return;
  if (["review", "explain"].includes(action) && !approach) {
    $("approach").setCustomValidity("Describe your approach first.");
    $("approach").reportValidity();
    return;
  }
  if (!state.coach?.provider) {
    openCoach(action, approach);
    return;
  }
  const id = state.problem.id;
  const payload = coachPayload(action, approach);
  state.reviewing.add(id);
  renderDraft();
  renderFeedback();
  try {
    const { answer } = await request("/api/coach", payload);
    state.reviews.set(id, { action, approach, answer });
  } catch (error) {
    state.reviews.set(id, { action, approach, error: error.message });
  } finally {
    state.reviewing.delete(id);
    if (state.problem.id === id) {
      renderDraft();
      renderFeedback();
    }
  }
}

$("search").addEventListener("input", () => {
  state.page = 1;
  loadLibrary();
});
$("rating").addEventListener("change", () => {
  state.page = 1;
  loadLibrary();
});
$("view-all").addEventListener("click", () => setView("all"));
$("view-solved").addEventListener("click", () => setView("solved"));
$("open-solved").addEventListener("click", () => {
  setView("solved");
  if (matchMedia("(max-width: 620px)").matches) $("library-title").scrollIntoView();
});
$("previous").addEventListener("click", () => {
  state.page -= 1;
  loadLibrary();
});
$("next").addEventListener("click", () => {
  state.page += 1;
  loadLibrary();
});
$("shuffle").addEventListener("click", async () => {
  const params = libraryParams();
  params.set("shuffle", "1");
  params.set("exclude", state.problem?.id || "");
  try {
    const { problems: [problem] } = await request(`/api/catalog?${params}`);
    if (problem) selectProblem(problem.id, { metadata: problem });
    if (problem && matchMedia("(max-width: 620px)").matches) $("page-title").scrollIntoView();
  } catch (error) {
    $("workspace-status").textContent = error.message;
  }
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "/" || event.altKey || event.ctrlKey || event.metaKey ||
      event.target.matches("input, textarea, select, [contenteditable]") || document.querySelector("dialog[open]")) return;
  event.preventDefault();
  $("search").focus();
});

$("tab-statement").addEventListener("click", () => { state.tab = "statement"; renderTab(); });
$("tab-examples").addEventListener("click", () => { state.tab = "examples"; renderTab(); });
$("mark-solved").addEventListener("click", async () => {
  if (!state.problem || state.saving) return;
  const id = state.problem.id;
  const done = !state.solved.has(id);
  state.saving = true;
  renderSolved();
  try {
    const { solved } = await request("/api/solved", { id, done });
    state.solvedRevision++;
    state.solved = new Set(solved);
    $("workspace-status").textContent = done ? `${id} marked as solved.` : `${id} removed from solved problems.`;
    loadLibrary();
  } catch (error) {
    $("workspace-status").textContent = error.message;
  } finally {
    state.saving = false;
    renderSolved();
  }
});
$("open-link").addEventListener("click", () => {
  $("reference").value = "";
  $("link-error").textContent = "";
  $("link-dialog").showModal();
});
$("link-form").addEventListener("submit", async (event) => {
  if (event.submitter?.getAttribute("formmethod") === "dialog") return;
  event.preventDefault();
  $("load-link").disabled = true;
  $("link-error").textContent = "Opening problem…";
  try {
    const opened = await selectProblem($("reference").value);
    if (opened && $("link-dialog").open) $("link-dialog").close();
    if (opened && matchMedia("(max-width: 620px)").matches) $("page-title").scrollIntoView();
  } catch (error) {
    $("link-error").textContent = error.message;
  } finally {
    $("load-link").disabled = false;
  }
});
$("paste-form").addEventListener("submit", (event) => {
  if (event.submitter?.getAttribute("formmethod") === "dialog") return;
  event.preventDefault();
  const statement = $("pasted-statement").value.trim();
  if (!statement) return;
  writeLocal("statement", state.problem.id, statement);
  state.problem = { ...state.problem, statement, source: "pasted", notice: "" };
  $("paste-dialog").close();
  renderProblem();
});
$("approach").addEventListener("input", () => {
  $("approach").setCustomValidity("");
  if (state.problem) writeLocal("draft", state.problem.id, $("approach").value);
  renderDraft();
});
$("review-form").addEventListener("submit", (event) => {
  event.preventDefault();
  runCoach("review");
});
$("hint").addEventListener("click", () => runCoach("hint"));
$("solution").addEventListener("click", () => $("solution-dialog").showModal());
$("confirm-solution").addEventListener("click", () => {
  $("solution-dialog").close();
  runCoach("solution");
});
$("coach-status").addEventListener("click", () => openCoach());
$("copy-coach").addEventListener("click", async () => {
  const pending = state.pendingAction;
  if (!pending) return;
  $("copy-coach").disabled = true;
  try {
    const payload = coachPayload(pending.action, pending.approach || $("approach").value.trim());
    const { answer } = await request("/api/coach", { ...payload, copy: true });
    try {
      await navigator.clipboard.writeText(answer);
      $("coach-dialog-error").textContent = "Copied. Paste this request into your assistant.";
    } catch {
      $("copy-fallback").hidden = false;
      $("copy-fallback").value = answer;
      $("copy-fallback").select();
      $("coach-dialog-error").textContent = "The request is ready to copy below.";
    }
  } catch (error) {
    $("coach-dialog-error").textContent = error.message;
  } finally {
    $("copy-coach").disabled = false;
  }
});

loadLibrary();
selectProblem("4A").catch((error) => { $("workspace-status").textContent = error.message; });
request("/api/coach").then((config) => {
  state.coach = config;
  if (config.provider) {
    $("coach-status").classList.add("connected");
    $("coach-label").textContent = `${config.provider} coach`;
  }
}).catch((error) => { $("workspace-status").textContent = error.message; });
