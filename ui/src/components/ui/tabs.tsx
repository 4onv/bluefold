"use client"

import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "../../lib/utils"
import { Tabs as TabsPrimitive } from "radix-ui"

function Tabs({
  className,
  orientation = "horizontal",
  ...props
}: React.ComponentProps<typeof TabsPrimitive.Root>) {
  return (
    <TabsPrimitive.Root
      data-slot="tabs"
      data-orientation={orientation}
      orientation={orientation}
      className={cn(
        "group/tabs flex gap-2 data-[orientation=horizontal]:flex-col",
        className
      )}
      {...props}
    />
  )
}

// default: boxed segments on a transparent list.
// line: underline tabs sitting on a hairline.
// page: boxed and underlined, for the main sections of a page.
// segmented: a raised segment on a recessed track, for views inside a section.
// metric: equal cells that each hold a Stat and select what the panel below shows.
const tabsListVariants = cva(
  "group/tabs-list inline-flex w-fit text-muted-foreground data-[orientation=vertical]:h-fit data-[orientation=vertical]:flex-col data-[orientation=vertical]:items-stretch",
  {
    variants: {
      variant: {
        default: "items-center gap-1.5 bg-transparent",
        line: "items-stretch justify-start gap-3.5 border-b border-border pt-0.5 data-[orientation=horizontal]:h-11 data-[orientation=vertical]:gap-1 data-[orientation=vertical]:border-r data-[orientation=vertical]:border-b-0 data-[orientation=vertical]:pt-0",
        page: "max-w-full items-stretch gap-1.5 overflow-x-auto border-b border-border [scrollbar-width:none] scroll-fade-x data-[orientation=horizontal]:w-full",
        segmented: "max-w-full items-stretch overflow-x-auto rounded-(--radius-button) bg-segment-track p-0.5 [scrollbar-width:none] data-[orientation=horizontal]:h-control-md",
        metric: "w-full flex-wrap items-stretch",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  }
)

const tabsTriggerVariants = cva(
  "relative inline-flex items-center justify-center gap-1.5 text-sm font-medium whitespace-nowrap text-muted-foreground transition-colors duration-(--duration-feedback) focus-ring hover:text-foreground disabled:pointer-events-none disabled:opacity-50 data-[orientation=vertical]:justify-start data-[state=active]:text-foreground [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        default: "rounded-(--radius-button) border border-transparent px-2.5 py-1 data-[state=active]:border-outline-border data-[state=active]:bg-tab-active-surface dark:data-[state=active]:border-gray-alpha-400",
        line: "-mb-px rounded-none border-b-[1.5px] border-transparent px-0 py-1 data-[orientation=vertical]:-mr-px data-[orientation=vertical]:mb-0 data-[orientation=vertical]:border-r-[1.5px] data-[orientation=vertical]:border-b-0 data-[orientation=vertical]:pr-3 data-[state=active]:border-tab-active-border",
        page: "h-10.5 shrink-0 border-b-[1.5px] border-transparent px-[11px] pb-2.5 before:absolute before:inset-x-0 before:top-0.5 before:h-7.5 before:rounded-(--radius-button) before:border before:border-transparent before:transition-colors focus-ring-inset data-[state=active]:border-foreground data-[state=active]:before:border-outline-border dark:data-[state=active]:before:border-gray-alpha-400",
        segmented: "shrink-0 rounded-[max(0px,calc(var(--radius-button)-3px))] border border-transparent px-2.5 font-normal focus-ring-inset data-[orientation=vertical]:py-1 data-[state=active]:border-(--segment-edge) data-[state=active]:bg-background data-[state=active]:font-medium",
        metric: "min-w-max flex-1 flex-col items-start justify-start border-b border-outline-border bg-gray-alpha-50 p-4 text-left focus-ring-inset hover:bg-gray-alpha-100 data-[state=active]:border-foreground data-[state=active]:bg-background data-[state=active]:shadow-[inset_0_-0.5px_0_var(--foreground)]",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  }
)

type TabsVariant = NonNullable<VariantProps<typeof tabsListVariants>["variant"]>

const TabsVariantContext = React.createContext<TabsVariant>("default")

function TabsList({
  className,
  variant = "default",
  ...props
}: React.ComponentProps<typeof TabsPrimitive.List> &
  VariantProps<typeof tabsListVariants>) {
  const resolved = variant ?? "default"
  return (
    <TabsVariantContext.Provider value={resolved}>
      <TabsPrimitive.List
        data-slot="tabs-list"
        data-variant={resolved}
        className={cn(tabsListVariants({ variant: resolved }), className)}
        {...props}
      />
    </TabsVariantContext.Provider>
  )
}

function TabsTrigger({
  className,
  ...props
}: React.ComponentProps<typeof TabsPrimitive.Trigger>) {
  const variant = React.useContext(TabsVariantContext)
  return (
    <TabsPrimitive.Trigger
      data-slot="tabs-trigger"
      data-variant={variant}
      className={cn(tabsTriggerVariants({ variant }), className)}
      {...props}
    />
  )
}

function TabsContent({
  className,
  ...props
}: React.ComponentProps<typeof TabsPrimitive.Content>) {
  return (
    <TabsPrimitive.Content
      data-slot="tabs-content"
      className={cn("flex-1 focus-ring", className)}
      {...props}
    />
  )
}

export { Tabs, TabsList, TabsTrigger, TabsContent, tabsListVariants, tabsTriggerVariants }
