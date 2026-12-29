"use client"

import { createContext, useContext, useRef, useState, type ComponentProps, type DragEvent } from "react"
import { cn } from "../../lib/utils"
import { Button } from "./button.js"

type DropzoneProps = Omit<ComponentProps<"div">, "onDrop"> & {
  /** Receives the files that match `accept`, from the picker or a drop. */
  onFiles: (files: File[]) => void
  /** Receives refused files. Return false to reject the entire drop. */
  onReject?: (files: File[]) => void | false
  /** Same format as the `accept` attribute, for example `audio/*,.csv`. */
  accept?: string
  multiple?: boolean
  disabled?: boolean
  /** Accessible name of the hidden file input. */
  inputLabel?: string
}

const DropzoneContext = createContext<{ browse: () => void; disabled: boolean } | null>(null)

function matches(file: File, accept?: string) {
  const rules = accept?.split(",").map(rule => rule.trim().toLowerCase()).filter(Boolean) ?? []
  if (!rules.length) return true
  const name = file.name.toLowerCase()
  const type = file.type.toLowerCase()
  return rules.some(rule =>
    rule.startsWith(".") ? name.endsWith(rule) : rule.endsWith("/*") ? type.startsWith(rule.slice(0, -1)) : type === rule
  )
}

const carriesFiles = (event: DragEvent) => event.dataTransfer.types.includes("Files")

/** A drop target with a file picker. Include a DropzoneTrigger so keyboard users can open the picker. */
function Dropzone({
  onFiles, onReject, accept, multiple = false, disabled = false, inputLabel = "Choose files",
  className, children, onClick, onDragEnter, onDragOver, onDragLeave, ...props
}: DropzoneProps) {
  const input = useRef<HTMLInputElement>(null)
  // dragenter and dragleave also fire for children, so count them instead of toggling.
  const depth = useRef(0)
  const [dragging, setDragging] = useState(false)

  function browse() {
    if (!disabled) input.current?.click()
  }

  function receive(files: File[]) {
    const allowed = files.filter(file => matches(file, accept))
    const taken = multiple ? allowed : allowed.slice(0, 1)
    const refused = files.filter(file => !taken.includes(file))
    if (refused.length && onReject?.(refused) === false) return
    if (taken.length) onFiles(taken)
  }

  function endDrag() {
    depth.current = 0
    setDragging(false)
  }

  return (
    <DropzoneContext.Provider value={{ browse, disabled }}>
      <div
        data-slot="dropzone"
        data-dragging={dragging && !disabled || undefined}
        data-disabled={disabled || undefined}
        className={cn(
          "flex min-h-45 w-full cursor-pointer flex-col items-center justify-center gap-4 rounded-2xl border-[1.5px] border-dashed border-transparent bg-surface p-panel text-center text-surface-foreground transition-colors duration-(--duration-overlay)",
          "data-dragging:border-foreground data-dragging:bg-gray-alpha-100 data-disabled:cursor-not-allowed data-disabled:opacity-50",
          className
        )}
        onClick={event => {
          onClick?.(event)
          if (event.defaultPrevented || (event.target as HTMLElement).closest("button, a, input, select, textarea")) return
          browse()
        }}
        onDragEnter={event => {
          onDragEnter?.(event)
          if (disabled || !carriesFiles(event)) return
          depth.current += 1
          setDragging(true)
        }}
        onDragOver={event => {
          onDragOver?.(event)
          // Always claim file drags; otherwise the browser would navigate to the dropped file.
          if (!carriesFiles(event)) return
          event.preventDefault()
          event.dataTransfer.dropEffect = disabled ? "none" : "copy"
        }}
        onDragLeave={event => {
          onDragLeave?.(event)
          if (!carriesFiles(event)) return
          depth.current = Math.max(0, depth.current - 1)
          if (depth.current === 0) setDragging(false)
        }}
        onDrop={event => {
          if (!carriesFiles(event)) return
          event.preventDefault()
          endDrag()
          if (!disabled) receive([...event.dataTransfer.files])
        }}
        {...props}
      >
        <input
          ref={input} type="file" tabIndex={-1} aria-label={inputLabel} className="hidden"
          accept={accept} multiple={multiple} disabled={disabled}
          onChange={event => {
            receive([...(event.target.files ?? [])])
            // Lets the same file be chosen again.
            event.target.value = ""
          }}
        />
        {children}
      </div>
    </DropzoneContext.Provider>
  )
}

function DropzoneHeader({ className, ...props }: ComponentProps<"div">) {
  return <div data-slot="dropzone-header" className={cn("flex flex-col items-center gap-1", className)} {...props} />
}

function DropzoneTitle({ className, ...props }: ComponentProps<"p">) {
  return <p data-slot="dropzone-title" className={cn("text-sm font-medium", className)} {...props} />
}

function DropzoneDescription({ className, ...props }: ComponentProps<"p">) {
  return <p data-slot="dropzone-description" className={cn("text-sm text-muted-foreground", className)} {...props} />
}

/** Opens the file picker. Must be inside a Dropzone. */
function DropzoneTrigger({ onClick, disabled, variant = "outline", ...props }: ComponentProps<typeof Button>) {
  const zone = useContext(DropzoneContext)
  if (!zone) throw new Error("DropzoneTrigger must be used inside a Dropzone")
  return (
    <Button
      type="button"
      data-slot="dropzone-trigger"
      variant={variant}
      disabled={disabled ?? zone.disabled}
      onClick={event => {
        onClick?.(event)
        if (!event.defaultPrevented) zone.browse()
      }}
      {...props}
    />
  )
}

export { Dropzone, DropzoneDescription, DropzoneHeader, DropzoneTitle, DropzoneTrigger, type DropzoneProps }
