import { clsx, type ClassValue } from "clsx"
import { extendTailwindMerge } from "tailwind-merge"

// Teach tailwind-merge the scale names that theme.css adds, so they replace their stock counterparts
// (text-xm vs text-sm, h-control-md vs h-9, shadow-card vs shadow-none) instead of being read as colors.
const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      text: ["2xs", "xm", "page", "section"],
      spacing: ["control-xs", "control-sm", "control-md", "control-lg", "field", "menu-item", "panel", "stack"],
      shadow: ["card", "raised", "popover", "dialog", "toast"],
    },
  },
})

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}
