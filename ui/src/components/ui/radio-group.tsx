"use client"

import { useId, type ComponentProps, type ReactNode } from "react"
import { Check } from "lucide-react"
import { RadioGroup as RadioPrimitive } from "radix-ui"
import { cn } from "../../lib/utils"

function RadioGroup({ className, ...props }: ComponentProps<typeof RadioPrimitive.Root>) {
  return <RadioPrimitive.Root data-slot="radio-group" className={cn("grid gap-3", className)} {...props} />
}

function RadioGroupItem({ className, ...props }: ComponentProps<typeof RadioPrimitive.Item>) {
  return (
    <RadioPrimitive.Item
      data-slot="radio-group-item"
      className={cn(
        "peer inline-grid size-4 shrink-0 place-items-center rounded-full border border-gray-alpha-450 bg-background outline-none focus-ring transition-colors duration-(--duration-feedback) data-[state=unchecked]:enabled:hover:border-gray-alpha-600",
        "data-[state=checked]:border-primary data-[state=checked]:bg-primary",
        "disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive",
        className
      )}
      {...props}
    >
      <RadioPrimitive.Indicator data-slot="radio-group-indicator" className="size-1.5 rounded-full bg-primary-foreground" />
    </RadioPrimitive.Item>
  )
}

/** A radio option with room for an explanation. Use two to four of them inside a RadioGroup. */
function RadioCard({ label, description, icon, className, ...props }: Omit<ComponentProps<typeof RadioPrimitive.Item>, "children" | "asChild"> & {
  label: ReactNode
  description?: ReactNode
  icon?: ReactNode
}) {
  const id = useId()
  return (
    <RadioPrimitive.Item
      data-slot="radio-card"
      aria-labelledby={id}
      aria-describedby={description ? id + "-description" : undefined}
      className={cn(
        "group/radio-card flex min-w-0 items-start gap-3 rounded-(--radius-panel) border border-outline-border bg-background p-4 text-left focus-ring transition-colors duration-(--duration-dialog) enabled:hover:border-outline-border-hover data-[state=checked]:border-primary data-[state=checked]:enabled:hover:border-primary",
        "disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive",
        className
      )}
      {...props}
    >
      {icon && <span aria-hidden="true" className="mt-0.5 shrink-0 text-muted-foreground transition-colors duration-(--duration-dialog) group-data-[state=checked]/radio-card:text-foreground [&>svg]:size-4">{icon}</span>}
      <span className="grid min-w-0 flex-1 gap-0.5">
        <span id={id} className="text-sm font-medium">{label}</span>
        {description && <span id={id + "-description"} className="text-xm text-pretty text-muted-foreground">{description}</span>}
      </span>
      <span aria-hidden="true" className="mt-0.5 grid size-4 shrink-0 place-items-center rounded-full border border-gray-alpha-450 text-primary-foreground transition-colors duration-(--duration-dialog) group-data-[state=checked]/radio-card:border-primary group-data-[state=checked]/radio-card:bg-primary">
        <RadioPrimitive.Indicator asChild><Check className="size-2.5" strokeWidth={3.5} /></RadioPrimitive.Indicator>
      </span>
    </RadioPrimitive.Item>
  )
}

export { RadioGroup, RadioGroupItem, RadioCard }
