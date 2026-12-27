"use client"

import {
  Children, cloneElement, createContext, isValidElement, useContext, useEffect, useId, useRef, useState,
  type ComponentProps, type MouseEvent, type ReactElement, type ReactNode, type RefObject,
} from "react"
import { ChevronRight, Menu, PanelLeft } from "lucide-react"
import { Slot } from "radix-ui"
import { Undescribed } from "../../lib/undescribed"
import { useControllable } from "../../lib/use-controllable"
import { useMediaQuery } from "../../lib/use-media-query"
import { cn } from "../../lib/utils"
import { Button } from "./button.js"
import { Sheet, SheetContent, SheetTitle } from "./sheet.js"
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "./tooltip.js"

type SidebarState = {
  id: string
  /** On wide screens, whether only the icons show. */
  collapsed: boolean
  setCollapsed: (collapsed: boolean) => void
  mobile: boolean
  /** On narrow screens, whether the sidebar is open over the page. */
  open: boolean
  setOpen: (open: boolean) => void
  opener: RefObject<HTMLButtonElement | null>
}

const SidebarContext = createContext<SidebarState | null>(null)
// True only inside the docked copy while it is collapsed. The copy in the sheet always shows its labels.
const IconsOnly = createContext(false)

function useSidebar() {
  const state = useContext(SidebarContext)
  if (!state) throw new Error("Sidebar parts must be inside a SidebarProvider")
  return state
}

/** Holds the state that Sidebar and SidebarTrigger share. Save `onCollapsedChange` to remember the choice. */
function SidebarProvider({ collapsed, defaultCollapsed = false, onCollapsedChange, children }: {
  collapsed?: boolean
  defaultCollapsed?: boolean
  onCollapsedChange?: (collapsed: boolean) => void
  children: ReactNode
}) {
  const id = useId()
  const opener = useRef<HTMLButtonElement>(null)
  const [isCollapsed, setCollapsed] = useControllable(collapsed, defaultCollapsed, onCollapsedChange)
  const [open, setOpen] = useState(false)
  const mobile = useMediaQuery("(width < 64rem)")

  // A sheet left open when switching to desktop should not reopen when switching back.
  useEffect(() => {
    if (!mobile && open) setOpen(false)
  }, [mobile, open])

  return (
    <SidebarContext.Provider value={{ id, collapsed: isCollapsed, setCollapsed, mobile, open, setOpen, opener }}>
      <TooltipProvider>{children}</TooltipProvider>
    </SidebarContext.Provider>
  )
}

/**
 * App navigation, placed in a flex row beside the page. From 1024px it is docked and can shrink to icons; below that
 * it opens as a sheet.
 * Elements that only fit the full width can hide with `group-data-collapsed/sidebar:hidden`.
 */
function Sidebar({ label = "Sidebar", className, children, ...props }: Omit<ComponentProps<"aside">, "id"> & { label?: string }) {
  const { id, collapsed, mobile, open, setOpen, opener } = useSidebar()
  // Only one instance may own the navigation's IDs, refs and event handlers.
  if (mobile) {
    return (
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent
          side="left"
          aria-describedby={undefined}
          className="w-72 gap-0 bg-sidebar p-3"
          onCloseAutoFocus={event => {
            event.preventDefault()
            opener.current?.focus()
          }}
        >
          <SheetTitle className="sr-only">{label}</SheetTitle>
          {children}
        </SheetContent>
      </Sheet>
    )
  }
  return (
    <aside
      id={id}
      aria-label={label}
      data-slot="sidebar"
      data-collapsed={collapsed || undefined}
      className={cn(
        "group/sidebar hidden shrink-0 flex-col overflow-hidden border-r border-sidebar-border bg-sidebar p-3 transition-[width] duration-(--duration-expand) ease-(--ease-expand) lg:flex",
        // 12px padding and a 32px square leave the icons exactly where they are in the full sidebar.
        collapsed ? "w-[57px]" : "w-64",
        className
      )}
      {...props}
    >
      <IconsOnly.Provider value={collapsed}>{children}</IconsOnly.Provider>
    </aside>
  )
}

function SidebarHeader({ className, ...props }: ComponentProps<"div">) {
  return <div data-slot="sidebar-header" className={cn("mb-1.5 flex h-8 shrink-0 items-center gap-2 px-1.5 whitespace-nowrap", className)} {...props} />
}

/** The part that scrolls. Give the nav an aria-label when the page has more than one. */
function SidebarNav({ className, ...props }: ComponentProps<"nav">) {
  return <nav data-slot="sidebar-nav" className={cn("-mx-3 flex min-h-0 flex-1 flex-col gap-5 overflow-x-hidden overflow-y-auto px-3 py-1", className)} {...props} />
}

function SidebarFooter({ className, ...props }: ComponentProps<"div">) {
  return <div data-slot="sidebar-footer" className={cn("mt-auto flex shrink-0 flex-col gap-1 pt-3", className)} {...props} />
}

