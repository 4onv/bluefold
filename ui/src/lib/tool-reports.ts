import { at } from "@/route"

export const primaryReports = [
  { id: "serving", title: "Serving benchmarks", formats: "vLLM, SGLang and AIPerf", shared: false },
  { id: "llama", title: "llama-bench", formats: "llama.cpp throughput", shared: false },
  { id: "torch", title: "PyTorch Profiler", formats: "Chrome trace JSON", shared: true },
  { id: "nsight", title: "Nsight", formats: "Compute and Systems CSV", shared: false },
  { id: "nccl", title: "NCCL Tests", formats: "Collective bandwidth", shared: true },
  { id: "sanitizer", title: "Compute Sanitizer", formats: "CUDA diagnostics", shared: true },
] as const

export const moreReports = [
  { id: "flight", title: "Flight Recorder", formats: "PyTorch rank JSON", shared: true },
  { id: "perfetto", title: "Perfetto", formats: "Trace Processor", shared: true },
  { id: "tests", title: "JUnit tests", formats: "Test report XML", workspace: "agent", shared: false },
  { id: "prometheus", title: "Prometheus", formats: "Inference history", workspace: "inference", shared: false },
  { id: "trackers", title: "MLflow and W&B", formats: "Training metrics", workspace: "training", shared: false },
  { id: "adapter", title: "PEFT adapters", formats: "Safetensors", workspace: "training", shared: false },
  { id: "optuna", title: "Optuna", formats: "Trial JSON", workspace: "training", shared: false },
  { id: "jobs", title: "Slurm and Ray", formats: "Jobs and logs", workspace: "training", shared: false },
  { id: "zotero", title: "Zotero", formats: "Local library", workspace: "agent", shared: false },
  { id: "mcp", title: "MCP server", formats: "Project summaries", workspace: "agent", shared: false },
] as const

export const reports = [...primaryReports, ...moreReports] as const

export function reportRoute(report: typeof reports[number], workspace: string) {
  return at("tools", report.id, "workspace" in report ? report.workspace : report.shared && workspace === "training" ? "training" : "inference")
}
