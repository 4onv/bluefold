// From ui/ after npm run build. Same Playwright setup as clicks.mjs, no real account, GPU or download.
import assert from "node:assert/strict"
import { spawn } from "node:child_process"
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, realpathSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { chromium } from "playwright"

const place = realpathSync(mkdtempSync(join(tmpdir(), "bluefold-eval-")))
const root = fileURLToPath(new URL("../", import.meta.url))
const pictures = process.argv[2]
if (pictures) mkdirSync(pictures, { recursive: true })
const home = join(place, ".bluefold")
mkdirSync(home)
const reviewer = join(place, "review.cjs")
writeFileSync(reviewer, `const text = require('node:fs').readFileSync(0, "utf8")
if (text.includes("PRIVATE") || !text.includes("Review this redacted trace")) process.exit(1)
console.log(JSON.stringify({finding:"Tool failure detected.", hypothesis:"Missing fallback.", nextCheck:"Check the receipt.", evidence:[3]}))`)
writeFileSync(join(home, "agents.json"), JSON.stringify({ analyst: { name: "Test reviewer", command: [process.execPath, reviewer] } }))
const env = { ...process.env, PATH: "/usr/bin:/bin", HOME: place, USERPROFILE: place, BLUEFOLD_HOME: home, HF_HOME: join(place, "hf"), UV_OFFLINE: "1" }
const backend = spawn(join(root, ".venv/bin/bluefold"), ["open", "--no-browser", "--port", "0"], { cwd: place, env })
let browser, page
try {
  const address = await new Promise((resolve, reject) => {
    let text = ""
    backend.stdout.on("data", chunk => {
      text += chunk
      const found = text.match(/open at (http:\S+)/)
      if (found) resolve(found[1])
    })
    backend.on("error", reject)
    backend.on("exit", () => reject(new Error("Could not start the test server")))
  })
  browser = await chromium.launch()
  page = await browser.newPage({ viewport: { width: 1320, height: 860 }, colorScheme: "light" })
  page.setDefaultTimeout(8000)
  const errors = []
  page.on("pageerror", e => errors.push(e.message))
  page.on("response", r => { if (r.status() >= 400) errors.push(new URL(r.url()).pathname) })
  await page.route("**/*", route => {
    if (new URL(route.request().url()).origin !== new URL(address).origin) { errors.push("external request"); return route.abort() }
    return route.continue()
  })
  const button = name => page.getByRole("button", { name, exact: true })
  const link = name => page.getByRole("link", { name, exact: true })
  const nav = name => page.locator("aside").getByRole("link", { name, exact: true })
  const heading = name => page.getByRole("heading", { name, level: 1, exact: true }).waitFor()
  const field = name => page.getByLabel(name, { exact: true })
  const see = text => page.getByText(text, { exact: true }).first().waitFor()
  const choose = async (label, name) => { await field(label).click(); await page.getByRole("option", { name, exact: true }).click() }
  const shot = async name => {
    await page.waitForTimeout(250)
    if (pictures) await page.screenshot({ path: join(pictures, name + ".png"), fullPage: true })
    for (const width of [390, 1024, 1320]) {
      await page.setViewportSize({ width, height: 860 })
      await page.waitForTimeout(120)
      const over = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
      assert.equal(over, 0, name + " overflows at " + width)
    }
  }
  await page.goto(address)
  await heading("Welcome to Bluefold")
  await shot("home")
  await link("Open monitor").click()
  await button("Open sample project").waitFor()
  await shot("start")
  await button("Open sample project").click()
  await link("RF-018 · 1.7 · fail").waitFor()
  await shot("monitor")
  await link("RF-018 · 1.7 · fail").click()
  await heading("RF-018")
  await see("Execution trace")
  await shot("trace")
  await button("Step 6").click()
  await see("Step 6 of 6")
  await button("Replay steps").click()
  await button("Pause replay").click()
  await nav("Regression").click()
  await see("6 / 8")
  await see("7 / 8")
  await shot("regression")
  await button("Score a new version").click()
  await field("New version").fill("release-candidate")
  await field("Answers file").setInputFiles({ name: "response.jsonl", mimeType: "application/json", buffer: Buffer.from('{"id":"RF-018","response":"unknown"}') })
  await button("Score answers").click()
  await see("1 / 1")
  await see("0 / 1")
  await nav("Monitor").click()
  await link("Import trace").click()
  await heading("Import a trace")
  await field("Runtime log").setInputFiles({ name: "sample.jsonl", mimeType: "application/json", buffer: Buffer.from([
    { type: "thread.started", thread_id: "PRIVATE_ID" }, { type: "turn.started" },
    { type: "item.completed", item: { type: "command_execution", command: "PRIVATE_COMMAND", id: "x", exit_code: 1 } },
    { type: "item.completed", item: { type: "agent_message", id: "y", text: "PRIVATE_TEXT" } },
    { type: "turn.completed", usage: { input_tokens: 32, output_tokens: 4 } },
  ].map(r => JSON.stringify(r)).join("\n")) })
  await field("Case name").fill("Delivery")
  await field("Version").fill("v1")
  await shot("import")
  await button("Save trace").click()
  await heading("Delivery")
  await button("Label task").click()
  await field("Task input").fill("PRIVATE_LABEL")
  await field("Expected answer").fill("Pending")
  await field("Observed answer").fill("Delivered")
  await choose("Save to", "Training examples")
  await button("Save labels").click()
  await see("PRIVATE_LABEL")
  await button("Agent review").click()
  await choose("Review agent", "Test reviewer")
  assert.doesNotMatch(await page.getByRole("dialog").innerText(), /PRIVATE/)
  await button("Send for review").click()
  await see("Tool failure detected.")
  await page.reload()
  await see("Tool failure detected.")
  await nav("Training examples").click()
  await page.getByRole("radio", { name: "DPO" }).click()
  await field("Select Delivery · v1").check()
  await button("Continue to Train · 1").click()
  await heading("New run")
  await see("From Eval · 1 example")
  await shot("handoff")
  await field("Practice file").setInputFiles({ name: "practice.jsonl", mimeType: "application/json", buffer: Buffer.from('{"prompt":"Other question","chosen":"A","rejected":"B"}') })
  await see("Practice")
  const folder = join(place, "Bluefold", readdirSync(join(place, "Bluefold"))[0], "eval")
  assert.doesNotMatch(readFileSync(join(folder, "traces.sqlite3")).toString(), /PRIVATE_(TEXT|ID|COMMAND)/)
  const row = JSON.parse(readFileSync(join(folder, readdirSync(folder).find(name => name.endsWith(".jsonl")))))
  assert.equal(row.chosen, "Pending")
  assert.equal(row.rejected, "Delivered")
  await nav("Live trace").click()
  await field("Log file path").fill(join(root, "tests/files/trace-otlp.json"))
  await button("Start watching").click()
  await see("Execution trace")
  await button("Pause").click()
  await shot("live")
  await button("Stop").click()
  await nav("Monitor").click()
  await link("Delivery · v1 · fail").click()
  await button("Delete trace").click()
  await button("Delete").click()
  await heading("Agent monitor")
  await link("Delivery · v1 · fail").waitFor({ state: "detached" })
  assert.deepEqual(errors, [])
  console.log("Eval → Train passed: sample, replay, regression scoring, import, privacy, review, persistence, DPO handoff, live trace, delete, responsive layouts")
} catch (e) {
  if (page) console.error((await page.locator("body").innerText()).slice(-1350))
  throw e
} finally {
  await browser?.close()
  if (backend.exitCode === null && backend.pid) {
    const end = new Promise(resolve => backend.once("exit", resolve))
    backend.kill("SIGINT")
    await end
  }
  rmSync(place, { recursive: true, force: true })
}
