// Run with node --experimental-strip-types --test ui/llama-bench.test.mjs
import assert from "node:assert/strict"
import test from "node:test"
import { llamaByteLimit, llamaChange, llamaPlan, parseLlamaBench } from "./src/lib/llama-bench.ts"

const privateText = "PRIVATE_MODEL_OR_CPU"
const pp = {
  n_prompt: 512, n_gen: 0, n_depth: 0, n_threads: 4, n_batch: 512, n_ubatch: 128, n_gpu_layers: -1,
  avg_ts: 900, stddev_ts: 12, model_filename: privateText, cpu_info: privateText, gpu_info: privateText,
  samples_ts: [888, 912], backends: privateText, devices: privateText,
}
const tg = { n_prompt: 0, n_gen: 128, avg_ts: 42.5, stddev_ts: 0, n_threads: 8, n_gpu_layers: 0 }
const both = { ...pp, n_gen: 128, avg_ts: 91.5, stddev_ts: undefined }

test("parses arrays, single rows and JSON lines into anonymized benchmark phases", () => {
  const rows = [pp, tg, both]
  const runs = parseLlamaBench(JSON.stringify(rows, null, 2))
  assert.deepEqual(runs, parseLlamaBench("\uFEFF\n" + rows.map(row => JSON.stringify(row)).join("\r\n\n")))
  assert.deepEqual(runs.map(r => r.phase), ["Prompt", "Generation", "Combined"])
  assert.deepEqual(runs.map(r => r.spread), [12, 0, null])
  assert.deepEqual(runs.map(r => r.gpuLayers), [-1, 0, -1])
  assert.equal(runs[0].microbatch, 128)
  assert.equal(runs[0].batch, 512)
  assert.equal(runs[1].batch, null)
  assert.equal(runs[2].speed, 91.5)
  assert.doesNotMatch(JSON.stringify(runs), /PRIVATE|samples_ts|devices|backends/)
  const plan = llamaPlan(runs[1])
  assert.match(plan, /Generation/)
  assert.match(plan, /42\.5 tok\/s/)
  assert.match(plan, /Threads = 8/)
  assert.match(plan, /GPU layer setting = 0/)
  assert.doesNotMatch(plan, /PRIVATE|undefined|null|Microbatch/)
  assert.doesNotMatch(llamaPlan(runs[0]), /PRIVATE/)
  assert.equal(parseLlamaBench(JSON.stringify(pp)).length, 1)
})

test("shows relative change only for matching model and workload within the sweep", () => {
  const [baseline, candidate, ...others] = parseLlamaBench(JSON.stringify([
    pp, { ...pp, avg_ts: 1080, n_threads: 8 }, both, tg, { ...pp, n_depth: 1 }, { ...pp, n_depth: null },
    { ...pp, model_filename: "another" }, { ...pp, model_filename: null }, { ...pp, n_prompt: 128 },
  ]))
  assert.equal(llamaChange(baseline, candidate), .2)
  for (const other of others) assert.equal(llamaChange(baseline, other), null)
})

test("rejects unsupported or misleading runs without echoing private data", () => {
  const reject = text => assert.throws(() => parseLlamaBench(text), e => e instanceof Error && !e.message.includes(privateText))
  for (const diff of [
    { n_prompt: 0 }, { n_prompt: null }, { n_gen: undefined }, { n_depth: -1 }, { n_gen: .5 },
    { n_batch: 0 }, { n_threads: "8" }, { n_ubatch: false }, { n_gpu_layers: -2 },
    { avg_ts: 0 }, { avg_ts: null }, { stddev_ts: -1 }, { stddev_ts: "5" }, { embeddings: true },
  ]) reject(JSON.stringify({ ...pp, ...diff }))
  for (const text of [null, "", "[]", "{}", privateText, JSON.stringify(tg) + "\n" + privateText,
    JSON.stringify(pp).replace("900", "1e999"), JSON.stringify(Array(2049).fill(tg)), "x".repeat(llamaByteLimit + 1)]) reject(text)
})
