import * as React from "react"
import { completeOnTab, suggestion, type Suggestions } from "../../lib/completion"
import { cn } from "../../lib/utils"

const inputSizes = {
  sm: "h-control-md rounded-(--radius-button) px-2.5",
  default: "h-field rounded-(--radius-field) px-3",
  lg: "h-control-lg rounded-(--radius-field) px-3",
} as const

/** `size` picks a height, as it does on Button. Set the width with a class; the native `size` attribute is not passed on. */
type InputProps = Omit<React.ComponentProps<"input">, "size"> & {
  size?: keyof typeof inputSizes; suggestions?: Suggestions
}

function Input({ suggestions, ...props }: InputProps) {
  return suggestions ? <CompletionInput {...props} suggestions={suggestions} /> : <BaseInput {...props} />
}

function BaseInput({ className, type, size = "default", ...props }: Omit<InputProps, "suggestions">) {
  return (
    <input
      type={type}
      data-slot="input"
      data-size={size}
      className={cn(
        "w-full min-w-0 border border-input bg-field-surface py-1 text-base text-foreground outline-hidden transition-colors duration-(--duration-feedback) selection:bg-selection selection:text-selection-foreground placeholder:text-muted-foreground file:inline-flex file:h-7 file:border-0 file:bg-transparent file:text-sm file:font-medium file:text-foreground md:text-sm",
        "hover:border-input-hover hover:bg-field-hover focus-visible:border-input-focus focus-visible:ring-[0.5px] focus-visible:ring-input-focus",
        "disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-50",
        "aria-invalid:border-destructive aria-invalid:focus-visible:ring-[3px] aria-invalid:focus-visible:ring-field-invalid-ring",
        inputSizes[size],
        className
      )}
      {...props}
    />
  )
}

// Mirror the typed text invisibly so the suggestion follows the caret without measuring the font.
// The preview cannot intercept clicks, obscure adjacent rows, or take focus from the field.
function CompletionInput({ suggestions, size, className, ...props }: InputProps & { suggestions: Suggestions }) {
  const [editing, setEditing] = React.useState(false)
  const hint = React.useId()
  const query = String(props.value ?? "")
  const next = editing && !props.disabled && !props.readOnly
    ? suggestion(query, suggestions, props.maxLength) : undefined
  const prefix = next?.toLowerCase().startsWith(query.toLowerCase())
  return <span className={cn("relative block w-full min-w-0", className, "p-0")}>
    <BaseInput {...props} size={size} className={cn(className, "w-full min-w-0")} autoComplete="off"
      aria-keyshortcuts={next ? "Tab" : undefined}
      aria-describedby={[props["aria-describedby"], next && hint].filter(Boolean).join(" ") || undefined}
      onFocus={event => { setEditing(true); props.onFocus?.(event) }}
      onBlur={event => { setEditing(false); props.onBlur?.(event) }}
      onCompositionStart={event => { setEditing(false); props.onCompositionStart?.(event) }}
      onCompositionEnd={event => { setEditing(true); props.onCompositionEnd?.(event) }}
      onChange={event => { setEditing(!(event.nativeEvent as InputEvent).isComposing); props.onChange?.(event) }}
      onKeyDown={event => {
        completeOnTab(event, next)
        if (event.defaultPrevented || event.key === "Escape") setEditing(false)
        if (!event.defaultPrevented) props.onKeyDown?.(event)
      }} />
    {next && <>
      <span aria-hidden className={cn(
        "pointer-events-none absolute inset-0 flex items-center overflow-hidden border border-transparent whitespace-pre text-base text-muted-foreground select-none md:text-sm",
        inputSizes[size ?? "default"], className, "w-full min-w-0 pr-8"
      )}>
        <span className="invisible shrink-0">{query}</span>
        <span className={cn("truncate", !prefix && "ml-1")}>{prefix ? next.slice(query.length) : "→ " + next}</span>
        <kbd className="ml-1.5 shrink-0 rounded border px-1 text-2xs leading-4">Tab</kbd>
      </span>
      <span id={hint} className="sr-only" role="status">Tab to fill {next}</span>
    </>}
  </span>
}

export { Input }
