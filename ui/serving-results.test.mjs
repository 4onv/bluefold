// Run with node --experimental-strip-types --test ui/serving-results.test.mjs
import assert from "node:assert/strict"
import test from "node:test"
import { parseServingResults, servingByteLimit, servingChange, servingIssues } from "./src/lib/serving-results.ts"

const privateText = "PRIVATE_prompts_and_secrets"
const common = {
  duration: 2, completed: 10, total_input_tokens: 640, total_output_tokens: 320,
  request_throughput: 5, output_throughput: 160, max_concurrency: 4,
  mean_tpot_ms: 5, mean_itl_ms: 4, mean_ttft_ms: 80,
}
const vllm = {
  ...common, model_id: privateText, failed: 0, num_prompts: 10,
  total_token_throughput: 480, request_rate: "inf", p95_ttft_ms: 100, median_e2el_ms: 225,
  generated_texts: [privateText], prompts: [privateText], ttfts: [999], itls: [[999]],
}
const sglang = {
  ...common, dataset_name: "random", server_info: { details: privateText }, request_rate: "Infinity",
  input_throughput: 320, total_throughput: 480, p95_ttft_ms: 75, median_e2e_latency_ms: 200,
}
const parse = async run => (await parseServingResults(JSON.stringify(run)))[0]

test("one pretty JSON or multiple JSONL records, no request payloads or identities", async () => {
  const [single] = await parseServingResults("\uFEFF" + JSON.stringify(vllm, null, 2))
  const runs = await parseServingResults(JSON.stringify(vllm) + "\r\n\n" + JSON.stringify(sglang).replace('"Infinity"', "Infinity") + "\n")
  assert.equal(runs.length, 2)
  assert.deepEqual(single, runs[0])
  const [a, b] = runs
  assert.equal(a.format, "vLLM")
  assert.equal(b.format, "SGLang")
  assert.equal(a.rate, "Unlimited")
  assert.equal(a.rate, b.rate)
  assert.equal(b.metrics.failed, null)
  assert.equal(a.metrics.median_e2el_ms, 225)
  assert.equal(b.metrics.median_e2el_ms, 200)
  assert.equal(a.metrics.total_token_throughput, b.metrics.total_token_throughput)
  assert.equal(a.metrics.mean_ttft_ms, 80)
  assert.equal(a.metrics.mean_itl_ms, 4)
  assert.equal(a.metrics.mean_tpot_ms, 5)
  assert.equal(a.metrics.p99_tpot_ms, null)
  assert.deepEqual(servingIssues(a, b), [])
  assert.equal(servingChange(a.metrics.p95_ttft_ms, b.metrics.p95_ttft_ms), -.25)
  assert.doesNotMatch(JSON.stringify(runs), /PRIVATE|prompts|generated_texts|server_info|ttfts|itls|random/)
})

test("zero streamed timings and missing percentiles stay unavailable", async () => {
  const { metrics } = await parse({ ...common, mean_ttft_ms: 0, mean_itl_ms: 0, p50_tpot_ms: 1.25 })
  assert.equal(metrics.mean_ttft_ms, null)
  assert.equal(metrics.mean_itl_ms, null)
  assert.equal(metrics.median_tpot_ms, 1.25)
  assert.equal(servingChange(0, 5), null)
  assert.equal(servingChange(1, null), null)
  assert.equal(servingChange(1, 1), 0)
})

test("failed requests and known workload differences block like-for-like claims", async () => {
  const a = await parse(vllm)
  const b = await parse({ ...sglang, errors: [...Array(10).fill(""), privateText] })
  assert.equal(b.metrics.failed, 1)
  assert.deepEqual(servingIssues(a, b), ["failed requests"])
  assert.doesNotMatch(JSON.stringify(b), /PRIVATE/)
  for (const diff of [
    { failed: 1 }, { num_prompts: 12 }, { completed: 9 }, { total_input_tokens: 1 }, { total_output_tokens: 1 },
    { max_concurrency: null }, { request_rate: 3 }, { request_rate: "trace" }, { model_id: "another" },
    { ramp_up_strategy: "linear" },
  ]) assert.ok(servingIssues(a, await parse({ ...vllm, ...diff })).length)
  assert.ok(servingIssues(b, await parse({ ...sglang, dataset_name: "other" })).includes("different dataset"))
})

test("invalid, contradictory and oversized data fail without including private file content", async () => {
  const safe = e => e instanceof Error && !e.message.includes(privateText)
  for (const bad of [
    "", " ", "null", "[]", privateText, JSON.stringify([vllm]), "{" + privateText + "}",
    JSON.stringify(sglang) + "\n" + privateText, JSON.stringify(vllm).replace('"duration":2', '"duration":Infinity'),
    JSON.stringify(vllm).replace('"duration":2', '"duration":1e999'),
    (JSON.stringify(common) + "\n").repeat(129), "x".repeat(servingByteLimit + 1),
  ]) await assert.rejects(parseServingResults(bad), safe)
  for (const diff of [
    { duration: 0 }, { completed: 0 }, { completed: 1.1 }, { failed: -1 }, { errors: [""] },
    { errors: [...Array(10).fill(""), privateText] }, { errors: [false] }, { request_rate: false },
    { mean_tpot_ms: "5" }, { output_throughput: undefined }, { total_output_tokens: -1 },
    { max_concurrency: 2.5 }, { p99_itl_ms: -1 }, { request_rate: privateText },
  ]) await assert.rejects(parse({ ...vllm, ...diff }), safe)
})

test("AIPerf recognizes aggregate blocks, time units, load and skipped evidence", async () => {
  const profile = {
    request_throughput: { unit: "requests/sec", avg: 4 }, request_count: { unit: "requests", avg: 16 },
    benchmark_duration: { unit: "sec", avg: 4 }, total_isl: { unit: "tokens", avg: 1600 },
    total_osl: { unit: "tokens", avg: 400 }, output_token_throughput: { unit: "tokens/sec", avg: 100 },
    request_latency: { unit: "ms", p95: 330 }, time_to_first_token: { unit: "us", p95: 10000 },
    input_config: { loadgen: { concurrency: 4 }, endpoint: { model_names: [privateText] }, cli_command: privateText },
  }
  const [run] = await parseServingResults(JSON.stringify(profile))
  assert.equal(run.metrics.p95_ttft_ms, 10)
  assert.equal(run.metrics.total_output_tokens, 400)
  assert.equal(run.metrics.failed, null)
  assert.equal(run.format, "AIPerf")
  assert.deepEqual(run.issues, [])
  assert.ok(!JSON.stringify(run).includes(privateText))
  assert.ok(servingIssues(run, (await parseServingResults(JSON.stringify(common)))[0]).length)
  assert.ok((await parseServingResults(JSON.stringify({ ...profile, was_cancelled: true })))[0].issues.length)
  await assert.rejects(parseServingResults(JSON.stringify({ ...profile, request_latency: { unit: "ticks", avg: 4 } })))
})
