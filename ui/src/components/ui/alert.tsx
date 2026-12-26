import type { ComponentProps } from "react"
import { cn } from "../../lib/utils"

const tones = {
  default: "border-border bg-card text-card-foreground [&>svg]:text-muted-foreground",
  success: "border-success/25 bg-success-surface text-success",
  warning: "border-warning/25 bg-warning-surface text-warning",
  destructive: "border-destructive/25 bg-danger-surface text-destructive",
}

function Alert({ className, variant = "default", role, ...props }: ComponentProps<"div"> & {
  variant?: keyof typeof tones
}) {
  return <div data-slot="alert" data-variant={variant} role={role ?? (variant === "destructive" ? "alert" : "status")}
    className={cn(
      "group/alert grid min-w-0 grid-cols-1 gap-x-2.5 gap-y-0.5 rounded-xl border p-3 text-sm has-[>svg]:grid-cols-[auto_minmax(0,1fr)] [&>svg]:row-span-2 [&>svg]:mt-0.5 [&>svg]:size-4", tones[variant], className
    )}
    {...props}
  />
}

function AlertTitle({ className, ...props }: ComponentProps<"div">) {
  return <div data-slot="alert-title" className={cn("font-medium", className)} {...props} />
}

function AlertDescription({ className, ...props }: ComponentProps<"div">) {
  return <div data-slot="alert-description" className={cn(
    "text-sm group-data-[variant=default]/alert:text-muted-foreground", className
  )} {...props} />
}

export { Alert, AlertTitle, AlertDescription }
