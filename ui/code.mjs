// After npm run build, run node code.mjs [screenshots]. Only the provider is a stand-in.
import assert from "node:assert/strict"
import { spawn } from "node:child_process"
import { mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { chromium } from "playwright"

const root = fileURLToPath(new URL("../", import.meta.url))
const screens = process.argv[2]
if (screens) mkdirSync(screens, { recursive: true })
const place = realpathSync(mkdtempSync(join(tmpdir(), "bluefold-code-")))
const folder = join(place, "refund-agent"), source = join(folder, "agent.py")
const original = `def refund_status(receipt):
    if receipt is None:
        return "settled"
    return receipt["status"]
`
const edit = { path: "agent.py", old: '        return "settled"', new: '        return "unknown"' }
const answer = { summary: "Report an unknown refund status when the receipt is missing.", edits: [edit] }
const followup = "Also handle an empty receipt."
const revision = {
  summary: "Handle both missing and empty receipts.",
  edits: [{ path: "agent.py", old: "if receipt is None:", new: "if not receipt:" }]
}
const updated = original.replace(edit.old, edit.new)
const read = () => readFileSync(source, "utf8")
const log = join(place, "requests.jsonl")
const requests = () => readFileSync(log, "utf8").split("\n").filter(Boolean).map(line => JSON.parse(line))
mkdirSync(folder)
writeFileSync(source, original)
writeFileSync(join(folder, "notes.py"), '# Not selected\nexample = "unselected-marker"\n')
writeFileSync(log, "")

// Exercise the real loopback server, approval checks and filesystem in a temporary home.
const env = { PATH: "/usr/bin:/bin", HOME: place, BLUEFOLD_HOME: join(place, ".bluefold"), UV_OFFLINE: "1", PYTHONPATH: root }
const backend = spawn(join(root, ".venv/bin/python"), ["-B", "-c", `
import json
from bluefold import agents, api, server

def ask(id, prompt, *args, **kwargs):
    with open("requests.jsonl", "a") as log:
        print(json.dumps([id, prompt]), file=log)
    if len(json.loads(prompt)["requests"]) == 2:
        return {"answer": ${JSON.stringify(revision)}}
    return {"answer": ${JSON.stringify(answer)}}

agents.ask = ask
agents.listing = lambda: [agents.shown("codex", agents.known("codex"), "program", offline=False)]
api.agent_choices = lambda **kwargs: None
api.set_agent_preference("codex")
server.serve(port=0, browser=False)
`], { cwd: place, env, stdio: ["ignore", "pipe", "inherit"] })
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
  page = await browser.newPage({ viewport: { width: 1250, height: 850 }, colorScheme: "dark" })
  page.setDefaultTimeout(7000)
  page.on("pageerror", e => errors.push(e.message))
  await page.route("**/*", route => {
    const url = new URL(route.request().url())
    if (url.origin === new URL(address).origin) return route.continue()
    errors.push("Unexpected request to " + url.origin)
    return route.abort()
  })
  const button = name => page.getByRole("button", { name, exact: true })
  const sidebar = name => page.locator("aside").getByRole("link", { name, exact: true }).click()
  const apply = button("Apply changes"), undo = button("Undo changes")
  const verify = page.getByRole("link", { name: "Verify change", exact: true })
  const diff = page.getByLabel("Changes in agent.py", { exact: true })
  const consent = page.getByRole("checkbox", { name: /^Send .*Codex/ })
  const connect = page.getByRole("link", { name: /^Connect an agent/ })
  const goal = "Leave the refund status unknown when a lookup returns no receipt."
  const preview = async () => {
    const before = requests().length
    await page.getByRole("checkbox", { name: /agent\.py/ }).check()
    await page.getByLabel("Describe a change").fill(goal)
    if (screens && !before) await page.screenshot({ path: join(screens, "code-request.png"), fullPage: true, animations: "disabled" })
    await button("Preview request").click()
    await consent.waitFor()
    const send = button("Send to agent")
    assert.equal(await consent.isChecked(), false)
    assert.equal(await send.isDisabled(), true)
    assert.equal(requests().length, before, "Preview must not contact an agent")
    if (screens && !before) await page.screenshot({ path: join(screens, "code-approval.png"), fullPage: true, animations: "disabled" })
    assert.equal(read(), original)
    await consent.check()
    await send.click()
    await apply.waitFor()
    const sent = requests()
    assert.equal(sent.length, before + 1)
    const [agent, prompt] = sent.at(-1)
    assert.equal(agent, "codex")
    assert.deepEqual(JSON.parse(prompt), { requests: [goal], files: { "agent.py": original } }, "Only the selected file and request may go to the agent")
    await page.getByText(answer.summary, { exact: true }).waitFor()
    const lines = await diff.innerText()
    for (const part of [edit.old.trim(), edit.new.trim()]) assert.ok(lines.includes(part), "Missing in diff: " + part)
    assert.equal(read(), original, "Reviewing the diff must not write the file")
  }
  await page.goto(address)
  await sidebar("Code")
  await page.getByLabel("Source folder", { exact: true }).fill("~/refund-agent")
  await button("Open folder").click()
  await preview()
  await sidebar("Home")
  await connect.waitFor()
  await diff.waitFor({ state: "hidden" })
  await sidebar("Code")
  await diff.waitFor()
  assert.equal(requests().length, 1, "Returning to a draft should not request another edit")
  await page.setViewportSize({ width: 390, height: 815 })
  await diff.waitFor()
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "The diff should scroll within its panel")
  if (screens) await page.screenshot({ path: join(screens, "code-diff-narrow.png"), fullPage: true, animations: "disabled" })
  await page.setViewportSize({ width: 1250, height: 850 })
  if (screens) {
    for (const colorScheme of ["dark", "light"]) {
      await page.emulateMedia({ colorScheme })
      await page.waitForSelector(colorScheme === "dark" ? "html.dark" : "html:not(.dark)")
      await page.mouse.move(420, 20)
      await page.screenshot({ path: join(screens, "code-diff-" + colorScheme + ".png"), fullPage: true, animations: "disabled" })
    }
  }
  // Revising previews the proposed file contents. Going back should retain the unmodified draft.
  await page.getByLabel("Refine this draft").fill(followup)
  await button("Preview request").click()
  await consent.waitFor()
  assert.equal(await consent.isChecked(), false)
  assert.ok((await page.locator("main").innerText()).includes(edit.new.trim()))
  await button("Back to editing").click()
  await diff.waitFor()
  assert.equal(requests().length, 1)
  assert.equal(read(), original)
  await button("Preview request").click()
  await consent.check()
  await button("Send to agent").click()
  await page.getByText(revision.summary, { exact: true }).waitFor()
  assert.deepEqual(JSON.parse(requests().at(-1)[1]), { requests: [goal, followup], files: { "agent.py": updated } })
  assert.equal(read(), original)
  for (const part of [edit.new, revision.edits[0].new]) assert.ok((await diff.innerText()).includes(part.trim()))
  await apply.click()
  await undo.waitFor()
  assert.equal(read(), updated.replace(revision.edits[0].old, revision.edits[0].new))
  if (screens) await page.screenshot({ path: join(screens, "code-applied.png"), fullPage: true, animations: "disabled" })
  // A trip to verification must not lose the undo action.
  await verify.click()
  await page.waitForURL("**/#/cycle/verify")
  await sidebar("Code")
  await undo.click()
  await undo.waitFor({ state: "hidden" })
  assert.equal(read(), original, "Undo should restore the original bytes")

  // Start from a detected app this time, without running it or putting its folder in the URL.
  await sidebar("Home")
  await connect.click()
  await page.getByLabel("Source folder or Python script").fill("~/refund-agent")
  await button("Detect").click()
  await button("Edit code").click()
  await page.waitForURL("**/#/code")
  await preview()
  // An edit made outside Bluefold between review and apply must survive both apply and discard.
  const external = original + "\n# Edited in another window\n"
  writeFileSync(source, external)
  await apply.click()
  await page.getByText(/file changed/i).first().waitFor()
  assert.equal(read(), external)
  await button("Discard").click()
  await apply.waitFor({ state: "hidden" })
  assert.equal(read(), external)

  assert.equal(requests().length, 3)
  assert.deepEqual(errors, [])
  console.log("Code passed. Request approval, selected files, diff, apply, undo, external changes, discard and verification navigation.")
} catch (e) {
  if (page) console.error((await page.locator("body").innerText()).slice(-1600))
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
