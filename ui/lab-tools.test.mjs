import assert from "node:assert/strict"
import test from "node:test"
import { compareCollectives, flight } from "./src/lib/diagnostic-reports.ts"
import { grid, studyTrials } from "./src/lib/optuna.ts"
import { splitOTLP } from "./src/lib/otlp-batch.ts"

test("ordered collectives pair only within the same process group and sequence", () => {
  const event = (id, patch) => ({ pg_id: 1, collective_seq_id: id, profiling_name: "nccl:all_reduce",
    state: "completed", frames: ["PRIVATE"], ...patch })
  const read = (...entries) => flight(JSON.stringify({ entries }))
  const a = read(event(1), event(2), event(3), event(4), event(4), event(5), event(6, {is_p2p:true}), event(-1))
  const b = read(event(1), event(2, {state:"started"}), event(3, {profiling_name:"nccl:broadcast"}), event(5, {pg_id:2}))
  assert.equal(a.skipped, 2)
  assert.doesNotMatch(JSON.stringify(a), /PRIVATE/)
  assert.deepEqual(Object.fromEntries(compareCollectives(a, b).map(r => [r.id,r.issue])), {
    "1/1":"Completed", "1/2":"Unfinished", "1/3":"Different operations", "1/4":"Ambiguous", "1/5":"One rank only", "2/5":"One rank only",
  })
  assert.throws(() => flight("pickle"))
})

test("Optuna JSON keeps one numeric dimension and never retains user attributes", () => {
  const trial = {number:0, state:"COMPLETE", params:{batch:1}, value:3, user_attrs:{url:"PRIVATE"}}
  const second = {number:1, state:"PRUNED", params:{batch:2}, value:7}
  const { trials } = studyTrials(JSON.stringify([trial, second]))
  assert.deepEqual(trials, [{number:0, state:"COMPLETE", setting:1, score:3}, {number:1, state:"PRUNED", setting:2}])
  for (const patch of [{number:0},{params:{batch:2, seed:3}}, {params:{width:2}}, {state:"UNRECOGNIZED"}, {values:[1, 2]}]) {
    assert.throws(() => studyTrials(JSON.stringify([trial, {...second, ...patch}])))
  }
  assert.deepEqual(grid("1, 2, 4e-3", trials), [1, 2, 0.004])
  for (const bad of ["1, 2,", "1, 1, 2", "1, 3", "1, 2, true", "1, 2, Infinity"]) assert.equal(grid(bad, trials), undefined)
})

test("OTLP batches keep span identities scoped to each trace and drop resource attributes", () => {
  const span = id => ({ spanId: "e".repeat(16), traceId: id.repeat(32) })
  const batch = spans => JSON.stringify({resourceSpans:[{resource:{label:"PRIVATE"},scopeSpans:[{spans}]}]})
  const choices = splitOTLP(batch([span("a"), {...span("b"), status:{code:2}}]))
  assert.deepEqual(choices.map(c => [c.steps,c.errors]), [[1,0],[1,1]])
  assert.doesNotMatch(choices[0].text, /PRIVATE|bbbb/)
  assert.equal(splitOTLP(batch([span("a")])), undefined)
  assert.throws(() => splitOTLP(batch([span("a"), {...span("b"), startTimeUnixNano:2**54}])))
})
