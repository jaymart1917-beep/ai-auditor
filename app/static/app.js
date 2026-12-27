"use strict";
// Shows one screen at a time and asks this PC's own server for the work. Nothing here talks to the internet.

const $ = (id) => document.getElementById(id);
const wait = (ms) => new Promise((done) => setTimeout(done, ms));
const SCREENS = ["contact", "home", "loading", "error", "report"];
const EXAMPLES = 5; // tickers offered on the first screen
const SLOW = 20; // seconds before the loading screen says it is still working
const CLOSED = { title: "AI Auditor has closed", text: "Close this window, then open it again.", code: "closed" };

// The secret for this run arrives after the # in the address. It is kept for a reload and removed from view.
let token = "";
if (location.hash.startsWith("#t=")) {
  token = location.hash.slice(3);
  sessionStorage.setItem("token", token);
  history.replaceState(null, "", "/");
} else {
  token = sessionStorage.getItem("token") || "";
}

let run = 0; // goes up with every new request, so answers to an older one are ignored
let ticker = "";
let state = { offline: false, needs_contact: false, saved: [], recent: [] };

async function api(path, body) {
  const options = { headers: { "X-Token": token } };
  if (body) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  let reply;
  try {
    reply = await fetch(path, options);
  } catch {
    throw CLOSED;
  }
  const data = await reply.json();
  if (!reply.ok) throw data.error;
  return data;
}

function show(name) {
  for (const s of SCREENS) $(s).hidden = s !== name;
  const report = name === "report";
  $("again").hidden = $("jump").hidden = $("print").hidden = !report;
  for (const b of $("jump").children) b.hidden = !report || !$(b.dataset.go)?.childElementCount;
  closeFound();
  scrollTo({ top: 0, behavior: "instant" });
  const target = name === "home" ? $("ticker") : name === "contact" ? $("email") : $(name).querySelector("h1");
  if (target) target.focus({ preventScroll: true });
}

function home() {
  run++;
  document.title = "AI Auditor";
  show("home");
  $("ticker").select();
  api("/api/state").then((fresh) => { state = fresh; drawRecent(); }).catch(() => {});
}

function drawRecent() {
  $("recent-list").replaceChildren(...state.recent.map((r) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "quiet";
    for (const [name, text] of [["name", r.company], ["when", `${r.ticker}, year ended ${r.period}`], [r.look ? "result look" : "result", r.result]]) {
      const part = document.createElement("span");
      part.className = name;
      part.textContent = text;
      button.append(part);
    }
    button.addEventListener("click", () => check(r.ticker));
    const item = document.createElement("li");
    item.append(button);
    return item;
  }));
  $("recent").hidden = !state.recent.length;
}

// --- finding a company by name ---
let found = [];
let picked = -1; // the highlighted row, which is what Enter checks
let search = 0;

function closeFound() {
  search++;
  $("found").hidden = true;
  $("ticker").setAttribute("aria-expanded", "false");
  $("ticker").removeAttribute("aria-activedescendant");
}

function pick(i) {
  picked = i;
  [...$("found").children].forEach((li, n) => li.setAttribute("aria-selected", String(n === i)));
  if (i >= 0) $("ticker").setAttribute("aria-activedescendant", `found-${i}`);
}

async function lookUp() {
  const mine = ++search;
  const text = $("ticker").value.trim();
  const reply = text ? await api(`/api/search?q=${encodeURIComponent(text)}`).catch(() => ({ found: [] })) : { found: [] };
  if (mine !== search) return false;
  found = reply.found;
  $("found").replaceChildren(...found.map((c, i) => {
    const li = document.createElement("li");
    li.id = `found-${i}`;
    li.setAttribute("role", "option");
    const code = document.createElement("strong");
    code.textContent = c.ticker;
    const name = document.createElement("span");
    name.textContent = c.company;
    li.append(code, name);
    li.addEventListener("pointerdown", (e) => { e.preventDefault(); check(c.ticker); });
    return li;
  }));
  $("found").hidden = !found.length;
  $("ticker").setAttribute("aria-expanded", String(found.length > 0));
  pick(found.length ? 0 : -1);
  return true;
}

