import { usePreferences } from "@/parts/preferences"
import { useEffect, useLayoutEffect, useRef, useState } from "react"
import { Bookmark, BookmarkCheck, Bot, ChevronRight, Search } from "lucide-react"
import { call, useAction, useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { toast } from "@/components/ui/toast"
import { useAgentChoice } from "@/parts/agent-switcher"
import { ago, count } from "@/lib/words"
import { AgentChoice, Citation, PostRow, Reader, Topics, type Paper, type Post, type ReadingList, type Saved } from "@/parts/research"
import type { ResearchLaunch } from "@/parts/assistance"
import { ChangePlan } from "@/parts/change-plan"
import type { Trace } from "@/parts/trace"
import { at, go } from "@/route"
import { ProblemNote } from "@/parts/state"
import { useNativeWindows } from "@/platform"

const examples = [
  ["τ-bench", "2406.12045", "Tool use and repeated trials"],
  ["AI Agents That Matter", "2407.01502", "Accuracy and cost"],
  ["Direct Preference Optimization", "2305.18290", "Training on preference pairs"],
]
const STEP = 30
/** Hugging Face gives an ID without a version, which stands for every version of the paper. */
const base = (id: string) => id.replace(/v\d+$/, "")
const same = (a: string, b: string) => a === b || base(a) === b || a === base(b)
const needsLookup = (text: string) => /^(?:[a-z]+:\/\/|arxiv:|www\.|arxiv\.org\/|\d{4}\.\d+)/i.test(text.trim())

export function ResearchPage({ project, intent }: { project: string | null; intent?: ResearchLaunch }) {
  const last = useRef<ResearchLaunch | undefined>(undefined)
  const [proposal, setProposal] = useState<Saved>()
  const trace = useCall<Trace>(project && proposal && intent?.caseId ? "trace" : null, { project, id: intent?.caseId })
  const windows = useNativeWindows()
  const { data, reload, problem } = useCall<Saved[]>("paper_library")
  const saved = data ?? []
  const byId = new Map(saved.map(row => [row.id, row]))
  const mine = (paper: Paper) => byId.get(paper.id) ?? saved.find(row => same(row.id, paper.id))
  const { data: latest, reload: reloadLatest, problem: listProblem } = useCall<ReadingList>("reading_list")
  const topics = latest?.topics ?? []
  const { prefs } = usePreferences()
  const [tab, setTab] = useState<string>(prefs.researchTab)
  const [query, setQuery] = useState("")
  const [goal, setGoal] = useState("")
  const [enabled, setEnabled] = useState(false)
  const { active: agent, ask } = useAgentChoice()
  const [results, setResults] = useState<Paper[]>()
  const [review, setReview] = useState<Paper[]>()
  const [searched, setSearched] = useState("")
  const [filter, setFilter] = useState("")
  const [unread, setUnread] = useState(false)
  const [topic, setTopic] = useState("")
  const [kind, setKind] = useState("all")
  const [length, setLength] = useState(STEP)
  const [opened, setOpened] = useState<Paper>()
  const height = useRef(0)
  const [step, setStep] = useState("")
  const action = useAction()
  const guided = enabled && !!agent
  const lookup = needsLookup(query)
  const text = query.trim()
  const picks = review ?? []
  const other = results?.filter(p => !picks.some(r => r.id === p.id)) ?? []
  const missing = picks.filter(p => byId.get(p.id)?.ref !== p.ref)
  const about = (ids: string[]) => topics.filter(t => ids.includes(t.id)).map(t => t.name).join(", ")
  const feed = [...kind === "blogs" ? [] : latest?.papers ?? [], ...kind === "papers" ? [] : latest?.posts ?? []]
    .filter(row => !topic || row.topics.includes(topic)).sort((a, b) => b.published.localeCompare(a.published))
  const terms = searched.toLowerCase().split(/\s+/).filter(Boolean)
  const posts = results && !needsLookup(searched) ? latest?.posts.filter(p => terms.every(word => [p.title, p.summary, p.source].join(" ").toLowerCase().includes(word))) ?? [] : []
  const visible = saved.filter(p => (!unread || !p.read) && (!topic || p.topics.includes(topic)) && [p.title, ...p.authors, p.id, p.notes].join(" ").toLowerCase().includes(filter.trim().toLowerCase()))

  useEffect(() => {
    if (!intent || intent === last.current || action.going || opened || (intent.paperId && !data)) return
    last.current = intent
    setProposal(undefined)
    if (intent.paperId) {
      const item = data?.find(p => p.id === intent.paperId)
      if (item) { setOpened(item); return }
    }
    setTab("discover")
    setEnabled(!!intent.guided && !windows)
    setQuery(intent.keywords)
    setGoal(intent.question)
    setResults(undefined)
    setReview(undefined)
    action.clear()
  }, [intent, action.going, action.clear, opened, data, windows])

  // The list is where it was when a paper is closed again.
  useLayoutEffect(() => { window.scrollTo(0, opened ? 0 : height.current) }, [opened])

  function run(label: string, work: () => Promise<void>) {
    setStep(label)
    void action.run(work)
  }
  function search() {
    run(lookup ? "Looking up this paper…" : "Searching recent papers…", async () => {
      setResults(undefined)
      setReview(undefined)
      const rows = lookup ? [await call<Paper>("lookup_paper", { identifier: text.replace(/^(?:www\.)?arxiv\.org\//i, "https://arxiv.org/") })] : await call<Paper[]>("search_papers", { query: text })
      setResults(rows)
      setSearched(text)
      if (!rows.length || !guided) return
      setStep("Reviewing abstracts with your agent…")
      setReview(await ask<Paper[]>("recommend_papers", {
        topic: goal.trim() || (lookup ? "Practical uses in agent evaluation and post-training" : text),
        refs: rows.map(p => p.ref),
      }))
    })
  }
  async function save(rows: Paper[]) {
    await call("save_papers", { refs: rows.map(p => p.ref) })
    reload()
    toast.success(rows.length === 1 ? "Saved to library" : `Saved ${rows.length} papers`)
  }
  function refresh() {
    run("Reading the blogs and today’s papers…", async () => {
      await call("refresh_reading_list")
      reloadLatest()
    })
  }
  function open(paper: Paper) {
    height.current = window.scrollY
    setOpened(byId.get(paper.id) || paper.guide ? paper : mine(paper) ?? paper)
  }
  function list(rows: (Paper | Post | ReadingList["papers"][number])[]) {
    return <ul className="divide-y divide-border">
      {rows.map(p => {
        if (!("ref" in p)) return <PostRow key={p.url} post={p} topics={about(p.topics)} />
        const item = mine(p)
        const done = item && (!p.guide || item.ref === p.ref)
        const more = "votes" in p ? [p.votes ? count(p.votes, "vote") : "", about(p.topics)] : tab === "library" && item ? [about(item.topics)] : []
        return <li key={p.ref} className="flex min-w-0 items-start gap-3 py-4">
          <button className="group grid min-w-0 flex-1 gap-1 rounded-sm text-left focus-ring" disabled={action.going} onClick={() => open(p)}>
            <span className="text-sm leading-5 font-medium [overflow-wrap:anywhere] group-hover:underline">{p.title}</span>
            <Citation paper={p} short more={more.filter(Boolean)} />
            <span className="line-clamp-2 text-xm leading-5 text-muted-foreground [overflow-wrap:anywhere]">{p.guide?.why ?? p.abstract}</span>
            {tab === "library" && item && <span className="mt-1 text-xs text-muted-foreground">{[item.read ? "Read" : "Unread", item.hasPdf && (item.page > 1 ? `PDF, page ${item.page}` : "PDF"), item.hasText && !item.hasPdf && "Offline text", item.guide && "Reading guide", item.notes && "Notes"].filter(Boolean).join(" · ")}</span>}
          </button>
          {item && project && intent?.caseId && <Button variant="outline" size="sm" onClick={() => setProposal(item)}>Use in plan</Button>}
          {tab === "library" ? <ChevronRight className="mt-1 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
            : done ? <span className="grid size-control-sm shrink-0 place-items-center text-muted-foreground" title="Saved"><BookmarkCheck className="size-4" aria-label="Saved" /></span>
            : <Button variant="ghost" size="icon-sm" disabled={action.going} title={item ? "Save guide" : "Save to library"} aria-label={`Save ${p.title}`} onClick={() => run("Saving…", () => save([p]))}><Bookmark /></Button>}
        </li>
      })}
    </ul>
  }
  if (opened) return <Reader key={opened.ref} paper={opened} saved={byId.get(opened.id)} refresh={reload} save={save} back={() => setOpened(undefined)} />
  return <div className="mx-auto grid min-w-0 max-w-3xl gap-4">
    <PageHeader title="Research" actions={intent && <Button variant="outline" size="sm" asChild><a href={intent.back}>Return to {intent.back.startsWith("#/home") ? "Home" : "cycle"}</a></Button>} />
    {intent?.caseId && <p className="text-xs leading-5 text-muted-foreground">Save a paper, then choose Use in plan to attach its citation to the working case. No private case data goes to the index.</p>}
    {intent?.question && !enabled && <p className="text-xm text-muted-foreground">{intent.question}</p>}
    <ProblemNote problem={trace.problem} />
    {proposal && trace.data && project && (trace.data.changeKind
      ? <p className="text-xm">This case has a plan. <a className="underline" href={at("eval", trace.data.id, "plan")}>Edit the plan</a> to choose a saved paper.</p>
      : <ChangePlan project={project} trace={trace.data} close={() => setProposal(undefined)} reload={() => go("eval", trace.data!.id)}
          suggestion={{ kind: "prompt", note: proposal.guide?.experiment ?? "", target: "", metric: "correctness", paper: { id: proposal.id, title: proposal.title } }} />)}
    <ProblemNote problem={problem} />
    <Tabs value={tab} onValueChange={next => { setTab(next); action.clear() }} className="min-w-0 gap-5">
      <TabsList variant="line">
        <TabsTrigger value="discover">Discover</TabsTrigger>
        <TabsTrigger value="library">Library · {saved.length}</TabsTrigger>
      </TabsList>
      <TabsContent value="discover" className="grid min-w-0 gap-5">
        <form className="grid min-w-0 gap-3" onSubmit={e => { e.preventDefault(); if (text && !action.going && (!enabled || agent)) search() }}>
          <div className="flex flex-wrap gap-2">
            <Input type="search" size="sm" className="min-w-40 flex-1" autoComplete="off" aria-label="Paper search" maxLength={180}
              placeholder="Keywords, arXiv ID or link" value={query} disabled={action.going} onChange={e => setQuery(e.target.value)} />
            {!windows && <Button type="button" size="sm" variant="ghost" aria-pressed={enabled} disabled={action.going} onClick={() => setEnabled(!enabled)}>
              <Bot aria-hidden="true" />Use agent
            </Button>}
            <Button type="submit" size="sm" disabled={!text || action.going || enabled && !agent}>
              <Search aria-hidden="true" />{guided ? lookup ? "Find & review" : "Search & review" : lookup ? "Look up" : "Search"}
            </Button>
          </div>
          <p className="text-xs leading-5 text-muted-foreground">{lookup ? "Only the arXiv ID goes to the index." : "Search terms go to arXiv."} Hugging Face Papers is the fallback if arXiv is unavailable. {windows && "Use WSL 2 for agent reviews."}</p>
          {enabled && <div className="grid min-w-0 gap-3 border-y border-border py-4 text-xm">
            <AgentChoice disabled={action.going} />
            <label htmlFor="research-goal" className="text-xm font-medium">Research question <span className="font-normal text-muted-foreground">· Optional, shared with your agent</span></label>
            <div className="flex flex-wrap gap-2">
              <Input size="sm" id="research-goal" className="min-w-44 flex-1" maxLength={500} value={goal} disabled={action.going}
                placeholder="What change could improve task success at a fixed cost?" onChange={e => setGoal(e.target.value)} />
              <Button size="sm" type="button" variant="outline" disabled={action.going || !agent || !goal.trim()} onClick={() => run("Asking for keywords…", async () => {
                const keywords = await ask<string>("paper_query", { topic: goal.trim() })
                setQuery(keywords)
                toast.success("Check the keywords before searching")
              })}>Suggest keywords</Button>
            </div>
            <p className="text-xs text-muted-foreground">Review suggested keywords before searching. The agent can select up to four papers and propose a test for each.</p>
          </div>}
        </form>
        {action.going && <p className="text-xm text-muted-foreground" role="status">{step}</p>}
        <ProblemNote problem={action.problem ?? listProblem} />
        {!results && latest && (latest.updatedAt ? <section className="grid min-w-0 gap-3">
          <SectionHeader title="Latest papers and posts" actions={<SegmentedControl aria-label="Show" value={kind} onValueChange={next => { setKind(next); setLength(STEP) }}>
            <SegmentedControlItem value="all">All</SegmentedControlItem>
            <SegmentedControlItem value="papers">Papers</SegmentedControlItem>
            <SegmentedControlItem value="blogs">Blogs</SegmentedControlItem>
          </SegmentedControl>} description={<span className="text-xs">
            Updated {ago(latest.updatedAt)} · <button type="button" className="rounded-sm underline underline-offset-2 focus-ring disabled:no-underline" disabled={action.going} onClick={refresh}>Refresh</button>
            {latest.failed.length > 0 && <span className="block">No answer from {latest.failed.join(", ")}. Earlier entries stay in the list.</span>}
          </span>} />
          <Topics topics={topics} value={topic} onChange={next => { setTopic(next); setLength(STEP) }} />
          {!feed.length && <p className="text-xm text-muted-foreground">Nothing on this topic yet.</p>}
          {list(feed.slice(0, length))}
          {feed.length > length && <Button size="sm" variant="outline" className="justify-self-center" onClick={() => setLength(length + STEP)}>Show more</Button>}
        </section> : !action.going && <>
          <section className="grid justify-items-start gap-3">
            <SectionHeader title="Latest papers and posts" description={`Popular papers from Hugging Face and posts from ${latest.blogs} AI lab and engineering blogs, sorted by topic. Loading reads their public feeds. It sends no search terms or notes.`} />
            <Button size="sm" variant="outline" onClick={refresh}>Load latest</Button>
          </section>
          <section className="min-w-0 border-t border-border pt-4">
            <SectionHeader title="Starting points" description="Select a reference to fill in its arXiv ID." />
            <ul className="mt-2 divide-y divide-border">
              {examples.map(([title, id, reason]) => <li key={id}>
                <button className="group flex w-full items-center gap-3 rounded-sm py-3 text-left focus-ring" onClick={() => { setQuery(id); setGoal(""); action.clear() }}>
                  <span className="min-w-0 flex-1 text-xm"><span className="font-medium group-hover:underline">{title}</span><span className="mt-0.5 block text-muted-foreground">{reason}</span></span>
                  <span className="text-xs text-muted-foreground">{id}</span><ChevronRight className="size-3.5 text-muted-foreground" />
                </button>
              </li>)}
            </ul>
          </section>
        </>)}
        {results && <>
          <div className="flex flex-wrap items-center justify-between gap-2 text-xm text-muted-foreground">
            <span className="[overflow-wrap:anywhere]">{results.length} {results.length === 1 ? "result" : "results"} for “{searched}”</span>
            <Button size="xs" variant="ghost" disabled={action.going} onClick={() => { setResults(undefined); setReview(undefined); action.clear(); setGoal(""); setQuery("") }}>Clear results</Button>
          </div>
          {!results.length && <p className="text-sm">No matches. Try fewer keywords or paste an arXiv ID.</p>}
          {review && !picks.length && <p className="text-xm text-muted-foreground">Your agent found no strong match. The original results are below.</p>}
          {!!picks.length && <section className="min-w-0">
            <SectionHeader title="Agent picks" description="Based on abstracts. Open a paper for evidence, a suggested experiment and limitations."
              actions={missing.length ? <Button size="sm" variant="outline" disabled={action.going} onClick={() => run("Saving picks…", () => save(missing))}>Save picks</Button> : undefined} />
            {list(picks)}
          </section>}
          {!!other.length && <section className="min-w-0">
            <SectionHeader title={picks.length ? "Other results" : "Search results"} description="Newest first" />
            {list(other)}
          </section>}
          {!!posts.length && <section className="min-w-0">
            <SectionHeader title="Blog posts" description="From the list you loaded" />
            {list(posts)}
          </section>}
        </>}
      </TabsContent>
      <TabsContent value="library" className="grid min-w-0 gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <Input size="sm" type="search" aria-label="Search library" className="min-w-40 flex-1" value={filter} onChange={e => setFilter(e.target.value)} placeholder="Find a title, author, ID or note" />
          <label className="flex items-center gap-2 text-xm"><input type="checkbox" checked={unread} onChange={e => setUnread(e.target.checked)} />Unread only</label>
        </div>
        {!saved.length && data && <div className="grid justify-items-start gap-2 border-t border-border pt-5">
          <SectionHeader title="No papers saved" description="Save papers from Discover to read them offline and keep notes. This library is shared across your projects on this computer." />
          <Button variant="link" onClick={() => setTab("discover")}>Find papers</Button>
        </div>}
        {saved.length > 0 && <Topics topics={topics} value={topic} onChange={setTopic} />}
        {saved.length > 0 && !visible.length && <p className="text-xm text-muted-foreground">No saved papers match your filters.</p>}
        {list(visible)}
      </TabsContent>
    </Tabs>
  </div>
}
