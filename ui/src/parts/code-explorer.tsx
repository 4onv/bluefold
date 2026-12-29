import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react"
import {
  Braces, ChevronRight, ChevronsDownUp, ChevronsUpDown, CodeXml, Database, FileCode2, FileCog,
  FileJson2, FileText, Folder, FolderOpen, Gpu, Palette, RefreshCw, Search, SquareTerminal,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { cn } from "@/lib/utils"
import { count } from "@/lib/words"
import type { Workspace } from "@/parts/workspaces"

type Props = {
  workspace?: Workspace
  files: string[]; selected: string[]; toggle: (path: string) => void
  active?: string; open: (path: string) => void; truncated: boolean; disabled: boolean; locked: boolean; refresh: () => void
}

type Directory = { children: Map<string, Directory>; files: string[]; size: number }
type Entry = { name: string; path: string; parent: string; depth: number; size: number }
const directory = (): Directory => ({ children: new Map(), files: [], size: 0 })
const order = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" })
const fileTypes = {
  All: undefined,
  "GPU sources": /\.cuh?$/,
  Python: /\.pyi?$/,
  Configs: /\.(?:ya?ml|toml|json)$/,
  "Launch scripts": /\.(?:sh|bash)$/,
}
type FileType = keyof typeof fileTypes
const filters: Record<Workspace, FileType[]> = {
  agent: [],
  inference: ["All", "GPU sources", "Python", "Configs"],
  training: ["All", "Python", "Configs", "Launch scripts"],
}

// Paths come from the bounded, local catalog. Building and filtering the tree never reads file contents.
function index(files: string[], query: string, pattern?: RegExp) {
  const root = directory(), folders = new Set<string>()
  const words = query.split(/\s+/)
  for (const path of files) {
    const key = path.toLowerCase()
    if ((pattern && !pattern.test(key)) || !words.every(word => key.includes(word))) continue
    const parts = path.split("/"), name = parts.pop()!
    let dir = root, parent = ""
    dir.size++
    for (const part of parts) {
      parent = parent ? parent + "/" + part : part
      folders.add(parent)
      if (!dir.children.has(part)) dir.children.set(part, directory())
      dir = dir.children.get(part)!
      dir.size++
    }
    dir.files.push(name)
  }
  return { root, folders }
}

function entries(root: Directory, closed: Set<string>) {
  const rows: Entry[] = []
  function walk(dir: Directory, parent: string, depth: number) {
    const prefix = parent && parent + "/"
    for (const name of [...dir.children.keys()].sort(order.compare)) {
      const child = dir.children.get(name)!, path = prefix + name
      rows.push({ name, path, parent, depth, size: child.size })
      if (!closed.has(path)) walk(child, path, depth + 1)
    }
    for (const name of [...dir.files].sort(order.compare)) rows.push({ name, path: prefix + name, parent, depth, size: 0 })
  }
  walk(root, "", 0)
  return rows
}

function FileIcon({ name }: { name: string }) {
  const ext = name.split(".").pop()?.toLowerCase()
  switch (ext) {
    case "cu": case "cuh": return <Gpu className="text-success" />
    case "py": case "pyi": return <FileCode2 className="text-chart-primary" />
    case "ts": case "tsx": return <Braces className="text-chart-primary" />
    case "mjs": case "cjs": case "js": case "jsx": return <Braces className="text-warning" />
    case "html": case "vue": case "svelte": return <CodeXml className="text-warning" />
    case "json": return <FileJson2 className="text-warning" />
    case "yml": case "yaml": case "toml": return <FileCog />
    case "sh": case "bash": return <SquareTerminal className="text-success" />
    case "css": case "scss": return <Palette className="text-(--run-4)" />
    case "sql": return <Database />
    case "md": case "mdx": case "txt": return <FileText />
    default: return <FileCode2 />
  }
}

export function CodeExplorer({ workspace = "agent", files, selected, toggle, active, open, truncated, disabled, locked, refresh }: Props) {
  const [filter, setFilter] = useState("")
  const [fileType, setFileType] = useState<FileType>("All")
  const [collapsed, setCollapsed] = useState(new Set<string>())
  const [filtered, setFiltered] = useState(new Set<string>())
  const [cursor, setCursor] = useState("")
  const list = useRef<HTMLUListElement>(null)
  const query = filter.trim().toLowerCase()
  const { root, folders } = useMemo(() => index(files, query, fileTypes[fileType]), [files, query, fileType])
  // A search reveals matches without erasing the folder layout from before the search.
  const filtering = query || fileType !== "All"
  const closed = filtering ? filtered : collapsed
  const change = filtering ? setFiltered : setCollapsed
  const rows = useMemo(() => entries(root, closed), [root, closed])
  const expand = folders.size > 0 && rows.every(row => !row.size || closed.has(row.path))
  const tabStop = rows.find(row => row.path === cursor) ?? rows.find(row => row.path === active) ?? rows[0]
  const fold = (path: string) => change(old => {
    const next = new Set(old)
    if (next.has(path)) next.delete(path)
    else next.add(path)
    return next
  })
  function search(value: string, type = fileType) {
    setFilter(value)
    setFileType(type)
    setFiltered(new Set())
    setCursor("")
    if (list.current) list.current.scrollTop = 0
  }
  useEffect(() => {
    if (!active) return
    setCursor(active)
    setCollapsed(old => new Set([...old].filter(path => !active.startsWith(path + "/"))))
  }, [active])
  const focus = (i: number) => list.current?.children.item(i)?.querySelector("button")?.focus()
  function navigate(event: KeyboardEvent, row: Entry, i: number) {
    if (disabled || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
    switch (event.key) {
      case "ArrowDown": focus(Math.min(rows.length - 1, i + 1)); break
      case "ArrowUp": focus(Math.max(0, i - 1)); break
      case "Home": focus(0); break
      case "End": focus(rows.length - 1); break
      case "ArrowLeft":
        if (row.size && !closed.has(row.path)) fold(row.path)
        else if (row.parent) focus(rows.findIndex(item => item.path === row.parent))
        break
      case "ArrowRight":
        if (row.size && closed.has(row.path)) fold(row.path)
        else if (row.size) focus(i + 1)
        break
      default: return
    }
    event.preventDefault()
  }
  const action = expand ? "Expand folders" : "Collapse folders"
  return <section aria-label="Source files" className="flex min-h-0 min-w-0 flex-1 flex-col text-xm">
    <div className="flex min-w-0 items-center gap-1 px-2.5 pt-2.5">
      <div className="relative min-w-0 flex-1">
        <Search aria-hidden="true" className="pointer-events-none absolute z-10 top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
        <Input type="search" size="sm" aria-label="Find a file" placeholder="Find a file" autoComplete="off" spellCheck={false}
          suggestions={() => rows.filter(row => !row.size).map(row => row.path)}
          className="pl-8" disabled={disabled} value={filter} onChange={e => search(e.target.value)} onKeyDown={e => {
            if (e.key === "ArrowDown" && rows.length) { e.preventDefault(); focus(0) }
            if (e.key === "Escape" && filter) { e.preventDefault(); e.stopPropagation(); search("") }
          }} />
      </div>
      <Button type="button" variant="ghost" size="icon-sm" aria-label={action} title={action}
        disabled={disabled || !folders.size} onClick={() => change(expand ? new Set() : new Set(folders))}>
        {expand ? <ChevronsUpDown /> : <ChevronsDownUp />}
      </Button>
      <Button type="button" variant="ghost" size="icon-sm" aria-label="Refresh files" title="Refresh files" disabled={disabled} onClick={refresh}>
        <RefreshCw />
      </Button>
    </div>
    {workspace !== "agent" && <div className="px-2.5 pt-2">
      <SegmentedControl aria-label="File type" className="h-7 w-full" value={fileType} disabled={disabled}
        onValueChange={value => search(filter, value as FileType)}>
        {filters[workspace].map(type => <SegmentedControlItem key={type} value={type} className="grow px-1.5 text-xs">
          {type}
        </SegmentedControlItem>)}
      </SegmentedControl>
    </div>}
    <div className="flex flex-wrap items-center justify-between gap-1 px-3 py-2 text-xs text-muted-foreground tabular-nums">
      <span>{count(root.size, "file")}</span>
      <span role="status">{selected.length} of 8 attached · 128 KiB total limit</span>
    </div>
    {truncated && <p className="px-3 pb-2 text-xs text-muted-foreground">Partial list. Open a smaller folder to see more files.</p>}
    <ul ref={list} aria-label="Files and folders" className="min-h-0 min-w-0 flex-1 overflow-y-auto overscroll-contain px-1.5 pb-2">
      {rows.map((row, i) => {
        const { name, path, depth, size } = row
        const current = active === path, checked = selected.includes(path), expanded = !closed.has(path)
        const limited = locked || (!checked && selected.length >= 8)
        const tabIndex = row === tabStop ? 0 : -1
        return <li key={path} className={cn("flex min-w-0 items-center rounded-md hover:bg-control-hover", current && "bg-(--selection-tint)")}
          onKeyDown={e => navigate(e, row, i)} onFocus={() => setCursor(path)} style={{ paddingInlineStart: 5 + depth * 13 }}>
          {size ? <button type="button" aria-expanded={expanded} aria-label={path} title={path} disabled={disabled}
            tabIndex={tabIndex} onClick={() => fold(path)}
            className="flex h-9 min-w-0 flex-1 items-center gap-1.5 rounded-sm pr-2 text-left focus-ring-inset sm:h-7">
            <ChevronRight aria-hidden="true" className={cn("size-3.5 shrink-0 text-muted-foreground", expanded && "rotate-90")} />
            {expanded ? <FolderOpen className="size-4 shrink-0 text-muted-foreground" /> : <Folder className="size-4 shrink-0 text-muted-foreground" />}
            <span className="min-w-0 flex-1 truncate font-medium">{name}</span>
            {!expanded && <span className="text-xs text-muted-foreground tabular-nums">{size}</span>}
          </button> : <>
            <button type="button" aria-label={"View " + path} title={"Preview " + path + " locally"} aria-current={current || undefined}
              className="flex h-9 min-w-0 flex-1 items-center gap-1.5 rounded-sm pl-5 text-left focus-ring-inset sm:h-7"
              tabIndex={tabIndex} disabled={disabled} onClick={() => open(path)}>
              <span aria-hidden="true" className="shrink-0 text-muted-foreground [&>svg]:size-4"><FileIcon name={name} /></span>
              <span className={cn("truncate", current && "font-medium")}>{name}</span>
            </button>
            <label className={cn("grid size-9 shrink-0 place-items-center sm:size-7", disabled || limited ? "cursor-default" : "cursor-pointer")}
              title={locked ? "Revisions keep the same files" : limited ? "Detach a file before adding another" : (checked ? "Detach " : "Attach ") + path}>
              <input type="checkbox" aria-label={"Attach " + path} tabIndex={tabIndex} checked={checked}
                disabled={disabled || limited} className="size-3.5 cursor-[inherit] accent-(--action)" onChange={() => toggle(path)} />
            </label>
          </>}
        </li>
      })}
      {!rows.length && <li className="grid justify-items-start gap-1 px-2 py-4 text-muted-foreground">
        {files.length ? "No matching files." : "No supported files in this folder."}
        {(filter || fileType !== "All") && <Button type="button" variant="link" size="xs" disabled={disabled} onClick={() => search("", "All")}>
          {fileType === "All" ? "Clear search" : "Clear filters"}
        </Button>}
      </li>}
    </ul>
  </section>
}
