import { Activity, Braces, Bug, CodeXml, Cpu, Gauge, ListChecks, MemoryStick, Settings2, TestTube2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import type { CodeExperiment } from "@/parts/code-launch"
import type { Workspace } from "@/parts/workspaces"
import { VerifyServing } from "@/parts/serving-results"
import { KernelComparison } from "@/parts/kernel-comparison"
import { TrainingCodeComparison } from "@/parts/training-code-comparison"
import { at } from "@/route"

export const codeTasks = {
  agent: {
    heading: "What would you like to change?", folder: "~/work/my-agent",
    placeholder: "Describe a bug, a refactor, or a test you want to add…",
    hint: "Attach files from the tree or type @ in your message. Click a filename to read it first.",
    actions: [
      { icon: Bug, title: "Fix a bug", text: "Fix the bug where " },
      { icon: TestTube2, title: "Add tests", text: "Add regression tests for " },
      { icon: CodeXml, title: "Refactor", text: "Refactor the selected code without changing its behavior. Focus on " },
    ],
  },
  inference: {
    heading: "What would you like to optimize?", folder: "~/work/inference",
    placeholder: "Describe a CUDA or Triton kernel, serving bottleneck or benchmark to change…",
    hint: "Attach a kernel and its caller, a serving config or a benchmark. Keep a reference output for comparison.",
    actions: [
      { icon: Cpu, title: "CUDA / Triton", text: "Inspect memory access in the selected kernel. Propose one change to reduce redundant loads. Preserve precision, boundary masks and synchronization. Include a reference check for uneven shapes and explain how to profile the same launch." },
      { icon: Settings2, title: "Serving", text: "Test one reversible change to the batching policy to reduce P95 time to first token. Hold the model, decoding and request mix fixed. Check output quality, per-token latency and throughput." },
      { icon: Gauge, title: "Benchmark", text: "Add a repeatable comparison to the selected benchmark. Check outputs against the reference first. Separate warmup from timed repetitions, synchronize GPU work at timing boundaries and report latency and throughput for fixed inputs." },
    ],
  },
  training: {
    heading: "What would you like to change in training?", folder: "~/work/trainer",
    placeholder: "Describe a change to your training loop, recipe, loss or reward function…",
    hint: "Attach a training script, recipe or scorer. Keep the base model, data splits and seed fixed.",
    actions: [
      { icon: Braces, title: "Recipe", text: "Inspect the training recipe and its overrides. Propose a one-setting trial to improve validation loss. Hold the base model, data splits and seed fixed. Compare practice answers and keep the final test separate." },
      { icon: MemoryStick, title: "GPU memory", text: "Inspect tensor lifetimes in the training loop. Propose a single change to reduce peak memory without changing the effective batch or optimizer updates. Check loss and gradients on a fixed batch, then compare peak VRAM and tokens per second." },
      { icon: ListChecks, title: "Loss / reward", text: "Check the loss or reward computation for padding, masking and reduction errors. Add a deterministic regression check with known scores for a mixed-length batch. Preserve the training recipe and use no held-out test examples." },
    ],
  },
}

export function withSuggestion(workspace: Workspace, current: string, added: string) {
  if (!current || workspace !== "agent" && codeTasks[workspace].actions.some(action => action.text === current)) return added
  const combined = current + "\n" + added
  return combined.length <= 8000 ? combined : current
}

export function CodeSuggestions({ workspace, suggest }: { workspace: Workspace; suggest: (text: string) => void }) {
  return <div className="flex flex-wrap justify-center gap-1.5">
    {codeTasks[workspace].actions.map(({ icon: Icon, title, text }) =>
      <Button type="button" size="sm" variant="outline" key={title} onClick={() => suggest(text)}><Icon />{title}</Button>)}
  </div>
}

export function VerifyExperiment({ workspace, experiment }: { workspace: Exclude<Workspace, "agent">; experiment?: CodeExperiment }) {
  const training = workspace === "training"
  const rollouts = experiment?.workspace === "training" && experiment.rollouts
  const primary = rollouts ? { href: at("watch", "inspect", "rollouts"), label: "Inspect rollouts" }
    : training ? { href: at("watch"), label: "Analyze training" } : { href: at("benchmark"), label: "Benchmark endpoints" }
  return <div className="grid min-w-0 gap-2">
    <p className="text-xs leading-5 text-muted-foreground">{rollouts ? "Replay the scorer on the same training prompts and inspect the new rollout file. Check practice quality separately." : training
      ? "Run the changed trainer separately with the same model, splits and seed. Compare validation metrics and practice answers before using the final test."
      : "Build and run the change on your GPU separately. Check reference outputs first, then compare latency and throughput on the same workload."}</p>
    {experiment?.workspace === "inference" && experiment.serving && <VerifyServing baseline={experiment.serving} />}
    {experiment?.workspace === "inference" && experiment.kernel && <KernelComparison baseline={experiment.kernel} />}
    {experiment?.workspace === "training" && !!experiment.baseline?.metrics.length && <TrainingCodeComparison baseline={experiment.baseline} />}
    <div className="flex flex-wrap gap-2">
      <Button size="sm" asChild><a href={primary.href}><Gauge />{primary.label}</a></Button>
      <Button size="sm" variant="outline" asChild><a href={training ? at("training-compare") : at("inference", "live")}>
        <Activity />{training ? "Compare runs" : "Live monitor"}</a></Button>
    </div>
  </div>
}
