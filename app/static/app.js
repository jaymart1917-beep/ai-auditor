"use strict";
// Shows one screen at a time and asks this PC's own server for the work. Nothing here talks to the internet.

const $ = (id) => document.getElementById(id);
const wait = (ms) => new Promise((done) => setTimeout(done, ms));
const SCREENS = ["opening", "contact", "home", "loading", "error", "report"];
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
let state = { offline: false, needs_contact: false, saved: [] };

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
  $("bar").hidden = name !== "report";
  scrollTo({ top: 0, behavior: "instant" });
  const target = name === "home" ? $("ticker") : name === "contact" ? $("email") : $(name).querySelector("h1");
  if (target) target.focus({ preventScroll: true });
}

function home() {
  run++;
  document.title = "AI Auditor";
  show("home");
  $("ticker").select();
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

function drawSteps(job) {
  // The bar moves only when a step is really finished.
  $("fill").style.width = `${Math.max(4, (100 * job.step) / $("steps").children.length)}%`;
  if (job.seconds >= SLOW) $("slow").hidden = false;
  [...$("steps").children].forEach((li, i) => {
    li.className = i < job.step ? "done" : i === job.step ? "now" : "";
    if (i === job.step) li.setAttribute("aria-current", "step");
    else li.removeAttribute("aria-current");
    li.querySelector(".note").textContent = job.notes[i] || "";
  });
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
  $("first-time").hidden = state.offline;
  $("slow").hidden = true;
  drawSteps({ step: 0, notes: [] });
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
    await wait(500); // long enough to see the last step get its tick
    if (mine !== run) return;
    // This HTML is built by app/report.py, which escapes everything that comes from a filing.
    $("report").innerHTML = report.html;
    document.title = `${ticker} - AI Auditor`;
    show("report");
  } catch (error) {
    if (mine === run) fail(error);
  }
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

$("ticker-form").addEventListener("submit", (e) => { e.preventDefault(); check($("ticker").value); });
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
  if (state.offline) $("saved-title").textContent = "Saved on this PC";
  $("saved").hidden = !state.saved.length;
  if (state.needs_contact) show("contact");
  else home();
})();
