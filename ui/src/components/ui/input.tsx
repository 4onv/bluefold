import * as React from "react"
import { cn } from "../../lib/utils"

const inputSizes = {
  sm: "h-control-md rounded-(--radius-button) px-2.5",
  default: "h-field rounded-(--radius-field) px-3",
  lg: "h-control-lg rounded-(--radius-field) px-3",
} as const

/** `size` picks a height, as it does on Button. Set the width with a class; the native `size` attribute is not passed on. */
function Input({ className, type, size = "default", ...props }: Omit<React.ComponentProps<"input">, "size"> & { size?: keyof typeof inputSizes }) {
  return (
    <input
      type={type}
      data-slot="input"
      data-size={size}
      className={cn(
        "w-full min-w-0 border border-input bg-field-surface py-1 text-base text-foreground outline-hidden transition-colors duration-(--duration-feedback) selection:bg-selection selection:text-selection-foreground placeholder:text-muted-foreground file:inline-flex file:h-7 file:border-0 file:bg-transparent file:text-sm file:font-medium file:text-foreground md:text-sm",
        "hover:border-input-hover hover:bg-field-hover focus-visible:border-input-focus focus-visible:ring-[0.5px] focus-visible:ring-input-focus",
        "disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-50",
        "aria-invalid:border-destructive aria-invalid:focus-visible:ring-[3px] aria-invalid:focus-visible:ring-field-invalid-ring",
        inputSizes[size],
        className
      )}
      {...props}
    />
  )
}

export { Input }
