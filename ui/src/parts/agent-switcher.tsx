import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react"
import { Bot, ChevronDown, RefreshCw, Settings2 } from "lucide-react"
import { call, useAction, useCall, type Agent } from "@/api"
import { Button } from "@/components/ui/button"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { toast } from "@/components/ui/toast"
import { ProblemNote } from "@/parts/state"
import { useNativeWindows } from "@/platform"
import { at, go } from "@/route"

type Preference = { agent: string; model: string | null } | null
const labels: Record<string, string> = {
  codex: "Codex", claude: "Claude Code", gemini: "Gemini CLI", cursor: "Cursor", antigravity: "Antigravity",
  ollama: "Ollama", lmstudio: "LM Studio", llamacpp: "llama.cpp",
}

export const readyAgent = (a: Agent) => a.kind !== "plan" && a.installed && a.signedIn !== false && a.models?.length !== 0

function useSelection() {
  const windows = useNativeWindows()
  const initial = useCall<Preference>(windows ? null : "agent_preference")
  const [saved, setSaved] = useState<Preference>()
  const preference = saved === undefined ? initial.data : saved
  const [agents, setAgents] = useState<Agent[]>()
  const { run, going: looking, problem } = useAction()
  const write = useAction()
  const requested = useRef(false)
  const discover = useCallback((refresh = false) => {
    if (windows || (requested.current && !refresh)) return
    requested.current = true
    void run(async () => setAgents(await call<Agent[]>("agents")))
  }, [windows, run])

  // Only the preference is read on startup. Discovery can contact configured providers.
  const ready = agents?.filter(readyAgent) ?? []
  const selected = ready.find(a => a.id === preference?.agent)
  const model = preference?.model ?? null
  const missingModel = selected?.models ? !model || !selected.models.includes(model) : model !== null
  const stale = !!agents && !!preference && (!selected || missingModel)
  const busy = looking || write.going || (preference === undefined && !initial.problem)
  const error = write.problem ?? problem ?? (saved === undefined ? initial.problem : null)
  const active = !busy && !error && !stale && selected ? { agent: selected.id, model, local: selected.offline } : undefined
  function choose(agent: Agent | null, name = agent?.models?.[0] ?? null) {
    if (busy || (agent && !readyAgent(agent))) return
    void write.run(async () => {
      try {
        const next = await call<Preference>("set_agent_preference", { agent: agent?.id ?? null, model: name })
        setSaved(next)
      } catch (err) {
        toast.error("Could not save agent selection")
        throw err
      }
    })
  }
  const id = preference?.agent
  const title = id ? agents?.find(a => a.id === id)?.name ?? (Object.hasOwn(labels, id) ? labels[id] : id) : "Agent"
  return { agents, discover, choose, active, selected, preference, ready, busy, looking, model, error, stale, title }
}

const Context = createContext<ReturnType<typeof useSelection> | null>(null)

export function AgentProvider({ children }: { children: ReactNode }) {
  const value = useSelection()
  return <Context.Provider value={value}>{children}</Context.Provider>
}

export function useAgentChoice(discoverNow = false) {
  const selection = useContext(Context)
  if (!selection) throw Error("Agent controls need an AgentProvider")
  const { discover } = selection
  useEffect(() => { if (discoverNow) discover() }, [discoverNow, discover])
  return selection
}

