import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "../../lib/utils"
import { Slot } from "radix-ui"

const badgeVariants = cva(
  "inline-flex w-fit shrink-0 items-center justify-center gap-1 overflow-hidden rounded-(--badge-radius) border border-transparent font-medium whitespace-nowrap focus-ring transition-colors duration-(--duration-feedback) aria-invalid:border-destructive [&>svg]:pointer-events-none [&>svg]:size-3",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground [a&]:hover:bg-primary-hover [a&]:active:bg-primary-pressed",
        secondary:
          "bg-secondary text-foreground [a&]:hover:bg-secondary-hover [a&]:active:bg-secondary-pressed",
        destructive:
          "bg-destructive text-destructive-foreground [a&]:hover:bg-destructive-hover [a&]:active:bg-destructive-pressed",
        // Soft tones for a state. Pair the color with words or an icon.
        success: "bg-success-surface text-success",
        warning: "bg-warning-surface text-warning",
        danger: "bg-danger-surface text-destructive",
        outline:
          "border-outline-border text-foreground [a&]:hover:border-outline-border-hover [a&]:hover:bg-control-hover [a&]:active:bg-control-pressed",
        ghost: "text-foreground [a&]:hover:bg-ghost-hover [a&]:active:bg-ghost-pressed",
        link: "text-foreground underline decoration-gray-alpha-400 underline-offset-2 dark:decoration-gray-alpha-450 [a&]:hover:decoration-gray-alpha-800",
      },
      size: {
        default: "h-5 px-2 text-xs",
        // Value pill for settings rows.
        lg: "h-6.5 px-2.5 text-xm",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
)

function Badge({
  className,
  variant = "default",
  size = "default",
  asChild = false,
  ...props
}: React.ComponentProps<"span"> &
  VariantProps<typeof badgeVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : "span"

  return (
    <Comp
      data-slot="badge"
      data-variant={variant}
      data-size={size}
      className={cn(badgeVariants({ variant, size }), className)}
      {...props}
    />
  )
}

export { Badge, badgeVariants }
