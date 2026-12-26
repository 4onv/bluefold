"use client"

import { useEffect, useState, type ComponentProps } from "react"
import { Check, Copy, X } from "lucide-react"
import { Undescribed } from "../../lib/undescribed"
import { Button } from "./button.js"
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "./tooltip.js"

const messages = { idle: "Copy", copied: "Copied", failed: "Couldn’t copy" }

/** Copies `value`, then says so in its tooltip for a moment. Pass `label` to name what is copied. */
function CopyButton({ value, label = messages.idle, variant = "ghost", size = "icon-sm", onClick, ...props }: Omit<ComponentProps<typeof Button>, "value" | "children" | "asChild"> & {
  value: string | (() => string)
  label?: string
}) {
  const [hovered, setHovered] = useState(false)
  // A fresh object per click restarts the timer when someone copies twice.
  const [result, setResult] = useState<{ status: "copied" | "failed" } | null>(null)
  const status = result?.status ?? "idle"

  useEffect(() => {
    if (!result) return
    const timer = setTimeout(() => setResult(null), 1500)
    return () => clearTimeout(timer)
  }, [result])

  async function copy() {
    try {
      // The clipboard is missing on pages served without HTTPS.
      await navigator.clipboard.writeText(typeof value === "function" ? value() : value)
      setResult({ status: "copied" })
    } catch {
      setResult({ status: "failed" })
    }
  }

  const Icon = { idle: Copy, copied: Check, failed: X }[status]
  return (
    <TooltipProvider>
      <Tooltip open={hovered || result !== null} onOpenChange={setHovered}>
        <TooltipTrigger asChild><Undescribed>
          <Button
            type="button"
            data-slot="copy-button"
            data-status={status}
            variant={variant}
            size={size}
            aria-label={label}
            onClick={event => {
              onClick?.(event)
              if (!event.defaultPrevented) void copy()
            }}
            {...props}
          >
            <Icon aria-hidden="true" />
          </Button>
        </Undescribed></TooltipTrigger>
        <TooltipContent>{status === "idle" ? label : messages[status]}</TooltipContent>
      </Tooltip>
      <span role="status" className="sr-only">{result && messages[result.status]}</span>
    </TooltipProvider>
  )
}

export { CopyButton }
