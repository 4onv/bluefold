import assert from "node:assert/strict"
import { join } from "node:path"

export async function checkProfiles(page, address, screens) {
  const size = page.viewportSize()
  const leaks = []
  const observe = request => {
    if (request.url().includes("PRIVATE_") || request.postData()?.includes("PRIVATE_")) leaks.push(request.method())
  }
  page.on("request", observe)
  const region = name => page.getByRole("region", { name, exact: true })
  const button = (root, name) => root.getByRole("button", { name, exact: true })
  const upload = (label, file, text) => page.getByLabel(label, { exact: true }).setInputFiles({
    name: "PRIVATE_" + file, mimeType: file.endsWith(".json") ? "application/json" : "text/plain", buffer: Buffer.from(text),
  })
  async function inspect(panel, name) {
    for (const width of [390, 1280]) {
      await page.setViewportSize({ width, height: 880 })
      await page.evaluate(() => document.fonts.ready)
      for (const block of [page.locator("main"), panel]) {
        assert.ok(await block.evaluate(el => el.scrollWidth <= el.clientWidth + 1), name + " overflow at " + width)
      }
      if (screens) await panel.screenshot({ path: join(screens, name + (width === 390 ? "-narrow" : "") + ".png"), animations: "disabled" })
    }
  }
  async function checkTask(workspace, expected) {
    await page.waitForURL("**/#/code/" + workspace)
    const composer = page.getByRole("textbox", { name: "Describe a change" })
    await composer.waitFor()
    await page.waitForFunction(s => [...document.querySelectorAll('textarea[aria-label="Describe a change"]')]
      .some(el => el.getClientRects().length && el.value.includes(s)), expected)
    assert.doesNotMatch(await composer.inputValue() + page.url(), /PRIVATE_|ncclDevKernel|aten::linear/)
  }
  try {
    const torch = region("PyTorch Profiler")
    await page.goto(address + "#/tools/torch/training")
    await button(torch, "Explore trace example").click()
    await torch.getByText(/Simulated trace/).waitFor()
    await inspect(torch, "torch-profile")
    const trace = text => upload("PyTorch trace JSON", "trace.json", text)
    await trace("PRIVATE_bad_json")
    await torch.getByRole("alert").waitFor()
    assert.doesNotMatch(await torch.innerText(), /PRIVATE_|Simulated trace/)
    await trace(JSON.stringify({ traceEvents: [
      { ph: "X", cat: "cpu_op", name: "aten::linear", ts: 0, dur: 30, args: { code: "PRIVATE_ARGS" } },
      { ph: "X", cat: "kernel", name: "PRIVATE_matmul", ts: 10, dur: 20 },
      { ph: "X", cat: "kernel", name: "ncclDevKernel_AllReduce", ts: 20, dur: 15 },
    ] }))
    await torch.getByText(/3 events · 35 µs window/).waitFor()
    await torch.getByLabel("Filter operations").fill("matmul")
    await button(torch, "PRIVATE_matmul").click()
    await torch.getByText(/Mean 20 µs/).waitFor()
    await button(torch, "All").click()
    await button(torch, "Communication").click()
    assert.equal(await torch.getByRole("table", { name: "Profiled operations" }).getByRole("row").count(), 2)
    await button(torch, "Edit from trace").click()
    await checkTask("training", "15 µs")

    const nccl = region("NCCL Tests")
    await page.goto(address + "#/tools/nccl/inference")
    const report = lines => upload("NCCL Tests output", "collective.log", [
      "# PRIVATE_computer", "# out-of-place in-place",
      "# size count type redop root time algbw busbw #wrong time algbw busbw #wrong",
      "# (B) (elements) (us) (GB/s) (GB/s) (us) (GB/s) (GB/s)", ...lines,
    ].join("\n"))
    await button(nccl, "Explore NCCL example").click()
    await nccl.getByText(/Simulated results/).waitFor()
    await button(nccl, "Inspect row 2").click()
    await inspect(nccl, "nccl-tests")
    await report(["host: Test NCCL failure PRIVATE_REASON"])
    await nccl.getByRole("alert").waitFor()
    assert.doesNotMatch(await nccl.innerText(), /PRIVATE_|Simulated results/)
    await report([
      "1048576 262144 float sum -1 50 20.97 31.46 0 40 26.21 39.32 0",
      "2097152 524288 float sum -1 60 34.95 52.43 N/A 65 32.26 48.40 3",
    ])
    await button(nccl, "Inspect row 2").click()
    await nccl.getByText("3 wrong", { exact: true }).waitFor()
    await nccl.getByText("Unchecked", { exact: true }).waitFor()
    await button(nccl, "Inspect row 1").click()
    await nccl.getByText("-20%", { exact: true }).waitFor()
    await button(nccl, "Edit collective test").click()
    await checkTask("inference", "1048576 bytes")
    assert.deepEqual(leaks, [])
  } finally {
    page.off("request", observe)
    if (size) await page.setViewportSize(size)
  }
}
