import type { ComponentProps } from "react"
import { LoaderCircle } from "lucide-react"
import { cn } from "../../lib/utils"

function Spinner({ className, ...props }: ComponentProps<typeof LoaderCircle>) {
  return <LoaderCircle data-slot="spinner" role="status" aria-label="Loading"
    className={cn("size-4 shrink-0 text-muted-foreground motion-safe:animate-spin", className)} {...props} />
}

export { Spinner }
