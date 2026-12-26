"use client"

import type { ComponentProps } from "react"
import { Switch as SwitchPrimitive } from "radix-ui"
import { cn } from "../../lib/utils"

/* The thumb sits 2px from each end of the track and stretches toward the middle while pressed. The small track reaches a 24px target with its ::after. */
const sizes = {
  sm: {
    track: "relative h-4 w-7 after:absolute after:-inset-1.25",
    thumb: "size-3 group-enabled/switch:group-active/switch:w-3.5 data-[state=checked]:translate-x-3.25 group-enabled/switch:group-active/switch:data-[state=checked]:translate-x-2.75 rtl:data-[state=checked]:-translate-x-3.25 rtl:group-enabled/switch:group-active/switch:data-[state=checked]:-translate-x-2.75",
  },
  default: {
    track: "h-5 w-9",
    thumb: "size-4 group-enabled/switch:group-active/switch:w-5 data-[state=checked]:translate-x-4.25 group-enabled/switch:group-active/switch:data-[state=checked]:translate-x-3.25 rtl:data-[state=checked]:-translate-x-4.25 rtl:group-enabled/switch:group-active/switch:data-[state=checked]:-translate-x-3.25",
  },
}

/* The unchecked track gets a 3:1 outline (WCAG 1.4.11); the border also carries the invalid color. */
function Switch({ className, size = "default", ...props }: ComponentProps<typeof SwitchPrimitive.Root> & { size?: keyof typeof sizes }) {
  return (
    <SwitchPrimitive.Root
      data-slot="switch"
      data-size={size}
      className={cn(
        "group/switch peer inline-flex shrink-0 items-center rounded-full border border-transparent bg-gray-alpha-200 outline-none focus-ring transition-colors duration-(--duration-feedback)",
        "data-[state=unchecked]:not-aria-invalid:border-gray-alpha-450 data-[state=unchecked]:enabled:hover:bg-gray-alpha-300 data-[state=checked]:bg-primary data-[state=checked]:enabled:hover:bg-primary-hover",
        "disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive",
        sizes[size].track,
        className
      )}
      {...props}
    >
      <SwitchPrimitive.Thumb
        data-slot="switch-thumb"
        className={cn(
          "pointer-events-none block translate-x-px rounded-full bg-background shadow-card transition-[translate,width] duration-150 ease-(--ease-standard) rtl:-translate-x-px",
          sizes[size].thumb
        )}
      />
    </SwitchPrimitive.Root>
  )
}

export { Switch }
