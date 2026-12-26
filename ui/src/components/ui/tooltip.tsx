"use client"

import type { ComponentProps } from "react"
import { Tooltip as Primitive } from "radix-ui"
import { cn } from "../../lib/utils.js"

function TooltipProvider({ delayDuration = 350, ...props }: ComponentProps<typeof Primitive.Provider>) {
  return <Primitive.Provider delayDuration={delayDuration} {...props} />
}

const Tooltip = Primitive.Root

function TooltipTrigger(props: ComponentProps<typeof Primitive.Trigger>) {
  return <Primitive.Trigger data-slot="tooltip-trigger" {...props} />
}

function TooltipContent({
  children, className, sideOffset = 6, collisionPadding = 8, asChild, ...props
}: ComponentProps<typeof Primitive.Content>) {
  return (
    <Primitive.Portal>
      <Primitive.Content
        data-slot="tooltip-content"
        asChild={asChild}
        sideOffset={sideOffset}
        collisionPadding={collisionPadding}
        className={cn(
          "z-50 max-w-[min(20rem,var(--radix-tooltip-content-available-width))] rounded-(--radius-tooltip) bg-tooltip px-[0.625em] py-[0.375em] text-xs font-medium text-tooltip-foreground",
          "origin-(--radix-tooltip-content-transform-origin) animate-in fade-in zoom-in-75 duration-(--duration-dialog) ease-out data-[state=closed]:animate-out data-[state=closed]:fade-out data-[state=closed]:zoom-out-75 data-[state=closed]:duration-(--duration-overlay) data-[state=closed]:ease-in",
          className
        )}
        {...props}
      >
        {asChild ? children : <>{children}<Primitive.Arrow className="fill-tooltip" width={8} height={4} /></>}
      </Primitive.Content>
    </Primitive.Portal>
  )
}

export { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger }
