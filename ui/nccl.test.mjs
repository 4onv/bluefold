// Run with node --experimental-strip-types --test ui/nccl.test.mjs
import assert from "node:assert/strict"
import test from "node:test"
import { ncclByteLimit, parseNccl, relativeChange } from "./src/lib/nccl.ts"

const header = [
  "#   out-of-place           in-place",
  "# size   count   type   redop    root    time algbw busbw #wrong     time algbw busbw #wrong",
  "# (B)   (elements)             (us) (GB/s) (GB/s)                  (us) (GB/s) (GB/s)",
].join("\n") + "\n"
const sample = "1048576 262144 float sum -1 50 20.97 31.46 0 40 26.21 39.32 0"
const unchecked = "4096 2048 half none 0 1.2e+1 0.34 0.00 N/A 11.7 0.35 0.0 3"

test("reads both placement groups with reported units, preserving zero and unchecked values", () => {
  const text = "# Rank 0 on PRIVATE_HOST\n" + header + sample + "\n" + unchecked + "\n# Avg bus bandwidth : 17.70\n"
  const report = parseNccl(text.replaceAll("\n", "\r\n"))
  assert.deepEqual(report, { failure: false, rows: [
    { bytes: 1048576, count: 262144, type: "float", reduction: "sum", root: -1,
      out: { time: 50, algbw: 20.97, busbw: 31.46, wrong: 0 },
      inPlace: { time: 40, algbw: 26.21, busbw: 39.32, wrong: 0 } },
    { bytes: 4096, count: 2048, type: "half", reduction: "none", root: 0,
      out: { time: 12, algbw: .34, busbw: 0, wrong: null },
      inPlace: { time: 11.7, algbw: .35, busbw: 0, wrong: 3 } },
  ] })
  assert.equal(parseNccl(header + unchecked.replace("N/A", "1e+06")).rows[0].out.wrong, 1000000)
})

test("distinguishes failure before measurements, partial runs and a normal footer", () => {
  for (const line of ["PRIVATE: Test NCCL failure common.cu", "PRIVATE: Test timeout", "# Out of bounds values : 1 FAILED", "NCCL WARN PRIVATE"]) {
    assert.throws(() => parseNccl(header + line), /failure before any results/)
    const partial = parseNccl(header + sample + "\n" + line)
    assert.equal(partial.failure, true)
    assert.equal(partial.rows.length, 1)
    assert.doesNotMatch(JSON.stringify(partial), /PRIVATE/)
  }
  assert.equal(parseNccl(header + sample + "\n# Out of bounds values : 0 OK").failure, false)
})

test("rejects malformed, unsupported or unbounded reports without echoing log data", () => {
  for (const text of [
    "", header, sample, "\0", header + sample + "\n" + header + sample,
    header.replace(/time/g, "cputime") + sample,
    header.replace("out-of-place           in-place", "in-place out-of-place") + sample,
    header.replace("(us)", "(ms)") + sample,
    header + sample.slice(0, -2), header + sample + " extra", header + sample.replace("20.97", "-1"),
    header + sample.replace("50 ", "NaN "), header + sample.replace("50 ", "1e999 "),
    header + sample.replace("float", "<script>"), header + sample.replace("262144", "123.45"),
    header + sample.replace("1048576", "99999999999999999999"), header + sample.slice(0, -1) + "0.5",
    header + (sample + "\n").repeat(4097), "X".repeat(ncclByteLimit + 1), "é".repeat(ncclByteLimit / 2 + 1),
  ]) {
    assert.throws(() => parseNccl("# PRIVATE_METADATA\n" + text), e => e instanceof Error && !e.message.includes("PRIVATE"))
  }
})

test("measures change against the out-of-place value only for a nonzero baseline", () => {
  assert.equal(relativeChange(50, 40), -.2)
  assert.equal(relativeChange(40, 50), .25)
  assert.equal(relativeChange(4, 0), -1)
  assert.equal(relativeChange(0, 4), null)
  assert.equal(relativeChange(0, 0), null)
})
