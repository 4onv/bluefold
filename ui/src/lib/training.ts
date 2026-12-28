import { going, type Run } from "@/api"
import { at } from "@/route"

/** A draft should be compared with its source when both have practice answers. */
function parent(run: Run, runs: Run[]) {
  const id = run.tag?.match(/^trial\/(run-\d{4,})\/[a-f0-9]{64}$/)?.[1]
  return id && runs.find(r => r.run === id && r.state === "finished" && r.answers?.practice)
}

export function compareRuns(run: Run, runs: Run[]) {
  const source = parent(run, runs)
  return at("training-compare", run.run, ...(source ? [source.run] : []))
}

export function trainingStep(run: Run, runs: Run[], windows: boolean) {
  const href = at("runs", run.run)
  if (run.state === "stalled" || run.state === "stopped" || run.state === "failed")
    return { title: "Inspect the last step", detail: "Review the log before retrying.", href }
  if (going(run.state))
    return { title: "Follow run", detail: run.step ? "Training step " + run.step + (run.totalSteps ? " of " + run.totalSteps : "") : "Waiting for training metrics.", href }
  if (run.origin !== "made here" || run.state === "unknown")
    return { title: "Inspect measurements", detail: "Review the log and check which metrics were recorded.", href }
  if (run.state === "ready")
    return { title: "Review setup", detail: run.exported ? "Inspect the job files before running them externally." : "Check the recipe and data splits before training.", href }
  const source = parent(run, runs)
  if (run.answers?.practice && (run.answers["practice-before"] || source))
    return { title: "Compare runs", detail: "Check fixes and regressions against " + (source ? source.run : "the base model") + ".", href: compareRuns(run, runs) }
  if (windows || run.exported)
    return { title: "Review run", detail: "Inspect the saved measurements and practice results.", href }
  return { title: "Collect practice answers", detail: run.answers?.practice
    ? "Ask the base model the same questions before comparing."
    : "Score the trained model before using any final test questions.", href }
}
