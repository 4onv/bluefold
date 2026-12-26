import { useCallback, useState } from "react"

/** True while the element hides content, so it can take keyboard focus for scrolling only when that is useful. */
export function useOverflow() {
  const [overflows, setOverflows] = useState(false)
  // A conditional scroller can mount or be replaced long after the first render.
  const ref = useCallback((element: HTMLElement | null) => {
    if (!element) return
    const measure = () => setOverflows(element.scrollWidth > element.clientWidth + 1 || element.scrollHeight > element.clientHeight + 1)
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    for (const child of element.children) observer.observe(child)
    return () => observer.disconnect()
  }, [])
  return [ref, overflows] as const
}