/** A list of items, with an optional heading. Collapsed, the heading becomes a short line so the groups stay apart. */
function SidebarGroup({ label, secondary, className, children, ...props }: ComponentProps<"ul"> & {
  label?: string
  secondary?: boolean
}) {
  const id = useId()
  const iconsOnly = useContext(IconsOnly)
  // Reveal deep links while active. Only a deliberate expansion keeps a group open on other pages.
  const active = Children.toArray(children).find((item): item is ReactElement<SidebarItemProps> =>
    isValidElement<SidebarItemProps>(item) && !!item.props.active)?.props.href
  const [pinned, setPinned] = useState(!secondary)
  const [dismissed, setDismissed] = useState<string>()
  useEffect(() => { setDismissed(undefined) }, [active])
  const closed = !iconsOnly && !pinned && (!active || dismissed === active)
  function toggle() {
    setPinned(closed)
    setDismissed(closed ? undefined : active)
  }
  return (
    <div data-slot="sidebar-group">
      {label && (
        iconsOnly ? <div className="relative my-1 h-px bg-border"><span id={id} className="sr-only">{label}</span></div>
          : <button type="button" id={id} aria-expanded={!closed} aria-controls={id + "-items"} onClick={toggle}
              className="flex min-h-7 w-full items-center justify-between rounded-md px-2 text-xs font-medium text-muted-foreground focus-ring hover:bg-sidebar-accent hover:text-foreground">
              {label}
              <ChevronRight aria-hidden="true" className={cn("size-3.5", !closed && "rotate-90")} />
            </button>
      )}
      <ul id={id + "-items"} aria-labelledby={label ? id : undefined} className={cn("flex flex-col gap-1", className, closed && "hidden")} {...props}>{children}</ul>
    </div>
  )
}

type SidebarItemProps = Omit<ComponentProps<"a">, "children"> & {
  label: string
  icon: ReactNode
  /** Marks the page that is showing now. */
  active?: boolean
  /** A count or short note at the end of the row. */
  badge?: ReactNode
  /** Renders an empty element you pass as the child, such as a router link, in place of the `a`. */
  asChild?: boolean
  children?: ReactElement<{ children?: ReactNode }>
}

/** One destination: a link with `href`, otherwise a button. It also closes the sheet on narrow screens. */
function SidebarItem({ label, icon, active, badge, asChild, className, onClick, children, ...props }: SidebarItemProps) {
  const { setOpen } = useSidebar()
  const iconsOnly = useContext(IconsOnly)
  const [hovered, setHovered] = useState(false)
  const content = (
    <>
      {icon}
      <span className={iconsOnly ? "sr-only" : "min-w-0 flex-1 truncate"}>{label}</span>
      {badge !== undefined && <span className={iconsOnly ? "sr-only" : "shrink-0 text-xs text-muted-foreground tabular-nums"}>{badge}</span>}
    </>
  )
  const shared = {
    "data-slot": "sidebar-item",
    "aria-current": active ? "page" as const : undefined,
    className: cn(
      "flex h-8 w-full min-w-0 items-center gap-2 rounded-(--radius-control) px-2 text-left text-sm font-medium whitespace-nowrap text-sidebar-foreground focus-ring transition-colors duration-(--duration-feedback) hover:bg-sidebar-accent hover:text-sidebar-accent-foreground aria-[current=page]:bg-sidebar-accent aria-[current=page]:text-sidebar-accent-foreground [&_svg]:size-4 [&_svg]:shrink-0",
      className
    ),
    onClick: (event: MouseEvent<HTMLAnchorElement>) => {
      onClick?.(event)
      setOpen(false)
    },
    ...props,
  }

  return (
    <li data-slot="sidebar-list-item">
      <Tooltip open={iconsOnly && hovered} onOpenChange={setHovered}>
        <TooltipTrigger asChild><Undescribed>
          {asChild && children
            ? <Slot.Root {...shared}>{cloneElement(children, undefined, content)}</Slot.Root>
            : props.href === undefined
              ? <button type="button" {...shared as unknown as ComponentProps<"button">}>{content}</button>
              : <a {...shared}>{content}</a>}
        </Undescribed></TooltipTrigger>
        <TooltipContent side="right">{label}</TooltipContent>
      </Tooltip>
    </li>
  )
}

/** Opens the sheet on narrow screens, and shrinks or widens the docked sidebar on wide ones. */
function SidebarTrigger({ className }: { className?: string }) {
  const { id, collapsed, setCollapsed, open, setOpen, opener } = useSidebar()
  const look = cn("text-muted-foreground hover:text-foreground", className)
  return (
    <>
      <Button ref={opener} type="button" variant="ghost" size="icon" data-slot="sidebar-trigger" className={cn(look, "lg:hidden")}
        aria-label="Open sidebar" aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(true)}>
        <Menu aria-hidden="true" />
      </Button>
      <Button type="button" variant="ghost" size="icon" data-slot="sidebar-trigger" className={cn(look, "hidden lg:inline-flex")}
        aria-label="Toggle sidebar" title="Toggle sidebar" aria-expanded={!collapsed} aria-controls={id} onClick={() => setCollapsed(!collapsed)}>
        <PanelLeft aria-hidden="true" />
      </Button>
    </>
  )
}

export {
  Sidebar, SidebarFooter, SidebarGroup, SidebarHeader, SidebarItem, SidebarNav, SidebarProvider, SidebarTrigger, useSidebar,
  type SidebarItemProps,
}
