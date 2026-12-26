"use client"

import { useState, type ComponentProps, type ReactNode } from "react"
import { Minus, Plus } from "lucide-react"
import { useControllable, useFormReset } from "../../lib/use-controllable"
import { cn } from "../../lib/utils"
import { Button } from "./button.js"
import { InputGroup, InputGroupAddon, InputGroupInput } from "./input-group.js"

type NumberFieldProps = Omit<ComponentProps<"input">, "value" | "defaultValue" | "size" | "type" | "min" | "max" | "step"> & {
  /** null while the field is empty. */
  value?: number | null
  defaultValue?: number | null
  onValueChange?: (value: number | null) => void
  min?: number
  max?: number
  step?: number
  /** Shown after the number, for example "seconds". Include it in the label too. */
  unit?: ReactNode
  size?: ComponentProps<typeof InputGroup>["size"]
}

function decimals(value: number) {
  const [digits, exponent = "0"] = String(value).split("e")
  return Math.max(0, (digits.split(".")[1]?.length ?? 0) - Number(exponent))
}

// Count whole steps in decimal units so, for example, 1.1 + 0.1 reaches 1.2.
function lastStep(base: number, max: number, step: number) {
  const scale = 10 ** Math.max(decimals(base), decimals(max), decimals(step))
  const start = Math.round(base * scale)
  const end = Math.round(max * scale)
  const size = Math.round(step * scale)
  return (start + Math.floor((end - start) / size) * size) / scale
}

/** A number with step buttons. Arrow keys step it too. Typing past a limit is corrected when focus leaves. */
function NumberField({
  value, defaultValue = null, onValueChange, min, max, step = 1, unit, size, className, disabled, readOnly, onChange, onBlur, ...props
}: NumberFieldProps) {
  const [current, setCurrent, reset] = useControllable<number | null>(value, defaultValue, onValueChange)
  const input = useFormReset<HTMLInputElement>(props.ref, reset)
  const [initial] = useState(current ?? 0)
  // Without min, React mirrors the current number to the native step base (the value attribute).
  // Use the original base for corrections so an out-of-range draft cannot move the limit.
  const base = min ?? (current !== null && max !== undefined && current <= max ? current : initial)
  const upper = max === undefined ? Infinity : lastStep(base, max, step > 0 ? step : 1)
  const locked = disabled || readOnly

  // The native field steps by its own min, max and step, then reports the change like typing does.
  function stepBy(direction: "stepUp" | "stepDown") {
    const field = input.current
    if (!field || locked) return
    field[direction]()
    field.dispatchEvent(new Event("input", { bubbles: true }))
  }

  return (
    <InputGroup data-slot="number-field" size={size} className={cn("w-36", className)}>
      <InputGroupInput
        type="number"
        inputMode={Number.isInteger(step) ? "numeric" : "decimal"}
        value={current ?? ""}
        min={min}
        max={max}
        step={step}
        disabled={disabled}
        readOnly={readOnly}
        onChange={event => {
          onChange?.(event)
          setCurrent(Number.isNaN(event.target.valueAsNumber) ? null : event.target.valueAsNumber)
        }}
        onBlur={event => {
          onBlur?.(event)
          if (current === null || locked) return
          const limited = Math.min(upper, Math.max(min ?? -Infinity, current))
          if (limited !== current) {
            event.currentTarget.valueAsNumber = limited
            event.currentTarget.dispatchEvent(new Event("input", { bubbles: true }))
          }
        }}
        {...props}
        ref={input}
        className="[appearance:textfield] tabular-nums [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none"
      />
      {unit && <InputGroupAddon>{unit}</InputGroupAddon>}
      {/* Arrow keys already step the field, so the buttons stay out of the tab order. */}
      <Button type="button" variant="ghost" size="icon-xs" tabIndex={-1} aria-label="Decrease" disabled={locked || (current !== null && min !== undefined && current <= min)} onClick={() => stepBy("stepDown")}>
        <Minus aria-hidden="true" />
      </Button>
      <Button type="button" variant="ghost" size="icon-xs" tabIndex={-1} aria-label="Increase" className="-ml-1.5" disabled={locked || (current !== null && current >= upper)} onClick={() => stepBy("stepUp")}>
        <Plus aria-hidden="true" />
      </Button>
    </InputGroup>
  )
}

export { NumberField, type NumberFieldProps }
