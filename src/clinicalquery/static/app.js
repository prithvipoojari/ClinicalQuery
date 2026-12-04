const form = document.querySelector("#chat");
const input = document.querySelector("#message");
const send = document.querySelector("#send");
const messages = document.querySelector("#messages");
const status = document.querySelector("#status");
const mode = document.querySelector("#mode");

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function scrollToLatest() {
  messages.scrollTop = messages.scrollHeight;
}

function appendMessage(sender, text, type) {
  const message = node("article", undefined, `message ${type}`);
  message.append(node("p", sender, "sender"), node("p", text));
  messages.append(message);
  scrollToLatest();
  return message;
}

async function post(path, payload) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) {
    throw new Error(typeof result?.detail === "string" ? result.detail : "The request could not be completed.");
  }
  return result;
}

function showRows(message, columns, rows) {
  if (!Array.isArray(columns) || columns.length === 0 || !Array.isArray(rows) || rows.length === 0) return;
  const region = node("div", undefined, "record-data");
  region.tabIndex = 0;
  region.setAttribute("role", "region");
  region.setAttribute("aria-label", "Query results");
  if (rows.length === 1 && columns.length > 4) {
    const fields = node("dl", undefined, "record-fields");
    columns.forEach((column, index) => {
      const field = node("div");
      field.append(
        node("dt", column.replaceAll("_", " ")),
        node("dd", formatCell(rows[0][index])),
      );
      fields.append(field);
    });
    region.append(fields);
    message.append(region);
    return;
  }
  const table = node("table");
  const header = table.createTHead().insertRow();
  for (const column of columns) {
    const cell = node("th", column.replaceAll("_", " "));
    cell.scope = "col";
    header.append(cell);
  }
  const body = table.createTBody();
  for (const row of rows) {
    const line = body.insertRow();
    for (const value of row) line.append(node("td", formatCell(value)));
  }
  region.append(table);
  message.append(region);
}

function formatCell(value) {
  return value === null ? "—" : String(value);
}

function showTools(message, calls) {
  if (!calls?.length) return;
  const details = node("details");
  const summary = node("summary", `${calls.length} tool call${calls.length === 1 ? "" : "s"}`);
  const list = node("ul");
  for (const call of calls) list.append(node("li", call.name || call.tool || "Tool"));
  details.append(summary, list);
  message.append(details);
}

function showCitations(message, citations) {
  if (!Array.isArray(citations) || citations.length === 0) return;
  const sources = node("ul", undefined, "citations");
  for (const citation of citations) {
    if (typeof citation.url !== "string" || !citation.url.startsWith("https://")) continue;
    const link = node("a", citation.title || "Guideline source");
    link.href = citation.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    const item = node("li");
    item.append(link);
    sources.append(item);
  }
  if (sources.children.length) message.append(sources);
}

function showApproval(result) {
  const pending = result.approval;
  const card = node("section", undefined, "approval");
  card.append(
    node("h2", "Approve follow-up flag?"),
    node("p", `Patient ID: ${pending.patient_id}`),
    node("p", `Reason: ${pending.reason}`),
  );
  const controls = node("div", undefined, "approval-controls");
  const approve = node("button", "Approve flag", "primary");
  const decline = node("button", "Decline");
  const resolve = async (approved) => {
    approve.disabled = decline.disabled = true;
    try {
      const decision = await post(`/api/threads/${encodeURIComponent(result.thread_id)}/approval`, { approved });
      if (decision.status === "error") throw new Error(decision.answer || "The decision could not be saved.");
      controls.replaceChildren(node("span", decision.answer || "Decision saved."));
      scrollToLatest();
    } catch (error) {
      appendMessage("ClinicalQuery", error.message, "agent error");
      approve.disabled = decline.disabled = false;
    }
  };
  approve.addEventListener("click", () => resolve(true));
  decline.addEventListener("click", () => resolve(false));
  controls.append(approve, decline);
  card.append(controls);
  messages.append(card);
  scrollToLatest();
}

function showResult(result) {
  if (result.status === "approval_required" && result.approval) {
    showApproval(result);
    return;
  }
  const message = appendMessage("ClinicalQuery", result.answer || "No answer was returned.", result.status === "error" ? "agent error" : "agent");
  showRows(message, result.columns, result.rows);
  showCitations(message, result.citations);
  showTools(message, result.tool_calls);
  scrollToLatest();
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const message = input.value.trim();
  if (!message || send.disabled) return;
  document.querySelector("#empty")?.remove();
  appendMessage("You", message, "user");
  input.value = "";
  send.disabled = true;
  status.textContent = "Waiting for the agent…";
  try {
    showResult(await post("/api/chat", { message }));
  } catch (error) {
    appendMessage("ClinicalQuery", error.message, "agent error");
  } finally {
    send.disabled = false;
    status.textContent = "";
    input.focus();
  }
});

input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});

document.querySelectorAll("[data-prompt]").forEach((button) => {
  button.addEventListener("click", () => {
    input.value = button.dataset.prompt;
    form.requestSubmit();
  });
});

fetch("/api/health").then((response) => response.json()).then((health) => {
  if (health.mode === "demo") {
    mode.textContent = "Scripted demo";
    mode.hidden = false;
  }
}).catch(() => {
  status.textContent = "Server unavailable.";
});
