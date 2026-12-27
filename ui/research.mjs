// Run from ui after npm run build. Optional --live uses public metadata, public feeds and one arXiv PDF only.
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
import datetime
from bluefold import blogs, paper_sources, paper_reader
def row(id,title):
    return dict(id=id,title=title,abstract="A paper about evaluation and reliability in agent systems.",published="2025-05-10",authors=["Test author"],source="arXiv",url="",pdf="")
def post(n, topic, title):
    return dict(url=f"https://lab.example/{n}",title=title,source="Example lab",published=f"2026-12-{n:02d}",summary="Notes from our agent evaluation.",topics=[topic])
def pdf():
    # Three pages, two entries in the contents and a citation on the first page that points to the last one.
    # The last page has a red square, which is an image in a fax format, and a symbol whose font is not in the file.
    def stream(text): return b"<</Length %d>>stream\\n%s\\nendstream" % (len(text), text)
    def words(line): return stream(b"BT /F 18 Tf 72 700 Td (%s) Tj ET" % line)
    def page(n, more=b""): return b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F 3 0 R/S 14 0 R>>/XObject<</I 13 0 R>>>>/Contents %d 0 R%s>>" % (n, more)
    objects = [b"<</Type/Catalog/Pages 2 0 R/Outlines 4 0 R>>", b"<</Type/Pages/Count 3/Kids[7 0 R 9 0 R 11 0 R]>>", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
        b"<</Count 2/First 5 0 R/Last 6 0 R>>", b"<</Title(Introduction)/Parent 4 0 R/Next 6 0 R/Dest[7 0 R/XYZ 0 792 0]>>", b"<</Title(Results)/Parent 4 0 R/Prev 5 0 R/Dest[9 0 R/XYZ 0 792 0]>>",
        page(8, b"/Annots[<</Type/Annot/Subtype/Link/Rect[72 690 300 720]/Border[0 0 0]/Dest[11 0 R/XYZ 0 792 0]>>]"), words(b"Example reliability, see [1]."),
        page(10), words(b"Reliability results."), page(12), stream(b"BT /F 18 Tf 72 700 Td ([1] Example reference.) Tj /S 18 Tf 0 -40 Td (l) Tj ET q 1 0 0 rg 100 0 0 100 72 500 cm /I Do Q"),
        b"<</Type/XObject/Subtype/Image/Width 16/Height 16/ImageMask true/Decode[1 0]/BitsPerComponent 1/Filter[/ASCIIHexDecode/CCITTFaxDecode]/DecodeParms[null<</K -1/Columns 16/Rows 16>>]/Length 11>>stream\\nFFFF001001>\\nendstream",
        b"<</Type/Font/Subtype/Type1/BaseFont/ZapfDingbats>>"]
    data, places = b"%PDF-1.7\\n", []
    for n, body in enumerate(objects, 1):
        places.append(len(data))
        data += b"%d 0 obj%s endobj\\n" % (n, body)
    start = len(data)
    return data + b"xref\\n0 %d\\n0000000000 65535 f \\n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \\n" % at for at in places) + b"trailer<</Size %d/Root 1 0 R>>\\nstartxref\\n%d\\n%%%%EOF" % (len(objects) + 1, start)
