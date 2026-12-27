import { lazy, Suspense, type ComponentProps } from "react"
import { CopyButton } from "@/components/ui/copy-button"
import type { HarnessPatch } from "@/parts/trace"

const Editor = lazy(() => import("./harness-optimization"))

export function HarnessOptimization(props: ComponentProps<typeof Editor>) {
  return <Suspense fallback={<p role="status">Loading optimization…</p>}><Editor {...props} /></Suspense>
}

export function PatchDetails({ patch }: { patch: HarnessPatch }) {
  const text = JSON.stringify(patch, null, 2)
  return <div className="grid min-w-0 gap-1">
    <div className="flex items-center justify-between gap-1">
      <span className="text-xs font-medium">Workflow patch</span>
      <CopyButton label="Copy harness patch" value={text} />
    </div>
    <pre className="max-h-36 overflow-auto rounded-md bg-muted p-2.5 text-xs leading-5 whitespace-pre-wrap [overflow-wrap:anywhere]" tabIndex={0}>{text}</pre>
  </div>
}
