import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react"
import { Bot, ChevronDown, RefreshCw } from "lucide-react"
import { Popover } from "radix-ui"
import { call, Problem, useAction, useCall, type Agent, type Choices } from "@/api"
import { Button } from "@/components/ui/button"
import { menuPanel } from "@/components/ui/menu-styles"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { toast } from "@/components/ui/toast"
import { cn } from "@/lib/utils"
import { chosen, closest, EffortPicker, modelOf, ModelPicker, named, Percent, sent, unread, UsageLine, useNow, usual, type Choice, type Reading } from "@/parts/agent-choice"
import { ProblemNote } from "@/parts/state"
import { useNativeWindows } from "@/platform"
import { at } from "@/route"

/** `model` and `effort` are what goes to the agent. `earlier` has the same for each agent that was chosen before. */
type Preference = (Choice & { agent: string; earlier: Record<string, Choice> }) | null
const labels: Record<string, string> = {
  codex: "Codex", claude: "Claude Code", gemini: "Gemini CLI", cursor: "Cursor", antigravity: "Antigravity",
  ollama: "Ollama", lmstudio: "LM Studio", llamacpp: "llama.cpp",
}

export const agentLabel = (id: string) => Object.hasOwn(labels, id) ? labels[id] : id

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

/** Translate between a displayed option and the exact model ID the program needs. */
function nextPreference(previous: Preference | undefined, agent: Agent, data: Choices | null, choice?: Choice) {
  const old = previous?.earlier[agent.id]
  const { model, effort } = choice ? sent(choice, data?.models ?? [])
    : agent.models ? { model: agent.models.find(m => m === old?.model) ?? agent.models[0] ?? null, effort: null } : old ?? usual
  return { agent: agent.id, model, effort, earlier: { ...previous?.earlier, [agent.id]: { model, effort } } }
}

function resolve(preference: Preference | undefined, agents: Agent[] | undefined, readings: Record<string, Reading>, busy: boolean, error: Problem | null) {
  const id = preference?.agent
  const ready = agents?.filter(readyAgent) ?? []
  const selected = ready.find(a => a.id === id)
  const reading = selected?.kind === "server" ? ofServer(selected) : id ? readings[id] ?? unread : unread
  // A server has a complete list. What a program offers changes, and people may type an ID.
  const missingModel = !!selected?.models && (!preference?.model || !selected.models.includes(preference.model))
  const stale = !!agents && !!preference && (!selected || missingModel)
  const active = !busy && !error && !stale && selected && preference ? { agent: selected.id, model: preference.model, effort: preference.effort, local: selected.offline } : undefined
  const title = id ? agents?.find(a => a.id === id)?.name ?? agentLabel(id) : "Agent"
  const models = reading.data?.models ?? []
  const choice = chosen(preference ?? usual, models), names = named(choice, models)
  return { active, selected, preference, ready, stale, title, reading, choice, names }
}

