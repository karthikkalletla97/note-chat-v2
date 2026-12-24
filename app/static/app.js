// The chat page. It uses the same API as curl does, so nothing here has special powers.
// Text always goes in with textContent and never as HTML, so a note can't run code in the page.

const $ = (id) => document.getElementById(id);

function make(tag, className = "", text = "") {
  const element = document.createElement(tag);
  element.className = className;
  element.textContent = text;
  return element;
}

async function api(path, body) {
  const options = body && {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  };
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("Can't reach the app. Check that it is still running.");
  }
  const data = await response.json().catch(() => null);
  if (response.ok && data) return data;
  const problem = typeof data?.detail === "string" ? data.detail : `Error ${response.status}`;
  throw Object.assign(new Error(problem), { status: response.status });
}

// Claude marks bold text with **stars**.
function paragraph(text) {
  const p = make("p");
  text.split("**").forEach((part, i) => p.append(i % 2 ? make("strong", "", part) : part));
  return p;
}

function showReply(box, reply) {
  box.replaceChildren(path(reply), paragraph(reply.answer));
  if (reply.approval_id) box.append(approvalCard(box, reply));
  box.append(details(reply));
}

function path(reply) {
  const { plan, tool_calls: calls } = reply;
  const approved = calls.some((call) => call.agent === "approval");
  const ran = {
    Planner: true,
    Retriever: Boolean(plan.find || !plan.change),
    Action: Boolean(plan.change),
    "Your approval": approved,
  };
  const row = make("div", "path");
  for (const [name, yes] of Object.entries(ran)) {
    const step = make("span", yes ? "ran" : "", name);
    step.title = yes ? "Ran" : "Did not run";
    row.append(step);
  }
  return row;
}

function approvalCard(box, reply) {
  const card = make("div", "changes");
  const list = make("ul");
  list.append(...reply.changes.map((change) => make("li", "", change.description)));
  const approve = make("button", "primary", "Approve");
  const cancel = make("button", "", "Cancel");
  card.append(make("strong", "", "Waiting for your approval"), list, approve, cancel);

  const decide = async (yes) => {
    approve.disabled = cancel.disabled = true;
    try {
      showReply(box, await api(`/approvals/${reply.approval_id}`, { approve: yes }));
    } catch (error) {
      card.append(make("p", "error", error.message));
      // 409 means it was already decided. Anything else is worth another try.
      approve.disabled = cancel.disabled = error.status === 409;
    }
    await refresh();
  };
  approve.onclick = () => decide(true);
  cancel.onclick = () => decide(false);
  return card;
}

function details(reply) {
  const box = make("details");
  const tokens = reply.input_tokens + reply.output_tokens;
  const seconds = (reply.latency_ms / 1000).toFixed(1);
  box.append(make("summary", "", `How it got there (${seconds} s, ${tokens.toLocaleString()} tokens)`));
  box.append("Plan", make("pre", "", JSON.stringify(reply.plan, null, 2)));
  for (const call of reply.tool_calls) {
    box.append(`${call.agent} ran ${call.name}${call.is_error ? " (failed)" : ""}`);
    box.append(make("pre", "", `${JSON.stringify(call.input)}\n${call.output}`));
  }
  return box;
}

// Sent with every question so the app remembers the ones before it.
let conversationId = null;

function newChat() {
  conversationId = null;
  $("chat").replaceChildren($("examples"));
  $("question").focus();
}

const busy = () => $("ask").querySelector("button").disabled;

async function ask(question) {
  const send = $("ask").querySelector("button");
  const box = make("div", "reply", "Working on it…");
  $("chat").append(make("div", "question", question), box);
  box.scrollIntoView({ block: "end" });
  send.disabled = $("new-chat").disabled = true;
  try {
    const reply = await api("/chat", { question, conversation_id: conversationId });
    conversationId = reply.conversation_id;
    showReply(box, reply);
  } catch (error) {
    box.replaceChildren(make("p", "error", error.message));
  }
  send.disabled = $("new-chat").disabled = false;
  box.scrollIntoView({ block: "nearest" });
}

// Remembers what each row said, so a row that changed can be highlighted.
const seen = {};

function fill(id, rows, empty) {
  const before = seen[id];
  seen[id] = new Set(rows.map((row) => row.join()));
  const items = rows.map(([title, info]) => {
    const isNew = before && !before.has([title, info].join());
    const item = make("li", isNew ? "changed" : "", title);
    item.append(make("small", "", info));
    return item;
  });
  $(id).replaceChildren(...(items.length ? items : [make("li", "", empty)]));
}

async function refresh() {
  try {
    const [contacts, tasks] = await Promise.all([api("/contacts"), api("/tasks")]);
    const names = Object.fromEntries(contacts.map((c) => [c.id, c.name]));
    const money = (n) => (n == null ? "no budget" : `$${n.toLocaleString()}`);
    fill("contacts", contacts.map((c) => [c.name, `${c.stage}, ${money(c.budget_usd)}`]), "None yet");
    fill(
      "tasks",
      tasks.filter((t) => !t.done).map((t) => [
        t.title,
        [names[t.contact_id], t.due_date ? `due ${t.due_date}` : "no due date"].filter(Boolean).join(", "),
      ]),
      "Nothing to do",
    );
    if (!$("note-contact").options.length) {
      $("note-contact").append(
        new Option("No one", ""),
        ...contacts.map((c) => new Option(c.name, c.id)),
      );
    }
  } catch (error) {
    $("contacts").replaceChildren(make("li", "error", error.message));
  }
}

$("ask").onsubmit = (event) => {
  event.preventDefault();
  const question = $("question").value.trim();
  if (!question || busy()) return;
  $("question").value = "";
  ask(question);
};

$("new-chat").onclick = newChat;

$("examples").onclick = (event) => {
  if (event.target.tagName === "BUTTON" && !busy()) ask(event.target.textContent);
};

$("note").onsubmit = async (event) => {
  event.preventDefault();
  const status = $("note-status");
  try {
    const contact = $("note-contact").value;
    await api("/notes", { text: $("note-text").value, contact_id: contact ? Number(contact) : null });
    $("note-text").value = "";
    status.className = "";
    status.textContent = "Saved. You can ask about it now.";
  } catch (error) {
    status.className = "error";
    status.textContent = error.message;
  }
};

refresh();
