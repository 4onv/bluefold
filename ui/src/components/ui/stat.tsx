import type { ComponentProps } from "react"
import { cn } from "../../lib/utils"

// Spans keep a Stat valid inside a button, so it can fill a metric tab or a link.
function Stat({ className, ...props }: ComponentProps<"span">) {
  return <span data-slot="stat" className={cn("flex flex-col items-start gap-1", className)} {...props} />
}

function StatLabel({ className, ...props }: ComponentProps<"span">) {
  return <span data-slot="stat-label" className={cn("text-xm font-medium text-muted-foreground", className)} {...props} />
}

function StatValue({ className, ...props }: ComponentProps<"span">) {
  return <span data-slot="stat-value" className={cn("text-lg font-medium text-foreground tabular-nums", className)} {...props} />
}

function StatUnit({ className, ...props }: ComponentProps<"span">) {
  return <span data-slot="stat-unit" className={cn("text-sm font-normal text-muted-foreground", className)} {...props} />
}

export { Stat, StatLabel, StatUnit, StatValue }
