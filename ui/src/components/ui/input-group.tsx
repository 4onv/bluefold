import type { ComponentProps, MouseEvent } from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "../../lib/utils"

const inputGroupVariants = cva(
  [
    "flex w-full min-w-0 items-center gap-2 rounded-(--radius-field) border border-input bg-field-surface text-foreground transition-colors duration-(--duration-feedback)",
    "hover:border-input-hover hover:bg-field-hover has-[[data-slot=input-group-input]:focus-visible]:border-input-focus has-[[data-slot=input-group-input]:focus-visible]:ring-[0.5px] has-[[data-slot=input-group-input]:focus-visible]:ring-input-focus",
    "has-[[data-slot=input-group-input][aria-invalid=true]]:border-destructive has-[[data-slot=input-group-input]:disabled]:pointer-events-none has-[[data-slot=input-group-input]:disabled]:opacity-50",
  ],
  {
    variants: {
      size: {
        sm: "h-control-md rounded-(--radius-button) px-2.5 has-[>button:last-child]:pr-1",
        default: "h-field px-3 has-[>button:last-child]:pr-1.5",
        lg: "h-control-lg px-3 has-[>button:last-child]:pr-1.5",
      },
    },
    defaultVariants: { size: "default" },
  }
)

// Clicking an icon or the padding focuses the field, as it does in a plain input.
function focusField(event: MouseEvent<HTMLDivElement>) {
  if ((event.target as HTMLElement).closest("input, button, a, select, [role=button]")) return
  event.preventDefault()
  event.currentTarget.querySelector<HTMLInputElement>("[data-slot=input-group-input]")?.focus()
}

/** A field with icons, buttons or keycaps inside its border. Children render in order. */
function InputGroup({ className, size, onMouseDown, ...props }: ComponentProps<"div"> & VariantProps<typeof inputGroupVariants>) {
  return (
    <div
      data-slot="input-group"
      data-size={size ?? "default"}
      className={cn(inputGroupVariants({ size }), className)}
      onMouseDown={event => {
        onMouseDown?.(event)
        if (!event.defaultPrevented) focusField(event)
      }}
      {...props}
    />
  )
}

function InputGroupInput({ className, ...props }: ComponentProps<"input">) {
  return (
    <input
      data-slot="input-group-input"
      className={cn(
        "h-full min-w-0 flex-1 bg-transparent text-base outline-hidden placeholder:text-muted-foreground md:text-sm [&::-webkit-search-cancel-button]:appearance-none",
        className
      )}
      {...props}
    />
  )
}

function InputGroupAddon({ className, ...props }: ComponentProps<"span">) {
  return (
    <span
      data-slot="input-group-addon"
      className={cn("flex shrink-0 items-center gap-1 text-sm text-muted-foreground [&_svg:not([class*='size-'])]:size-4", className)}
      {...props}
    />
  )
}

export { InputGroup, InputGroupAddon, InputGroupInput }
