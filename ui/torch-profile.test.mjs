// Run with node --experimental-strip-types --test ui/torch-profile.test.mjs
import assert from "node:assert/strict"
import test from "node:test"
import { parseTorchTrace, torchTraceByteLimit } from "./src/lib/torch-profile.ts"

const event = (cat, name, ts, dur) => ({ ph: "X", cat, name, ts, dur })
const parse = events => parseTorchTrace(JSON.stringify(events))
const coverage = trace => Object.fromEntries(trace.coverage.map(({ label, duration }) => [label, duration]))

test("merges overlapping intervals per activity while retaining inclusive totals across tracks", () => {
  const rows = [
    { ...event("cpu_op", "aten::mm", 150, 100), pid: 1, tid: 10, args: { private: "secret" } },
    { ...event("cpu_op", "aten::mm", 100, 100), pid: 1, tid: 20 },
    event("cpu_op", "aten::nested", 122, 5),
    event("kernel", "gemm", 175, 90),
    event("gpu_memcpy", "copy", 107, 6),
    event("gpu_memset", "set", 140, 10),
    { ph: "B", ts: 0 }, { ph: "E", ts: 999 }, { ph: "M", name: "rank" },
  ]
  const trace = parseTorchTrace("\uFEFF" + JSON.stringify({ traceEvents: rows, deviceProperties: ["secret"] }))
  assert.deepEqual(trace, parse(rows))
  assert.equal(trace.events, 6)
  assert.equal(trace.skipped, 3)
  assert.equal(trace.window, 165)
  assert.deepEqual(coverage(trace), { "CPU ops": 150, "GPU kernels": 90, "GPU memory": 16 })
  assert.deepEqual(trace.operations[0], { activity: "CPU ops", communication: false, calls: 2, total: 200, longest: 100, name: "aten::mm" })
  assert.doesNotMatch(JSON.stringify(trace), /secret/)
})

test("communication is a subset across host and device events without merging CPU and GPU counts", () => {
  const trace = parse([
    event("kernel", "ncclDevKernel_AllReduce", 10, 50),
    event("cpu_op", "c10d::allreduce_", 0, 20),
    event("kernel", "gemm", 30, 40),
    event("cpu_op", "gemm", 10, 60),
    event("communication", "transfer", 80, 5),
  ])
  assert.deepEqual(coverage(trace), { "GPU kernels": 60, "CPU ops": 70, Communication: 65, Other: 5 })
  assert.deepEqual(trace.operations.map(op => op.communication), [true, true, false, false, true])
  assert.equal(trace.events, 5)
})

test("preserves zero, fractional durations at large timestamps and literal event names", () => {
  const name = '__proto__<img src=x>"\\' + "{[".repeat(150)
  const ts = 1700000000000000
  const trace = parse([event("kernel", name, ts, .0125), { name, ts, ph: "X", dur: 0 }])
  assert.equal(trace.window, .0125)
  assert.equal(trace.operations[0].name, name)
  assert.equal(trace.operations[1].total, 0)
  assert.deepEqual(coverage(trace), { "GPU kernels": .0125, Other: 0 })
})

test("rejects invalid and unbounded traces with messages that omit private input", () => {
  const row = event("cpu_op", "PRIVATE", 1, 2)
  for (const text of [
    "PRIVATE", "[]", "null", '{"traceEvents":"PRIVATE"}', '[{"ph":"B"}]',
    JSON.stringify([row]).replace('"dur":2', '"dur":1e999'),
    ...[{ dur: -1 }, { ts: "2" }, { dur: undefined }, { name: "" }, { name: "x".repeat(16385) }, { cat: [] }]
      .map(change => JSON.stringify([{ ...row, ...change }])),
    "[".repeat(129) + "]".repeat(129), JSON.stringify(Array(100001).fill(null)),
    "x".repeat(torchTraceByteLimit + 1), "é".repeat(torchTraceByteLimit / 2 + 1),
  ]) {
    assert.throws(() => parseTorchTrace(text), e => e instanceof Error && !e.message.includes("PRIVATE"))
  }
})

test("reads a gzip rank trace, rejecting corrupt files and bounding the expanded stream", async () => {
  const { gzipSync } = await import("node:zlib")
  const { readTorchTrace } = await import("./src/lib/torch-profile.ts")
  const row = event("kernel", "gemm", 0, 30)
  const text = JSON.stringify({ traceEvents: [row] })
  const file = bytes => new File([bytes], "rank0.PRIVATE.pt.trace.json.gz")
  assert.deepEqual(await readTorchTrace(file(gzipSync(text))), parse([row]))
  assert.deepEqual(await readTorchTrace(new File([text], "rank1.pt.trace.json")), parse([row]))
  await assert.rejects(readTorchTrace(file(gzipSync(text).subarray(0, -5))), /readable/)
  await assert.rejects(readTorchTrace(file(gzipSync(" ".repeat(torchTraceByteLimit) + text))), /16 MiB/)
  await assert.rejects(readTorchTrace(file(gzipSync(Buffer.from([0xff])))), /UTF-8/)
})
