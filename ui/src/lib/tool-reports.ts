import { at } from "@/route"

export const reports = [
  { id: "serving", title: "Serving benchmarks", formats: "vLLM and SGLang", shared: false },
  { id: "llama", title: "llama-bench", formats: "llama.cpp throughput", shared: false },
  { id: "torch", title: "PyTorch Profiler", formats: "Chrome trace JSON", shared: true },
  { id: "nsight", title: "Nsight", formats: "Compute and Systems CSV", shared: false },
  { id: "nccl", title: "NCCL Tests", formats: "Collective bandwidth", shared: true },
  { id: "sanitizer", title: "Compute Sanitizer", formats: "CUDA diagnostics", shared: true },
] as const

export function reportRoute(report: typeof reports[number], workspace: string) {
  return at("tools", report.id, report.shared && workspace === "training" ? "training" : "inference")
}
