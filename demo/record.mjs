// Records the Cognexa demo video with Playwright (Chromium, 1920x1080, recordVideo).
//
// Normally run by demo/make_video.py, which writes the plan (scene list with narration durations,
// accounts, answer key) and passes the demo password in DEMO_PASSWORD (never printed or saved).
//   node demo/record.mjs demo/output/work/plan.json
//
// Output (in plan.outDir): raw.webm and timings.json (start/end of every scene, in seconds from
// the moment the page was created, plus the wall-clock length of the recording for sync checks).

import { readFileSync, renameSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const requireWeb = createRequire(path.join(here, "..", "apps", "web", "package.json"));
const { chromium } = requireWeb("@playwright/test");

const plan = JSON.parse(readFileSync(process.argv[2], "utf-8"));
const PASSWORD = process.env.DEMO_PASSWORD;
if (!PASSWORD) throw new Error("DEMO_PASSWORD is not set (make_video.py passes it in)");
const BASE = plan.baseURL.replace(/\/$/, "");
const W = 1920;
const H = 1080;
const T = 45_000; // timeout for app responses
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const log = (...a) => console.log("[record]", ...a);

// ---------------------------------------------------------------- overlay (runs in every page)
const overlayScript = readFileSync(path.join(here, "overlay.js"), "utf-8");

// ---------------------------------------------------------------- browser
const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({
  viewport: { width: W, height: H },
  deviceScaleFactor: 1,
  recordVideo: { dir: plan.outDir, size: { width: W, height: H } },
  reducedMotion: "no-preference",
  colorScheme: "dark",
});
await context.addInitScript({ content: overlayScript });
const page = await context.newPage();
const t0 = Date.now();
const now = () => (Date.now() - t0) / 1000;
page.setDefaultTimeout(T);

// overlay state lives in sessionStorage (survives navigations); these helpers set it
const ov = (fn, arg) => page.evaluate(([f, a]) => window.__cgx && window.__cgx[f](a), [fn, arg]);
const setMode = () => ov("mode", plan.mode.label);
async function where(step, name, urlPath) {
  await ov("where", `Step ${step} · ${name} · ${urlPath}`);
}
const what = (text) => ov("what", text);
const clearHighlight = () => ov("highlight", null);
async function highlight(locator, label, { scroll = true } = {}) {
  await locator.waitFor({ state: "visible", timeout: T });
  if (scroll) await locator.scrollIntoViewIfNeeded().catch(() => {});
  await page.evaluate(() =>
    document.querySelectorAll("[data-cgx-target]").forEach((e) => e.removeAttribute("data-cgx-target")),
  );
  await locator.evaluate((el) => el.setAttribute("data-cgx-target", "1"));
  await ov("highlight", label);
  await sleep(350);
}
const curtain = (text) => ov("curtain", text);

// slow, visible pointer movement before every click
let mouse = { x: W / 2, y: H / 2 };
async function moveTo(x, y, ms = 650) {
  const steps = Math.max(8, Math.round(ms / 16));
  await page.mouse.move(x, y, { steps });
  mouse = { x, y };
}
async function click(locator, { pause = 250 } = {}) {
  await locator.waitFor({ state: "visible", timeout: T });
  await locator.scrollIntoViewIfNeeded().catch(() => {});
  const box = await locator.boundingBox();
  if (!box) throw new Error("element has no box");
  await moveTo(box.x + box.width / 2, box.y + box.height / 2);
  await sleep(pause);
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
}
async function type(locator, text, cps = 25) {
  await click(locator);
  await page.keyboard.type(text, { delay: Math.round(1000 / cps) });
}
async function smoothScrollTo(locator, offset = 110, ms = 1600) {
  const y = await locator.evaluate((el, off) => el.getBoundingClientRect().top + window.scrollY - off, offset);
  await page.evaluate(
    ([target, dur]) =>
      new Promise((done) => {
        const from = window.scrollY;
        const start = performance.now();
        const ease = (t) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2);
        const step = (nowTs) => {
          const p = Math.min(1, (nowTs - start) / dur);
          window.scrollTo(0, from + (target - from) * ease(p));
          if (p < 1) requestAnimationFrame(step);
          else done();
        };
        requestAnimationFrame(step);
      }),
    [y, ms],
  );
}
async function goto(urlPath) {
  await page.goto(BASE + urlPath, { waitUntil: "domcontentloaded" });
  await page.waitForLoadState("networkidle", { timeout: 15_000 }).catch(() => {});
  await setMode();
}

