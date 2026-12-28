import { useRef, useState } from "react"
import { call, useCall } from "@/api"
import { toast } from "@/components/ui/toast"

export type ReadingView = { item: string; kind: string; topic: string; unread: boolean }
type Tab = "discover" | "library"
type State = { views: Partial<Record<Tab, ReadingView>>; dismissed: string[] }
const empty: ReadingView = { item: "", kind: "all", topic: "", unread: false }

// The desktop server can restart on another port. Keep IDs and filters with the library,
// and leave search terms and the contents of the selected source out of this preference.
export function useReadingView(tab: Tab) {
  const initial = useCall<State>("reading_view")
  const [changes, setChanges] = useState<State["views"]>({})
  const [hidden, setHidden] = useState<Record<string, boolean>>({})
  const queue = useRef(Promise.resolve())
  const view = changes[tab] ?? initial.data?.views[tab] ?? empty
  const pending = useRef<State["views"]>({})
  function update(patch: Partial<ReadingView>) {
    const next = { ...(pending.current[tab] ?? view), ...patch }
    pending.current[tab] = next
    setChanges(old => ({ ...old, [tab]: next }))
    // Serialize writes, skipping positions already superseded by quick keyboard navigation.
    queue.current = queue.current.then(async () => {
      if (pending.current[tab] !== next) return
      await call("keep_reading_view", { tab, ...next })
    }).catch(() => { toast.error("Could not remember this reading list") })
  }
  return {
    view, ready: !!initial.data || !!initial.problem, problem: initial.problem,
    update,
    dismissed: (id: string) => hidden[id] ?? initial.data?.dismissed.includes(id) ?? false,
    dismiss: async (id: string, dismissed: boolean) => {
      await call("dismiss_reading_item", { id, dismissed })
      setHidden(old => ({ ...old, [id]: dismissed }))
      toast.success(dismissed ? "Dismissed from inbox" : "Restored to inbox")
    },
  }
}
