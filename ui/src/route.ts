import { useSyncExternalStore } from "react"

const listen = (changed: () => void) => {
  addEventListener("hashchange", changed)
  return () => removeEventListener("hashchange", changed)
}

/** The page that is open, from the address: #/runs/run-0001 is ["runs", "run-0001"]. */
export function useRoute() {
  const hash = useSyncExternalStore(listen, () => location.hash)
  return hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent)
}

export const at = (...parts: string[]) => "#/" + parts.map(encodeURIComponent).join("/")
export const go = (...parts: string[]) => { location.hash = at(...parts) }
