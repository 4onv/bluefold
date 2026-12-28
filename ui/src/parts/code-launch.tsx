import { createContext, useContext } from "react"

import { Button } from "@/components/ui/button"
import { useNativeWindows } from "@/platform"
import type { Trace } from "@/parts/trace"

export type CodeIntent = { source?: string; plan?: { id: string; name: string; instruction: string; regression: boolean } }

// Keep source paths and private change plans out of the URL.
export const CodeLaunch = createContext<(intent: CodeIntent) => void>(() => {})
export const useCodeLaunch = () => useContext(CodeLaunch)

export function EditPlan({ trace }: { trace: Trace }) {
  const launch = useCodeLaunch()
  const windows = useNativeWindows()
  const instruction = trace.changeNote
  if (windows || !instruction) return null
  return <Button size="sm" variant="outline" onClick={() => launch({ plan: {
    id: trace.id, name: trace.name, instruction, regression: trace.use === "regression"
  } })}>Edit code</Button>
}
