import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "../../lib/utils"
import { Slot } from "radix-ui"
import { Spinner } from "./spinner.js"

const buttonVariants = cva(
  "relative inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap font-medium focus-ring transition-colors duration-(--duration-feedback) disabled:pointer-events-none aria-invalid:border-destructive [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        default:
          "bg-primary text-primary-foreground hover:bg-primary-hover active:bg-primary-pressed data-[state=open]:bg-primary-pressed data-[state=on]:bg-primary-pressed disabled:bg-primary-disabled disabled:text-primary-disabled-foreground",
        destructive:
          "bg-destructive text-destructive-foreground hover:bg-destructive-hover active:bg-destructive-pressed data-[state=open]:bg-destructive-pressed disabled:opacity-50",
        outline:
          "border border-outline-border bg-background bg-clip-padding text-foreground hover:border-outline-border-hover hover:bg-control-hover active:border-outline-border-hover active:bg-control-pressed data-[state=open]:border-outline-border-hover data-[state=open]:bg-control-hover data-[state=on]:border-foreground data-[state=on]:bg-control-pressed aria-pressed:border-foreground aria-pressed:bg-control-pressed disabled:text-subtle-foreground",
        secondary:
          "bg-secondary text-secondary-foreground hover:bg-secondary-hover active:bg-secondary-pressed data-[state=open]:bg-secondary-pressed data-[state=on]:bg-secondary-pressed disabled:text-subtle-foreground",
        ghost:
          "bg-transparent text-foreground hover:bg-ghost-hover active:bg-ghost-pressed data-[state=open]:bg-ghost-pressed data-[state=on]:bg-ghost-pressed aria-pressed:bg-ghost-pressed disabled:text-subtle-foreground",
        link:
          "text-foreground underline decoration-gray-alpha-400 underline-offset-2 hover:decoration-gray-alpha-800 dark:decoration-gray-alpha-450 disabled:text-subtle-foreground disabled:no-underline",
      },
      size: {
        default: "h-control-md rounded-(--radius-button) px-2.5 text-xm",
        xs: "h-control-xs gap-1 rounded-sm px-1.5 text-xs [&_svg:not([class*='size-'])]:size-3.5",
        sm: "h-control-sm rounded-(--radius-button) px-2.5 text-xm",
        lg: "h-control-lg rounded-(--radius-button) px-4 text-sm",
        icon: "size-control-md rounded-(--radius-button)",
        "icon-xs": "size-control-xs rounded-sm [&_svg:not([class*='size-'])]:size-3.5",
        "icon-sm": "size-control-sm rounded-(--radius-button)",
        "icon-lg": "size-control-lg rounded-(--radius-button)",
      },
    },
    compoundVariants: [
      // Text links sit on the baseline like inline links instead of filling a control box.
      { variant: "link", size: ["default", "xs", "sm", "lg"], class: "h-auto px-0" },
    ],
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
)

function Button({
  className,
  variant = "default",
  size = "default",
  asChild = false,
  loading = false,
  onClick,
  children,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & {
    asChild?: boolean
    /** Shows a spinner over the label and ignores clicks. Width, name and focus stay. Has no effect with `asChild`. */
    loading?: boolean
  }) {
  const Comp = asChild ? Slot.Root : "button"
  const busy = loading && !asChild

  return (
    <Comp
      data-slot="button"
      data-variant={variant}
      data-size={size}
      data-loading={busy || undefined}
      aria-busy={busy || undefined}
      aria-disabled={busy || undefined}
      className={cn(buttonVariants({ variant, size, className }), busy && "pointer-events-none")}
      onClick={busy ? event => event.preventDefault() : onClick}
      {...props}
    >
      {busy ? (
        <>
          <span className="inline-flex items-center gap-[inherit] opacity-0">{children}</span>
          <Spinner aria-hidden="true" className="absolute text-current" />
        </>
      ) : children}
    </Comp>
  )
}

export { Button, buttonVariants }
