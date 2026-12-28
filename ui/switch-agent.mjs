// From ui after npm run build. The store and sample traces are real. No external program is called.
import assert from "node:assert/strict"
import { spawn } from "node:child_process"
import { mkdirSync, mkdtempSync, realpathSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { chromium } from "playwright"

const root = fileURLToPath(new URL("../", import.meta.url))
const place = realpathSync(mkdtempSync(join(tmpdir(), "bluefold-switch-")))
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
  const cli = { installed: true, signedIn: true, kind: "program", offline: false, models: null }
  const agents = [
    { ...cli, id: "codex", name: "Codex", maker: "OpenAI" },
    { ...cli, id: "claude", name: "Claude Code", maker: "Anthropic" },
    { ...cli, id: "cursor", name: "Cursor", maker: "Cursor" },
    { ...cli, id: "ollama", name: "Ollama", maker: "Ollama", kind: "server", offline: true, models: ["small", "large"] }
  ]
  const hours = n => new Date(Date.now() + n * 3_600_000).toISOString()
  const level = (level, model = null) => ({ level, model })
  const model = (id, name, more = {}) => ({ id, name, note: null, default: false, older: false, efforts: [], effort: null, ...more })
  const many = Array.from({ length: 40 }, (_, i) => model("claude-old-" + i, "Old " + i, { older: true }))
  const said = {
    claude: {
      usual: "Opus 5.6", usage: { plan: "Claude Max", windows: [
        { name: "5 hours", usedPercent: 16, minutes: 300, resetsAt: hours(3.4), models: null },
        { name: "Week", usedPercent: 41, minutes: 10080, resetsAt: hours(63), models: null },
        { name: "Week, Fable", usedPercent: 86, minutes: 10080, resetsAt: hours(63), models: ["claude-fable-5-2"] }] },
      models: [
        model("claude-opus-5-6", "Opus 5.6", { note: "For complex work", default: true, efforts: ["low", "medium", "high"].map(l => level(l)) }),
        model("claude-fable-5-2", "Fable 5.2", { note: "For the hardest and longest tasks", efforts: ["low", "medium", "high"].map(l => level(l)) }),
        model("claude-haiku-5-5", "Haiku 5.5", { note: "Fastest for quick answers" }), ...many]
    },
    codex: { usual: "GPT-6.1-Sol", models: [model("gpt-6.1-sol", "GPT-6.1-Sol", { default: true })], usage: { plan: "ChatGPT", windows: [{ name: "Week", usedPercent: 17, minutes: 10080, resetsAt: hours(90), models: null }] } },
    cursor: {
      usual: "Sun 5 Extended Thinking 300K Max", usage: { plan: "Cursor Pro", windows: [] }, usageNote: "Cursor's CLI does not report how much of your plan is used", usageLink: "https://cursor.com/dashboard",
      models: [model("sun-5-high", "Sun 5", { efforts: [level("low", "sun-5-low"), level("high", "sun-5-high")], effort: "high" })]
    }
  }
  const errors = [], asked = [], sent = [], kept = new Set()
  let discoveries = 0, run = false, hold = null
  browser = await chromium.launch()
  page = await browser.newPage({ userAgent: "Mozilla/5.0 (Macintosh) BluefoldDesktop/test BluefoldNativeMenu/1", viewport: { width: 1250, height: 820 } })
  page.setDefaultTimeout(6500)
  page.on("pageerror", e => errors.push(e.message))
  await page.route("**/*", route => {
    const url = new URL(route.request().url())
    if (/\/(improve|review_trace|diagnose_traces|draft_prompt|run_experiment)$/.test(url.pathname)) {
      sent.push(route.request().postDataJSON())
      return route.fulfill({ status: 400, json: { error: "This agent is a stand-in", code: "agent_failed", detail: null, link: null } })
    }
    if (url.origin !== new URL(address).origin || /\/(recommend_papers|test_agent|paper_query)$/.test(url.pathname)) {
      errors.push(url.pathname)
      return route.abort()
    }
    if (url.pathname === "/api/agents") {
      discoveries++
      return Promise.resolve(hold).then(() => route.fulfill({ json: agents }))
    }
    // Like the real one: the last answer costs nothing, and only a refresh starts a program.
    if (url.pathname === "/api/agent_choices") {
      const { agent, refresh } = route.request().postDataJSON()
      if (refresh) { asked.push(agent + " " + refresh); kept.add(agent) }
      return route.fulfill({ json: said[agent] && kept.has(agent) ? { agent, takesModel: true, modelsNote: null, modelsAt: hours(0), usageNote: null, usageLink: null, usageAt: hours(0), ...said[agent] } : null })
    }
    if (run && url.pathname === "/api/runs") return route.fulfill({ json: [{ run: "run-001", state: "finished", origin: "made here", practiceLossAfter: 1 }] })
    return route.continue()
  })
  const button = name => page.getByRole("button", { name, exact: true })
  const radio = name => page.getByRole("radio", { name })
  const panel = page.getByRole("dialog", { name: "Agent for new requests" })
  const close = async () => { await page.keyboard.press("Escape"); await panel.waitFor({ state: "detached" }) }
  const sidebar = name => page.locator("aside").getByRole("link", { name, exact: true }).click()
  const menu = detail => page.evaluate(detail => window.dispatchEvent(new CustomEvent("bluefold-navigation", { detail })), detail)
  const title = name => button("Switch agent").filter({ hasText: name }).waitFor()
  const field = name => page.getByLabel(name, { exact: true })
  const choose = async (name, display = name) => {
    await button("Switch agent").click()
    await radio(name).click()
    await title(display)
    await close()
  }
  const pick = async (field, model) => {
    await field.click()
    await page.getByRole("option", { name: model }).click()
  }
  const shot = async name => {
    await page.mouse.move(405, 32)
    await page.waitForTimeout(220)
    if (screens) await page.screenshot({ path: join(screens, name + ".png") })
  }
  await page.goto(address)
  await title("Choose agent")
  assert.equal(discoveries, 0)
  await choose("Codex")
  await page.reload()
  await title("Codex")
  await title("17%")
  assert.equal(discoveries, 1)
  assert.deepEqual(asked, ["codex old"], "Nothing is asked on startup, and an agent that was never chosen is not asked")

  // A limit that has started again since the last answer is not known. Neither that nor Home's agent mode asks the program by itself.
  const week = said.codex.usage.windows[0], later = week.resetsAt
  week.resetsAt = hours(-1)
  await Promise.all([page.waitForResponse(r => r.url().endsWith("/api/agent_choices")), page.reload()])
  await title("Codex")
  await page.getByRole("radio", { name: "Agent", exact: true }).click()
  await page.getByLabel("What would you like to improve?").waitFor()
  assert.doesNotMatch(await button("Switch agent").innerText(), /%/)
  assert.deepEqual([discoveries, ...asked], [1, "codex old"])
  await button("Switch agent").click()
  await panel.getByText("Reset since then").waitFor()
  await panel.getByText("Not known").waitFor()
  week.resetsAt = later
  await close()

  // One panel for the agent, its model, how hard it thinks and the plan. The arrow keys only pass over an agent.
  let release
  hold = new Promise(done => { release = done })
  await page.reload()
  await title("Codex")
  await button("Switch agent").click()
  await panel.getByText("Checking availability").waitFor()
  assert.equal(await radio("No agent").getAttribute("aria-checked"), "false", "Nothing is marked while the agents are not known yet")
  release()
  hold = null
  await radio("Codex").focus()
  await page.keyboard.press("ArrowDown")
  assert.equal(await radio("Claude Code").evaluate(e => e === document.activeElement), true)
  assert.equal(await radio("Codex").getAttribute("aria-checked"), "true")
  await page.keyboard.press("Enter")
  await title("Claude Code")
  await panel.getByText("Claude Max plan").waitFor()
  assert.equal(await panel.getByText("Close to a limit").count(), 0, "The limit of another model is no warning")
  await pick(field("Model"), /^Fable 5.2/)
  await panel.getByText("Close to a limit").waitFor()
  await title("86%")
  await field("Effort").click()
  await page.getByRole("option", { name: "High", exact: true }).click()
  await field("Model").click()
  await page.getByLabel("Find a model of Claude Code").fill("claude-next-6")
  await page.keyboard.press("Enter")
  await title("claude-next-6")
  await pick(field("Model"), /^Opus 5.6/)
  await title("Opus 5.6")
  await title("41%")
  await radio("Cursor").click()
  await panel.getByRole("link", { name: "Open account page" }).waitFor()
  assert.equal(await field("Model").getByText("Default", { exact: true }).evaluate(e => e.scrollWidth <= e.clientWidth), true, "A long name leaves the word Default whole")
  await pick(field("Model"), /^Sun 5/)
  await field("Effort").click()
  await page.getByRole("option", { name: "Low" }).click()
  await field("Effort").filter({ hasText: "Low" }).waitFor()
  const saved = () => page.evaluate(async () => (await fetch("/api/agent_preference", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })).json())
  await page.waitForFunction(async () => (await (await fetch("/api/agent_preference", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })).json()).model === "sun-5-low")
  assert.match(await button("Switch agent").getAttribute("title"), /Sun 5 · low effort/)
  assert.deepEqual((await saved()).effort, null, "Cursor has an ID of its own for each effort")
  await radio("Claude Code").click()
  await title("Opus 5.6")
  assert.deepEqual((({ model, effort }) => ({ model, effort }))((await saved()).earlier.claude), { model: "claude-opus-5-6", effort: null })
  await radio("Codex").click()
  await title("Codex")
  await close()
  asked.length = 0
  await menu("research")
  await button("Use agent").click()
  await field("Research agent").filter({ hasText: "Codex" }).waitFor()
  await choose("Claude Code")
  await field("Research agent").filter({ hasText: "Claude Code" }).waitFor()
  await field("Research model").filter({ hasText: "Opus 5.6" }).waitFor()
  await page.getByLabel(/^Research question/).fill("How can I measure this?")
  assert.equal(await button("Suggest keywords").isEnabled(), true)
  await menu("eval")
  await button("Open sample project").click()
  await page.getByRole("link", { name: "RF-018 · 1.7 · fail" }).click()
  await button("Switch agent").click()
  await radio("Codex").waitFor()
  await shot("switch-agent")
  await close()

  // A list inside a dialog can be scrolled, and the review goes out with what was chosen. Then the usage is asked again.
  await button("Agent review").click()
  await field("Review model").click()
  await page.getByRole("option", { name: /^More models/ }).click()
  const list = page.getByRole("listbox", { name: "Models" })
  await list.hover()
  await page.mouse.wheel(0, 500)
  await page.waitForFunction(() => document.querySelector('[role="listbox"][aria-label="Models"]').scrollTop > 100)
  await page.keyboard.press("Escape")
  await list.waitFor({ state: "detached" })
  await page.getByRole("heading", { name: "Ask an agent to investigate" }).waitFor()
  await field("Review effort").click()
  await page.getByRole("option", { name: "Low" }).click()
  await page.getByRole("dialog").getByText("Week: 41% used").waitFor()
  asked.length = 0
  await button("Send for review").click()
  await page.getByText("This agent is a stand-in").waitFor()
  const { agent, model: used, effort } = sent.pop()
  assert.deepEqual([agent, used, effort], ["claude", "claude-opus-5-6", "low"])
  assert.deepEqual(asked, ["claude usage"])
  await field("Review agent").filter({ hasText: "Claude Code" }).click()
  await page.getByRole("option", { name: "Codex" }).click()
  await field("Review agent").filter({ hasText: "Codex" }).waitFor()
  await menu("home")
  await button("Cancel").click()
  await title("Codex")
  run = true
  await page.goto(new URL("/#/improve", address).href)
  await page.reload()
  await button("Fixed plan").waitFor()
  assert.equal(await button("Fixed plan").getAttribute("aria-pressed"), "true")
  await button("Use agent").click()
  await field("Training agent").filter({ hasText: "Codex" }).waitFor()
  const examples = async () => { await page.locator("#examples").fill("3"); await page.locator("#examples").blur() }
  const reset = () => page.waitForFunction(() => document.querySelector("#examples")?.value === "0")
  await examples()
  await pick(field("Training model"), /^GPT-6.1-Sol/)
  await reset()
  await examples()
  await choose("Claude Code")
  await field("Training agent").filter({ hasText: "Claude Code" }).waitFor()
  await reset()
  // An agent with a chosen model stays usable after the window was closed.
  await page.reload()
  await button("Use agent").click()
  await field("Training model").filter({ hasText: "Opus 5.6" }).waitFor()
  await field("Training effort").filter({ hasText: "Low effort" }).waitFor()
  await button("Plan and train").click()
  await page.getByText("This agent is a stand-in").waitFor()
  assert.deepEqual((({ agent, model, effort, examples }) => [agent, model, effort, examples])(sent.pop()), ["claude", "claude-opus-5-6", "low", 0])
  // The analysis of many traces on Home goes out with the same choice.
  await page.goto(new URL("/#/home", address).href)
  await page.getByRole("radio", { name: "Agent", exact: true }).click()
  await button("Preview analysis").click()
  await field("Analysis model").filter({ hasText: "Opus 5.6" }).waitFor()
  await button("Send for analysis").click()
  await page.getByText("This agent is a stand-in").waitFor()
  assert.deepEqual((({ agent, model, effort }) => [agent, model, effort])(sent.pop()), ["claude", "claude-opus-5-6", "low"])
  // Both requests of a prompt experiment as well. Another effort needs a new approval, and the usage is asked again.
  await sidebar("Monitor")
  await page.getByRole("link", { name: "RF-018 · 1.7 · fail" }).click()
  await page.getByRole("link", { name: "Reply after a tool error" }).click()
  await page.getByRole("link", { name: "Prompt experiment", exact: true }).click()
  await button("Draft with agent").click()
  await field("Goal").fill("Do not confirm without a receipt.")
  await button("Preview draft request").click()
  const approval = page.getByRole("checkbox"), told = text => page.getByText(text).waitFor()
  await told(/once to Claude Code · Opus 5.6 · low effort\./)
  await approval.check()
  await field("Draft effort").click()
  await page.getByRole("option", { name: "High", exact: true }).click()
  await told(/once to Claude Code · Opus 5.6 · high effort\./)
  assert.equal(await approval.isChecked(), false)
  assert.equal(await button("Draft prompt").isDisabled(), true)
  await approval.check()
  asked.length = 0
  await button("Draft prompt").click()
  await page.getByText("This agent is a stand-in").waitFor()
  assert.deepEqual((({ agent, model, effort }) => [agent, model, effort])(sent.pop()), ["claude", "claude-opus-5-6", "high"])
  assert.deepEqual(asked, ["claude usage"])
  await button("Cancel draft").click()
  await field("Candidate instruction").fill("Return unknown without a receipt.")
  await button("Save and review").click()
  await field("Candidate version").fill("receipt")
  await told(/8 cases to Claude Code · Opus 5.6 · high effort\./)
  await approval.check()
  await button("Run experiment").click()
  await page.getByText("This agent is a stand-in").waitFor()
  assert.deepEqual((({ agent, model, effort, version }) => [agent, model, effort, version])(sent.pop()), ["claude", "claude-opus-5-6", "high", "receipt"])
  assert.equal(sent.length, 0)
  await page.goto(new URL("/#/improve", address).href)
  await button("Use agent").click()
  await choose("Ollama")
  await field("Training model").filter({ hasText: "small" }).click()
  await page.getByRole("option", { name: "large" }).click()
  await field("Training model").filter({ hasText: "large" }).waitFor()
  await sidebar("Research")
  await button("Use agent").click()
  await field("Research model").filter({ hasText: "large" }).waitFor()
  agents.pop()
  await button("Refresh").click()
  await page.getByText(/large is unavailable/).waitFor()
  assert.equal(await button("Suggest keywords").isEnabled(), false)
  await choose("No agent", "Choose agent")
  await page.reload()
  await title("Choose agent")
  await menu("home")
  assert.equal(await button("Evidence").getAttribute("aria-expanded"), "false")
  await button("Evidence").click()
  assert.equal(await button("Evidence").getAttribute("aria-expanded"), "true")
  await button("Evidence").click()
  assert.equal(await button("Evidence").getAttribute("aria-expanded"), "false")
  await menu("sidebar")
  await page.locator("aside[data-collapsed]").waitFor()
  await menu("sidebar")
  await page.locator("aside:not([data-collapsed])").waitFor()
  // The same choice controls Settings, the toolbar and future requests.
  await menu("settings")
  const settings = page.getByRole("dialog", { name: "Settings", exact: true })
  await settings.getByRole("tab", { name: "Agents" }).click()
  await pick(settings.getByLabel("Default agent"), "Claude Code")
  await pick(settings.getByLabel("Model", { exact: true }), /^Opus 5\.6/)
  await pick(settings.getByLabel("Reasoning effort"), /^Low$/)
  await shot("agent-settings")
  await settings.getByRole("button", { name: "Close", exact: true }).click()
  await title("Claude Code")
  assert.match(await button("Switch agent").getAttribute("title"), /Opus 5.6 · low effort/)
  await page.reload()
  await title("Claude Code")
  await button("Settings").click()
  await settings.getByRole("tab", { name: "Agents" }).click()
  await settings.getByLabel("Reasoning effort").filter({ hasText: "Low" }).waitFor()
  await pick(settings.getByLabel("Default agent"), "No agent")
  await settings.getByRole("button", { name: "Manage agents…" }).click()
  await title("Choose agent")
  await page.waitForURL("**/#/agents")

  // A saved choice can need setup. Keep it visible without showing the last account's quota.
  const claude = agents.find(a => a.id === "claude")
  Object.assign(claude, { signedIn: false, signIn: "claude auth login", version: "2.1.353", plans: "Claude Pro, Max or Team plan, or an API key" })
  Object.assign(agents[0], { signIn: "codex login", account: "ChatGPT plan", version: "0.180.0" })
  Object.assign(agents[2], { account: "Cursor account" })
  Object.assign(said.codex.models[0], { efforts: [level("low"), level("high")], effort: "high" })
  agents.push(
    { ...cli, id: "gemini", name: "Gemini CLI", signedIn: null, plans: "Gemini Code Assist Standard or Enterprise, or an API key" },
    { ...cli, id: "antigravity", name: "Antigravity", installed: false, signedIn: null, link: "https://antigravity.google/download" },
    ...["Ollama", "LM Studio", "llama.cpp"].map((name, i) => ({ ...cli, id: ["ollama", "lmstudio", "llamacpp"][i], name, kind: "server", installed: false, signedIn: null, offline: true, link: "https://example.org/setup" })),
    { id: "fixed", name: "Fixed plan", kind: "plan", installed: true, offline: true },
  )
  await page.evaluate(async () => fetch("/api/set_agent_preference", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ agent: "claude", model: "claude-opus-5-6", effort: "low" }) }))
  await page.emulateMedia({ colorScheme: "dark" })
  asked.length = 0
  await page.reload()
  await title("Sign in required")
  await button("Copy sign-in command").waitFor()
  assert.equal((await saved()).agent, "claude")
  assert.doesNotMatch(await button("Switch agent").innerText(), /%|Opus/)
  assert.equal(await page.getByText("Fixed plan", { exact: true }).count(), 0)
  await button("Set Gemini CLI as default").waitFor()
  assert.deepEqual(asked, [])
  await shot("agents-sign-in")
  const fits = async width => {
    await page.setViewportSize({ width, height: 850 })
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0)
  }
  await fits(390)
  await shot("agents-narrow")
  await fits(1250)
  await button("Switch agent").click()
  await panel.getByText(/Sign in required/).waitFor()
  assert.equal(await radio("Claude Code").count(), 0)
  await close()
  const setDefault = button("Set Codex as default")
  const rest = await setDefault.evaluate(el => getComputedStyle(el).boxShadow)
  await button("Codex details").focus()
  await page.keyboard.press("Tab")
  assert.ok(await setDefault.evaluate(el => el.matches(":focus-visible")))
  const ring = await setDefault.evaluate(el => getComputedStyle(el).boxShadow)
  assert.notEqual(ring, "none")
  assert.notEqual(ring, rest, "The outline button's resting shadow must not hide keyboard focus")
  await page.keyboard.press("Enter")
  await title("Codex")
  await pick(field("Default model"), /^GPT-6.1-Sol/)
  await field("Reasoning effort").click()
  const checked = page.locator('[data-slot="select-item"][data-state="checked"]')
  await checked.waitFor()
  await page.keyboard.press("ArrowDown")
  const low = page.getByRole("option", { name: "Low", exact: true })
  await page.locator('[data-slot="select-item"][data-highlighted]').filter({ hasText: /^Low$/ }).waitFor()
  await shot("effort-keyboard")
  assert.notEqual(await low.evaluate(el => getComputedStyle(el).backgroundColor), await checked.evaluate(el => getComputedStyle(el).backgroundColor))
  await page.keyboard.press("Enter")
  await title("GPT-6.1-Sol")
  assert.match(await button("Switch agent").getAttribute("title"), /low effort/)
  await button("Codex details").click()
  await page.getByText("17% used", { exact: true }).waitFor()
  await shot("agents-usage")
  await fits(390)
  await fits(1250)
  await page.emulateMedia({ colorScheme: "light" })
  await button("Codex details").click()
  await shot("agents-light")
  // Sign-in can also expire after discovery. A late refresh must not restore that account.
  let finish
  const delayed = new Promise(done => { finish = done })
  const pending = page.waitForRequest(r => r.url().endsWith("/api/agent_choices") && r.postDataJSON().refresh === "all")
  await page.route("**/api/agent_choices", async route => {
    await delayed
    await route.fallback()
  }, { times: 1 })
  await button("Codex details").click()
  await button("Refresh Codex usage").click()
  await pending
  await page.route("**/api/test_agent", route => {
    const { agent, model, effort } = route.request().postDataJSON()
    sent.push([agent, model, effort])
    return route.fulfill({ status: 400, json: { error: "Sign in to Codex", code: "agent_signed_out" } })
  }, { times: 1 })
  await button("Test connection").click()
  await title("Sign in required")
  assert.deepEqual(sent.pop(), ["codex", "gpt-6.1-sol", "low"])
  const late = page.waitForResponse(r => r.url().endsWith("/api/agent_choices"))
  finish()
  await late
  await page.getByText("codex login").waitFor()
  assert.doesNotMatch(await button("Switch agent").innerText(), /%|GPT/)
  assert.equal((await saved()).agent, "codex")
  week.usedPercent = 32
  asked.length = 0
  await button("Refresh agents").click()
  await title("32%")
  await title("GPT-6.1-Sol")
  assert.deepEqual(asked, ["codex all"])
  // A missing local model needs an explicit replacement, even if another model is available.
  const local = agents.find(a => a.id === "ollama")
  Object.assign(local, { installed: true, models: ["first", "second"] })
  await button("Refresh agents").click()
  await button("Set Ollama as default").click()
  await field("Default model").filter({ hasText: "first" }).waitFor()
  local.models = ["second"]
  await button("Refresh agents").click()
  await title("Model unavailable")
  await page.getByText("Choose a model to replace first.").waitFor()
  assert.equal((await saved()).model, "first")
  await pick(field("Default model"), "second")
  await title("second")
  await button("Clear default").click()
  await title("Choose agent")
  assert.equal(sent.length, 0)
  assert.deepEqual(errors, [])
  console.log("Agent, model and effort choices, plan usage, persistence, macOS navigation, cross-screen switching, training consent reset, fixed mode and unavailable providers passed.")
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
