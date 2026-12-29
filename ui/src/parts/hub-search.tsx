import { useEffect, useId, useRef, useState } from "react"
import { Search } from "lucide-react"
import { call, type ModelInfo, type useAction } from "@/api"
import { Button } from "@/components/ui/button"
import { Field, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { plainTab } from "@/lib/completion"

type Props = {
  id: string; label?: string; name: string; change: (name: string) => void
  action: ReturnType<typeof useAction>; found: (info: ModelInfo | null) => void
}

/** Public suggestions never load a model's files. Only an explicit choice requests the download preview. */
export function HubSearch({ id, label, name, change, action, found }: Props) {
  const query = name.trim()
  const [open, setOpen] = useState(false)
  const [cursor, setCursor] = useState<number>()
  const [result, setResult] = useState<{ ids: string[]; error?: string }>()
  const [picked, setPicked] = useState("")
  const field = useRef<HTMLInputElement>(null)
  const list = useId()
  const exact = /^[\w.-]+\/[\w.-]+$/.test(query) || !!picked && query === picked
  const eligible = (query.match(/[a-z0-9]/gi)?.length ?? 0) >= 2
  const ids = result?.ids ?? []
  const index = cursor ?? 0
  const active = ids[index]
  const direct = exact && cursor === undefined
  const visible = open && !!query && !action.going

  useEffect(() => {
    if (visible && active) document.getElementById(list + index)?.scrollIntoView({ block: "nearest" })
  }, [visible, active, list, index])

  useEffect(() => {
    if (!visible || !eligible || result) return
    let cancelled = false
    const timer = setTimeout(async () => {
      try {
        const ids = await call<string[]>("search_models", { query })
        if (!cancelled) setResult({ ids })
      } catch (error) {
        if (!cancelled) setResult({ ids: [], error: (error as Error).message })
      }
    }, 280)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [query, visible, eligible, result])

  function edit(value: string, browse: boolean) {
    change(value)
    found(null)
    action.clear()
    setPicked(browse ? "" : value)
    setOpen(browse)
    setResult(undefined)
    setCursor(undefined)
  }

  function inspect(value: string) {
    edit(value, false)
    void action.run(async () => found(await call<ModelInfo>("model_info", { name: value })))
  }

  return <form className="min-w-0" onSubmit={e => {
    e.preventDefault()
    if (!query || action.going) return
    if (exact) return inspect(query)
    if (result?.error) setResult(undefined)
    setOpen(true)
    field.current?.focus()
  }} onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false) }}>
    <Field>
      <FieldLabel htmlFor={id} className={label ? undefined : "sr-only"}>{label ?? "Hugging Face model"}</FieldLabel>
      <div className="flex gap-2">
        <Input ref={field} id={id} role="combobox" aria-expanded={visible && !!ids.length}
          aria-controls={visible && ids.length ? list : undefined} aria-autocomplete="list"
          aria-activedescendant={visible && active ? list + index : undefined} aria-describedby={list + "-hint"}
          autoComplete="off" spellCheck={false} disabled={action.going} placeholder="Qwen or Qwen/Qwen3-0.6B"
          onFocus={() => { if (result) setOpen(true) }}
          value={name} onChange={e => edit(e.target.value, !(e.nativeEvent as InputEvent).isComposing)}
          onCompositionEnd={e => edit(e.currentTarget.value, true)}
          onKeyDown={e => {
            if (e.nativeEvent.isComposing) return
            if (e.key === "Escape" && visible) { e.preventDefault(); e.stopPropagation(); setOpen(false) }
            if (query && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
              e.preventDefault()
              setOpen(true)
              if (visible && ids.length) setCursor((index + (e.key === "ArrowDown" ? 1 : -1) + ids.length) % ids.length)
            }
            if (!visible || !active) return
            if (plainTab(e) && active !== name) {
              e.preventDefault()
              edit(active, false)
            } else if (e.key === "Enter" && !direct) {
              e.preventDefault()
              inspect(active)
            }
          }} />
        <Button type="submit" variant="outline" className="h-field" loading={action.going} disabled={!query || action.going}>
          <Search aria-hidden />{exact ? "Look it up" : "Search"}
        </Button>
      </div>
      {visible && !!ids.length && <div className="min-w-0 rounded-(--radius-field) border bg-popover p-1 text-popover-foreground">
        <div id={list} role="listbox" aria-label="Matching models" className="max-h-[min(40dvh,18rem)] overflow-y-auto overscroll-contain">
          {ids.map((value, i) => <div key={value} role="option" id={list + i} aria-selected={i === index} title={value} aria-label={value}
            onMouseDown={e => e.preventDefault()} onMouseMove={() => setCursor(i)} onClick={() => inspect(value)}
            className="flex min-h-8 cursor-pointer items-center gap-2 rounded-(--radius-button) px-2 py-1 text-xm aria-selected:bg-(--selection-tint)">
            <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">
              <span className="text-muted-foreground">{value.slice(0, value.lastIndexOf("/") + 1)}</span>
              <span className="font-medium">{value.slice(value.lastIndexOf("/") + 1)}</span>
            </span>
            {i === index && value !== name && <kbd aria-hidden className="rounded border px-1 text-xs text-muted-foreground">Tab</kbd>}
          </div>)}
        </div>
      </div>}
      <div id={list + "-hint"} className="flex flex-wrap items-center justify-between gap-x-3 text-xs text-muted-foreground" role="status">
        <span>{!visible ? "Searches Hugging Face as you type. You can also paste a full model ID."
          : !eligible ? "Type at least two letters or numbers."
          : !result ? "Searching Hugging Face…"
          : result.error ?? (ids.length ? direct ? "Enter to look up the ID you typed" : "↑ ↓ Navigate · Tab to fill · Enter for details"
            : "No matching models. Try fewer words or paste the full model ID.")}</span>
        {visible && result && !exact && !ids.includes(query) && /^[\w.-]+$/.test(query) &&
          <Button type="button" variant="link" size="xs" onMouseDown={e => e.preventDefault()} onClick={() => inspect(query)}>Look up exact ID</Button>}
      </div>
    </Field>
  </form>
}
