import type { ComponentProps, ReactNode } from "react"
import { cn } from "../../lib/utils"

const tones = {
  default: "text-muted-foreground",
  success: "text-success",
  warning: "text-warning",
  danger: "text-destructive",
}

/** Events in order. Give it an aria-label. */
function Timeline({ className, ...props }: ComponentProps<"ol">) {
  return <ol data-slot="timeline" className={cn("min-w-0", className)} {...props} />
}

/** One event. `tone` only colors the marker, so put the outcome in words too. Without an icon the marker is a dot. */
function TimelineItem({ title, time, icon, tone = "default", className, children, ...props }: Omit<ComponentProps<"li">, "title"> & {
  title: ReactNode
  time?: ReactNode
  icon?: ReactNode
  tone?: keyof typeof tones
}) {
  return (
    <li
      data-slot="timeline-item"
      data-tone={tone}
      className={cn(
        "relative grid grid-cols-[1.5rem_minmax(0,1fr)] gap-x-3 pb-5 text-sm last:pb-0",
        // The line runs from this marker to the next one.
        "not-last:before:absolute not-last:before:top-7 not-last:before:bottom-1 not-last:before:left-3 not-last:before:w-px not-last:before:-translate-x-1/2 not-last:before:bg-gray-alpha-200",
        className
      )}
      {...props}
    >
      <span aria-hidden="true" className={cn("flex size-6 items-center justify-center rounded-full [&>svg]:size-3.5", icon && "bg-gray-alpha-100", tones[tone])}>
        {icon ?? <span className="size-2 rounded-full bg-current" />}
      </span>
      <div className="min-w-0 pt-0.5">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3">
          <div className="min-w-0 [overflow-wrap:anywhere] font-medium">{title}</div>
          {time && <div className="shrink-0 text-xs text-muted-foreground tabular-nums">{time}</div>}
        </div>
        {children && <div className="mt-0.5 min-w-0 [overflow-wrap:anywhere] text-muted-foreground">{children}</div>}
      </div>
    </li>
  )
}

export { Timeline, TimelineItem }
