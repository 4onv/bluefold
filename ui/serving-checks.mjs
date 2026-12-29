import assert from "node:assert/strict"
import { join } from "node:path"

export async function checkServing(page, address, screens) {
  const initial = page.viewportSize()
  const requests = []
  const observe = request => {
    if (request.url().includes("PRIVATE_") || request.postData()?.includes("PRIVATE_")) requests.push(request.method())
  }
  page.on("request", observe)
  const file = (input, extension, text) => page.getByLabel(input, { exact: true }).setInputFiles({
    name: "PRIVATE_report." + extension, mimeType: extension === "json" ? "application/json" : "text/plain",
    buffer: Buffer.from(text),
  })
  const shot = async (name, width = 1280) => {
    await page.setViewportSize({ width, height: 880 })
    await page.evaluate(() => document.fonts.ready)
    const main = page.getByRole("main")
    assert.ok(await main.evaluate(el => el.scrollWidth <= el.clientWidth + 1 &&
      document.documentElement.scrollWidth <= window.innerWidth + 1), name)
    assert.doesNotMatch(await main.innerText(), /PRIVATE_/)
    if (screens) await page.screenshot({ path: join(screens, name + ".png"), animations: "disabled", fullPage: true })
  }

  try {
    await page.goto(address + "#/tools/serving/inference")
    const serving = page.getByRole("region", { name: "Serving benchmarks", exact: true })
    const table = serving.getByRole("table", { name: "Serving measurements" })
    const common = {
      duration: 2, completed: 10, max_concurrency: 4, total_input_tokens: 640, total_output_tokens: 320,
      request_throughput: 5, output_throughput: 160, mean_tpot_ms: 5, mean_itl_ms: 4,
      generated_texts: ["PRIVATE_completion"], prompts: ["PRIVATE_prompt"],
    }
    const base = { ...common, model_id: "PRIVATE_model", request_rate: "inf", total_token_throughput: 480, failed: 0, p95_ttft_ms: 100 }
    const candidate = { ...common, request_rate: "Infinity", total_throughput: 480, p95_ttft_ms: 75 }
    const row = data => JSON.stringify(data).replace('"Infinity"', "Infinity")
    await file("Baseline serving results", "json", JSON.stringify(base, null, 2))
    await table.waitFor()
    await file("Candidate serving results", "jsonl", [candidate, { ...candidate, failed: 1 },
      { ...candidate, max_concurrency: 8 }].map(row).join("\n"))
    const selector = serving.getByRole("combobox", { name: "Candidate run" })
    await selector.waitFor()
    await table.getByText("-25%", { exact: true }).waitFor()
    await serving.getByText(/Missing failure count/).waitFor()
    await serving.getByText(/Output quality is unverified/).waitFor()
    assert.match(await table.innerText(), /Mean TPOT/)
    assert.match(await table.innerText(), /Mean ITL/)
    await shot("serving-comparison")
    await shot("serving-mobile", 390)
    await selector.selectOption("1")
    await serving.getByText(/failed requests/).waitFor()
    assert.equal(await table.getByRole("columnheader", { name: "Change" }).count(), 0)
    await selector.selectOption("2")
    await serving.getByText(/different concurrency limit/).waitFor()
    await file("Candidate serving results", "json", "{PRIVATE_bad_input")
    await serving.getByRole("alert").waitFor()
    assert.doesNotMatch(await serving.innerText(), /PRIVATE_/)
    assert.equal(await table.getByRole("columnheader", { name: "Candidate" }).count(), 0)
    await serving.getByRole("button", { name: "Clear results" }).click()
    await table.waitFor({ state: "hidden" })

    await page.goto(address + "#/tools/sanitizer/training")
    const sanitizer = page.getByRole("region", { name: "Compute Sanitizer", exact: true })
    const load = (...lines) => file("Compute Sanitizer log", "log",
      ["COMPUTE-SANITIZER", ...lines].map(line => "========= " + line).join("\n") + "\n")
    await load("Invalid __global__ write of size 4 bytes")
    await sanitizer.getByRole("alert").waitFor()
    await load("Warning: Potential RAW hazard detected at __shared__ 0x0 in block (0,0,0)",
      "RACECHECK SUMMARY: 1 hazard displayed (0 errors, 1 warning)")
    await sanitizer.getByText("1 warning", { exact: true }).waitFor()
    await sanitizer.getByText("Race hazard", { exact: true }).waitFor()
    await sanitizer.getByRole("button", { name: "Clear log" }).click()
    await sanitizer.getByRole("status").waitFor({ state: "hidden" })
    await load("Invalid __global__ write of size 4 bytes", "    at PRIVATE_kernel in /PRIVATE_path.cu:21",
      "Leaked 1,024 bytes at 0xABCDE", "LEAK SUMMARY: 1024 bytes leaked in 1 allocations", "ERROR SUMMARY: 2 errors")
    await sanitizer.getByText("Invalid memory access", { exact: true }).waitFor()
    await sanitizer.getByText("Memory leak", { exact: true }).waitFor()
    await shot("compute-sanitizer-mobile", 390)
    await shot("compute-sanitizer")
    await sanitizer.getByRole("button", { name: "Edit CUDA code" }).click()
    await page.waitForURL("**/#/code/training")
    await page.getByRole("heading", { name: "CUDA correctness", exact: true }).waitFor()
    const text = await page.getByRole("textbox", { name: "Describe a change" }).inputValue()
    assert.match(text, /Invalid memory access/)
    assert.match(text, /Leaked bytes = 1024/)
    assert.doesNotMatch(text + page.url(), /PRIVATE_|0xABCDE/)
    assert.deepEqual(requests, [])
  } finally {
    page.off("request", observe)
    if (initial) await page.setViewportSize(initial)
  }
}
