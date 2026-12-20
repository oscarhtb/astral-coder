"use strict";

const $ = (id) => document.getElementById(id);
const CHATGPT_USAGE = "https://chatgpt.com/settings/usage";
const number = new Intl.NumberFormat("en-US");
const state = {
  list: null, page: 1, view: "all", listRequest: 0, problemRequest: 0,
  problem: null, solved: new Set(), solvedRevision: 0,
  coach: null, tab: "statement", pendingAction: null, modelRequest: 0, connecting: false,
  chatgpt: null, chatgptRequest: 0, chatgptBusy: false, chatgptPoll: null,
  antigravity: null, antigravityRequest: 0, antigravityPoll: null, antigravityAutoConnect: false,
  chats: new Map(), sending: new Map(), chatErrors: new Map(), saving: false,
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
  if (!response.ok) {
    const error = new Error(data.error || "The practice room couldn’t complete the request.");
    error.code = data.code;
    throw error;
  }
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

const compactLayout = matchMedia("(max-width: 959px)");

function setLibraryOpen(open) {
  const toggle = $("library-toggle");
  $("library").hidden = !open;
  toggle.setAttribute("aria-expanded", String(open));
  toggle.title = open ? "Hide problem library" : "Show problem library";
  toggle.setAttribute("aria-label", toggle.title);
}

function restoreLibrary() {
  setLibraryOpen(!compactLayout.matches && readLocal("layout", "library") !== "closed");
}

function showProblem() {
  if (compactLayout.matches) {
    setLibraryOpen(false);
    $("library-toggle").focus({ preventScroll: true });
    window.scrollTo(0, 0);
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
      showProblem();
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
  $("workspace").scrollTop = 0;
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
  renderChat();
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
  const working = state.sending.has(state.problem?.id);
  const hasStatement = Boolean(state.problem?.statement);
  $("review").disabled = !hasStatement || working || !$("approach").value.trim();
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

function turnsFor(id) {
  if (!state.chats.has(id)) {
    let turns = [];
    try {
      const saved = JSON.parse(readLocal("chat", id) || "[]");
      if (Array.isArray(saved)) turns = saved;
    } catch {
      // A broken browser entry should not prevent a new conversation.
    }
    state.chats.set(id, turns);
  }
  return state.chats.get(id);
}

function chatBubble(role, text, explain = false) {
  const bubble = element("article", `chat-message ${role}`);
  bubble.append(element("h3", "", role === "user" ? "You" : "Astral coach"));
  if (role === "user") {
    bubble.append(element("p", "", text));
    return bubble;
  }
  const [first, ...rest] = text.split("\n");
  const stance = first.trim().replace(/^[#*\s]+|[*:.\s]+$/g, "");
  const namedStance = /^(Correct & Complete|Correct but Incomplete|Wrong|Implementation Check)$/i.test(stance);
  if (namedStance) bubble.append(element("h4", "", stance));
  const content = namedStance ? rest.join("\n") : text;
  for (const [index, part] of content.split(/```[^\n]*\n([\s\S]*?)```/g).entries()) {
    if (index % 2) bubble.append(element("pre", "", part.trimEnd()));
    else addParagraphs(bubble, part.replace(/^#{1,4}\s+|\*\*/gm, ""));
  }
  if (explain && /^wrong$/i.test(stance)) {
    bubble.append(textButton("Explain why", () => runCoach("explain")));
  }
  return bubble;
}

function renderChat() {
  const id = state.problem?.id;
  const thread = $("chat-thread");
  const turns = id ? turnsFor(id) : [];
  const pending = state.sending.get(id);
  thread.replaceChildren();
  if (!turns.length && !pending) {
    const intro = state.coach?.ready ? "Share your reasoning or ask about the selected problem." :
      "Connect a model to start chatting here.";
    thread.append(chatBubble("assistant", intro));
  }
  turns.forEach((turn, index) => {
    thread.append(chatBubble("user", turn.message),
      chatBubble("assistant", turn.answer, !pending && index === turns.length - 1 && turn.action === "chat"));
  });
  if (pending) {
    thread.append(chatBubble("user", pending), chatBubble("assistant", "Thinking…"));
  }
  thread.scrollTop = thread.scrollHeight;
  const error = state.chatErrors.get(id);
  $("chat-error").hidden = !error;
  $("chat-error").textContent = error?.message || "";
  if (error?.code === "subscription_sharing_usage_limit_exceeded") {
    const link = element("a", "", "Manage usage ↗");
    link.href = CHATGPT_USAGE;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    $("chat-error").append(link);
  }
}

function renderCoachStatus() {
  const ready = Boolean(state.coach?.ready);
  const provider = { ollama: "Ollama", openai: "OpenAI", chatgpt: "ChatGPT",
    antigravity: "Antigravity" }[state.coach?.provider];
  $("coach-plan-usage").hidden = !ready || state.coach.provider !== "chatgpt";
  const chip = $("chat-model");
  chip.classList.toggle("connected", ready);
  const label = state.coach?.model_label || state.coach?.model;
  $("coach-label").textContent = ready ? label : "Model setup";
  chip.title = ready ? `${provider} connected · Change model · ${label}` : "Connect a chat model";
  chip.setAttribute("aria-label", chip.title);
}

async function loadOllamaModels() {
  const id = ++state.modelRequest;
  const dropdown = $("ollama-model");
  const selected = dropdown.value || (state.coach?.provider === "ollama" ? state.coach.model : "");
  dropdown.disabled = true;
  dropdown.replaceChildren(new Option("Loading installed models…", ""));
  $("refresh-models").disabled = true;
  $("ollama-model-status").textContent = "";
  $("ollama-install").hidden = true;
  try {
    const { models } = await request("/api/coach/models");
    if (id !== state.modelRequest) return;
    dropdown.replaceChildren(new Option("Choose an installed model", ""),
      ...models.map((model) => new Option(model, model)));
    dropdown.value = models.includes(selected) ? selected : models.length === 1 ? models[0] : "";
    dropdown.disabled = !models.length;
    const status = $("ollama-model-status");
    if (models.length) {
      status.textContent = "Messages stay on this computer when you use a local model.";
    } else {
      status.append("No models found. Run ", element("code", "", "ollama pull qwen2.5-coder:1.5b"),
        " in a terminal, then refresh.");
    }
  } catch (error) {
    if (id !== state.modelRequest) return;
    dropdown.replaceChildren(new Option("Ollama unavailable", ""));
    $("ollama-model-status").textContent = error.message;
    $("ollama-install").hidden = false;
  } finally {
    if (id === state.modelRequest) {
      $("refresh-models").disabled = false;
      renderConnectButton();
    }
  }
}

function renderConnectButton() {
  const provider = $("coach-provider").value;
  const picker = { ollama: $("ollama-model"), chatgpt: $("chatgpt-model"),
    antigravity: $("antigravity-model") }[provider];
  const button = $("connect-coach");
  button.hidden = (provider === "chatgpt" && !state.chatgpt?.ready) ||
    (provider === "antigravity" && state.antigravity?.phase !== "ready");
  button.disabled = button.hidden || state.connecting || Boolean(picker && (picker.disabled || !picker.value));
  button.textContent = state.connecting ? "Connecting…" :
    provider === "antigravity" ? "Use Antigravity" : "Connect model";
}

function renderKeySource() {
  const environment = $("openai-key-source").value === "environment";
  $("openai-environment").hidden = !environment;
  $("openai-session").hidden = environment;
}

function selectProvider() {
  const provider = $("coach-provider").value;
  for (const option of ["chatgpt", "antigravity", "ollama", "openai"]) {
    $(`${option}-settings`).hidden = option !== provider;
  }
  $("coach-dialog-error").textContent = "";
  if (provider === "ollama") loadOllamaModels();
  if (provider === "antigravity") loadAntigravity("refresh");
  else clearAntigravityPoll();
  if (provider === "chatgpt") loadChatGPT();
  else {
    state.chatgptRequest++;
    clearTimeout(state.chatgptPoll);
  }
  renderConnectButton();
}

function clearAntigravityPoll() {
  state.antigravityRequest++;
  clearTimeout(state.antigravityPoll);
  state.antigravityAutoConnect = false;
}

async function loadAntigravity(action = "poll") {
  const ticket = ++state.antigravityRequest;
  const current = () => ticket === state.antigravityRequest && $("coach-dialog").open &&
    $("coach-provider").value === "antigravity";
  clearTimeout(state.antigravityPoll);
  const picker = $("antigravity-model");
  const signIn = $("antigravity-sign-in");
  const cancel = $("antigravity-cancel");
  const refresh = $("antigravity-refresh");
  const status = $("antigravity-status");
  if (action !== "poll") {
    state.antigravityAutoConnect = action === "sign-in";
    state.antigravity = null;
    signIn.disabled = cancel.disabled = refresh.disabled = picker.disabled = true;
    status.textContent = action === "sign-in" ? "Opening Google sign-in…" : "Checking Antigravity…";
    renderConnectButton();
  }
  try {
    const session = action === "sign-in" || action === "cancel" ?
      await request(`/api/antigravity/${action}`, {}) :
      await request(action === "refresh" ? "/api/antigravity?refresh=1" : "/api/antigravity");
    if (!current()) return;
    state.antigravity = session;
    const ready = session.phase === "ready";
    const waiting = session.phase === "waiting";
    status.textContent = session.message;
    signIn.hidden = ready || waiting || session.phase === "missing";
    cancel.hidden = !waiting;
    refresh.hidden = ready || waiting;
    $("antigravity-install").hidden = session.phase !== "missing";
    $("antigravity-model-field").hidden = !ready;
    signIn.disabled = cancel.disabled = refresh.disabled = false;
    if (waiting) {
      state.antigravityPoll = setTimeout(loadAntigravity, 900);
    } else if (ready) {
      const saved = state.coach?.provider === "antigravity" ? state.coach.model : "default";
      picker.replaceChildren(new Option("Antigravity default", "default"),
        ...session.models.filter((item) => item.id !== "default").map((item) => new Option(item.label, item.id)));
      picker.value = [...picker.options].some((item) => item.value === saved) ? saved : "default";
      picker.disabled = false;
      if (state.antigravityAutoConnect) {
        state.antigravityAutoConnect = false;
        renderConnectButton();
        $("coach-form").requestSubmit();
      }
    } else {
      state.antigravityAutoConnect = false;
    }
  } catch (error) {
    if (!current()) return;
    status.textContent = error.message;
    state.antigravityAutoConnect = false;
    refresh.hidden = refresh.disabled = false;
    cancel.hidden = true;
  } finally {
    if (current()) renderConnectButton();
  }
}

async function loadChatGPT() {
  const ticket = ++state.chatgptRequest;
  const current = () => ticket === state.chatgptRequest && $("coach-provider").value === "chatgpt";
  clearTimeout(state.chatgptPoll);
  const picker = $("chatgpt-model");
  picker.disabled = true;
  renderConnectButton();
  try {
    const session = await request("/api/chatgpt");
    if (!current()) return;
    state.chatgpt = session;
    const waiting = session.sign_in.phase === "waiting";
    const pending = waiting || session.sign_in.phase === "exchanging";
    const account = session.accounts.find((item) => item.id === session.selected);
    const accountPicker = $("chatgpt-account");
    accountPicker.replaceChildren(...session.accounts.map((item) => new Option(item.label, item.id)));
    accountPicker.value = session.selected;
    $("chatgpt-account-field").hidden = !session.accounts.length;
    accountPicker.disabled = pending;
    $("chatgpt-sign-in").disabled = pending;
    $("chatgpt-sign-in").hidden = pending;
    const signInLink = $("chatgpt-open-sign-in");
    signInLink.hidden = !waiting;
    $("chatgpt-cancel").hidden = !waiting;
    if (waiting) signInLink.href = chatgptSignInPath(session.sign_in.attempt);
    else signInLink.removeAttribute("href");
    $("chatgpt-add-account").hidden = pending || !session.accounts.length;
    $("chatgpt-sign-out").hidden = pending || !account?.signed_in;
    $("chatgpt-model-field").hidden = pending || !session.ready;
    $("chatgpt-status").textContent = waiting ? "Complete sign-in in the OpenAI tab. If you closed it, reopen it here." :
      pending ? "Finishing your ChatGPT sign-in…" :
      session.sign_in.message || (session.ready ? "Using ChatGPT plan. Choose a model for the coach." :
        account?.signed_in ? "Continue with ChatGPT to allow plan usage for this account." : "");
    if (pending) {
      state.chatgptPoll = setTimeout(loadChatGPT, 950);
      return;
    }
    if (session.ready) {
      const saved = picker.dataset.account === session.selected ? picker.value :
        state.coach?.chatgpt_account === session.selected ? state.coach.model : "";
      picker.replaceChildren(new Option("Loading models…", ""));
      const { models, account: catalogAccount } = await request("/api/chatgpt/models");
      if (!current()) return;
      if (catalogAccount !== session.selected) {
        state.chatgptPoll = setTimeout(loadChatGPT, 250);
        return;
      }
      picker.replaceChildren(...models.map((model) => new Option(model.label, model.id)));
      picker.dataset.account = catalogAccount;
      picker.value = models.some((model) => model.id === saved) ? saved : models[0]?.id || "";
      picker.disabled = !models.length;
      if (!models.length) $("chatgpt-status").textContent = "No ChatGPT models are available to this account.";
    }
  } catch (error) {
    if (current()) $("chatgpt-status").textContent = error.message;
  } finally {
    if (current()) renderConnectButton();
  }
}

function chatgptSignInPath(attempt) {
  return `/auth/start/${encodeURIComponent(attempt)}`;
}

async function chatgptAction(action, body = {}) {
  if (state.chatgptBusy) return;
  let signInTab = null;
  if (action === "sign-in") {
    signInTab = window.open("about:blank", "_blank");
    if (signInTab) signInTab.opener = null;
  }
  state.chatgptBusy = true;
  clearTimeout(state.chatgptPoll);
  state.chatgptRequest++;
  $("chatgpt-sign-in").disabled = true;
  $("chatgpt-model").disabled = true;
  renderConnectButton();
  $("coach-dialog-error").textContent = "";
  try {
    const result = await request(`/api/chatgpt/${action}`, body);
    if (signInTab && result.sign_in.attempt) {
      if (!signInTab.closed) signInTab.location.replace(new URL(chatgptSignInPath(result.sign_in.attempt), location.href));
      signInTab = null;
    }
    if (result.warning) $("coach-dialog-error").textContent = result.warning;
    if (state.coach?.provider === "chatgpt") {
      state.coach = await request("/api/coach");
      renderCoachStatus();
      renderChat();
    }
    if ($("coach-dialog").open && $("coach-provider").value === "chatgpt") await loadChatGPT();
  } catch (error) {
    $("coach-dialog-error").textContent = error.message;
    $("chatgpt-sign-in").disabled = false;
  } finally {
    if (signInTab && !signInTab.closed) signInTab.close();
    state.chatgptBusy = false;
  }
}

function openCoach(payload = null) {
  state.pendingAction = payload;
  $("coach-dialog-status").textContent = state.coach?.ready ?
    `Currently using ${state.coach.model_label || state.coach.model}. Select a model to change it.` :
    "Choose a provider and model to start chatting in the practice room.";
  $("coach-provider").value = state.coach?.provider || "ollama";
  $("openai-model").value = state.coach?.provider === "openai" ?
    state.coach.model : state.coach?.default_openai_model || "gpt-5.4-mini";
  $("openai-key-variable").value = state.coach?.openai_key_variable || "ASTRAL_CODER_API_KEY";
  $("openai-key-source").value = state.coach?.has_openai_session_key ? "session" : "environment";
  $("openai-key").value = "";
  $("openai-key").placeholder = state.coach?.has_openai_session_key ? "Use the existing session key" : "sk-…";
  renderKeySource();
  $("copy-coach-row").hidden = !payload;
  $("copy-coach-row").open = false;
  $("copy-fallback").hidden = true;
  $("copy-coach-status").textContent = "";
  selectProvider();
  $("coach-dialog").showModal();
}

function coachPayload(action, message) {
  const p = state.problem;
  const parts = [p.statement];
  for (const [label, text] of [["Time limit", p.time_limit], ["Memory limit", p.memory_limit],
    ["Input", p.input_spec], ["Output", p.output_spec], ["Note", p.note]]) {
    if (text) parts.push(`${label}\n${text}`);
  }
  for (const [index, sample] of (p.samples || []).entries()) {
    parts.push(`Sample ${index + 1}\nInput\n${sample.input}\nOutput\n${sample.output}`);
  }
  const history = turnsFor(p.id).slice(-8).flatMap((turn) => [
    { role: "user", content: turn.message },
    { role: "assistant", content: turn.answer.slice(0, 4200) },
  ]);
  return { action, problem: p.id, title: p.title, statement: parts.join("\n\n"), message, history };
}

async function runCoach(action) {
  const id = state.problem?.id;
  if (!state.problem?.statement || state.sending.has(id)) return;
  const draft = $("approach").value;
  const messages = { chat: draft.trim(), hint: "Give me a hint.", solution: "Show me the solution.",
    explain: "Can you explain why my approach is wrong?" };
  const message = messages[action];
  if (!message) return;
  const payload = coachPayload(action, message);
  if (!state.coach?.ready) {
    openCoach(payload);
    return;
  }
  state.chatErrors.delete(id);
  state.sending.set(id, message);
  renderDraft();
  renderChat();
  if (action === "chat") $("approach").focus({ preventScroll: true });
  try {
    const { answer } = await request("/api/coach", payload);
    const turns = [...turnsFor(id), { action, message, answer }].slice(-24);
    state.chats.set(id, turns);
    writeLocal("chat", id, JSON.stringify(turns));
    if (action === "chat") {
      const current = state.problem?.id === id ? $("approach").value : readLocal("draft", id);
      if (current === draft) {
        writeLocal("draft", id, "");
        if (state.problem?.id === id) $("approach").value = "";
      }
    }
  } catch (error) {
    if (error.code === "antigravity_sign_in_required" && state.coach?.provider === "antigravity") {
      state.coach.ready = false;
      renderCoachStatus();
    }
    state.chatErrors.set(id, error);
  } finally {
    state.sending.delete(id);
    if (state.problem?.id === id) {
      renderDraft();
      renderChat();
    }
  }
}

compactLayout.addEventListener("change", restoreLibrary);
$("library-toggle").addEventListener("click", () => {
  const open = $("library").hidden;
  setLibraryOpen(open);
  if (!compactLayout.matches) writeLocal("layout", "library", open ? "open" : "closed");
});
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
  setLibraryOpen(true);
  $("library").scrollTop = 0;
  setView("solved");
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
    if (problem) showProblem();
  } catch (error) {
    $("workspace-status").textContent = error.message;
  }
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "/" || event.altKey || event.ctrlKey || event.metaKey ||
      event.target.matches("input, textarea, select, [contenteditable]") || document.querySelector("dialog[open]")) return;
  event.preventDefault();
  setLibraryOpen(true);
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
    if (opened) showProblem();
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
  if (state.problem) writeLocal("draft", state.problem.id, $("approach").value);
  renderDraft();
});
$("approach").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!$("review").disabled) $("review-form").requestSubmit();
  }
});
$("review-form").addEventListener("submit", (event) => {
  event.preventDefault();
  runCoach("chat");
});
$("hint").addEventListener("click", () => runCoach("hint"));
$("solution").addEventListener("click", () => $("solution-dialog").showModal());
$("confirm-solution").addEventListener("click", () => {
  $("solution-dialog").close();
  runCoach("solution");
});
$("chat-model").addEventListener("click", () => openCoach());
$("coach-provider").addEventListener("change", selectProvider);
$("openai-key-source").addEventListener("change", renderKeySource);
$("ollama-model").addEventListener("change", renderConnectButton);
$("refresh-models").addEventListener("click", loadOllamaModels);
$("chatgpt-sign-in").addEventListener("click", () =>
  chatgptAction("sign-in", { account: state.chatgpt?.selected || "" }));
