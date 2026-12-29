// Run after npm run build. This checks both offline examples and user-supplied files.
import assert from "node:assert/strict"
import { spawn } from "node:child_process"
import { once } from "node:events"
import { mkdirSync, mkdtempSync, realpathSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { chromium } from "playwright"
import { createServer } from "node:http"
import { gzipSync } from "node:zlib"

const requests = []
function report(start, series, model = "demo") {
  return JSON.stringify({status: "success", data: {resultType: "matrix", result:
    Object.entries(series).map(([name, samples]) => ({
      metric: { __name__: name, instance: "demo:8002", model, version: "1" },
      values: samples.map((n, i) => [start + i * 15, String(n)]),
    })),
  }})
}
const prometheus = createServer((req, res) => {
  const url = new URL(req.url, "http://localhost")
  requests.push(url)
  res.writeHead(200, {"Content-Type": "application/json"})
  res.end(report(Number(url.searchParams.get("start")), {
    nv_inference_request_success: [100,130,190],
    nv_inference_pending_request_count: [2,5,10],
    nv_inference_count: [100,160,280],
    nv_inference_exec_count: [20,30,50],
  }))
})
prometheus.listen(0, "127.0.0.1")
await once(prometheus, "listening")

const root = fileURLToPath(new URL("../", import.meta.url))
const home = realpathSync(mkdtempSync(join(tmpdir(), "bluefold-range-")))
const screens = process.argv[2]
if (screens) mkdirSync(screens, { recursive: true })
const env = { HOME: home, BLUEFOLD_HOME: join(home, ".bluefold"), PATH: "/usr/bin:/bin", UV_OFFLINE: "1" }
const backend = spawn(join(root, ".venv/bin/python"), ["-I", "-c", `
from pathlib import Path
import sys
from bluefold import server
if sys.argv[1]:
    server.WEB = Path(sys.argv[1])
server.serve(None, 0, False)
`, process.env.BLUEFOLD_TEST_WEB || ""], { cwd: home, env })
let browser
try {
  const address = await new Promise((resolve, reject) => {
    let output = ""
    backend.stdout.on("data", chunk => {
      output += chunk
      const found = output.match(/open at (http:\S+)/)
      if (found) resolve(found[1])
    })
    backend.on("error", reject)
    backend.once("exit", () => reject(Error("Test service did not start")))
  })
  browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1250, height: 880 } })
  page.setDefaultTimeout(7000)
  const errors = []
  page.on("pageerror", e => errors.push(e.message))
  await page.route("**/*", route => {
    const request = route.request()
    if (new URL(request.url()).origin !== new URL(address).origin || request.postData()?.includes("PRIVATE_TRACE")) {
      errors.push("Unexpected upload or external request")
      return route.abort()
    }
    return route.continue()
  })
  const button = name => page.getByRole("button", {name, exact: true})
  await page.goto(address)
  await page.goto(address + "#/tools/prometheus/inference")
  const panel = page.getByRole("region", {name: "Prometheus history"})
  await panel.getByLabel("Metrics port").fill(String(prometheus.address().port))
  await panel.getByLabel("Instance label").fill("demo:8002")
  await button("Review query").click()
  await panel.getByText(/GET .*api\/v1\/query_range/).waitFor()
  assert.equal(requests.length, 0)
  await button("Fetch history").click()
  await panel.getByText(/Triton · 3 evaluations/).waitFor()
  const table = panel.getByRole("table", {name:"Historical metrics"})
  assert.equal(await table.getByRole("row").filter({hasText:"Mean execution batch"}).locator("td").last().innerText(), "6")
  assert.equal(await table.getByRole("row").filter({hasText:"Request rate"}).locator("td").last().innerText(), "4")
  assert.equal(requests[0].pathname, "/api/v1/query_range")
  assert.match(requests[0].searchParams.get("query"), /instance="demo:8002"/)
  if (screens) await panel.screenshot({path: join(screens, "triton.png"), animations:"disabled"})
  await button("Clear history").click()
  await page.getByLabel("Prometheus range JSON").setInputFiles({
    name: "report.json", mimeType: "application/json", buffer: Buffer.from(report(1000, {
      "vllm:num_requests_waiting": [1,2,3,4],
      "vllm:prefix_cache_hits_total": [0,1,2,5],
      "vllm:prefix_cache_queries_total": [0,2,4,8],
      "vllm:num_preemptions_total": [0,15,45,90],
    }, "PRIVATE_MODEL")),
  })
  await panel.getByText(/vLLM · 4 evaluations/).waitFor()
  assert.equal(await table.getByRole("row").filter({hasText:"Prefix cache hit rate"}).locator("td").last().innerText(), "75")
  assert.equal(await table.getByRole("row").filter({hasText:"Preemptions"}).locator("td").last().innerText(), "3")
  assert.doesNotMatch(await panel.innerText(), /PRIVATE_MODEL/)
  assert.equal(requests.length, 1)
  await page.setViewportSize({width: 680, height: 920})
  await page.evaluate(() => document.fonts.ready)
  for (const el of [page.locator("main"), panel]) assert.ok(await el.evaluate(e => e.scrollWidth <= e.clientWidth + 1))
  if (screens) await panel.screenshot({path: join(screens, "range.png"), animations:"disabled"})
  await page.goto(address + "#/tools/torch/training")
  await page.getByLabel("PyTorch trace JSON").setInputFiles({
    name: "rank0.pt.trace.json.gz", mimeType: "application/gzip", buffer: gzipSync(JSON.stringify({
      traceEvents: [{ ph:"X", cat:"kernel", name:"PRIVATE_TRACE_gemm", ts:0, dur:100 }],
    })),
  })
  await page.getByText("PRIVATE_TRACE_gemm").first().waitFor()
  assert.deepEqual(errors, [])
  console.log("Approved Prometheus query, Triton, vLLM history and compressed PyTorch trace passed.")
} finally {
  prometheus.close()
  await browser?.close()
  if (backend.exitCode === null && backend.pid) {
    const stopped = once(backend, "exit")
    backend.kill("SIGINT")
    await stopped
  }
  rmSync(home, { recursive: true, force: true })
}
