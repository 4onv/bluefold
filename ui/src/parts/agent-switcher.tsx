import { createContext, useCallback, useContext, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react"
import { Bot, Check, ChevronDown, RefreshCw, Settings2 } from "lucide-react"
import { Popover } from "radix-ui"
import { call, Problem, useAction, useCall, type Agent, type Choices } from "@/api"
import { Button } from "@/components/ui/button"
import { menuPanel, menuRow } from "@/components/ui/menu-styles"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { toast } from "@/components/ui/toast"
import { cn } from "@/lib/utils"
import { chosen, closest, EffortPicker, modelOf, ModelPicker, named, Percent, PlanUsage, sent, unread, UsageLine, useNow, usual, type Choice, type Reading } from "@/parts/agent-choice"
import { ProblemNote } from "@/parts/state"
import { useNativeWindows } from "@/platform"
import { at, go } from "@/route"

/** `model` and `effort` are what goes to the agent. `earlier` has the same for each agent that was chosen before. */
type Preference = (Choice & { agent: string; earlier: Record<string, Choice> }) | null
const labels: Record<string, string> = {
  codex: "Codex", claude: "Claude Code", gemini: "Gemini CLI", cursor: "Cursor", antigravity: "Antigravity",
  ollama: "Ollama", lmstudio: "LM Studio", llamacpp: "llama.cpp",
}

export const readyAgent = (a: Agent) => a.kind !== "plan" && a.installed && a.signedIn !== false && a.models?.length !== 0

/** What every agent said last about its models and the plan. All parts of the window share it, so its program is asked once. */
function useReadings() {
  const [readings, setReadings] = useState<Record<string, Reading>>({})
  const first = useRef<Record<string, Promise<Choices | null>>>({}), turns = useRef<Record<string, number>>({})
  const put = useCallback((id: string, change: (old: Reading) => Partial<Reading>) => setReadings(all => {
    const old = all[id] ?? unread
    return { ...all, [id]: { ...old, ...change(old) } }
  }), [])
  /** What is kept on this computer. No program is started. */
  const peek = useCallback((id: string) => first.current[id] ??= call<Choices | null>("agent_choices", { agent: id }).then(data => {
    if (data) put(id, old => ({ data: old.data ?? data }))
    return data
  }, () => null), [put])
  /** Asks its program: for what is no longer new, for the usage in any case, or for the models as well. */
  const read = useCallback(async (id: string, refresh: "old" | "usage" | "all") => {
    void peek(id)
    const turn = turns.current[id] = (turns.current[id] ?? 0) + 1
    const say = (more: Partial<Reading>) => { if (turn === turns.current[id]) put(id, () => more) }
    const soon = setTimeout(() => say({ asking: true }), refresh === "old" ? 150 : 0) // often there is nothing to ask
    try {
      say({ data: await call<Choices | null>("agent_choices", { agent: id, refresh }), asking: false, problem: null })
    } catch (problem) {
      say({ asking: false, problem: problem as Problem })
    } finally {
      clearTimeout(soon)
    }
  }, [peek, put])
  return { readings, peek, read }
}

/** A model server has its whole list at once, and no plan. */
const ofServer = (a: Agent): Reading => ({ ...unread, data: {
  agent: a.id, takesModel: true, models: (a.models ?? []).map(id => ({ id, name: id, note: null, default: false, older: false, efforts: [], effort: null })),
  usual: null, modelsNote: null, modelsAt: null, usage: null, usageNote: null, usageLink: null, usageAt: null,
} })

function useSelection() {
  const windows = useNativeWindows()
  const initial = useCall<Preference>(windows ? null : "agent_preference")
  const [changed, setChanged] = useState<Preference>()
  const preference = changed === undefined ? initial.data : changed
  const [agents, setAgents] = useState<Agent[]>()
  const { run, going: looking, problem } = useAction()
  const write = useAction(), writes = useRef(Promise.resolve())
  const { readings, peek, read } = useReadings()
  const requested = useRef(false)
  const discover = useCallback((refresh = false) => {
    if (windows || (requested.current && !refresh)) return
    requested.current = true
    void run(async () => setAgents(await call<Agent[]>("agents")))
  }, [windows, run])

  // Only the preference and the last answers are read on startup. Discovery can contact configured providers.
  const id = preference?.agent
  useEffect(() => { if (id) void peek(id) }, [id, peek])
  const ready = agents?.filter(readyAgent) ?? []
  const selected = ready.find(a => a.id === id)
  const reading = selected?.kind === "server" ? ofServer(selected) : id ? readings[id] ?? unread : unread
  // A server has a complete list. What a program offers changes, and people may type an ID.
  const missingModel = !!selected?.models && (!preference?.model || !selected.models.includes(preference.model))
  const stale = !!agents && !!preference && (!selected || missingModel)
  const busy = looking || (preference === undefined && !initial.problem)
  const error = write.problem ?? problem ?? (changed === undefined ? initial.problem : null)
  const active = !busy && !error && !stale && selected && preference ? { agent: selected.id, model: preference.model, effort: preference.effort, local: selected.offline } : undefined

  /** Shows at once. One is saved after the other, so the last choice is the one that stays. */
  function save(next: Preference) {
    const before = preference
    setChanged(next)
    writes.current = writes.current.then(() => write.run(async () => {
      try {
        const saved = await call<Preference>("set_agent_preference", { agent: next?.agent ?? null, model: next?.model ?? null, effort: next?.effort ?? null })
        setChanged(now => now === next ? saved : now)
      } catch (err) {
        setChanged(now => now === next ? before : now)
        toast.error("Could not save agent selection")
        throw err
      }
    }))
  }
  /** Without a choice, an agent gets back the model it had. */
  function choose(agent: Agent | null, choice?: Choice) {
    if (busy || (agent && !readyAgent(agent))) return
    if (!agent) return save(null)
    const old = preference?.earlier[agent.id]
    const next = choice ? sent(choice, readings[agent.id]?.data?.models ?? [])
      : agent.models ? { model: agent.models.find(m => m === old?.model) ?? agent.models[0] ?? null, effort: null } : old ?? usual
    save({ agent: agent.id, ...next, earlier: { ...preference?.earlier, [agent.id]: next } })
    if (agent.kind === "program" && agent.id !== id) void read(agent.id, "old")
  }
  /** One request to an agent, with its model. Afterwards its program is asked how much of the plan is used now, also when the request failed. */
  async function ask<T>(name: string, args: object, who: { agent: string; model: string | null; effort: string | null } | undefined = active) {
    if (!who) throw new Problem("Choose an agent first", "bad_input", null, null)
    const { agent, model, effort } = who
    try {
      return await call<T>(name, { ...args, agent, model, effort })
    } finally {
      if (agents?.find(a => a.id === agent)?.kind === "program") void read(agent, "usage")
    }
  }
  const title = id ? agents?.find(a => a.id === id)?.name ?? (Object.hasOwn(labels, id) ? labels[id] : id) : "Agent"
  const models = reading.data?.models ?? []
  /** What to show in the fields, and its name. */
  const choice = chosen(preference ?? usual, models), names = named(choice, models)
  return { agents, discover, choose, ask, active, selected, preference, ready, busy, looking, error, stale, title, reading, readings, peek, read, choice, names }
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
  const [open, setOpen] = useState(false)
  const { preference, reading, stale, title, names } = useAgentChoice()
  const limit = closest(reading.data, preference?.model ?? null, useNow())
  const description = [title, names.model, names.effort, stale ? "Unavailable" : limit && `${limit.name} ${Math.round(limit.used)}% used`].filter(Boolean).join(" · ")
  return <Popover.Root open={open} onOpenChange={setOpen}>
    <Popover.Trigger asChild>
      <button type="button" aria-label="Switch agent" title={description}
        className="flex size-8 shrink-0 items-center justify-center gap-1.5 rounded-md text-xm sm:w-auto sm:px-2 focus-ring hover:bg-control-hover data-[state=open]:bg-control-hover">
        <Bot className="size-4 text-muted-foreground" aria-hidden="true" />
        <span className="hidden max-w-36 truncate sm:block">{preference || windows ? title : "Choose agent"}</span>
        {names.model && <span className="hidden max-w-36 truncate text-muted-foreground md:block">{names.model}</span>}
        {limit && !stale && <Percent limit={limit} className={limit.tone ? "hidden sm:block" : "hidden md:block"} />}
        <ChevronDown aria-hidden="true" className="hidden size-3.5 text-muted-foreground sm:block" />
      </button>
    </Popover.Trigger>
    <Popover.Portal>
      <Popover.Content align="end" sideOffset={4} collisionPadding={8} aria-label="Agent for new requests"
        className={cn(menuPanel, "max-h-(--radix-popover-content-available-height) w-72 max-w-[calc(100vw-1rem)] origin-(--radix-popover-content-transform-origin) p-0 text-xm")}>
        {windows ? <p className="px-3 py-2.5 text-xs leading-5 text-muted-foreground">To use agents, choose Bluefold → Restart with WSL 2.</p> : <Panel description={description} close={() => setOpen(false)} />}
      </Popover.Content>
    </Popover.Portal>
  </Popover.Root>
}

const agentRow = "w-full disabled:pointer-events-none disabled:opacity-50"

function Panel({ description, close }: { description: string; close: () => void }) {
  const { agents, discover, choose, selected, preference, ready, busy, looking, error, stale, title, reading, readings, peek, read, choice } = useAgentChoice(true)
  const now = useNow(), rows = [null, ...ready]
  // No row has the mark while it is not known, or not in the list, what was chosen.
  const checked = preference === undefined ? -1 : rows.findIndex(a => a?.id === preference?.agent)
  // Opening the panel asks the agents that were chosen before, so that their limits can be compared. One that was never chosen is not asked.
  const programs = ready.filter(a => a.kind === "program").map(a => a.id).join("\n")
  useEffect(() => {
    for (const id of programs.split("\n").filter(Boolean)) void peek(id).then(data => { if (data || readings[id]?.data || id === preference?.agent) void read(id, "old") })
  }, [programs]) // eslint-disable-line react-hooks/exhaustive-deps

  function move(event: KeyboardEvent<HTMLDivElement>) {
    const all = [...event.currentTarget.querySelectorAll<HTMLButtonElement>("button:not(:disabled)")], from = all.indexOf(event.target as HTMLButtonElement)
    const to = { ArrowDown: from + 1, ArrowUp: from - 1, Home: 0, End: all.length - 1 }[event.key]
    if (to === undefined) return
    event.preventDefault()
    all.at(to % all.length)?.focus() // the arrow keys only pass over an agent. Enter or space chooses it
  }
  const models = reading.data?.models ?? [], takesModel = reading.data?.takesModel !== false
  return <div className="divide-y divide-border">
    <div className="p-1.25">
      <p className="px-2 py-1 text-xs font-medium text-muted-foreground">Agent for new requests</p>
      <div role="radiogroup" aria-label="Agent" onKeyDown={move}>
        {rows.map((a, i) => {
          const limit = a?.kind === "program" ? closest(readings[a.id]?.data ?? null, preference?.earlier[a.id]?.model ?? null, now) : null
          return <button key={a?.id ?? ""} type="button" role="radio" data-slot="agent-row" aria-checked={i === checked} tabIndex={i === Math.max(0, checked) ? 0 : -1} disabled={busy}
            className={cn(menuRow, agentRow, "pr-2 pl-7 text-left")} onClick={() => { if (!a || i !== checked || stale || error) choose(a) }}>
            {i === checked && <Check aria-hidden="true" className="absolute left-2" />}
            <span className="min-w-0 flex-1 truncate">{a?.name ?? "No agent"}</span>
            {a?.offline ? <span className="text-xs text-muted-foreground">Local</span> : limit && <Percent limit={limit} />}
          </button>
        })}
      </div>
      {looking && <p role="status" className="px-2 py-1 text-xs text-muted-foreground">Checking availability…</p>}
      {error && <p role="alert" className="px-2 py-1 text-xs text-destructive [overflow-wrap:anywhere]">{error.message}</p>}
      {stale && <p className="px-2 py-1 text-xs text-muted-foreground [overflow-wrap:anywhere]">{description}</p>}
      {agents && !ready.length && <p className="px-2 py-1 text-xs text-pretty text-muted-foreground">No agents available. Sign in to your CLI or start a model server.</p>}
    </div>
    {preference && (selected || !agents) && takesModel && <div className="grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-4 gap-y-2 p-3">
      <span className="text-xs text-muted-foreground">Model</span>
      <ModelPicker label="Model" agent={title} choices={reading.data} asking={reading.asking} complete={selected?.kind === "server"} value={choice} disabled={!selected} onChange={next => { if (selected) choose(selected, next) }} />
      {!!modelOf(choice, models)?.efforts.length && <>
        <span className="text-xs text-muted-foreground">Effort</span>
        <EffortPicker label="Effort" model={modelOf(choice, models)} value={choice.effort} disabled={!selected} onChange={effort => { if (selected) choose(selected, { ...choice, effort }) }} />
      </>}
    </div>}
    {preference && (selected ? selected.kind === "program" : !agents) && (reading.data || reading.asking || reading.problem) &&
      <PlanUsage agent={title} reading={reading} model={preference.model} onAgain={() => void read(preference.agent, "all")} className="p-3" />}
    <div className="p-1.25">
      <button type="button" data-slot="agent-row" disabled={busy} className={cn(menuRow, agentRow, "px-2")} onClick={() => discover(true)}><RefreshCw aria-hidden="true" />Refresh agents</button>
      <button type="button" data-slot="agent-row" className={cn(menuRow, agentRow, "px-2")} onClick={() => { close(); go("agents") }}><Settings2 aria-hidden="true" />Manage agents…</button>
    </div>
  </div>
}

/** The same choice is editable before each new request. The calling view still owns consent. */
export function AgentFields({ label, disabled }: { label: string; disabled: boolean }) {
  const { agents, discover, choose, selected, preference, ready, busy, looking, stale, error, title, reading, read, choice, names } = useAgentChoice(true)
  const program = selected?.kind === "program" ? selected.id : null
  useEffect(() => { if (program) void read(program, "old") }, [program, read])
  const model = modelOf(choice, reading.data?.models ?? [])
  return <div className="grid min-w-0 gap-2 text-xm">
    <div className="flex min-w-0 flex-wrap items-center gap-2">
      {looking || !agents && !error ? <span>Checking availability…</span> : agents && !ready.length ? <span>Sign in to an agent or start a model server.</span> :
        <Select disabled={disabled || busy} value={error || !selected ? "" : selected.id} onValueChange={id => {
          const next = ready.find(a => a.id === id)
          if (next) choose(next)
        }}>
          <SelectTrigger aria-label={label + " agent"} size="sm" className="max-w-full"><SelectValue placeholder="Choose an agent" /></SelectTrigger>
          <SelectContent>{ready.map(a => <SelectItem key={a.id} value={a.id}>{a.name}{a.offline ? " · local" : ""}</SelectItem>)}</SelectContent>
        </Select>}
      {selected && !looking && reading.data?.takesModel !== false && <>
        <ModelPicker label={label + " model"} agent={selected.name} choices={reading.data} asking={reading.asking} complete={selected.kind === "server"} value={choice} disabled={disabled || busy} size="sm" onChange={next => choose(selected, next)} />
        <EffortPicker label={label + " effort"} model={model} value={choice.effort} disabled={disabled || busy} size="sm" onChange={effort => choose(selected, { ...choice, effort })} />
      </>}
      <a className="text-muted-foreground hover:underline" href={at("agents")}>Manage agents</a>
      <Button size="xs" type="button" variant="ghost" disabled={disabled || busy} onClick={() => discover(true)}>Refresh</Button>
    </div>
    {selected && !stale && <UsageLine agent={selected.name} choices={reading.data} model={preference?.model ?? null} />}
    {stale && <p className="text-muted-foreground [overflow-wrap:anywhere]">{title}{names.model && " · " + names.model} is unavailable. Refresh or choose another agent or model.</p>}
    <ProblemNote problem={error} />
  </div>
}
