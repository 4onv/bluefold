import type { ComponentProps } from "react"
import { Slot } from "radix-ui"

/**
 * Goes between a TooltipTrigger and its button when the tooltip only repeats the button's name. Radix adds the
 * tooltip as a description, and screen readers would say the same words twice.
 */
export function Undescribed(props: ComponentProps<typeof Slot.Root>) {
  return <Slot.Root {...props} aria-describedby={undefined} />
}
