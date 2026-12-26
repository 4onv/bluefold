"use client"

import type { ComponentProps, CSSProperties, ReactNode } from "react"
import { useOverflow } from "../../lib/use-overflow"
import { cn } from "../../lib/utils"
import { CopyButton } from "./copy-button.js"

/** Code, JSON or a log, with a copy button. It scrolls past 24rem; change that with `[--code-height:40rem]`. */
function CodeBlock({ code, title, label = "Code", lineNumbers = false, wrap = false, highlightLines, className, ...props }: Omit<ComponentProps<"figure">, "title" | "children"> & {
  code: string
  /** A file name or description, shown above the code. */
  title?: ReactNode
  /** Names the code for screen readers, and the copy button: "Copy code". */
  label?: string
  lineNumbers?: boolean
  /** Wraps long lines instead of scrolling sideways. */
  wrap?: boolean
  /** Lines to mark, counted from 1. */
  highlightLines?: readonly number[]
}) {
  const [scroller, scrolls] = useOverflow()
  const lines = code.replace(/\n$/, "").split("\n")
  const copy = <CopyButton value={code} label={"Copy " + label.charAt(0).toLowerCase() + label.slice(1)} size="icon-xs" />

  return (
    <figure data-slot="code-block" className={cn("relative min-w-0 overflow-hidden rounded-xl border bg-code text-code-foreground [--code-height:24rem]", className)} {...props}>
      {title
        ? <figcaption className="flex h-9 items-center justify-between gap-3 border-b pr-1.5 pl-3 text-xs font-medium text-muted-foreground"><span className="truncate">{title}</span>{copy}</figcaption>
        : <div className="absolute top-1.5 right-1.5 z-1 rounded-sm bg-code">{copy}</div>}
      <pre
        ref={scroller}
        role="group"
        aria-label={label}
        tabIndex={scrolls ? 0 : undefined}
        className={cn("max-h-(--code-height) overflow-auto rounded-xl py-2.5 font-mono text-xs leading-5 focus-ring-inset", title && "rounded-t-none")}
        style={{ "--line-digits": String(lines.length).length + "ch" } as CSSProperties}
      >
        <code className={cn("block w-max min-w-full [counter-reset:line]", wrap && "w-full whitespace-pre-wrap [overflow-wrap:anywhere]")}>
          {lines.map((line, index) => (
            <span
              key={index}
              data-highlighted={highlightLines?.includes(index + 1) || undefined}
              className={cn(
                "block min-h-5 px-3 data-highlighted:bg-code-highlight",
                !title && index === 0 && "pr-10",
                lineNumbers && "relative pl-[calc(var(--line-digits)+1.75rem)] [counter-increment:line] before:absolute before:left-3 before:w-(--line-digits) before:text-right before:text-code-number before:content-[counter(line)]"
              )}
            >
              {line + "\n"}
            </span>
          ))}
        </code>
      </pre>
    </figure>
  )
}

export { CodeBlock }
