import { useImperativeHandle, useLayoutEffect, useRef, useState, type Ref } from "react"

/** A value the parent may own. While `value` is undefined, the component keeps its own copy. */
export function useControllable<T>(value: T | undefined, defaultValue: T, onChange?: (value: T) => void) {
  const initial = useRef(defaultValue)
  const [own, setOwn] = useState(defaultValue)
  function set(next: T) {
    if (value === undefined) setOwn(next)
    onChange?.(next)
  }
  function reset() {
    if (value === undefined) setOwn(initial.current)
  }
  return [value === undefined ? own : value, set, reset] as const
}

/** Use the native form owner, including a form linked by id outside the control's ancestors. */
export function useFormReset<E extends HTMLInputElement | HTMLButtonElement>(forwardedRef: Ref<E> | undefined, onReset: () => void) {
  const ref = useRef<E>(null)
  const latest = useRef(onReset)
  useImperativeHandle(forwardedRef, () => ref.current!, [])
  useLayoutEffect(() => { latest.current = onReset }, [onReset])
  useLayoutEffect(() => {
    const field = ref.current
    if (!field) return
    const root = field.getRootNode()
    function reset(event: Event) {
      if (event.target !== field?.form) return
      // Wait for cancelable reset handlers and the browser's native reset to finish.
      setTimeout(() => {
        if (!event.defaultPrevented && field === ref.current) latest.current()
      }, 0)
    }
    root.addEventListener("reset", reset, true)
    return () => root.removeEventListener("reset", reset, true)
  }, [])
  return ref
}
