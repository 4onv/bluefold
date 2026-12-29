// Run with node --experimental-strip-types --test ui/nsight.test.mjs
import assert from "node:assert/strict"
import test from "node:test"
import { parseNsight, profileByteLimit } from "./src/lib/nsight.ts"

const occupancy = "sm__warps_active.avg.pct_of_peak_sustained_active"
const sm = "sm__throughput.avg.pct_of_peak_sustained_elapsed"
const dram = "dram__throughput.avg.pct_of_peak_sustained_elapsed"
const duration = "gpu__time_duration.sum"
const systems = "Time (%),Total Time (ns),Instances,Avg (ns),Med (ns),Min (ns),Max (ns),StdDev (ns),Name\n"
const summary = '100,"2,400,000",2,1200000,1200000,1200000,1200000,0,"gemm<float, int>"'
const header = ["ID", "Process Name", "Kernel Name", duration, occupancy, sm, dram]
const raw = "\uFEFF" + header.map(key => '"' + key + '"').join(",") + '\r\n"","","","nsecond","%","%","%"\r\n'

test("Compute extracts measured fields per launch, preserving missing readings, zero and quoted names", () => {
  const csv = raw + '0,PRIVATE,"gemm<""A"", B>","12,000",45.6,0,N/A\r\n' +
    '1,PRIVATE,"gemm<""A"", B>",4.5e4,0,,80.3\r\n'
  assert.deepEqual(parseNsight(csv), { source: "compute", kernels: [
    { name: 'gemm<"A", B>', durationNs: 12000, occupancy: 45.6, sm: 0, dram: null, instances: null },
    { name: 'gemm<"A", B>', durationNs: 45000, occupancy: 0, sm: null, dram: 80.3, instances: null },
  ] })
})

test("Compute normalizes time units and accepts an occupancy-only profile without inventing duration", () => {
  for (const [unit, expected] of [["nsecond", 2], ["usecond", 2000], ["msecond", 2e6], ["second", 2e9]]) {
    const csv = "Kernel Name," + duration + "\n," + unit + "\nlaunch,2"
    assert.equal(parseNsight(csv).kernels[0].durationNs, expected)
  }
  const csv = "Kernel Name," + occupancy + '\n,%\n"matrix\nmul",62'
  assert.deepEqual(parseNsight(csv).kernels[0], {
    name: "matrix\nmul", durationNs: null, occupancy: 62, sm: null, dram: null, instances: null,
  })
})

test("Systems retains totals and launch counts, never treating time share as a hardware counter", () => {
  assert.deepEqual(parseNsight(systems + summary), { source: "systems", kernels: [
    { name: "gemm<float, int>", durationNs: 2400000, occupancy: null, sm: null, dram: null, instances: 2 },
  ] })
})

test("rejects unrelated reports, truncated exports, invalid units and invalid numbers without echoing input", () => {
  for (const csv of [
    "", raw, "Kernel Name,Metric Name,Metric Value\nPRIVATE,Duration,1",
    systems.replace("Instances", "Num Calls") + summary,
    systems.replace("Total Time (ns)", "Total Time (s)") + summary,
    systems + summary.replace(",2,", ",0,"),
    systems + summary.slice(0, -1),
    raw + '0,PRIVATE,"foo"x,1,1,1,1',
    raw + "0,PRIVATE,foo,1,1,1",
    raw + "0,PRIVATE,foo,,,,",
    raw + "0,PRIVATE,foo,NaN,0,1,1",
    raw + "0,PRIVATE,foo,0,120,1,1",
    raw + "0,PRIVATE,foo,0,-1,1,1",
    raw + "0,PRIVATE,foo,1e999,1,1,1",
    raw + "0,PRIVATE,foo,0,1,1,PRIVATE",
    raw.replace("nsecond", "cycles") + "0,PRIVATE,foo,1,2,3,4",
    raw.replace(sm, dram) + "0,PRIVATE,foo,1,2,3,4",
    raw.replace("%", "count") + "0,PRIVATE,foo,1,2,3,4",
    raw + "0,PRIVATE,\0,1,2,3,4",
    "a".repeat(profileByteLimit + 1),
  ]) {
    assert.throws(() => parseNsight(csv), error => error instanceof Error && !error.message.includes("PRIVATE"))
  }
})
