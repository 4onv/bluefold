import type { ComponentProps } from "react"
import { cn } from "../../lib/utils"
import { Label } from "./label.js"

function FieldSet({ className, ...props }: ComponentProps<"fieldset">) {
  return <fieldset data-slot="field-set" className={cn("flex min-w-0 flex-col gap-stack", className)} {...props} />
}

function FieldLegend({
  className, variant = "legend", ...props
}: ComponentProps<"legend"> & { variant?: "legend" | "label" }) {
  return (
    <legend data-slot="field-legend" data-variant={variant} className={cn("mb-2 font-medium text-foreground", variant === "legend" ? "text-base" : "text-sm", className)} {...props} />
  )
}

function FieldGroup({ className, ...props }: ComponentProps<"div">) {
  return <div data-slot="field-group" className={cn("@container/field-group flex w-full min-w-0 flex-col gap-5", className)} {...props} />
}

function Field({
  className, orientation = "vertical", ...props
}: ComponentProps<"div"> & { orientation?: "horizontal" | "vertical" | "responsive" }) {
  return (
    <div
      role="group"
      data-slot="field"
      data-orientation={orientation}
      className={cn(
        "group/field flex min-w-0 gap-2",
        orientation === "horizontal" && "items-center gap-3",
        orientation === "vertical" && "flex-col",
        orientation === "responsive" && "flex-col @sm/field-group:flex-row @sm/field-group:items-center @sm/field-group:gap-3",
        className
      )}
      {...props}
    />
  )
}

function FieldContent({ className, ...props }: ComponentProps<"div">) {
  return <div data-slot="field-content" className={cn("flex min-w-0 flex-1 flex-col gap-1", className)} {...props} />
}

function FieldLabel({ className, ...props }: ComponentProps<typeof Label>) {
  return <Label data-slot="field-label" className={cn("w-fit group-data-[disabled=true]/field:opacity-50", className)} {...props} />
}

function FieldTitle({ className, ...props }: ComponentProps<"div">) {
  return <div data-slot="field-title" className={cn("text-sm font-medium text-foreground", className)} {...props} />
}

function FieldDescription({ className, ...props }: ComponentProps<"p">) {
  return <p data-slot="field-description" className={cn("text-xs text-muted-foreground", className)} {...props} />
}

function FieldError({
  className, children, errors, ...props
}: ComponentProps<"div"> & { errors?: readonly ({ message?: string } | undefined)[] }) {
  const messages = [...new Set(errors?.map(error => error?.message).filter(Boolean))]
  const content = children ?? (messages.length > 1
    ? <ul className="list-disc ps-4">{messages.map(message => <li key={message}>{message}</li>)}</ul>
    : messages[0])

  if (!content) return null
  return <div role="alert" data-slot="field-error" className={cn("text-xs text-destructive", className)} {...props}>{content}</div>
}

function FieldSeparator({ className, children, ...props }: ComponentProps<"div">) {
  return (
    <div role="separator" data-slot="field-separator" className={cn("flex items-center gap-3 text-xs text-muted-foreground before:h-px before:grow before:bg-border", children && "after:h-px after:grow after:bg-border", className)} {...props}>
      {children}
    </div>
  )
}

export { Field, FieldContent, FieldDescription, FieldError, FieldGroup, FieldLabel, FieldLegend, FieldSeparator, FieldSet, FieldTitle }