function fail(error) {
  if (error.code === "contact") {
    show("contact");
    return;
  }
  $("error-title").textContent = error.title || "Something went wrong";
  $("error-text").textContent = error.text || "The app gave an answer this page couldn't read. Close the window and open it again.";
  const again = ["no_internet", "sec_busy", "sec_down", "sec_other", "failed"].includes(error.code);
  $("retry").hidden = !again;
  $("back").hidden = error.code === "closed";
  document.title = "AI Auditor";
  show("error");
}

// Only classes change here, and every row has a fixed height, so nothing on the screen moves.
function drawSteps(job) {
  [...$("steps").children].forEach((li, i) => {
    const look = i < job.step ? "done" : i === job.step ? "now" : "";
    if (li.className !== look) li.className = look;
    if (look === "now") li.setAttribute("aria-current", "step");
    else li.removeAttribute("aria-current");
  });
  $("slow").classList.toggle("on", job.seconds >= SLOW);
  const now = $("steps").children[job.step];
  const said = now ? now.querySelector(".step").textContent : "Finished";
  if ($("spoken").textContent !== said) $("spoken").textContent = said;
}

async function check(wanted) {
  ticker = wanted.trim().toUpperCase();
  if (!ticker) {
    $("ticker").focus();
    return;
  }
  const mine = ++run;
  $("loading-title").textContent = `Checking ${ticker}`;
  drawSteps({ step: 0, seconds: 0 });
  show("loading");
  try {
    let job = await api("/api/report", { ticker });
    while (mine === run && !job.error && !job.ready) {
      drawSteps(job);
      await wait(250);
      job = await api("/api/job");
    }
    if (mine !== run) return;
    if (job.error) throw job.error;
    drawSteps(job);
    const report = await api("/api/report");
    if (mine !== run) return;
    // This HTML is built by app/report.py, which escapes everything that comes from a filing.
    $("report").innerHTML = report.html;
    drawBars();
    document.title = `${ticker} - AI Auditor`;
    show("report");
  } catch (error) {
    if (mine === run) fail(error);
  }
}

// The security policy blocks sizes written in the HTML, so they are set here.
function drawBars() {
  for (const e of $("report").querySelectorAll("[data-grow]")) e.style.flexGrow = e.dataset.grow;
  for (const e of $("report").querySelectorAll("[data-tall]")) e.style.height = `${e.dataset.tall * 0.035}rem`;
}

// Shows only the lines of a statement with the typed text in their name.
function findLine(box) {
  const text = box.value.trim().toLowerCase();
  const part = box.closest(".inside");
  let any = false;
  for (const row of part.querySelectorAll("tbody tr")) {
    row.hidden = Boolean(text) && !(row.querySelector("td a") && row.cells[0].textContent.toLowerCase().includes(text));
    any ||= !row.hidden;
  }
  part.querySelector(".none").hidden = any;
}

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  $("theme").textContent = theme === "dark" ? "Light mode" : "Dark mode";
}

async function askAI() {
  const mine = run;
  const button = $("ask-ai");
  button.disabled = true;
  const say = (text) => {
    if ($("ai-note").textContent !== text) $("ai-note").textContent = text;
  };
  try {
    let job = await api("/api/ai", {});
    while (mine === run && job.ai.state === "running") {
      say(job.ai.total ? `The AI has finished ${job.ai.done} of ${job.ai.total}. The report above is complete without it.`
        : "Starting the AI. The report above is complete without it.");
      await wait(1000);
      job = await api("/api/job");
    }
    if (mine !== run) return;
    if (job.ai.state === "problem") {
      button.disabled = false;
      say(`The AI isn't available: ${job.ai.problem}. The report above is complete without it.`);
      return;
    }
    const report = await api("/api/report");
    if (mine !== run) return;
    const fresh = document.createElement("template");
    fresh.innerHTML = report.html;
    const open = [...$("flags").querySelectorAll("details")].map((d) => d.open);
    $("flags").replaceWith(fresh.content.querySelector("#flags"));
    $("flags").querySelectorAll("details").forEach((d, i) => { d.open = open[i]; });
    $("ask-ai").hidden = true;
    say("The AI has finished. Its suggestions are marked, and no label or number changed.");
  } catch (error) {
    if (mine === run) say(error.text || "The AI couldn't be reached.");
  }
}

