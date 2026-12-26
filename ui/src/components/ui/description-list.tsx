import type { ComponentProps, ReactNode } from "react"
import { cn } from "../../lib/utils"

/**
 * Names and values for one record. The columns stack when the list itself is narrow, wherever it sits.
 * Where there is room, the name column is 10rem wide; change that with `[--term-width:8rem]`.
 */
function DescriptionList({ className, ...props }: ComponentProps<"dl">) {
  return <dl data-slot="description-list" className={cn("@container min-w-0 divide-y divide-gray-alpha-100 text-sm [--term-width:10rem]", className)} {...props} />
}

function DescriptionItem({ term, className, children, ...props }: ComponentProps<"div"> & { term: ReactNode }) {
  return (
    <div data-slot="description-item" className={cn("grid gap-x-4 gap-y-0.5 py-2.5 @xs:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] @md:grid-cols-[var(--term-width)_minmax(0,1fr)]", className)} {...props}>
      <dt className="text-muted-foreground">{term}</dt>
      <dd className="min-w-0 [overflow-wrap:anywhere] text-foreground *:data-[slot=copy-button]:-my-1 *:data-[slot=copy-button]:ml-1 *:data-[slot=copy-button]:align-middle">{children}</dd>
    </div>
  )
}

export { DescriptionItem, DescriptionList }
