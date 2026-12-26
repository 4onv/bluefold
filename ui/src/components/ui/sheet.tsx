"use client"

import type { ComponentProps } from "react"
import { X } from "lucide-react"
import { Dialog as Primitive } from "radix-ui"
import { useReturnFocus } from "../../lib/use-return-focus"
import { cn } from "../../lib/utils.js"
import { Button } from "./button.js"
import { DialogOverlay } from "./dialog.js"

const Sheet = Primitive.Root
const SheetPortal = Primitive.Portal

function SheetTrigger(props: ComponentProps<typeof Primitive.Trigger>) {
  return <Primitive.Trigger data-slot="sheet-trigger" {...props} />
}

function SheetClose(props: ComponentProps<typeof Primitive.Close>) {
  return <Primitive.Close data-slot="sheet-close" {...props} />
}

function SheetOverlay(props: ComponentProps<typeof DialogOverlay>) {
  return <DialogOverlay data-slot="sheet-overlay" {...props} />
}

const sideStyles = {
  top: "inset-x-0 top-0 max-h-[90dvh] data-[state=open]:slide-in-from-top data-[state=closed]:slide-out-to-top",
  right: "inset-y-0 right-0 w-[min(24rem,100%)] data-[state=open]:slide-in-from-right data-[state=closed]:slide-out-to-right",
  bottom: "inset-x-0 bottom-0 max-h-[90dvh] data-[state=open]:slide-in-from-bottom data-[state=closed]:slide-out-to-bottom",
  left: "inset-y-0 left-0 w-[min(24rem,100%)] data-[state=open]:slide-in-from-left data-[state=closed]:slide-out-to-left",
}

function SheetContent({
  className, children, side = "right", showCloseButton = true, asChild, onOpenAutoFocus, onCloseAutoFocus, ...props
}: ComponentProps<typeof Primitive.Content> & {
  side?: keyof typeof sideStyles
  showCloseButton?: boolean
}) {
  const focus = useReturnFocus({ onOpenAutoFocus, onCloseAutoFocus })
  return (
    <SheetPortal>
      <SheetOverlay />
      <Primitive.Content
        data-slot="sheet-content"
        data-side={side}
        asChild={asChild}
        className={cn(
          "fixed z-50 flex flex-col gap-stack overflow-y-auto bg-background p-panel text-foreground shadow-dialog outline-hidden",
          "duration-(--duration-dialog) ease-(--ease-standard) data-[state=open]:animate-in data-[state=closed]:animate-out",
          sideStyles[side],
          className
        )}
        {...focus}
        {...props}
      >
        {asChild ? children : (
          <>
            {children}
            {showCloseButton && (
              <SheetClose asChild>
                <Button type="button" variant="ghost" size="icon-sm" className="absolute top-4 right-4" aria-label="Close">
                  <X aria-hidden="true" />
                </Button>
              </SheetClose>
            )}
          </>
        )}
      </Primitive.Content>
    </SheetPortal>
  )
}

function SheetHeader({ className, ...props }: ComponentProps<"div">) {
  return <div data-slot="sheet-header" className={cn("grid gap-1.5 pr-8", className)} {...props} />
}

function SheetFooter({ className, ...props }: ComponentProps<"div">) {
  return <div data-slot="sheet-footer" className={cn("mt-auto flex flex-wrap justify-end gap-2", className)} {...props} />
}

function SheetTitle({ className, ...props }: ComponentProps<typeof Primitive.Title>) {
  return <Primitive.Title data-slot="sheet-title" className={cn("font-display text-lg font-medium text-foreground", className)} {...props} />
}

function SheetDescription({ className, ...props }: ComponentProps<typeof Primitive.Description>) {
  return <Primitive.Description data-slot="sheet-description" className={cn("text-sm text-muted-foreground", className)} {...props} />
}

export {
  Sheet, SheetClose, SheetContent, SheetDescription, SheetFooter, SheetHeader,
  SheetOverlay, SheetPortal, SheetTitle, SheetTrigger,
}
