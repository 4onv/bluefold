// Real empty store and sample project. Provider snapshots and nonempty usage rows are fixtures.
import assert from "node:assert/strict"
import { spawn } from "node:child_process"
import { mkdirSync, mkdtempSync, realpathSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { chromium } from "playwright"

const root = fileURLToPath(new URL("../", import.meta.url))
const place = realpathSync(mkdtempSync(join(tmpdir(), "bluefold-usage-")))
const screens = process.argv[2]
if (screens) mkdirSync(screens, { recursive: true })
const env = { PATH: "/usr/bin:/bin", HOME: place, BLUEFOLD_HOME: join(place, ".bluefold"), UV_OFFLINE: "1" }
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
    backend.on("exit", () => reject(Error("Test service exited")))
  })
  const errors = []
  browser = await chromium.launch()
  page = await browser.newPage({ userAgent: "Mozilla/5.0 (Macintosh) BluefoldDesktop/test", viewport: { width: 1250, height: 820 } })
  page.setDefaultTimeout(12000)
  page.on("pageerror", e => errors.push(e.message))
  let populated = false, windows = false, expired = true, discoveries = 0
  const refreshes = []
  const plans = {
    claude: { name: "Claude Code", plan: "Claude Max", used: 16 },
    codex: { name: "Codex", plan: "Plus", used: 31 },
  }
  const time = minutes => new Date(Date.now() + minutes * 60_000).toISOString()
  const spent = { questions: 12, inputTokens: 4102, outputTokens: 500, uncounted: 2 }
  const unknown = { questions: 3, inputTokens: 0, outputTokens: 0, uncounted: 3 }
  await page.route("**/*", route => {
    const request = route.request(), url = new URL(request.url())
    if (url.origin !== new URL(address).origin) {
      errors.push(url.origin)
      return route.abort()
    }
    const reply = json => route.fulfill({ json })
    if (windows && url.pathname === "/api/platform") return reply("windows")
    if (url.pathname === "/api/agents") {
      discoveries++
      return reply([{ id: "claude", name: plans.claude.name, kind: "program", installed: true, signedIn: true, models: null }])
    }
    if (url.pathname === "/api/agent_choices") {
      const { agent, refresh } = request.postDataJSON()
      if (windows) errors.push(agent)
      if (refresh) refreshes.push([agent, refresh])
      if (!refresh && !populated) return reply(null)
      const { plan, used } = plans[agent]
      return reply({
        agent, usageAt: time(-1), models: [],
        usage: { plan, windows: [
          { name: "5 hours", usedPercent: used, resetsAt: time(150), models: null },
          { name: "Week", usedPercent: agent === "claude" ? 41 : 86, resetsAt: time(agent === "codex" && expired ? -30 : 3120), models: null },
        ] },
      })
    }
    if (populated && url.pathname === "/api/usage_overview") {
      assert.ok(request.postDataJSON().project)
      return reply({
        cachedAgents: ["claude", "codex"],
        project: {
          traces: { count: 30, tokenCount: 28, totalTokens: 36987, costCount: 0, totalCostUsd: null },
          inference: { count: 24, tokenCount: 24, totalTokens: 14500, costCount: 18, totalCostUsd: 0.014 },
        },
      })
    }
    if (populated && url.pathname === "/api/agent_questions") {
      const { days } = request.postDataJSON()
      return reply({ days, agents: days === 7 ? [] : [
        { agent: "claude", name: plans.claude.name, ...spent, lastAt: time(-2), uses: [{use:"review", ...spent}], models: [{ model: "Opus 5.6", ...spent }] },
        { agent: "codex", name: plans.codex.name, ...unknown, lastAt: time(-5), uses: [{use:"research", ...unknown}], models: [{ model: null, ...unknown }] },
      ] })
    }
    return route.continue()
  })
  const nav = name => page.locator("aside").getByRole("link", { name, exact: true })
  const button = name => page.getByRole("button", { name, exact: true })
  const text = value => page.getByText(value, { exact: true })
  const shot = async name => {
    await page.evaluate(() => document.fonts.ready)
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name)
    if (screens) await page.screenshot({ path: join(screens, name + ".png"), fullPage: true, animations: "disabled" })
  }
  await page.goto(address)
  await nav("Usage").click()
  await text("Open a project to see trace and inference costs.").waitFor()
  await text("No agent requests in the last 30 days.").waitFor()
  assert.equal(discoveries, 0)
  await shot("empty")
  await button("Find agents").click()
  await button("Check Claude Code usage").waitFor()
  assert.equal(discoveries, 1)
  assert.deepEqual(refreshes, [])
  await button("Check Claude Code usage").click()
  await text("16% used").waitFor()
  assert.deepEqual(refreshes, [["claude", "usage"]])
  await nav("Home").click()
  await button("Open sample project").click()
  await button("Try a fix").waitFor()
  await nav("Usage").click()
  await text("No measured traces or inference requests yet.").waitFor()

  // Reload without any discovered programs. Only cached plan data should be read.
  populated = true
  await page.reload()
  await text("Reset since then. Refresh to see the new number").waitFor()
  assert.equal(await page.getByRole("progressbar").count(), 3)
  assert.equal(discoveries, 1)
  assert.deepEqual(refreshes, [["claude", "usage"]])
  expired = false
  await button("Refresh Codex usage").click()
  await text("86% used").waitFor()
  assert.deepEqual(refreshes, [["claude", "usage"], ["codex", "usage"]])
  const table = name => page.getByRole("table", { name, exact: true })
  const summary = await table("Project usage").innerText()
  assert.match(summary, /36,987.*?From 28 of 30.*?Not reported/s)
  assert.match(summary, /14,500.*?\$0\.014.*?From 18 of 24/s)
  const history = await table("Agent requests").innerText()
  assert.match(history, /Claude Code.*?4,602.*?From 10 of 12/s)
  assert.match(history, /Codex.*?Not reported/s)
  assert.match(history, /Total.*?15.*?4,602.*?From 10 of 15/s)
  await shot("usage")
  await text("Request details").click()
  await text("4,102 in · 500 out").waitFor()
  await text("Trace reviews · 12").waitFor()
  await page.getByRole("radio", { name: "7 days" }).click()
  await text("No agent requests in the last 7 days.").waitFor()
  await page.getByRole("radio", { name: "90 days" }).click()
  await table("Agent requests").waitFor()
  await page.emulateMedia({ colorScheme: "dark" })
  await page.waitForSelector("html.dark")
  await shot("usage-dark")
  await page.setViewportSize({ width: 320, height: 750 })
  await shot("usage-narrow")
  await page.setViewportSize({ width: 1250, height: 820 })
  windows = true
  await page.reload()
  await text("Restart with WSL 2 to check subscription limits.").waitFor()
  await table("Project usage").waitFor()
  assert.equal(await button("Find agents").count(), 0)
  assert.equal(discoveries, 1)
  assert.equal(refreshes.length, 2)
  assert.deepEqual(errors, [])
  console.log("Usage page, explicit quota refresh, project coverage and request history passed.")
} catch (e) {
  if (page) console.error((await page.locator("body").innerText()).slice(-1100))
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
