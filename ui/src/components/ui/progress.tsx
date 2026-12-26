"use client"

import type { ComponentProps } from "react"
import { Progress as ProgressPrimitive } from "radix-ui"
import { cn } from "../../lib/utils"

/** Leave `value` out while the length of the work is unknown: the bar sweeps, or rests mid-track when motion is reduced. */
function Progress({ className, value, max = 100, ...props }: Omit<ComponentProps<typeof ProgressPrimitive.Root>, "children" | "asChild">) {
  const maximum = Number.isFinite(max) && max > 0 ? max : 100
  const current = typeof value === "number" && Number.isFinite(value)
    ? Math.min(maximum, Math.max(0, value))
    : null

  return <ProgressPrimitive.Root data-slot="progress" max={maximum} value={current}
    className={cn("relative h-1 w-full overflow-hidden rounded-full bg-track", className)}
    {...props}
  >
    <ProgressPrimitive.Indicator data-slot="progress-indicator"
      className="h-full rounded-full bg-primary transition-[width] duration-(--duration-feedback) motion-reduce:transition-none data-[state=indeterminate]:mx-auto data-[state=indeterminate]:w-1/3 motion-safe:data-[state=indeterminate]:mx-0 motion-safe:data-[state=indeterminate]:animate-progress-sweep"
      style={current === null ? undefined : { width: (current / maximum) * 100 + "%" }}
    />
  </ProgressPrimitive.Root>
}

export { Progress }
