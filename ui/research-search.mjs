// Run from ui after npm run build. Temporary local library, real PDF.js and a synthetic comparison agent.
import assert from "node:assert/strict"
import { spawn } from "node:child_process"
import { existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { chromium } from "playwright"

const root = fileURLToPath(new URL("../", import.meta.url))
const place = realpathSync(mkdtempSync(join(tmpdir(), "bluefold-search-")))
const home = join(place, ".bluefold")
const screens = process.argv[2]
if (screens) mkdirSync(screens, { recursive: true })
mkdirSync(home)
const prompt = join(place, "prompt.json"), reviewer = join(place, "review.cjs")
writeFileSync(reviewer, `const fs = require("node:fs")
const text = fs.readFileSync(0, "utf8")
if (/PRIVATE|Checkpoint|2601\\./.test(text)) process.exit(1)
const input = JSON.parse(text.split("\\n").find(line => line.startsWith('{"topic"')))
fs.writeFileSync(${JSON.stringify(prompt)}, JSON.stringify(input), { flag: "wx" })
console.log(JSON.stringify({
  findings: [{ kind: "conflict", claim: "Retry effects differ across the two workloads.",
    evidence: input.passages.map(p => ({ id: p.id, quote: p.text })) }],
  limitations: ["The studies use different tool sets."]
}))`)
writeFileSync(join(home, "agents.json"), JSON.stringify({ reviewer: { name: "Local reviewer", command: [process.execPath, reviewer] } }))
const titles = ["Retry limits in tool calling", "Recovering from timeouts"]
const quotes = ["One extra retry raised median latency by 20 ms.", "One extra retry reduced median latency by 40 ms."]
const question = "How did another retry affect response time?"

const fixture = String.raw`
import json, sys
sys.path.insert(0, sys.argv[1])
from bluefold import api, blogs, paper_reader, paper_sources, papers, server

def offline(*args, **kwargs):
    raise AssertionError("Unexpected network request")
blogs._get = paper_sources._read = paper_reader.fetch_pdf = offline
for i, (title, text) in enumerate(json.loads(sys.argv[2]), 1):
    ident = f"2601.0000{i}v1"
    paper = dict(id=ident, title=title, abstract="An empirical study of retries.", authors=["Test author"],
                 source="arXiv", published="2026-01-02", url="https://arxiv.org/abs/" + ident)
    api.save_papers([papers._preview(paper)["ref"]])
    paper_reader.fetch_text = lambda _: [dict(heading="Results", paragraphs=[text, "PRIVATE unselected text"])]
    api.download_paper(ident)
    api.update_paper(ident, api.paper_library()[0]["revision"], "PRIVATE vaultOnly", False)
paper_reader.fetch_text = offline

def stream(line):
    text = b"BT /F 15 Tf 60 530 Td (" + line + b") Tj ET"
    return b"<</Length %d>>stream\n%s\nendstream" % (len(text), text)
def page(n):
    return b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F 3 0 R>>>>/Contents %d 0 R>>" % n
objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Count 2/Kids[4 0 R 6 0 R]>>",
           b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>", page(5), stream(b"Methods"),
           page(7), stream(b"Checkpoint recovery succeeded.")]
pdf, positions = b"%PDF-1.7\n", []
for n, obj in enumerate(objects, 1):
    positions.append(len(pdf))
    pdf += b"%d 0 obj\n%s\nendobj\n" % (n, obj)
start = len(pdf)
pdf += b"xref\n0 8\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % pos for pos in positions)
papers.keep(papers.pdf("2601.00001v1"), pdf + b"trailer<</Size 8/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % start)
server.serve(None, 0, False)`
const env = { PATH: "/usr/bin:/bin", HOME: place, USERPROFILE: place, BLUEFOLD_HOME: home, HF_HOME: join(place, "hf"), UV_OFFLINE: "1" }
const rows = titles.map((title, i) => [title, quotes[i]])
const backend = spawn(join(root, ".venv/bin/python"), ["-c", fixture, root, JSON.stringify(rows)], { cwd: place, env })
backend.stderr.pipe(process.stderr)
let browser, page
try {
  const address = await new Promise((resolve, reject) => {
    let output = ""
    backend.stdout.on("data", chunk => {
      output += chunk
      const match = output.match(/open at (http:\S+)/)
      if (match) resolve(match[1])
    })
    backend.on("error", reject)
    backend.on("exit", () => reject(Error("Search service exited")))
  })
  browser = await chromium.launch()
  page = await browser.newPage({ viewport: { width: 1250, height: 820 }, colorScheme: "light" })
  page.setDefaultTimeout(12000)
  const errors = [], calls = []
  page.on("pageerror", e => errors.push(e.message))
  page.on("response", response => { if (response.status() >= 400) errors.push(new URL(response.url()).pathname) })
  await page.route("**/*", route => {
    const url = new URL(route.request().url())
    if (url.origin !== new URL(address).origin) { errors.push("External request"); return route.abort() }
    calls.push(url.pathname)
    return route.continue()
  })
  const role = (kind, name) => page.getByRole(kind, { name, exact: true })
  const button = name => role("button", name)
  const compare = role("region", "Compare evidence")
  const local = role("region", "Local search")
  const answer = role("article", "Cited answer")
  const shot = async name => {
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name)
    if (screens) await page.screenshot({ path: join(screens, name + ".png"), fullPage: true })
  }
  const start = async () => {
    await page.locator("aside").getByRole("link", { name: "Research", exact: true }).click()
    await role("tab", "Library · 2").waitFor()
    await role("tab", "Search & compare").click()
    await local.waitFor()
  }
  const complete = async (name, prefix, expected) => {
    const field = page.locator("input").and(page.getByLabel(name, { exact: true }))
    await field.fill(prefix)
    await field.press("Tab")
    assert.equal(await field.inputValue(), expected)
    assert.ok(await field.evaluate(el => el === document.activeElement))
  }
  const lookup = async text => {
    await page.getByLabel("Search full text", { exact: true }).fill(text)
    const lookup = page.waitForResponse("**/api/search_research")
    await button("Search locally").click()
    await lookup
    await local.getByText(/1 PDF searched/).waitFor()
    await page.waitForFunction(() => !document.querySelector('[aria-label="Search full text"]').disabled)
  }
  const marked = text => page.waitForFunction(text =>
    [...(CSS.highlights.get("bluefold-evidence") ?? [])][0]?.toString().includes(text), text)
  await page.goto(address)
  await start()
  await complete("Search full text", "Recover", titles[1])
  assert.ok(!calls.includes("/api/search_research"), "Tab fills a local suggestion without submitting")
  await lookup("vaultOnly")
  await local.getByText("0 of 0 matches", { exact: true }).waitFor()
  await lookup("Checkpoint")
  await local.getByText("Checkpoint recovery succeeded.", { exact: true }).waitFor()
  assert.equal(await local.getByRole("button", { name: /^Compare ·/ }).count(), 0)
  await button("Open passage").click()
  await marked("Checkpoint recovery")
  assert.equal(await page.getByLabel("Page", { exact: true }).inputValue(), "2")
  await button("Find in this paper").click()
  await complete("Find in this paper", "Checkp", "Checkpoint")
  await button("Close search").click()
  await button("Back").click()
  await button("Add as evidence").click()
  await page.getByRole("dialog").getByLabel("Research question").fill("Do checkpoints help?")
  await button("Save evidence").click()
  await page.getByRole("dialog").waitFor({ state: "hidden" })
  await lookup("Checkpoint")
  await local.getByText(/Saved in “Do checkpoints help/).waitFor()
  assert.equal(await local.getByRole("button", { name: /^Compare ·/ }).count(), 1)
  await lookup("latency")
  await button("Compare · " + titles[0]).click()
  assert.equal(await button("Choose comparison agent").isEnabled(), false)
  await button("Compare · " + titles[1]).click()
  assert.deepEqual(await compare.locator("blockquote").allTextContents(), quotes)
  await page.getByLabel("Ask across sources").fill(question)
  if (screens) await page.getByText("Evidence saved", { exact: true }).waitFor({ state: "hidden" })
  await shot("compare")
  await button("Choose comparison agent").click()
  await button("Comparison agent").click()
  const options = role("dialog", "Comparison options")
  const agent = options.getByRole("combobox", { name: "Comparison agent", exact: true })
  await agent.click()
  await role("option", "Local reviewer").click()
  await agent.filter({ hasText: "Local reviewer" }).waitFor()
  await page.keyboard.press("Escape")
  await options.waitFor({ state: "detached" })
  await button("Comparison agent").filter({ hasText: "Local reviewer" }).waitFor()
  await button("Preview question").click()
  await button("Send selected passages").waitFor()
  for (const quote of quotes) await compare.getByText(quote, { exact: true }).waitFor()
  assert.doesNotMatch(await compare.innerText(), /PRIVATE|Checkpoint/)
  assert.equal(existsSync(prompt), false)
  assert.ok(!calls.includes("/api/research_answer"))
  await shot("preview")
  await button("Send selected passages").click()
  await answer.getByText("Conflicting evidence", { exact: true }).waitFor()
  assert.deepEqual(JSON.parse(readFileSync(prompt, "utf8")), {
    topic: question, passages: rows.map(([title, text], i) => ({ id: "P" + (i + 1), title, text })),
  })
  assert.deepEqual(await answer.locator("blockquote").allTextContents(), quotes)
  await shot("answer")
  await button("P2 · " + titles[1]).click()
  await marked(quotes[1])
  await button("Find in text").click()
  await complete("Find in text", "median lat", "median latency")
  await button("Close search").click()
  await button("Back").click()
  await answer.waitFor()
  await page.reload()
  await start()
  await button("Answers · 1").click()
  await compare.getByText(question, { exact: true }).click()
  await answer.getByText("The studies use different tool sets.", { exact: true }).waitFor()
  await page.setViewportSize({ width: 390, height: 820 })
  await shot("answer-390")
  await button("Delete answer").click()
  await button("Delete").click()
  await compare.getByText("No answers saved yet.", { exact: true }).waitFor()
  assert.equal(calls.filter(path => path === "/api/research_answer").length, 1)
  assert.ok(!calls.some(path => /refresh_reading_list|download_pdf|download_paper|lookup_paper|search_papers/.test(path)))
  assert.deepEqual(errors, [])
  console.log("Passed offline search, cached PDF page, saved evidence, cross-paper consent, citations, answer history and deletion.")
} catch (e) {
  if (page && !page.isClosed()) console.error((await page.locator("body").innerText()).slice(-1500))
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