// The server ends when this request does, which is how closing the window closes the app.
async function stayOpen() {
  for (let tries = 0; tries < 3; tries++) {
    try {
      const reply = await fetch("/api/window", { headers: { "X-Token": token } });
      if (!reply.ok) return;
      tries = 0;
      const reader = reply.body.getReader();
      while (!(await reader.read()).done);
    } catch { /* tried again below */ }
    await wait(500);
  }
  $("lost").hidden = false;
}

$("ticker-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = $("ticker").value;
  if ($("found").hidden && !(await lookUp())) return; // Enter came before the list did
  check(found[picked]?.ticker || text);
});
let typing;
$("ticker").addEventListener("input", () => { clearTimeout(typing); closeFound(); typing = setTimeout(lookUp, 120); });
$("ticker").addEventListener("blur", () => { clearTimeout(typing); closeFound(); });
$("ticker").addEventListener("keydown", (e) => {
  if ($("found").hidden) return;
  if (e.key === "Escape") closeFound();
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  e.preventDefault();
  pick((picked + (e.key === "ArrowDown" ? 1 : -1) + found.length) % found.length);
});
$("forget").addEventListener("click", async () => {
  try {
    await api("/api/forget", {});
    state.recent = [];
    drawRecent();
    $("ticker").focus();
  } catch (error) { fail(error); }
});
$("theme").addEventListener("click", () => {
  const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  setTheme(theme);
  api("/api/theme", { theme }).catch(() => {});
});
$("print").addEventListener("click", () => print());
$("jump").addEventListener("click", (e) => {
  const part = e.target.dataset.go && $(e.target.dataset.go);
  if (!part) return;
  part.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" });
  part.focus({ preventScroll: true });
});
// On paper, every flag is open.
let shut = [];
addEventListener("beforeprint", () => { shut = [...$("report").querySelectorAll("#flags details:not([open])")]; for (const d of shut) d.open = true; });
addEventListener("afterprint", () => { for (const d of shut) d.open = false; });
$("report").addEventListener("input", (e) => { if (e.target.classList.contains("find")) findLine(e.target); });
$("retry").addEventListener("click", () => check(ticker));
$("back").addEventListener("click", home);
$("again").addEventListener("click", home);
$("cancel").addEventListener("click", home);
$("report").addEventListener("click", (e) => { if (e.target.id === "ask-ai") askAI(); });
$("contact-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("email-problem").textContent = "";
  try {
    await api("/api/contact", { email: $("email").value });
    $("email").value = "";
    if (ticker) check(ticker);
    else home();
  } catch (error) {
    $("email-problem").textContent = error.text;
  }
});

(async function start() {
  setTheme(document.documentElement.dataset.theme);
  try {
    state = await api("/api/state");
  } catch (error) {
    fail(error);
    return;
  }
  stayOpen();
  for (const t of state.offline ? state.saved : state.saved.slice(0, EXAMPLES)) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "quiet";
    button.textContent = t;
    button.addEventListener("click", () => check(t));
    const item = document.createElement("li");
    item.append(button);
    $("saved-list").append(item);
  }
  drawRecent();
  if (state.offline) $("saved-title").textContent = "Saved on this PC";
  $("saved").hidden = !state.saved.length;
  if (state.needs_contact) show("contact");
  else home();
})();
