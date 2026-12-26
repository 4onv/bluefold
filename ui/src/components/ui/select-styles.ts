// Shared by Select and Combobox: an outline button that fills a field row, or fits its text at `sm`.

export const selectTriggerSizes = {
  default: "h-field w-full px-3",
  sm: "h-control-md w-fit px-2.5",
} as const

export const selectTrigger = [
  "relative flex items-center justify-between gap-1.5 rounded-(--radius-button) border border-outline-border bg-background bg-clip-padding text-left text-sm font-medium whitespace-nowrap text-foreground shadow-none outline-none focus-ring transition-colors duration-(--duration-feedback)",
  "hover:border-outline-border-hover hover:bg-control-hover active:border-outline-border-hover active:bg-control-pressed data-[state=open]:border-outline-border-hover data-[state=open]:bg-control-hover",
  "data-[placeholder]:text-muted-foreground disabled:pointer-events-none disabled:opacity-50 aria-invalid:border-destructive",
  "*:data-[slot=select-value]:line-clamp-1 *:data-[slot=select-value]:flex *:data-[slot=select-value]:items-center *:data-[slot=select-value]:gap-2 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4 [&_svg:not([class*='text-'])]:text-muted-foreground",
]
