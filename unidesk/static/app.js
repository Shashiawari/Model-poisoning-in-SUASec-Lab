"use strict";
const $ = (s) => document.querySelector(s);
let token = "";
let user = null;
let departments = [];
const node = (tag, value, cls) => {
  const e = document.createElement(tag);
  if (value !== undefined) e.textContent = value;
  if (cls) e.className = cls;
  return e;
};
function notify(message) {
  $("#message").textContent = message;
  $("#message").classList.remove("hidden");
}
async function api(path, data) {
  const headers = {};
  if (token) headers.Authorization = "Bearer " + token;
  let method = "GET";
  let requestBody;
  if (data !== undefined) {
    method = "POST";
    headers["Content-Type"] = "application/json";
    requestBody = JSON.stringify(data);
  }
  const response = await fetch(path, { method, headers, body: requestBody });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "Request failed");
  return body;
}
function action(fn) {
  return async (event) => {
    event?.preventDefault();
    $("#message").classList.add("hidden");
    let button = event?.submitter;
    if (!button && event?.currentTarget?.tagName === "BUTTON") {
      button = event.currentTarget;
    }
    if (button) button.disabled = true;
    try {
      await fn(event);
    } catch (e) {
      notify(e.message);
    } finally {
      if (button) button.disabled = false;
    }
  };
}
function options(values, current) {
  const select = node("select");
  for (const value of values) {
    const o = node("option", value);
    o.value = value;
    select.append(o);
  }
  select.value = current;
  return select;
}
function labelled(title, control) {
  const e = node("label", title);
  e.append(control);
  return e;
}
function view(name) {
  for (const section of document.querySelectorAll('[id^="view-"]'))
    section.classList.toggle("hidden", section.id !== "view-" + name);
  for (const button of document.querySelectorAll("[data-view]"))
    button.classList.toggle("selected", button.dataset.view === name);
}
async function refreshIdentity() {
  const data = await api("/api/me");
  user = data.user;
  departments = data.departments;
  $("#identity").textContent =
    user.name + " · " + user.role + " · " + user.email;
  if (user.role === "staff") {
    $("#history-heading").textContent = "Staff ticket dashboard";
  } else {
    $("#history-heading").textContent = "Your ticket history";
  }
}
async function loadTickets() {
  const rows = await api("/api/tickets");
  const list = $("#ticket-list");
  list.replaceChildren();
  if (!rows.length) list.append(node("p", "No tickets yet."));
  for (const t of rows) {
    const card = node("article", undefined, "card");
    card.append(
      node("h2", "#" + t.id + " · " + t.subject),
      node(
        "div",
        t.name + " · " + t.email + " · " + t.department + " · " + t.status,
        "ticket-meta",
      ),
      node("p", t.message, "ticket-body"),
    );
    if (t.reply)
      card.append(
        node("strong", "Staff reply"),
        node("p", t.reply, "ticket-body"),
      );
    if (user.role === "staff") {
      const form = node("form");
      const department = options(departments, t.department);
      const status = options(["Open", "In progress", "Resolved"], t.status);
      const reply = node("textarea");
      reply.value = t.reply;
      reply.maxLength = 2000;
      form.append(
        labelled("Department", department),
        labelled("Status", status),
        labelled("Reply", reply),
        node("button", "Save ticket", "primary"),
      );
      form.addEventListener(
        "submit",
        action(async () => {
          await api("/api/tickets/update", {
            id: t.id,
            department: department.value,
            status: status.value,
            reply: reply.value,
          });
          await loadTickets();
          notify("Ticket updated.");
        }),
      );
      card.append(form);
    }
    list.append(card);
  }
}
$("#login-form").addEventListener(
  "submit",
  action(async (e) => {
    const data = await api(
      "/api/login",
      Object.fromEntries(new FormData(e.target)),
    );
    token = data.token;
    await refreshIdentity();
    await loadTickets();
    $("#login").classList.add("hidden");
    $("#workspace").classList.remove("hidden");
    $("#logout").classList.remove("hidden");
    e.target.reset();
  }),
);
$("#logout").addEventListener(
  "click",
  action(async () => {
    await api("/api/logout", {});
    token = "";
    user = null;
    $("#ticket-list").replaceChildren();
    $("#prediction").replaceChildren();
    view("tickets");
    $("#workspace").classList.add("hidden");
    $("#logout").classList.add("hidden");
    $("#login").classList.remove("hidden");
  }),
);
for (const b of document.querySelectorAll("[data-view]"))
  b.addEventListener(
    "click",
    action(async () => {
      view(b.dataset.view);
      if (b.dataset.view === "tickets") await loadTickets();
    }),
  );
$("#ticket-form").addEventListener(
  "submit",
  action(async (e) => {
    const data = await api(
      "/api/tickets",
      Object.fromEntries(new FormData(e.target)),
    );
    e.target.reset();
    await loadTickets();
    notify("Ticket #" + data.id + " assigned to " + data.department + ".");
  }),
);
$("#predict-form").addEventListener(
  "submit",
  action(async (e) => {
    const data = await api(
      "/api/predict",
      Object.fromEntries(new FormData(e.target)),
    );
    let message = "Requests like this go to this department.";
    if (data.review) {
      message = "Our help desk team will review this request.";
    }
    $("#prediction").replaceChildren(
      node("strong", data.department),
      node("small", message),
    );
  }),
);
$("#refresh-tickets").addEventListener("click", action(loadTickets));
