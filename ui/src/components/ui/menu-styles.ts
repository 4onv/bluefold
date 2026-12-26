// Shared by DropdownMenu and ContextMenu, so a right-click menu cannot drift from a button menu.

/** Every selectable row: 32px tall, 8px radius, accent fill while highlighted. */
export const menuRow =
  "relative flex h-menu-item cursor-default items-center gap-2 rounded-(--radius-menu-item) px-3 py-1.5 text-sm font-normal outline-hidden select-none transition-colors duration-(--duration-feedback) data-[highlighted]:bg-accent data-[highlighted]:text-accent-foreground data-[disabled]:pointer-events-none data-[disabled]:opacity-50 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4"

export const menuItemVariants =
  "data-[inset]:pl-9 data-[variant=destructive]:text-destructive data-[variant=destructive]:data-[highlighted]:bg-destructive-soft data-[variant=destructive]:data-[highlighted]:text-destructive"

/** The floating panel. Each menu adds its own max-height and transform origin from Radix. */
export const menuPanel =
  "z-50 min-w-[8rem] overflow-x-hidden overflow-y-auto rounded-(--radius-menu) bg-popover/90 p-1 text-popover-foreground shadow-popover backdrop-blur-(--popover-blur) outline-hidden duration-(--duration-overlay) data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95 data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95 data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2 data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2"