// ---------------------------------------------------------------- accounts
let signedInAs = null;
async function signIn(who, { visible }) {
  const acct = plan.accounts[who];
  await goto("/login");
  const email = page.getByLabel("Email");
  const pw = page.getByLabel("Password");
  if (visible) {
    await highlight(email, "Email");
    await type(email, acct.email);
    await pw.evaluate((el) => el.classList.add("cgx-blur"));
    await highlight(pw, "Password (entered off screen)");
    await click(pw);
    await pw.fill(PASSWORD); // not typed character by character, and blurred
    await sleep(500);
    await clearHighlight();
    await click(page.getByRole("button", { name: "Sign in" }));
  } else {
    await email.fill(acct.email);
    await pw.fill(PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
  }
  await page.waitForURL(/\/app(\/.*)?$/, { timeout: T });
  signedInAs = who;
}
async function signOut() {
  await page.context().clearCookies();
  await page.evaluate(() => {
    try {
      for (const k of Object.keys(localStorage)) if (k.startsWith("sb-")) localStorage.removeItem(k);
    } catch {}
  });
  signedInAs = null;
}
/** Switch account behind a full-screen card, so no login form is shown twice. */
async function switchTo(who, text) {
  if (signedInAs === who) return;
  await curtain(text);
  await signOut();
  await signIn(who, { visible: false });
  await curtain(text); // re-applied after the navigation
}

// ---------------------------------------------------------------- scenes
const scenes = {
  async 1(s) {
    await page.goto(pathToFileURL(plan.titleCard).href);
    await setMode();
    await what("Cognexa maps a student's question onto a prerequisite graph before it answers.");
  },

  async 2(s) {
    await goto("/");
    await where(s.n, "Landing page", "/");
    await what("Students describe symptoms, not the concept they are missing.");
    await highlight(page.locator("h1"), "The promise");
    await sleep(2500);
    const failure = page.getByText("The failure case", { exact: true });
    await clearHighlight();
    await smoothScrollTo(failure, 90);
    await what("The failure case: a recursion overflow question that never says “stack”, so plain search misses it.");
    await highlight(failure.locator("xpath=ancestor::section[1]"), "Failure case", { scroll: false });
    await sleep(Math.max(4000, s.duration * 1000 * 0.35));
    await clearHighlight();
    const pipeline = page.locator("#pipeline");
    await smoothScrollTo(pipeline, 60);
    await what("Cognexa's five steps: ask, classify, traverse the prerequisite graph, gather, answer.");
    await highlight(pipeline, "Five-step pipeline", { scroll: false });
  },

  async 3(s) {
    await signOut();
    await goto("/login");
    await where(s.n, "Sign in", "/login");
    await what("Signing in as the demo student, Riya Sharma; the password is entered off screen.");
    await signIn("student", { visible: true });
    await where(s.n, "Dashboard", "/app");
    await what("Riya is strong in the foundations but has struggled with recursion and tree traversals.");
    await highlight(page.getByRole("region", { name: "Next best step" }), "Her current next step");
  },

  async 4(s) {
    await goto("/app/tutor");
    await where(s.n, "Tutor", "/app/tutor");
    await what("Riya asks about a crash in her own words. The question never says “stack”.");
    const box = page.getByLabel("Your question");
    await highlight(box, "Question box");
    await type(box, plan.question);
    await sleep(400);
    await page.keyboard.press("Enter");
    const chat = page.getByRole("region", { name: "Tutor chat" });
    const strip = chat.locator("span.sr-only", { hasText: "Retrieval:" }).first().locator("..");
    await chat.getByText("Matched:").first().waitFor({ timeout: T });
    await what("The live trace: Recursion is matched, the graph walk brings in the Call Stack prerequisite, marked weak.");
    await highlight(strip, "Live trace");
    await sleep(5500);
    const check = page.getByRole("group", { name: "Quick check" });
    const answer = chat.getByText(/Here is what the course notes say/).first();
    await answer.or(check).first().waitFor({ timeout: T });
    if (await check.isVisible()) {
      await what("Because the Call Stack is weak for Riya, the tutor first asks a short quick check.");
      await highlight(check, "Quick check");
      await sleep(1500);
      await type(check.getByLabel("Your answer"), plan.quickCheckAnswer, 30);
      await click(check.getByRole("button", { name: "Answer" }));
    }
    await answer.waitFor({ timeout: T });
    await what(
      plan.mode.live
        ? "The answer is written only from the retrieved notes and cites the concepts it used."
        : "Offline demo: the answer is assembled from the retrieved notes (no language model), with concept citations.",
    );
    await chat.getByRole("button", { name: "Report answer" }).last().waitFor({ timeout: T });
    const bubble = answer.locator("xpath=ancestor::*[contains(@class,'rounded-2xl')][1]");
    await highlight((await bubble.count()) ? bubble : answer, "Grounded answer");
    await sleep(3000);
    const cite = chat.getByRole("link", { name: /Call Stack|Recursion/ }).last();
    if (await cite.isVisible().catch(() => false)) await highlight(cite, "Concept citation");
  },

  async 5(s) {
    await where(s.n, "Tutor · Why this answer?", "/app/tutor");
    const why = page.getByRole("complementary", { name: "Why this answer" });
    if (!(await why.isVisible().catch(() => false))) {
      await click(page.getByRole("button", { name: "Why this answer?" }).last());
    }
    await why.waitFor({ timeout: T });
    const section = (title) => why.locator("section").filter({ has: page.locator("h3", { hasText: title }) }).first();
    await what("Matched concepts, with the classifier's confidence for each one.");
    await highlight(section("Matched concepts"), "Matched concepts");
    await sleep(Math.max(3500, s.duration * 250));
    await what("The traversed subgraph: the Call Stack comes in through a prerequisite edge into Recursion.");
    await highlight(section("Graph walk"), "Traversed subgraph");
    await sleep(Math.max(4000, s.duration * 300));
    const notes = section("Notes used");
    await what("The exact note chunks placed in the context, within the token budget.");
    await highlight(notes, "Chunks used");
    const firstChunk = notes.getByRole("button", { expanded: false }).first();
    if (await firstChunk.isVisible().catch(() => false)) {
      await click(firstChunk);
      await sleep(600);
      await highlight(notes, "Chunks used");
    }
    await sleep(2500);
    const model = section("Model");
    if (await model.isVisible().catch(() => false)) {
      await what("The model and token counts are shown for every answer.");
      await highlight(model, "Model and tokens");
    }
  },

  async 6(s) {
    await switchTo("admin", "Switching to the administrator account");
    await goto("/app/tutor");
    await curtain(null);
    await where(s.n, "Tutor · Compare (admin)", "/app/tutor");
    await what("An administrator runs the same question through GraphRAG and plain RAG, side by side.");
    const compare = page.getByRole("button", { name: "Compare with plain RAG" });
    await highlight(compare, "Compare mode");
    await click(compare);
    await clearHighlight();
    await type(page.getByLabel("Your question"), plan.question, 40);
    await page.keyboard.press("Enter");
    const graph = page.getByRole("region", { name: "GraphRAG (Cognexa)" });
    const plain = page.getByRole("region", { name: "Plain RAG (baseline)" });
    await graph.waitFor({ timeout: T });
    await what("Same notes, same budget. Only GraphRAG brought in Call Stack content (highlighted).");
    await highlight(graph.locator("p", { hasText: "Context concepts:" }), "GraphRAG context");
    await sleep(Math.max(5000, s.duration * 350));
    await what("The similarity baseline retrieves recursion and function notes, but no Call Stack.");
    await highlight(plain.locator("p", { hasText: "Context concepts:" }), "Plain RAG context");
  },

  async 7(s) {
    await switchTo("student", "Back to the student account");
    await goto("/app/learn/recursion");
    await curtain(null);
    await where(s.n, "Learn · Recursion", "/app/learn/recursion");
    await what("Riya practises Recursion with a concept quiz.");
    const created = page.waitForResponse(
      (r) => /\/quiz\/sessions$/.test(r.url()) && r.request().method() === "POST",
      { timeout: T },
    );
    await click(page.getByRole("button", { name: "Practice this concept" }));
    const session = await (await created).json();
    await page.waitForURL(/\/app\/quizzes\//, { timeout: T });
    await setMode();
    await where(s.n, "Quiz · Recursion", "/app/quizzes/…");
    const questions = session.questions;
    // the last two (hardest) questions are answered wrong: the quiz runs easiest first, and a
    // student who misses the hard ones keeps a weak Recursion score, as the story needs
    const wrongSet = new Set(questions.map((_, i) => i).slice(-plan.wrongAnswers));
    for (let i = 0; i < questions.length; i++) {
      const q = questions[i];
      const key = plan.answerKey[q.id];
      const wrong = wrongSet.has(i);
      await what(
        wrong
          ? `Question ${i + 1} of ${questions.length}: answered wrong on purpose, to show the feedback.`
          : `Question ${i + 1} of ${questions.length}: graded immediately.`,
      );
      await answerQuestion(q, key, wrong);
      await click(page.getByRole("button", { name: "Check answer" }), { pause: 120 });
      await sleep(700);
      if (wrong) {
        await what("Wrong answers get feedback at once, explaining what was missed.");
        await highlight(page.getByRole("status").filter({ hasText: /Not quite|Partly|answer/ }).last(), "Feedback");
        await sleep(2800);
        await clearHighlight();
      }
      const next = page.getByRole("button", { name: i === questions.length - 1 ? "See results" : "Next question" });
      await click(next, { pause: 120 });
      await sleep(300);
    }
    await page.getByRole("heading", { name: /quiz results/i }).waitFor({ timeout: T });
    await setMode();
    await where(s.n, "Quiz results", "/app/quizzes/…");
    const weak = page.locator("section").filter({ has: page.getByRole("heading", { name: "Weak prerequisite detected" }) });
    if (await weak.isVisible().catch(() => false)) {
      await what("The mistakes point to an earlier concept: a weak prerequisite is detected.");
      await highlight(weak, "Weak prerequisite");
    } else {
      await what("The results summarise the score by concept.");
      await highlight(page.getByRole("heading", { name: /quiz results/i }), "Results");
    }
  },

  async 8(s) {
    await goto("/app");
    await where(s.n, "Dashboard", "/app");
    const card = page.getByRole("region", { name: "Next best step" });
    await what("Next best step: rule R1 walks prerequisite edges backwards to the first real gap.");
    await highlight(card, "Next best step (rule R1)");
  },

  async 9(s) {
    await goto("/app/graph");
    await where(s.n, "Knowledge map", "/app/graph");
    await what("The same graph, coloured by Riya's mastery: prerequisites sit above what builds on them.");
    const canvas = page.getByRole("img", { name: /^Knowledge map with/ });
    await canvas.waitFor({ timeout: T });
    await sleep(2500);
    await click(page.getByLabel("Cluster"));
    await page.getByLabel("Cluster").selectOption({ label: "Foundations" });
    await page.keyboard.press("Escape").catch(() => {});
    await what("Zooming into the foundations: strong concepts versus the weak recursion chain.");
    await canvas.evaluate((el) => {
      const cy = el._cyreg && el._cyreg.cy;
      if (!cy) return;
      const ids = new Set(["control_flow", "functions", "stack_heap_memory", "call_stack", "recursion", "arrays"]);
      const nodes = cy.nodes().filter((n) => ids.has(n.id()));
      cy.animate({ fit: { eles: nodes, padding: 110 } }, { duration: 1400 });
    });
    await sleep(1800);
    await highlight(canvas, "Foundations cluster", { scroll: false });
    await sleep(Math.max(3500, s.duration * 250));
    await clearHighlight();
    const pos = await canvas.evaluate((el) => {
      const cy = el._cyreg && el._cyreg.cy;
      const n = cy && cy.getElementById("call_stack");
      if (!n || n.empty()) return null;
      const r = el.getBoundingClientRect();
      const p = n.renderedPosition();
      return { x: r.left + p.x, y: r.top + p.y };
    });
    if (!pos) throw new Error("call_stack node not found on the map");
    await what("Selecting Function Calls & the Call Stack opens its details.");
    await moveTo(pos.x, pos.y, 900);
    await sleep(300);
    await page.mouse.click(pos.x, pos.y);
    const drawer = page.getByRole("dialog", { name: /Call Stack details/ }).or(page.getByLabel(/Call Stack details/));
    await highlight(drawer.first(), "Concept details");
  },

  async 10(s) {
    await switchTo("admin", "Switching to the administrator account");
    await goto("/admin/moderation");
    await curtain(null);
    await where(s.n, "Admin · Moderation", "/admin/moderation");
    await what("Reported answers wait in the moderation queue for a reviewer.");
    const card = page.getByRole("article").filter({ hasText: plan.reportComment }).first();
    await highlight(card, "Reported answer");
    await sleep(Math.max(5000, s.duration * 400));
    await goto("/admin/proposals");
    await where(s.n, "Admin · Proposals", "/admin/proposals");
    await what("An edge proposed by the language model waits for human approval.");
    const item = page.getByRole("list", { name: "Proposals" }).getByRole("button").filter({ hasText: /Call Stack/ }).first();
    await click(item);
    const detail = page.getByRole("article", { name: "Proposal detail" });
    await highlight(detail, "Awaiting human review");
  },

  async 11(s) {
    await goto("/how-it-works");
    await where(s.n, "How it works", "/how-it-works");
    await what("The pipeline in five steps; the same graph also drives the recommender.");
    await sleep(1500);
    const block = page.locator("#graphrag");
    await smoothScrollTo(block, 80);
    await highlight(block, "GraphRAG in five steps", { scroll: false });
  },

  async 12(s) {
    await page.goto(pathToFileURL(plan.closingCard).href);
    await setMode();
    await what("Phase I: working prototype. Phase II: live AI, deployment, real evaluation, user study.");
  },
};

async function answerQuestion(q, key, wrong) {
  if (!key) throw new Error(`no answer key for ${q.id}`);
  const t = q.type;
  if (t === "mcq" || t === "multi_select") {
    const group = page.getByRole(t === "mcq" ? "radiogroup" : "group", { name: "Options" });
    const opts = group.getByRole(t === "mcq" ? "radio" : "checkbox");
    const ids = (q.options || []).map((o) => o.id);
    let pick;
    if (t === "mcq") pick = [wrong ? ids.find((id) => id !== key.answer) : key.answer];
    else pick = wrong ? [ids.find((id) => !key.answer.includes(id))] : key.answer;
    for (const id of pick) await click(opts.nth(ids.indexOf(id)), { pause: 150 });
  } else if (t === "true_false") {
    const value = wrong ? !key.answer : key.answer;
    const group = page.getByRole("radiogroup", { name: "True or false" });
    await click(group.getByRole("radio", { name: value ? "True" : "False" }), { pause: 150 });
  } else {
    const box = page.locator(`[id="answer-${q.id}"]`);
    const text = wrong ? (t === "code_output" ? "0" : "I think it just runs out of time.") : String(key.answer);
    if (text.length > 60) {
      await click(box);
      await box.fill(text);
    } else {
      await type(box, text, 30);
    }
  }
}

// Sync markers: a full-screen magenta frame at a logged recorder time, before and after the
// scenes. make_video.py finds them in the video and maps recorder time to video time exactly.
const syncMarks = [];
async function syncFlash() {
  await page.setContent('<html style="background:#07060B;height:100%"></html>');
  await sleep(1200);
  await page.evaluate(
    () =>
      new Promise((done) => {
        const d = document.createElement("div");
        d.id = "cgx-sync";
        d.style.cssText = "position:fixed;inset:0;background:#FF00FF;z-index:2147483647";
        document.body.appendChild(d);
        requestAnimationFrame(() => requestAnimationFrame(done));
      }),
  );
  syncMarks.push(now());
  await sleep(800);
  await page.evaluate(() => document.getElementById("cgx-sync")?.remove());
  await sleep(600);
}

// ---------------------------------------------------------------- run
const timings = [];
await sleep(2000); // pre-roll: the video can start a little after the page exists
await syncFlash();
await setMode().catch(() => {});
for (const s of plan.scenes) {
  let status = "skipped";
  let error = null;
  let start = now();
  for (let attempt = 1; attempt <= 2; attempt++) {
    start = now();
    try {
      await ov("reset", null).catch(() => {});
      await scenes[s.n](s);
      const holdUntil = start + s.duration;
      while (now() < holdUntil) await sleep(50);
      await sleep(plan.tailPause * 1000);
      status = "ok";
      error = null;
      break;
    } catch (e) {
      error = String(e && e.message ? e.message : e).split("\n")[0];
      log(`scene ${s.n} attempt ${attempt} failed: ${error}`);
      await curtain(null).catch(() => {});
    }
  }
  const end = now();
  timings.push({ n: s.n, title: s.title, start, end, status, error });
  if (s.n === plan.midSyncAfter) {
    await ov("reset", null).catch(() => {});
    await syncFlash(); // middle sync check (between scenes, cut from the video)
  }
  log(`scene ${s.n} ${status} ${start.toFixed(2)}–${end.toFixed(2)} s`);
}
await ov("reset", null).catch(() => {});
await ov("mode", "").catch(() => {});
await syncFlash();
const recordedSeconds = now();
const video = page.video();
await context.close();
await browser.close();
const raw = path.join(plan.outDir, "raw.webm");
renameSync(await video.path(), raw);
writeFileSync(
  path.join(plan.outDir, "timings.json"),
  JSON.stringify({ recordedSeconds, syncMarks, scenes: timings }, null, 2),
);
log(`done: ${raw} (${recordedSeconds.toFixed(1)} s)`);
