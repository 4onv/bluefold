// Run with node --experimental-strip-types --test ui/sanitizer.test.mjs
import assert from "node:assert/strict"
import test from "node:test"
import { parseSanitizer, sanitizerByteLimit, sanitizerPlan } from "./src/lib/sanitizer.ts"

const prefix = "========= "
const run = (...lines) => ["COMPUTE-SANITIZER", ...lines].map(line => prefix + line).join("\n") + "\n"
const secret = "PRIVATE_path_or_source"
const summary = "ERROR SUMMARY: 1 error"

test("counts messages separately from errors and leaks, strips frames, addresses and arbitrary text", () => {
  const log = run(
    "Invalid __global__ write of size 4 bytes",
    "    at " + secret + " in /" + secret + ".cu:302",
    "    Address 0xFFAA is out of bounds",
    "Invalid __shared__ read of size 8 bytes",
    "Leaked 1,024 bytes at 0xDEAD",
    "LEAK SUMMARY: 1,024 bytes leaked in 1 allocations",
    "ERROR SUMMARY: 3 errors",
  )
  const report = parseSanitizer("\uFEFF\n" + log.replaceAll("\n", "\r\n"))
  assert.equal(report.errors, 3)
  assert.equal(report.race, null)
  assert.deepEqual(report.leaks, { bytes: 1024, allocations: 1 })
  assert.deepEqual(report.findings.map(f => [f.title, f.count, f.firstLine]), [
    ["Invalid memory access", 2, 3], ["Memory leak", 1, 7],
  ])
  assert.match(sanitizerPlan(report), /Invalid memory access/)
  assert.doesNotMatch(JSON.stringify(report) + sanitizerPlan(report), /PRIVATE|0xFFAA|0xDEAD|302/)
})

test("race summary counts displayed hazards even with grouped details or warnings", () => {
  const log = run(
    "Error: Race reported between Write access at " + secret,
    "    and Read access at " + secret + " [508 hazards]",
    "Warning: (Warp Level Programming) Potential RAW hazard detected at __shared__ 0xb",
    "RACECHECK SUMMARY: 2 hazards displayed (1 error, 1 warning)",
  )
  const report = parseSanitizer(log)
  assert.deepEqual(report.race, { displayed: 2, warnings: 1 })
  assert.equal(report.errors, 1)
  assert.equal(report.findings[0].count, 2)
  assert.doesNotMatch(sanitizerPlan(report), /PRIVATE|508|0xb/)
  const warning = parseSanitizer(run("RACECHECK SUMMARY: 1 hazard displayed (0 errors, 1 warning)"))
  assert.equal(warning.race.warnings, 1)
})

test("recognizes other diagnostic tools, preserves unknown messages only in the summary", () => {
  for (const [message, label] of [
    ["Barrier error detected. Divergent thread(s) in warp", "Barrier error"],
    ["Uninitialized __global__ memory read of size 4 bytes", "Uninitialized memory read"],
    ["Program hit cudaErrorMemoryAllocation (error 2)", "CUDA API error"],
    ["Double free of pointer 0xAF", "Invalid free"],
  ]) assert.equal(parseSanitizer(run(message, summary)).findings[0].title, label)
  assert.deepEqual(parseSanitizer(run(secret, summary)), { errors: 1, race: null, leaks: null, findings: [] })
  assert.equal(parseSanitizer(prefix + "ERROR SUMMARY: 0 errors").errors, 0)
  assert.equal(parseSanitizer(run("RACECHECK SUMMARY: 0 hazards displayed (0 errors, 0 warnings)")).race.displayed, 0)
})

test("rejects truncated, binary, malformed, concatenated and oversized logs with generic errors", () => {
  for (const bad of [
    null, "", secret, summary, run(secret), run("\0", summary), run(summary) + run(summary),
    run(summary) + run(secret), run("ERROR SUMMARY: -2 errors"), run("ERROR SUMMARY: 9,5 errors"),
    run("ERROR SUMMARY: 9007199254740992 errors"), run("RACECHECK SUMMARY: 1 hazard displayed (2 errors, 3 warnings)"),
    run("LEAK SUMMARY: negative bytes", summary), run(summary, "Invalid __global__ read"),
    " ".repeat(sanitizerByteLimit) + run(summary),
  ]) assert.throws(() => parseSanitizer(bad), e => e instanceof Error && !e.message.includes(secret))
})
