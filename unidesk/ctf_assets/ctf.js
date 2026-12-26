"use strict";
const $ = (s) => document.querySelector(s);
const node = (tag, value, cls) => {
  const e = document.createElement(tag);
  if (value !== undefined) e.textContent = value;
  if (cls) e.className = cls;
  return e;
};

async function api(path, data) {
  const opts = { method: "GET", headers: {} };
  if (data !== undefined) {
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(data);
  }
  const response = await fetch(path, opts);
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "Request failed");
  return body;
}

function applyTheme(light) {
  document.body.classList.toggle("light", light);
  $("#theme").textContent = light ? "☾" : "☀";
}

async function load() {
  const data = await api("/api/flags");
  const type = $("#type");
  type.replaceChildren();
  for (const t of data.types) {
    const o = node("option", t.label);
    o.value = t.value;
    type.append(o);
  }
  const overview = $("#overview");
  overview.replaceChildren();
  for (const c of data.challenges) {
    const item = node("div", undefined, "item");
    const head = node("button", undefined, "item-head");
    head.type = "button";
    const right = node("span", undefined, "head-right");
    right.append(
      node(
        "span",
        c.collected ? "collected" : "not collected",
        c.collected ? "pill ok" : "pill",
      ),
      node("span", "▾", "chevron"),
    );
    head.append(node("span", c.title), right);
    head.addEventListener("click", () => item.classList.toggle("open"));
    const bodyEl = node("div", undefined, "item-body");
    bodyEl.append(node("div", c.description || "", "desc"));
    item.append(head, bodyEl);
    overview.append(item);
  }
}

$("#claim-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const button = e.target.querySelector("button[type=submit]");
  const result = $("#result");
  button.disabled = true;
  try {
    const data = await api("/api/claim", {
      flag: $("#flag").value,
      type: $("#type").value,
    });
    result.className = data.correct ? "ok" : "bad";
    result.textContent = (data.correct ? "✓ " : "✗ ") + data.message;
    if (data.correct) {
      $("#flag").value = "";
      await load();
    }
  } catch (err) {
    result.className = "bad";
    result.textContent = "✗ " + err.message;
  } finally {
    button.disabled = false;
  }
});

$("#theme").addEventListener("click", () => {
  const light = !document.body.classList.contains("light");
  applyTheme(light);
  try {
    localStorage.setItem("ctf-theme", light ? "light" : "dark");
  } catch (e) {}
});

try {
  applyTheme(localStorage.getItem("ctf-theme") === "light");
} catch (e) {
  applyTheme(false);
}
load().catch((err) => {
  $("#result").className = "bad";
  $("#result").textContent = "✗ " + err.message;
});
