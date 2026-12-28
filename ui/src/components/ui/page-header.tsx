import type { ComponentProps, ReactNode } from "react"
import { cn } from "../../lib/utils"

type HeaderProps = Omit<ComponentProps<"div">, "title" | "children"> & {
  title: ReactNode
  description?: ReactNode
  /** Short metadata beside the title, wrapping underneath on narrow layouts. */
  inlineDescription?: boolean
  /** Buttons and controls. They move under the title when the row runs out of space. */
  actions?: ReactNode
  /** Heading level, so the page outline stays correct wherever the header is used. */
  level?: 1 | 2 | 3 | 4 | 5 | 6
  /** Set it to point a region's aria-labelledby at this heading. */
  titleId?: string
}

const styles = {
  page: { title: "font-display text-page font-semibold tracking-tight", description: "mt-1 text-xm", actions: "min-h-7" },
  section: { title: "font-display text-section font-semibold tracking-[-0.01em]", description: "mt-0.5", actions: "min-h-6.5" },
}

function Header({ kind, title, description, inlineDescription, actions, level, titleId, className, ...props }: HeaderProps & { kind: keyof typeof styles; level: number }) {
  const Heading = `h${level}` as "h1"
  return (
    <div data-slot={kind + "-header"} className={cn("flex min-w-0 flex-wrap items-start justify-between gap-x-4 gap-y-2", kind === "page" && "items-center", className)} {...props}>
      <div className={cn("min-w-0 flex-1 basis-60", inlineDescription && "flex flex-wrap items-center gap-x-3.5 gap-y-1")}>
        <Heading id={titleId} className={cn("[overflow-wrap:anywhere] text-foreground", styles[kind].title)}>{title}</Heading>
        {description && <p className={cn("min-w-0 max-w-[72ch] text-sm text-muted-foreground [overflow-wrap:anywhere]", inlineDescription ? "text-xs" : styles[kind].description)}>{description}</p>}
      </div>
      {actions && <div data-slot="header-actions" className={cn("flex max-w-full flex-wrap items-center gap-1.5", styles[kind].actions)}>{actions}</div>}
    </div>
  )
}

/** The title of a page, with its main actions. */
function PageHeader({ level = 1, ...props }: HeaderProps) {
  return <Header kind="page" level={level} {...props} />
}

/** The title of one part of a page. Inside a Card, use CardHeader instead. */
function SectionHeader({ level = 2, ...props }: HeaderProps) {
  return <Header kind="section" level={level} {...props} />
}

export { PageHeader, SectionHeader }
