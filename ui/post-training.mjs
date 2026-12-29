// Run after npm run build. Stub model files and an offline responder, never a training process.
import assert from "node:assert/strict"
import { spawn, execFileSync } from "node:child_process"
import { appendFileSync, mkdirSync, mkdtempSync, realpathSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { chromium } from "playwright"

const root = fileURLToPath(new URL("../", import.meta.url))
const place = realpathSync(mkdtempSync(join(tmpdir(), "bluefold-training-")))
const screens = process.argv[2]
if (screens) mkdirSync(screens, { recursive: true })
const env = { PATH: "/usr/bin:/bin", HOME: place, BLUEFOLD_HOME: join(place, ".bluefold"), UV_OFFLINE: "1" }
const python = join(root, ".venv/bin/python")
mkdirSync(env.BLUEFOLD_HOME)
const responder = join(place, "responder.py")
writeFileSync(join(env.BLUEFOLD_HOME, "agents.json"), JSON.stringify({ trainer: {name: "Offline coach", command: [python, "-I", responder]} }))
writeFileSync(join(env.BLUEFOLD_HOME, "agent-preference.json"), JSON.stringify({agent:"trainer",model:null}))
writeFileSync(responder, `import json, sys
text = sys.stdin.read()
assert "PRIVATE" not in text
print(json.dumps(dict(observation="Margin dropped at step 2.", hypothesis="Some labels may be reversed.",
    experiment="Review ten pairs.", check="Score the same validation pairs.")))
`)
const logs = join(place, "PRIVATE")
mkdirSync(logs)
writeFileSync(join(logs, "train.py"), "from trl import DPOConfig\nsetup = DPOConfig(max_steps=100)\nraise RuntimeError('PRIVATE')\n")
const metrics = join(logs, "metrics.jsonl")
writeFileSync(metrics, '{"step":1,"loss":0.79,"rewards/margins":0.12}\n')
execFileSync(python, ["-I", "-c", `
from pathlib import Path
from bluefold import api
from bluefold.engine.files import write, lines
from bluefold.engine.project import Project
model = Path("models--test--receipt/snapshots") / ("a" * 40)
model.mkdir(parents=True)
(model / "config.json").write_text("{}")
(model / "model.safetensors").write_text("stub")
(model / "tokenizer_config.json").write_text('{"chat_template": "{{ messages }}"}')
for part in ("train", "practice"):
    write(Path(part), lines([dict(prompt=f"{part} PRIVATE {i}", response="yes") for i in range(40)]))
project = api.make_project("Receipt tuning")["folder"]
p = Project(project)
run = api.create_run(project, "train", "practice", model_dir=str(model.resolve()), device="cpu", settings={"maxSteps":120})["run"]
with p.lock():
    p.add("ended", run, state="finished", endedBy="done", step=120, practiceLossAfter=1.26)
write(p.folder(run) / "metrics.jsonl", lines([dict(step=i*30, evalLoss=v, loss=2-i*0.35) for i,v in enumerate([2.3,1.45,1.07,1.12,1.26])]))
`], { cwd: place, env })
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
  const errors = [], calls = []
  browser = await chromium.launch()
  page = await browser.newPage({ viewport: { width: 1240, height: 880 } })
  page.setDefaultTimeout(13000)
  page.on("pageerror", e => errors.push(e.message))
  await page.route("**/*", route => {
    const url = new URL(route.request().url())
    if (url.origin !== new URL(address).origin || ["/api/start", "/api/improve", "/api/begin"].includes(url.pathname)) {
      errors.push("Unexpected request to " + url.pathname)
      return route.abort()
    }
    if (url.pathname.startsWith("/api/")) calls.push(url.pathname.slice(5))
    return route.continue()
  })
  const button = name => page.getByRole("button", { name, exact: typeof name === "string" })
  const heading = name => page.getByRole("heading", { name, exact: true })
  const link = name => page.getByRole("link", { name })
  const shot = async name => {
    if (screens) await page.screenshot({ path: join(screens, name + ".png"), fullPage: true, animations:"disabled" })
  }
  await page.goto(address)
  await button("Switch workspace").click()
  await page.getByRole("menuitemradio", { name: "Post-training", exact: true }).click()
  await link(/^Inspect rollouts/).click()
  await button("Try example").click()
  await heading("Simulated rollouts").waitFor()
  assert.ok(!(await page.locator("main").innerText()).includes("9 ÷ 3"))
  await button("Inspect group 4").click()
  await page.getByText("What is 9 ÷ 3?", {exact:true}).waitFor()
  await shot("rollouts")
  await page.setViewportSize({width:390, height:840})
  await button(/^Same reward · 2/).click()
  await button(/^Group 1 · Step/).click()
  await page.getByText("What is 7 + 8?", {exact:true}).waitFor()
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  await shot("rollouts-narrow")
  await page.setViewportSize({width:1240, height:880})
  const rollout = join(place, "rollouts.jsonl")
  writeFileSync(rollout, [0,1].map(score => JSON.stringify({step:3, input:"PRIVATE task", output:"same", score, gts:"PRIVATE reference"})).join("\n"))
  await page.getByLabel("Training rollouts (.jsonl)").fill(rollout)
  await button("Analyze file").click()
  await heading("verl rollouts").waitFor()
  assert.ok(!(await page.locator("main").innerText()).includes("PRIVATE task"))
  await button("Inspect group 1").click()
  await page.getByText("PRIVATE task", {exact:true}).waitFor()
  assert.ok(!(await page.locator("main").innerText()).includes("PRIVATE reference"))
  assert.ok(!page.url().includes("rollouts.jsonl"))
  await link("Training logs").click()
  const grpo = join(place, "grpo.jsonl")
  writeFileSync(grpo, [1,2,3].map(step => JSON.stringify({step, reward:0.5, frac_reward_zero_std:0.91,"completions/clipped_ratio":0.3})).join("\n") + "\n")
  await page.getByLabel("Folder or file with logs").fill(grpo)
  await button("Open").click()
  await heading("Most samples show zero reward spread").waitFor()
  await heading("Completions are repeatedly truncated").waitFor()
  await link("Inspect rollouts").waitFor()
  await shot("grpo")
  await link("Open another").click()
  await link("Explore example").click()
  await heading("Validation loss rose after its low").waitFor()
  await page.getByText(/Low 1.07/).waitFor()
  await shot("example")
  await button("Replay steps").click()
  await page.getByText("Step 10 / 120").waitFor()
  await button("Pause").click()
  assert.equal(await heading("Validation loss rose after its low").count(),0)
  await page.getByRole("slider",{name:"Training step"}).press("End")
  await heading("Validation loss rose after its low").waitFor()
  await button(/^Recipe/).click()
  await page.getByText("Learning rate", { exact: true }).waitFor()
  await button(/^Train Step/).click()
  await page.getByText(/Low 0.48/).waitFor()
  await page.setViewportSize({width:390, height:840})
  await button(/^Validate/).click()
  await shot("mobile")
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  await page.setViewportSize({width:1240, height:880})
  await link("Open another").click()
  await page.getByLabel("Folder or file with logs").fill(logs)
  await button("Open").click()
  await page.getByText("TRL · DPO", {exact:true}).waitFor()
  await button("Pause updates").click()
  await button("Resume updates").waitFor()
  appendFileSync(metrics, '{"step":2,"loss":0.71,"rewards/margins":-0.3}\n')
  await button("Refresh log").click()
  await heading("Preference margin is low").waitFor()
  await button("Resume updates").click()
  await button("Pause updates").waitFor()
  await button("Ask my agent").click()
  const dialog = page.getByRole("dialog")
  await dialog.getByText(/Review the training summary/).waitFor()
  assert.ok(!(await dialog.innerText()).includes("PRIVATE"))
  assert.equal(calls.includes("review_training"),false)
  await dialog.getByRole("checkbox").check()
  await button("Suggest an experiment").click()
  await page.getByText("Review ten pairs.").waitFor()
  await page.keyboard.press("Escape")
  await page.goto(new URL("/#/runs/run-0001",address).href)
  await button("Review trial").click()
  await dialog.getByText(/Steps 120 → 60/).waitFor()
  await shot("trial")
  assert.equal(calls.includes("draft_training_trial"),false)
  await button("Create draft").click()
  await heading("run-0002").waitFor()
  await button("Start training").waitFor()
  await link("Older run").click()
  await heading("run-0001").waitFor()
  await link("Newer run").click()
  await heading("run-0002").waitFor()
  await link("All runs").click()
  const search = page.getByRole("searchbox", {name:"Search runs, models and notes"})
  await search.fill("no-such-run")
  await button("Clear filters").click()
  await search.fill("run-0001")
  await page.getByRole("combobox", {name:"Sort runs"}).click()
  await page.getByRole("option", {name:"Lowest loss"}).click()
  const list = page.locator("main table")
  // The draft names the original run in its note. A second filter narrows both matches.
  await list.getByText("run-0002",{exact:true}).waitFor()
  const state = page.getByRole("combobox", {name:"Run status"})
  await state.click()
  await page.getByRole("option", {name:"Finished"}).click()
  assert.equal(await list.getByText("run-0002",{exact:true}).count(), 0)
  await list.getByRole("link",{name:"run-0001",exact:true}).click()
  await heading("run-0001").waitFor()
  await link("All runs").click()
  assert.equal(await search.inputValue(), "run-0001")
  assert.equal(await state.innerText(), "Finished")
  await search.press("Escape")
  await state.click()
  await page.getByRole("option", {name:"All states"}).click()
  await list.getByText("run-0002",{exact:true}).waitFor()
  await shot("runs")
  await page.setViewportSize({width:390, height:840})
  assert.ok(await list.evaluate(table => table.parentElement.scrollWidth <= table.parentElement.clientWidth + 1))
  await shot("runs-mobile")
  await page.setViewportSize({width:1240, height:880})
  await list.getByRole("link",{name:"run-0001",exact:true}).click()
  await heading("run-0001").waitFor()
  await link("Plan better runs").click()
  await button("Plan and train").waitFor()
  assert.ok((await page.locator("#from").innerText()).includes("run-0001"))
  await shot("plan")
  assert.equal(calls.filter(c => c === "draft_training_trial").length,1)
  assert.deepEqual(errors,[])
  console.log("Post-training passed. Simulated SFT, narrow layout, live DPO, private review, local draft and planner handoff.")
} catch (e) {
  if (page) console.error((await page.locator("body").innerText()).slice(-1200))
  throw e
} finally {
  await browser?.close()
  if (backend.exitCode === null && backend.pid) {
    const end = new Promise(resolve => backend.once("exit", resolve))
    backend.kill("SIGINT")
    await end
  }
  rmSync(place, { recursive:true, force:true })
}
