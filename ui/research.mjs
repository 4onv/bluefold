// Run from ui after npm run build. Optional --live uses public metadata and arXiv HTML only.
import assert from "node:assert/strict"
import { spawn } from "node:child_process"
import { mkdirSync, mkdtempSync, realpathSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { chromium } from "playwright"

const place = realpathSync(mkdtempSync(join(tmpdir(), "bluefold-research-")))
const root = fileURLToPath(new URL("../", import.meta.url))
const live = process.argv.includes("--live")
const screens = process.argv[2] === "--live" ? null : process.argv[2]
if (screens) mkdirSync(screens, { recursive: true })
const home = join(place, ".bluefold")
mkdirSync(home)
const reviewer = join(place, "review.cjs")
writeFileSync(reviewer, `const text = require("node:fs").readFileSync(0, "utf8")
if (text.includes("PRIVATE")) process.exit(1)
const input = JSON.parse(text.split("\\n").find(line => line.startsWith('{"topic"')))
const recommendations = input.papers?.slice(0, 2).map(p => ({
  id:p.id, why:"Example reading suggestion for a reliability study.", experiment:"Measure success before and after a tool change on the same tasks.",
  limitation:"Verify the evaluation split.", evidence:p.abstract.slice(0, 100).trim()
}))
console.log(JSON.stringify(recommendations ? {recommendations} : {query:"agent evaluation"}))`)
writeFileSync(join(home, "agents.json"), JSON.stringify({ reviewer: { name: "Test reviewer", command: [process.execPath, reviewer] } }))
const fixture = `
from bluefold import paper_sources, paper_reader
def row(id,title):
    return dict(id=id,title=title,abstract="A paper about evaluation and reliability in agent systems.",published="2025-05-10",authors=["Test author"],source="arXiv",url="",pdf="")
paper_sources.search = lambda query: [row("2505.00001","Agent performance"),row("2505.00002","Evaluation reports")]
paper_sources.lookup = lambda identifier: row("2402.03300v3", "DeepSeekMath")
paper_reader.fetch_text = lambda id: [dict(heading="Introduction",paragraphs=["Example article body."])]
`
const script = `import sys
sys.path.insert(0, sys.argv[1])
from bluefold import server
${live ? "" : fixture}
server.serve(None, 0, False)`
const env = { PATH: "/usr/bin:/bin", HOME: place, USERPROFILE: place, BLUEFOLD_HOME: home, HF_HOME: join(place, "hf"), UV_OFFLINE: "1" }
const server = spawn(join(root, ".venv/bin/python"), ["-c", script, root], { cwd: place, env })
server.stderr.pipe(process.stderr)
let browser, page
try {
  const address = await new Promise((resolve, reject) => {
    let text = ""
    server.stdout.on("data", chunk => {
      text += chunk
      const found = text.match(/open at (http:\S+)/)
      if (found) resolve(found[1])
    })
    server.on("error", reject)
    server.on("exit", () => reject(new Error("Test service exited")))
  })
  browser = await chromium.launch()
  page = await browser.newPage({ viewport: { width: 1250, height: 820 }, colorScheme: "light" })
  const calls = [], errors = []
  page.setDefaultTimeout(live ? 38000 : 8000)
  page.on("pageerror", e => errors.push(e.message))
  page.on("response", response => { if (response.status() >= 400) errors.push(new URL(response.url()).pathname) })
  await page.route("**/*", route => {
    const url = new URL(route.request().url())
    if (url.origin !== new URL(address).origin) { errors.push("external request"); return route.abort() }
    calls.push(url.pathname)
    return route.continue()
  })
  const button = name => page.getByRole("button", { name, exact: true })
  const go = name => page.locator("aside").getByRole("link", { name, exact: true }).click()
  const see = name => page.getByText(name, { exact: true }).first().waitFor()
  const tab = name => page.getByRole("tab", { name }).click()
  const field = name => page.getByLabel(name, { exact: true })
  const shot = async name => {
    if (screens) await page.screenshot({ path: join(screens, name + ".png") })
    for (const width of [390, 1024, 1250]) {
      await page.setViewportSize({ width, height: 820 })
      await page.waitForTimeout(120)
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0, name + " overflow " + width)
    }
  }
  await page.goto(address)
  await go("Research")
  await see("Starting points")
  await page.mouse.move(400, 50)
  await shot("discover")
  assert.ok(!calls.some(path => /agents|search_papers|lookup_paper|paper_query/.test(path)))
  await button("Use agent").click()
  await field("Research agent").click()
  await page.getByRole("option", { name: "Test reviewer" }).click()
  await page.getByLabel(/^Research question/).fill("How can we measure agent reliability?")
  await button("Suggest keywords").click()
  await page.waitForFunction(() => document.querySelector('[aria-label="Paper search"]').value === "agent evaluation")
  assert.ok(!calls.includes("/api/search_papers"))
  await button("Search & review").click()
  await see("Agent picks")
  await shot("picks")
  await button("Save picks").click()
  await see("Library · 2")
  await page.locator("main li button").first().click()
  await page.getByRole("heading", { name: /^Reading guide/ }).waitFor()
  await shot("guide")
  await field("Private notes").fill("PRIVATE notes")
  await field("Mark as read").check()
  await button("Save notes").click()
  await see("Reading progress saved")
  await page.waitForFunction(() => [...document.querySelectorAll("button")].some(b => b.textContent === "Save notes" && b.disabled))
  await button("Back").click()
  await go("Monitor")
  await go("Research")
  await see("Agent picks")
  await button("Use agent").click()
  await field("Paper search").fill("https://arxiv.org/abs/2402.03300")
  await button("Look up").click()
  await page.getByRole("button", { name: /^DeepSeekMath/ }).click()
  await button("Save to library").click()
  await button("Download text from arXiv").click()
  await see("Contents")
  await button("Close text").click()
  await page.reload()
  await tab("Library · 3")
  await shot("library")
  await field("Search library").fill("PRIVATE")
  assert.equal(await page.locator("main li").count(), 1)
  await field("Unread only").check()
  await see("No saved papers match your filters.")
  await field("Search library").fill("")
  await page.getByRole("button", { name: /^DeepSeekMath/ }).click()
  await button("Read offline").click()
  await see("Contents")
  await page.getByRole("heading", { name: "Reading copy" }).waitFor()
  await page.waitForTimeout(200)
  await shot("article")
  assert.equal(calls.filter(path => path === "/api/download_paper").length, 1)
  await button("Remove from library").click()
  await button("Remove").click()
  await see("Library · 2")
  if (live) {
    await tab("Discover")
    await field("Paper search").fill("agent evaluation")
    await button("Search").click()
    await see("Search results")
    await page.mouse.move(400, 50)
    await shot("results")
  }
  assert.deepEqual(errors, [])
  console.log("Research passed", live ? "(public indexes, stand-in agent)" : "(offline)", "keywords, recommendations, save, notes, filters, offline reading, removal and responsive layouts")
} catch (e) {
  if (page) console.error((await page.locator("body").innerText()).slice(0, 950))
  throw e
} finally {
  await browser?.close()
  if (server.exitCode === null && server.pid) {
    const end = new Promise(resolve => server.once("exit", resolve))
    server.kill("SIGINT")
    await end
  }
  rmSync(place, { recursive: true, force: true })
}
