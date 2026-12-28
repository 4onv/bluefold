import { createContext, useContext, useLayoutEffect, useMemo, useState, type ReactNode } from "react"

// Small view preferences only. A different project starts fresh. Never keep
// approvals, server responses, file contents or credentials here.
const Fields = createContext<Map<string, unknown> | null>(null)

export function WorkspaceMemory({ project, children }: { project: string | null; children: ReactNode }) {
  const fields = useMemo(() => new Map<string, unknown>(), [project])
  return <Fields.Provider value={fields}>{children}</Fields.Provider>
}

export function useWorkspaceField<T>(name: string, initial: T) {
  const fields = useContext(Fields)
  function read() { return fields?.has(name) ? fields.get(name) as T : initial }
  const [value, setValue] = useState<T>(read)
  const [owner, setOwner] = useState({ fields, name })
  if (owner.fields !== fields || owner.name !== name) {
    setOwner({ fields, name })
    setValue(read())
  }
  useLayoutEffect(() => { fields?.set(name, value) }, [fields, name, value])
  return [value, setValue] as const
}
