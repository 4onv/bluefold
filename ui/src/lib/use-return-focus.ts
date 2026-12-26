import { useRef } from "react"

type FocusHandlers = { onOpenAutoFocus?: (event: Event) => void; onCloseAutoFocus?: (event: Event) => void }

/**
 * Radix returns focus to a dialog's trigger, and loses it when the dialog was opened by code, such as from a table
 * row or a shortcut. This sends it back to whatever had focus before. Handlers that prevent the default still win.
 */
export function useReturnFocus({ onOpenAutoFocus, onCloseAutoFocus }: FocusHandlers): FocusHandlers {
  const opener = useRef<Element>(null)
  return {
    onOpenAutoFocus(event) {
      opener.current = document.activeElement
      onOpenAutoFocus?.(event)
    },
    onCloseAutoFocus(event) {
      onCloseAutoFocus?.(event)
      if (event.defaultPrevented) return
      // FocusScope runs after unmount. An outside click may already have focused the next field.
      const active = document.activeElement
      if (active && active !== document.body && active !== document.documentElement) {
        event.preventDefault()
        return
      }
      const target = opener.current
      if (!(target instanceof HTMLElement) || !target.isConnected || target === document.body) return
      event.preventDefault()
      target.focus()
    },
  }
}
