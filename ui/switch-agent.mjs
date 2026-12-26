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
    { ...cli, id: "ollama", name: "Ollama", maker: "Ollama", kind: "server", offline: true, models: ["small", "large"] }
  ]
  const errors = []
  let discoveries = 0, run = false
  browser = await chromium.launch()
  page = await browser.newPage({ userAgent: "Mozilla/5.0 (Macintosh) BluefoldDesktop/test BluefoldNativeMenu/1", viewport: { width: 1250, height: 820 } })
  page.setDefaultTimeout(6500)
  page.on("pageerror", e => errors.push(e.message))
  await page.route("**/*", route => {
    const url = new URL(route.request().url())
    if (url.origin !== new URL(address).origin || /\/(improve|review_trace|recommend_papers|test_agent|paper_query)$/.test(url.pathname)) {
      errors.push(url.pathname)
      return route.abort()
    }
    if (url.pathname === "/api/agents") {
      discoveries++
      return route.fulfill({ json: agents })
    }
    if (run && url.pathname === "/api/runs") return route.fulfill({ json: [{ run: "run-001", state: "finished", origin: "made here", practiceLossAfter: 1 }] })
    return route.continue()
  })
  const button = name => page.getByRole("button", { name, exact: true })
  const radio = name => page.getByRole("menuitemradio", { name })
  const sidebar = name => page.locator("aside").getByRole("link", { name, exact: true }).click()
  const menu = detail => page.evaluate(detail => window.dispatchEvent(new CustomEvent("bluefold-navigation", { detail })), detail)
  const title = name => button("Switch agent").filter({ hasText: name }).waitFor()
  const field = name => page.getByLabel(name, { exact: true })
  const choose = async (name, display = name) => {
    await button("Switch agent").click()
    await radio(name).click()
    await title(display)
  }
  const shot = async name => {
    await page.mouse.move(405, 32)
    await page.waitForTimeout(220)
    if (screens) await page.screenshot({ path: join(screens, name + ".png") })
  }
  await page.goto(address)
  await title("Agent")
  assert.equal(discoveries, 0)
  await choose("Codex")
  await page.reload()
  await title("Codex")
  assert.equal(discoveries, 1)
  await menu("research")
  await button("Use agent").click()
  await field("Research agent").filter({ hasText: "Codex" }).waitFor()
  await choose("Claude Code")
  await field("Research agent").filter({ hasText: "Claude Code" }).waitFor()
  await menu("eval")
  await button("Open sample project").click()
  await page.getByRole("link", { name: "RF-018 · 1.7 · fail" }).click()
  await button("Switch agent").click()
  await radio("Codex").waitFor()
  await shot("switch-agent")
  await page.keyboard.press("Escape")
  await button("Agent review").click()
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
  await page.locator("#model").fill("custom")
  await page.locator("#examples").fill("3")
  await page.locator("#examples").blur()
  await choose("Claude Code")
  await field("Training agent").filter({ hasText: "Claude Code" }).waitFor()
  await page.waitForFunction(() => document.querySelector("#model")?.value === "" && document.querySelector("#examples")?.value === "0")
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
  await choose("No agent", "Agent")
  await page.reload()
  await title("Agent")
  await menu("home")
  await button("Evidence").click()
  assert.equal(await button("Evidence").getAttribute("aria-expanded"), "false")
  await menu("sidebar")
  await page.locator("aside[data-collapsed]").waitFor()
  await menu("sidebar")
  await page.locator("aside:not([data-collapsed])").waitFor()
  assert.deepEqual(errors, [])
  console.log("Agent persistence, macOS navigation, cross-screen switching, training consent reset, fixed mode and unavailable providers passed.")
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
