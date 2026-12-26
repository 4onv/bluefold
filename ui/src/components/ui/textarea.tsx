import * as React from "react"
import { cn } from "../../lib/utils"

function Textarea({ className, ...props }: React.ComponentProps<"textarea">) {
  return (
    <textarea
      data-slot="textarea"
      className={cn(
        "flex field-sizing-content min-h-16 w-full rounded-(--radius-field) border border-input bg-field-surface px-3 py-2 text-base text-foreground outline-hidden transition-colors duration-(--duration-feedback) selection:bg-selection selection:text-selection-foreground placeholder:text-muted-foreground md:text-sm",
        "hover:border-input-hover hover:bg-field-hover focus-visible:border-input-focus focus-visible:ring-[0.5px] focus-visible:ring-input-focus",
        "disabled:cursor-not-allowed disabled:border-input disabled:opacity-50",
        "aria-invalid:border-destructive aria-invalid:focus-visible:ring-[3px] aria-invalid:focus-visible:ring-field-invalid-ring",
        className
      )}
      {...props}
    />
  )
}

export { Textarea }
