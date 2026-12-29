// Run with node --experimental-strip-types --test ui/vllm.test.mjs
import assert from "node:assert/strict"
import test from "node:test"
import { distribution, parseVllm } from "./src/lib/vllm.ts"

const privateText = "PRIVATE_PROMPT_AND_TOKEN"
const sample = {
  duration: 2, completed: 2, failed: 1,
  input_lens: [300, 10, 0], output_lens: [4, 0, 1],
  ttfts: [0.125, 0.01, 0.25], latencies: [0.5, 0, 0.25],
  errors: ["", privateText, ""], generated_texts: [privateText, "", privateText],
  prompts: [privateText], model_id: privateText, endpoint: privateText
}

function rejects(value) {
  const text = typeof value === "string" ? value : JSON.stringify(value)
  assert.throws(() => parseVllm(text), error => error instanceof Error && !!error.message && !error.message.includes(privateText))
}

test("nearest ranks use only measured readings, including zero", () => {
  assert.deepEqual(distribution([null]), {count: 0, mean: null, p50: null, p95: null, p99: null})
  assert.deepEqual(distribution([null, 15, 0, 5, 8]), {count: 4, mean: 7, p50: 5, p95: 15, p99: 15})
  assert.deepEqual(distribution(Array.from({ length: 100 }, (_, i) => 100 - i)), {count: 100, mean: 50.5, p50: 50, p95: 95, p99: 99})
})

test("returns only numeric evidence for successful requests, preserving original positions", () => {
  assert.deepEqual(parseVllm(JSON.stringify(sample)), {
    duration: 2, failed: 1, rows: [
      { index: 1, input: 300, output: 4, clientQueue: null, serverQueue: null, serverTtft: null, ttft: 125, elapsed: 500, tpot: 125 },
      { index: 3, input: 0, output: 1, clientQueue: null, serverQueue: null, serverTtft: null, ttft: 250, elapsed: 250, tpot: null }
    ]
  })
})

test("server and load generator readings are separate, optional and converted once", () => {
  const report = { ...sample, queue_times: [0.001, 0.02, 0.003], server_queue_times: [0, null, 0.125], server_ttfts: [0.075, null, null] }
  const { rows } = parseVllm(JSON.stringify(report))
  assert.deepEqual(rows.map(r => [r.clientQueue, r.serverQueue, r.serverTtft, r.ttft]), [[1, 0, 75, 125], [3, 125, null, 250]])
  for (const key of ["queue_times", "server_queue_times", "server_ttfts"]) {
    for (const values of [[null], [null, 0, -1], [false, null, 0], [0, null, privateText], [3, 0, null]]) {
      rejects({ ...report, [key]: values })
    }
  }
})

test("no streamed timing means no TTFT or TPOT even when the answer has many tokens", () => {
  const data = { ...sample, completed: 3, failed: 0, errors: undefined, ttfts: [0, 0, 0], latencies: [1, 0.1, 0.01] }
  const { rows } = parseVllm(JSON.stringify(data))
  assert.deepEqual(rows.map(row => row.elapsed), [1000, 100, 10])
  assert.ok(rows.every(row => row.ttft === null && row.tpot === null))
})

test("rejects missing and mismatched evidence without exposing file contents", () => {
  for (const key of ["duration", "completed", "failed", "errors", "latencies", "ttfts", "input_lens", "output_lens"]) {
    for (const bad of [undefined, null, false, privateText, [], [0, 0]]) rejects({ ...sample, [key]: bad })
  }
  for (const errors of [["", "", ""], ["", privateText, "x"], ["", null, ""], ["", 1, ""]]) rejects({ ...sample, errors })
  rejects({ ...sample, completed: 3, failed: 0 })
  rejects({ ...sample, completed: 0, failed: 3, errors: ["x", "x", "x"] })
  rejects({ ...sample, completed: 1.5, failed: 1.5 })
  rejects({ ...sample, completed: 4, failed: -1 })
  rejects({ ...sample, completed: 100_001, failed: 0 })
})

test("rejects unsafe token counts, malformed numbers, and impossible timings", () => {
  for (const key of ["input_lens", "output_lens", "ttfts", "latencies"]) {
    for (const bad of [-1, null, true, "1", 1e30]) rejects({ ...sample, [key]: [bad, 0, 0] })
  }
  rejects({ ...sample, input_lens: [1.2, 0, 1] })
  rejects({ ...sample, ttfts: [1, 0, 0] })
  rejects({ ...sample, latencies: [0, 0, 0] })
  for (const duration of [0, -1, 0.25, 1e308]) rejects({ ...sample, duration })
  rejects(JSON.stringify(sample).replace("0.125", "1e999"))
  rejects(JSON.stringify(sample).replace("0.125", "NaN"))
  rejects(JSON.stringify(sample).slice(0, -1))
  rejects([sample])
  rejects(null)
})