function useSelection() {
  const windows = useNativeWindows()
  const initial = useCall<Preference>(windows ? null : "agent_preference")
  const [changed, setChanged] = useState<Preference>()
  const committed = useRef<Preference>(undefined)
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
  const busy = looking || (preference === undefined && !initial.problem)
  const unavailable = problem ?? (changed === undefined ? initial.problem : null)
  const error = write.problem ?? unavailable
  const resolved = resolve(preference, agents, readings, busy, error)
  /** Shows at once. One is saved after the other, so the last choice is the one that stays. */
  function save(next: Preference) {
    setChanged(next)
    writes.current = writes.current.then(() => write.run(async () => {
      try {
        const saved = await call<Preference>("set_agent_preference", { agent: next?.agent ?? null, model: next?.model ?? null, effort: next?.effort ?? null })
        committed.current = saved
        setChanged(now => now === next ? saved : now)
      } catch (err) {
        setChanged(now => now === next ? committed.current : now)
        toast.error("Could not save agent selection")
        throw err
      }
    }))
  }
  /** Without a choice, an agent gets back the model it had. */
  function choose(agent: Agent | null, choice?: Choice) {
    if (busy || (agent && !readyAgent(agent))) return
    if (!agent) return save(null)
    save(nextPreference(preference, agent, readings[agent.id]?.data ?? null, choice))
    if (agent.kind === "program" && agent.id !== id) void read(agent.id, "old")
  }
  /** One request to an agent, with its model. Afterwards its program is asked how much of the plan is used now, also when the request failed. */
  async function ask<T>(name: string, args: object, who: { agent: string; model: string | null; effort: string | null } | undefined = resolved.active) {
    if (!who) throw new Problem("Choose an agent first", "bad_input", null, null)
    const { agent, model, effort } = who
    try {
      return await call<T>(name, { ...args, agent, model, effort })
    } finally {
      if (agents?.find(a => a.id === agent)?.kind === "program") void read(agent, "usage")
    }
  }
  return { agents, discover, choose, ask, busy, looking, error, unavailable, readings, peek, read, saving: write.going, ...resolved }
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

/**
 * A task shares discovery and subscription data, never its draft choice. The key
 * identifies a new task when its host stays mounted (e.g. another paper).
 */
export function useTaskAgent(key?: string) {
  const defaults = useAgentChoice()
  const [draft, setDraft] = useState<{ key?: string; preference: NonNullable<Preference> }>()
  if (draft && draft.key !== key) setDraft(undefined)
  const preference = draft && draft.key === key ? draft.preference : defaults.preference
  const { agents, readings, busy, unavailable } = defaults
  // A failed attempt to save a default must not block a valid one-off choice or its retry.
  const task = resolve(preference, agents, readings, busy, unavailable)
  const isDefault = preference?.agent === defaults.preference?.agent && preference?.model === defaults.preference?.model && preference?.effort === defaults.preference?.effort
  function choose(agent: Agent, choice?: Choice) {
    if (busy || !readyAgent(agent)) return
    setDraft({ key, preference: nextPreference(preference, agent, readings[agent.id]?.data ?? null, choice) })
  }
  function setDefault() {
    if (task.selected && task.active && !isDefault) defaults.choose(task.selected, task.choice)
  }
  function ask<T>(name: string, args: object) {
    // Passing undefined to defaults.ask would silently send to the default.
    if (!task.active) throw new Problem("Choose an agent first", "bad_input", null, null)
    return defaults.ask<T>(name, args, task.active)
  }
  const reset = useCallback(() => setDraft(undefined), [])
  return { ...defaults, ...task, choose, ask, isDefault, setDefault, reset }
}

type TaskAgent = ReturnType<typeof useTaskAgent>
const fieldRow = "grid min-w-0 grid-cols-[auto_minmax(0,1fr)] items-center gap-x-4 gap-y-2 text-xm"
const hint = "text-xs leading-4 text-muted-foreground [overflow-wrap:anywhere]"

/** This control only appears at an explicit request surface. Opening the app does not start a program. */
export function AgentFields({ task, label, disabled }: { task: TaskAgent; label: string; disabled: boolean }) {
  const { agents, discover, choose, selected, preference, ready, busy, looking, stale, error, title, reading, read, choice, names } = task
  const program = selected?.kind === "program" ? selected.id : null
  useEffect(() => { discover() }, [discover])
  useEffect(() => { if (program) void read(program, "old") }, [program, read])
  const model = modelOf(choice, reading.data?.models ?? [])
  const limit = closest(reading.data, preference?.model ?? null, useNow())
  const display = stale ? "Unavailable" : preference ? title : looking ? "Checking agents…" : "Choose agent"
  const detail = [names.model ?? reading.data?.usual, names.effort].filter(Boolean).join(" · ")
  const description = [title, detail, stale ? "Unavailable" : limit && `${limit.name} · ${Math.round(limit.used)}% used`].filter(Boolean).join(" · ")
  return <Popover.Root>
    <Popover.Trigger asChild>
      <Button type="button" size="sm" variant="ghost" disabled={disabled} aria-label={label + " agent"} aria-description={description}
        title={description} className="group w-fit max-w-full min-w-0 gap-1.5 px-1.5 font-normal data-[state=open]:bg-control-hover">
        <Bot aria-hidden="true" className="text-muted-foreground" />
        <span className={cn("max-w-40 truncate", (stale || error) && "text-warning")}>{display}</span>
        {detail && !stale && <span className="max-w-44 truncate text-xs text-muted-foreground">{detail}</span>}
        {limit?.tone && !stale && <Percent limit={limit} />}
        <ChevronDown aria-hidden="true" className="size-3.5 text-muted-foreground group-data-[state=open]:rotate-180" />
      </Button>
    </Popover.Trigger>
    <Popover.Portal>
      <Popover.Content side="top" align="start" sideOffset={6} collisionPadding={8} aria-label={label + " options"}
        className={cn(menuPanel, "grid max-h-(--radix-popover-content-available-height) w-80 max-w-[calc(100vw-1rem)] gap-3 overscroll-contain p-3.5 text-xm")}>
        <div className="flex items-center justify-between gap-2">
          <span className="font-medium">{label === "Review" ? "Reviewer" : label + " agent"}</span>
          <span className={hint}>This task only</span>
        </div>
        {agents && ready.length > 0 && <div className={fieldRow}>
          <span>Agent</span>
          <Select disabled={disabled || busy} value={selected?.id ?? ""} onValueChange={id => {
            const next = ready.find(a => a.id === id)
            if (next) choose(next)
          }}>
            <SelectTrigger aria-label={label + " agent"} className="min-w-0"><SelectValue placeholder="Choose an agent" /></SelectTrigger>
            <SelectContent>{ready.map(a => <SelectItem key={a.id} value={a.id}>{a.name}{a.offline ? " · local" : ""}</SelectItem>)}</SelectContent>
          </Select>
          {selected && reading.data?.takesModel !== false && <>
            <span>Model</span>
            <ModelPicker label={label + " model"} agent={selected.name} choices={reading.data} asking={reading.asking} complete={selected.kind === "server"} value={choice} disabled={disabled || busy} onChange={next => choose(selected, next)} />
            {!!model?.efforts.length && <>
              <span>Effort</span>
              <EffortPicker label={label + " effort"} model={model} value={choice.effort} disabled={disabled || busy} onChange={effort => choose(selected, { ...choice, effort })} />
            </>}
          </>}
        </div>}
        {looking ? <p role="status" className={hint}>Checking availability…</p>
          : stale ? <p role="status" className={hint}>{title}{names.model && " · " + names.model} is unavailable. Refresh or choose another agent or model.</p>
          : agents && !ready.length ? <p className={hint}>Sign in to an agent or start a model server, then refresh.</p>
          : selected?.offline ? <p className={hint}>Local model</p>
          : selected && <UsageLine agent={title} choices={reading.data} model={preference?.model ?? null} />}
        <ProblemNote problem={error ?? reading.problem} />
        <div className="flex flex-wrap items-center justify-between gap-1 border-t border-border pt-2">
          <div className="flex items-center gap-1.5">
            <Button size="icon-sm" type="button" variant="ghost" aria-label="Refresh agents" title="Refresh agents" disabled={disabled || busy || reading.asking}
              onClick={() => { discover(true); if (program) void read(program, "all") }}><RefreshCw aria-hidden="true" /></Button>
            <a className="rounded-sm text-xs text-muted-foreground focus-ring hover:underline" href={at("agents")}>Manage agents</a>
          </div>
          {task.active && (task.isDefault ? <span className={hint} role="status">{task.saving ? "Saving…" : "Current default"}</span> :
            <Button type="button" variant="outline" size="xs" disabled={disabled || task.saving} onClick={task.setDefault}>Set as default</Button>)}
        </div>
      </Popover.Content>
    </Popover.Portal>
  </Popover.Root>
}