paper_sources.search = lambda query: [row("2505.00001","Agent performance"),row("2505.00002","Evaluation reports")]
paper_sources.lookup = lambda identifier: row("2402.03300v3", "DeepSeekMath")
paper_sources.daily = lambda: [(dict(row("2612.00001","Faster serving benchmark"),published="2026-12-24",source="Hugging Face Papers"), 12)]
blogs.fetch = lambda: ([post(3,"evaluation","How we measure agents"),post(26,"inference","Speculative decoding")], ["Quiet lab"])
paper_reader.fetch_text = lambda id: [dict(heading="Introduction",paragraphs=["Example article body."])]
paper_reader.fetch_pdf = lambda id: pdf()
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
  assert.ok(!calls.some(path => /agents|search_papers|lookup_paper|paper_query|refresh_reading_list|download/.test(path)))

  // The latest papers and posts, by topic and by kind.
  const listed = () => page.locator("main li").evaluateAll(rows => rows.map(row => row.querySelector("span").textContent))
  await button("Load latest").click()
  await button("Refresh").waitFor()
  if (!live) {
    await page.getByText("No answer from Quiet lab.").waitFor()
    assert.deepEqual(await listed(), ["Speculative decoding", "Faster serving benchmark", "How we measure agents"])
    await button("Evaluation").click()
    assert.deepEqual(await listed(), ["Faster serving benchmark", "How we measure agents"])
    await page.getByRole("radio", { name: "Blogs" }).click()
    assert.deepEqual(await listed(), ["How we measure agents"])
    const link = page.getByRole("link", { name: /^How we measure agents/ })
    assert.deepEqual([await link.getAttribute("href"), await link.getAttribute("target"), await link.getAttribute("rel")], ["https://lab.example/3", "_blank", "noreferrer"])
    await button("All topics").click()
    await page.getByRole("radio", { name: "All" }).click()
  }
  await page.mouse.move(400, 50)
  await shot("latest")
  await button("Use agent").click()
  await field("Research agent").click()
  await page.getByRole("option", { name: "Test reviewer" }).click()
  await page.getByLabel(/^Research question/).fill("How can we measure agent reliability?")
  await button("Suggest keywords").click()
  await page.waitForFunction(() => document.querySelector('[aria-label="Paper search"]').value === "agent evaluation")
  assert.ok(!calls.includes("/api/search_papers"))
  await button("Search & review").click()
  await see("Agent picks")
  if (!live) await page.getByRole("heading", { name: "Blog posts" }).waitFor()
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
  await button("Read PDF").click()
  const drawn = () => page.locator(".pdfViewer .page canvas").first().waitFor()
  const at = async n => {
    await page.waitForFunction(n => document.querySelector('[aria-label="Page"]')?.value === n, String(n))
  }
  await drawn()
  await at(1)
  await shot("pdf")
  if (!live) {
    await see("of 3")
    // A citation leads to its reference, and one button leads back.
    await page.locator(".annotationLayer a").click()
    await at(3)
    await page.waitForFunction(() => {
      const sheet = document.querySelector('.page[data-page-number="3"] canvas'), copy = document.createElement("canvas")
      if (!sheet) return false
      Object.assign(copy, { width: 612, height: 792 })
      const pen = copy.getContext("2d")
      pen.drawImage(sheet, 0, 0, 612, 792)
      return String(pen.getImageData(122, 242, 1, 1).data) === "255,0,0,255"
    })
    assert.ok(calls.includes("/pdfjs/standard_fonts/FoxitDingbats.pfb"))
    await button("Back to page 1").click()
    await at(1)
    await page.keyboard.press("ControlOrMeta+f")
    await page.keyboard.type("reliability")
    await see("1 of 2")
    await page.keyboard.press("Enter")
    await see("2 of 2")
    await at(2)
    await page.keyboard.press("Escape")
    assert.equal(await page.locator(".textLayer .highlight").count(), 0)
    await button("Contents").click()
    await page.getByRole("menuitem", { name: "Introduction" }).click()
    await at(1)
    assert.match(await button("Zoom 125%. Fit to the window").innerText(), /125%/)
    await button("Zoom out").click()
    await button("Zoom 110%. Fit to the window").click()
    await button("Zoom 125%. Fit to the window").waitFor()
  }
  await button("Notes").click()
  await field("Private notes").fill("Beside the paper")
  await button("Save notes").click()
  await see("Reading progress saved")
  await shot("pdf-notes")
  await field("Page").fill("2")
  await page.keyboard.press("Enter")
  await at(2)
  // Another part of the window keeps its own layout, and the paper is where it was.
  await go("Monitor")
  await page.waitForFunction(() => getComputedStyle(document.querySelector("main")).paddingLeft !== "0px")
  await go("Research")
  await drawn()
  await at(2)
  await button("Back").click()
  // A paper from an earlier version can have a text copy.
  const older = await page.evaluate(async () => {
    const call = async (name, body) => (await fetch("/api/" + name, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json()
    const paper = (await call("paper_library", {})).find(row => !row.hasPdf)
    await call("download_paper", { id: paper.id })
    return paper.title
  })
  await page.reload()
  await tab("Library · 3")
  await shot("library")
  await field("Search library").fill("PRIVATE")
  assert.equal(await page.locator("main li").count(), 1)
  await field("Unread only").check()
  await see("No saved papers match your filters.")
  await field("Search library").fill("")
  await field("Unread only").uncheck()
  await button("Agents").click()
  assert.ok((await listed()).includes(older))
  await button("All topics").click()
  await page.getByRole("button", { name: older }).click()
  await button("Read offline text").click()
  await see("Contents")
  await page.getByRole("heading", { name: "Reading copy" }).waitFor()
  await page.waitForTimeout(200)
  await shot("article")
  await button("Back").click()
  // The page is remembered across a restart, and nothing is downloaded twice.
  await page.getByText(/PDF, page 2/).waitFor()
  await page.getByRole("button", { name: /^DeepSeekMath/ }).click()
  await drawn()
  await at(2)
  assert.equal(calls.filter(path => path === "/api/download_pdf").length, 1)
  await button("Notes").click()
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
  console.log("Research passed", live ? "(public indexes, stand-in agent)" : "(offline)", "latest papers and posts, keywords, recommendations, save, PDF reading, notes, filters, removal and responsive layouts")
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
