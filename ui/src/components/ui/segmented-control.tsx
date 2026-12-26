"use client"

import type { ComponentProps } from "react"
import { RadioGroup as Primitive } from "radix-ui"
import { cn } from "../../lib/utils"

/** One required choice between a few short options, such as a unit or a layout. Give the group an aria-label. */
function SegmentedControl({ className, orientation = "horizontal", ...props }: ComponentProps<typeof Primitive.Root>) {
  return (
    <Primitive.Root
      data-slot="segmented-control"
      orientation={orientation}
      className={cn("inline-flex h-control-md w-fit max-w-full items-stretch rounded-(--radius-button) bg-segment-track p-0.5", className)}
      {...props}
    />
  )
}

function SegmentedControlItem({ className, ...props }: ComponentProps<typeof Primitive.Item>) {
  return (
    <Primitive.Item
      data-slot="segmented-control-item"
      className={cn(
        "inline-flex min-w-7 items-center justify-center gap-1 rounded-[max(0px,calc(var(--radius-button)-2px))] px-2.5 text-xm font-medium whitespace-nowrap text-muted-foreground focus-ring transition-colors duration-(--duration-feedback) hover:text-foreground disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
        "data-[state=checked]:bg-background data-[state=checked]:text-foreground [&[data-state=checked]:not(:focus-visible)]:shadow-card dark:data-[state=checked]:border dark:data-[state=checked]:border-gray-alpha-400",
        className
      )}
      {...props}
    />
  )
}

export { SegmentedControl, SegmentedControlItem }
