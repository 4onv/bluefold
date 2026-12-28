// From ui after npm run build. The store and sample traces are real. No external program is called.
import assert from "node:assert/strict"
import { spawn } from "node:child_process"
import { mkdirSync, mkdtempSync, realpathSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { chromium } from "playwright"

const root = fileURLToPath(new URL("../", import.meta.url))
const place = realpathSync(mkdtempSync(join(tmpdir(), "bluefold-settings-")))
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
  await page.route("**/*", route => {
    const url = new URL(route.request().url())
    if (url.origin !== new URL(address).origin) {
      errors.push("Unexpected connection to " + url.pathname)
      return route.abort()
    }
    if (url.pathname === "/api/agents") return route.fulfill({ json: [] })
    return route.continue()
  })
  const button = name => page.getByRole("button", { name, exact: true })
  const shot = async name => {
    if (screens) await page.screenshot({ path: join(screens, name + ".png"), fullPage: true })
  }
  const panel = page.getByRole("dialog", { name: "Settings", exact: true })
  const palette = name => panel.getByRole("radiogroup", { name: "Color theme" }).getByRole("radio", { name, exact: true })
  const sidebarColor = () => page.locator("aside[data-slot=sidebar]").evaluate(el => getComputedStyle(el).backgroundColor)
  const tab = name => panel.getByRole("tab", { name, exact: true })
  const field = name => panel.getByRole("combobox", { name, exact: true })
  const toggle = name => panel.getByRole("switch", { name, exact: true })
  const dismiss = async () => {
    await page.keyboard.press("Escape")
    await panel.waitFor({ state: "detached" })
  }
  async function saved() {
    await panel.getByText("Saving…").waitFor({ state: "hidden" })
    return page.evaluate(async () => (await fetch("/api/client_preferences", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: "{}"
    })).json())
  }
  const checkWidth = async name => {
    await page.waitForTimeout(220)
    const overflow = await panel.evaluate(root => [root, root.querySelector('[role="tabpanel"]:not([hidden])')].map(n => n.scrollWidth - n.clientWidth))
    assert.deepEqual(overflow, [0, 0], name + " overflows")
    await shot(name)
  }
  await page.goto(address)
  await button("Open sample project").waitFor()
  await page.keyboard.press("Meta+Comma")
  await panel.waitFor()
  await checkWidth("appearance")
  // Fit the standard appearance panel including its last action, without making a shorter window inaccessible.
  assert.ok(await panel.locator('[role="tabpanel"]:not([hidden])').evaluate(n => n.scrollHeight <= n.clientHeight + 1))
  assert.equal(await panel.locator(':focus-visible').count(), 1)
  await page.keyboard.press("ArrowDown")
  await field("Open on launch").waitFor()
  await tab("Appearance").click()
  assert.equal(await palette("Bluefold").getAttribute("aria-checked"), "true")
  const original = await sidebarColor()
  await palette("GitHub").click()
  const githubLight = await sidebarColor()
  assert.notEqual(githubLight, original)
  await checkWidth("github-light")
  await page.emulateMedia({ colorScheme: "dark" })
  await page.waitForSelector("html.dark[data-color-theme=github]")
  assert.notEqual(await sidebarColor(), githubLight)
  await checkWidth("github-dark")
  await page.emulateMedia({ colorScheme: "light" })
  await page.waitForSelector("html:not(.dark)[data-color-theme=github]")
  assert.equal(await sidebarColor(), githubLight)
  await palette("GitHub").focus()
  await page.keyboard.down("ArrowRight")
  await panel.getByRole("radio", { name: "VS Code", checked: true }).waitFor()
  await page.keyboard.up("ArrowRight")
  await panel.getByRole("radio", { name: "Dark" }).click()
  await page.waitForSelector("html.dark")
  await field("Interface font").selectOption("inter")
  await field("Code font").selectOption("courier")
  await field("Text size").selectOption("16")
  await toggle("Reduce motion").click()
  await checkWidth("dark")
  assert.equal(await page.locator("html").getAttribute("data-font"), "inter")
  assert.equal(await page.locator("html").getAttribute("data-font-size"), "16")
  assert.match(await page.locator("body").evaluate(el => getComputedStyle(el).fontFamily), /Inter/)
  assert.match(await panel.locator("code").evaluate(el => getComputedStyle(el).fontFamily), /Courier/)
  await tab("General").click()
  await field("Open on launch").selectOption("research")
  await field("Research starts in").selectOption("library")
  await field("Default Home mode").selectOption("agent")
  await toggle("Compact sidebar").click()
  await checkWidth("general")
  await tab("Workflows").click()
  await field("Live trace refresh").selectOption("5")
  await field("Training log refresh").selectOption("10")
  await field("Training method").selectOption("dpo")
  await field("Workflow attempts").selectOption("3")
  await checkWidth("workflows")
  await tab("Privacy").click()
  await page.evaluate(() => localStorage.setItem("bluefold-logs", '["/private/test"]'))
  await toggle("Remember log paths").click()
  await toggle("Show recent activity on Home").click()
  assert.equal(await page.evaluate(() => localStorage.getItem("bluefold-logs")), null)
  await checkWidth("privacy")
  await tab("Updates").click()
  await panel.getByText(/Bluefold → Check for Updates/).waitFor()
  const stored = await saved()
  assert.deepEqual(stored, {theme:"dark", colorTheme:"vscode", font:"inter", codeFont:"courier", fontSize:16, reduceMotion:true,
    startPage:"research", researchTab:"library", homeMode:"agent", sidebarCollapsed:true,
    liveRefresh:5, logRefresh:10, workflowAttempts:3, trainingMethod:"dpo", rememberLogs:false, showRecent:false})
  await dismiss()
  await page.evaluate(() => localStorage.clear())
  await page.reload()
  await page.waitForSelector("html.dark[data-color-theme=vscode][data-reduce-motion]")
  await page.waitForSelector("aside[data-collapsed]")
  await page.getByRole("tab", { name: /Library/, selected: true }).waitFor()
  await page.goto(new URL("/#/home", address).href)
  await page.getByRole("radio", { name: "Agent", checked: true, exact: true }).waitFor()
  await page.goto(new URL("/#/live", address).href)
  await page.getByText(/every 5 seconds/).waitFor()
  await page.getByLabel("Log file path").fill("/test/unsaved")
  await page.setViewportSize({ width: 320, height: 480 })
  await button("Open sidebar").waitFor()
  // The titlebar is reserved for navigation, including at the largest text size.
  await page.waitForFunction(() => {
    const name = document.querySelector('header button[title="Switch project"] > span')
    return name && name.clientWidth >= 48
  })
  assert.equal(await page.locator("header").getByRole("button", { name: /Switch agent|Appearance|Settings/ }).count(), 0)
  await button("Open sidebar").click()
  const footer = page.locator('[data-slot="sidebar-footer"]')
  await footer.getByRole("button", { name: "Usage" }).waitFor()
  await footer.getByRole("button", { name: "Settings" }).click()
  await panel.waitFor()
  await footer.waitFor({state: "detached"})
  await dismiss()
  await page.getByLabel("Log file path").focus()
  await page.keyboard.press("Meta+Comma")
  for (const name of ["Appearance", "General", "Workflows", "Privacy", "Updates"]) {
    await tab(name).click()
    await checkWidth(name.toLowerCase() + "-narrow")
  }
  await tab("Appearance").click()
  await button("Restore defaults").click()
  await page.waitForSelector("html:not(.dark)[data-color-theme=bluefold][data-font=system][data-font-size='13']")
  assert.equal((await saved()).colorTheme, "bluefold")
  assert.equal((await saved()).workflowAttempts, 3)
  await dismiss()
  assert.equal(await page.getByLabel("Log file path").inputValue(), "/test/unsaved")
  assert.equal(await page.getByLabel("Log file path").evaluate(n => n === document.activeElement), true)
  await page.setViewportSize({ width: 1180, height: 760 })
  await button("Settings").click()
  await palette("Solarized").click()
  await page.waitForSelector("html:not(.dark)[data-color-theme=solarized]")
  await panel.getByRole("radio", {name:"Dark", exact:true}).click()
  await page.waitForSelector("html.dark[data-color-theme=solarized]")
  await saved()
  await dismiss()
  await button("Settings").click()
  await panel.getByRole("radio", { name: "Dark", checked: true }).waitFor()
  assert.equal(await palette("Solarized").getAttribute("aria-checked"), "true")
  await checkWidth("solarized-dark")
  await saved()
  await page.route("**/api/set_client_preferences", route => route.fulfill({ status: 400, json: { error: "Cannot save" } }), { times: 1 })
  await field("Text size").selectOption("15")
  await panel.getByRole("alert").waitFor()
  await button("Retry").click()
  assert.equal((await saved()).fontSize, 15)
  await dismiss()
  // New desktop shells expose native state. Other clients show a release link.
  await page.evaluate(() => {
    let notify
    const state = { automatic: false, busy: false }
    window.bluefoldUpdates = {
      read: async () => ({ ...state }),
      subscribe: listener => { notify = listener; return () => { notify = null } },
      setAutomatic: async value => { state.automatic = value; return { ...state } },
      check: async () => { state.busy = true; notify({ ...state }) },
    }
    window.nativeToggle = () => notify({ automatic: false, busy: false })
  })
  await button("Settings").click()
  await tab("Updates").click()
  const automatic = toggle("Automatically check for updates")
  await automatic.click()
  await panel.getByRole("switch", { checked: true }).waitFor()
  await button("Check for Updates…").click()
  await button("Checking…").waitFor()
  await page.evaluate(() => window.nativeToggle())
  await panel.getByRole("switch", { checked: false }).waitFor()
  await checkWidth("updates")
  await dismiss()
  // An unavailable preference store must neither show nor remove past log paths.
  await page.evaluate(() => localStorage.setItem("bluefold-logs", '["/private/hidden"]'))
  await page.route("**/api/client_preferences", route => route.fulfill({ status: 503, json: { error: "Unavailable" } }), { times: 1 })
  await page.goto(new URL("/#/watch", address).href)
  await page.reload()
  await page.getByRole("heading", { name: "Watch", exact: true }).waitFor()
  assert.equal(await page.getByText("/private/hidden").count(), 0)
  assert.equal(await page.evaluate(() => localStorage.getItem("bluefold-logs")), '["/private/hidden"]')
  await button("Settings").click()
  await tab("Privacy").click()
  await panel.getByRole("alert").waitFor()
  assert.equal(await toggle("Show recent activity on Home").isChecked(), false)
  assert.equal(await toggle("Remember log paths").isChecked(), false)
  await button("Retry").click()
  await panel.getByRole("alert").waitFor({ state: "detached" })
  await page.waitForFunction(() => localStorage.getItem("bluefold-logs") === null)
  assert.deepEqual(errors, [])
  console.log("Settings saved locally, applied across views, preserved drafts and synced the update menu.")
} catch (e) {
  if (page && screens) await page.screenshot({ path: join(screens, "error.png") })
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