$("chatgpt-add-account").addEventListener("click", () => chatgptAction("sign-in", { new_account: true }));
$("chatgpt-cancel").addEventListener("click", () =>
  chatgptAction("cancel", { attempt: state.chatgpt?.sign_in.attempt || "" }));
$("chatgpt-sign-out").addEventListener("click", () => chatgptAction("sign-out"));
$("chatgpt-account").addEventListener("change", () =>
  chatgptAction("select", { account: $("chatgpt-account").value }));
$("chatgpt-model").addEventListener("change", renderConnectButton);
$("antigravity-sign-in").addEventListener("click", () => loadAntigravity("sign-in"));
$("antigravity-cancel").addEventListener("click", () => loadAntigravity("cancel"));
$("antigravity-refresh").addEventListener("click", () => loadAntigravity("refresh"));
$("antigravity-model").addEventListener("change", renderConnectButton);
$("coach-dialog").addEventListener("close", () => {
  $("openai-key").value = "";
  state.chatgptRequest++;
  clearTimeout(state.chatgptPoll);
  clearAntigravityPoll();
});
$("coach-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (state.connecting || $("connect-coach").disabled) return;
  const provider = $("coach-provider").value;
  const body = { provider, model: $(`${provider}-model`).value };
  if (provider === "chatgpt") body.chatgpt_account = state.chatgpt?.selected;
  if (provider === "openai") {
    body.key_source = $("openai-key-source").value;
    if (body.key_source === "environment") body.api_key_variable = $("openai-key-variable").value.trim();
    else body.api_key = $("openai-key").value;
  }
  state.connecting = true;
  $("coach-provider").disabled = true;
  $("connect-coach").textContent = "Connecting…";
  $("coach-dialog-error").textContent = "";
  renderConnectButton();
  try {
    state.coach = await request("/api/coach/settings", body);
    renderCoachStatus();
    if (state.problem) state.chatErrors.delete(state.problem.id);
    renderChat();
    $("coach-dialog").close();
    $("approach").focus({ preventScroll: true });
  } catch (error) {
    $("coach-dialog-error").textContent = error.message;
  } finally {
    state.connecting = false;
    $("coach-provider").disabled = false;
    $("connect-coach").textContent = "Connect model";
    renderConnectButton();
  }
});
$("copy-coach").addEventListener("click", async () => {
  const payload = state.pendingAction;
  if (!payload) return;
  $("copy-coach").disabled = true;
  try {
    const { answer } = await request("/api/coach", { ...payload, copy: true });
    try {
      await navigator.clipboard.writeText(answer);
      $("copy-coach-status").textContent = "Copied. Paste this request into your assistant.";
    } catch {
      $("copy-fallback").hidden = false;
      $("copy-fallback").value = answer;
      $("copy-fallback").select();
      $("copy-coach-status").textContent = "The request is ready to copy below.";
    }
  } catch (error) {
    $("copy-coach-status").textContent = error.message;
  } finally {
    $("copy-coach").disabled = false;
  }
});

if (location.protocol === "file:") {
  const launch = $("file-launch");
  for (const page of document.body.children) page.hidden = page !== launch;
  location.replace(launch.querySelector("a").href);
} else {
  restoreLibrary();
  loadLibrary();
  selectProblem("4A").catch((error) => { $("workspace-status").textContent = error.message; });
  request("/api/coach").then((config) => {
    state.coach = config;
    renderCoachStatus();
    renderChat();
  }).catch((error) => { $("workspace-status").textContent = error.message; });
}
