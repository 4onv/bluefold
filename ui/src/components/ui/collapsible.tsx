"use client"

import type { ComponentProps } from "react"
import { Collapsible as Primitive } from "radix-ui"
import { cn } from "../../lib/utils.js"

function Collapsible(props: ComponentProps<typeof Primitive.Root>) {
  return <Primitive.Root data-slot="collapsible" {...props} />
}

function CollapsibleTrigger(props: ComponentProps<typeof Primitive.Trigger>) {
  return <Primitive.Trigger data-slot="collapsible-trigger" {...props} />
}

function CollapsibleContent({ className, ...props }: ComponentProps<typeof Primitive.Content>) {
  return (
    <Primitive.Content
      data-slot="collapsible-content"
      className={cn("overflow-hidden [--expand-height:var(--radix-collapsible-content-height)] data-[state=open]:animate-expand data-[state=closed]:animate-collapse", className)}
      {...props}
    />
  )
}

export { Collapsible, CollapsibleContent, CollapsibleTrigger }