export function AgentSwitcher() {
  const windows = useNativeWindows()
  const { agents, discover, choose, selected, preference, ready, busy, looking, model, error, stale, title } = useAgentChoice()
  const description = [title, model, stale ? "Unavailable" : null].filter(Boolean).join(" · ")
  return <DropdownMenu onOpenChange={open => { if (open && !windows) discover() }}>
    <DropdownMenuTrigger asChild>
      <button type="button" aria-label="Switch agent" title={description}
        className="flex h-8 shrink-0 items-center gap-1.5 rounded-md px-2 text-xm focus-ring hover:bg-control-hover data-[state=open]:bg-control-hover">
        <Bot className="size-4 text-muted-foreground" aria-hidden="true" />
        <span className="hidden max-w-36 truncate sm:block">{title}</span>
        <ChevronDown aria-hidden="true" className="size-3.5 text-muted-foreground" />
      </button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="end" className="w-60">
      {windows ? <DropdownMenuLabel className="leading-5">To use agents, choose Bluefold → Restart with WSL 2.</DropdownMenuLabel> : <>
        <DropdownMenuLabel>Agent for new requests</DropdownMenuLabel>
        {looking && <DropdownMenuLabel>Checking availability…</DropdownMenuLabel>}
        {error && <DropdownMenuLabel className="text-destructive">{error.message}</DropdownMenuLabel>}
        {stale && <DropdownMenuLabel className="[overflow-wrap:anywhere]">{description}</DropdownMenuLabel>}
        {agents && !ready.length && <DropdownMenuLabel>No agents available. Sign in to your CLI or start a model server.</DropdownMenuLabel>}
        <DropdownMenuRadioGroup value={preference?.agent ?? ""} onValueChange={id => {
          if (!id) choose(null)
          else {
            const next = ready.find(a => a.id === id)
            if (next && (next !== selected || stale || error)) choose(next)
          }
        }}>
          <DropdownMenuRadioItem disabled={busy} value="">No agent</DropdownMenuRadioItem>
          {ready.map(a => <DropdownMenuRadioItem key={a.id} value={a.id} disabled={busy}>
            <span className="truncate">{a.name}</span>
            {a.offline && <span className="ml-auto text-xs text-muted-foreground">Local</span>}
          </DropdownMenuRadioItem>)}
        </DropdownMenuRadioGroup>
        {selected?.models?.length ? <>
          <DropdownMenuSeparator />
          <DropdownMenuLabel>Model</DropdownMenuLabel>
          <DropdownMenuRadioGroup value={model ?? ""} onValueChange={v => choose(selected, v)}>
            {selected.models.map(m => <DropdownMenuRadioItem key={m} value={m} disabled={busy}><span className="truncate" title={m}>{m}</span></DropdownMenuRadioItem>)}
          </DropdownMenuRadioGroup>
        </> : null}
        <DropdownMenuSeparator />
        <DropdownMenuItem disabled={busy} onSelect={e => { e.preventDefault(); discover(true) }}><RefreshCw />Refresh agents</DropdownMenuItem>
        <DropdownMenuItem onSelect={() => go("agents")}><Settings2 />Manage agents…</DropdownMenuItem>
      </>}
    </DropdownMenuContent>
  </DropdownMenu>
}

/** The same choice is editable before each new request. The calling view still owns consent. */
export function AgentFields({ label, disabled }: { label: string; disabled: boolean }) {
  const { agents, discover, choose, selected, ready, busy, looking, model, stale, error, title } = useAgentChoice(true)
  return <div className="grid min-w-0 gap-2 text-xm">
    <div className="flex min-w-0 flex-wrap items-center gap-2">
      {looking || !agents && !error ? <span>Checking availability…</span> : agents && !ready.length ? <span>Sign in to an agent or start a model server.</span> :
        <Select disabled={disabled || busy} value={error || stale ? "" : selected?.id ?? ""} onValueChange={id => {
          const next = ready.find(a => a.id === id)
          if (next) choose(next)
        }}>
          <SelectTrigger aria-label={label + " agent"} size="sm" className="max-w-full"><SelectValue placeholder="Choose an agent" /></SelectTrigger>
          <SelectContent>{ready.map(a => <SelectItem key={a.id} value={a.id}>{a.name}{a.offline ? " · local" : ""}</SelectItem>)}</SelectContent>
        </Select>}
      {selected?.models?.length ? <Select disabled={disabled || busy} value={stale ? "" : model ?? ""} onValueChange={v => choose(selected, v)}>
        <SelectTrigger aria-label={label + " model"} size="sm" className="max-w-full"><SelectValue placeholder="Choose a model" /></SelectTrigger>
        <SelectContent>{selected.models.map(m => <SelectItem key={m} value={m}>{m}</SelectItem>)}</SelectContent>
      </Select> : null}
      <a className="text-muted-foreground hover:underline" href={at("agents")}>Manage agents</a>
      <Button size="xs" type="button" variant="ghost" disabled={disabled || busy} onClick={() => discover(true)}>Refresh</Button>
    </div>
    {stale && <p className="text-muted-foreground [overflow-wrap:anywhere]">{title}{model && " · " + model} is unavailable. Refresh or choose another agent or model.</p>}
    <ProblemNote problem={error} />
  </div>
}
