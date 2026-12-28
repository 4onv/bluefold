import { progressLabel } from "@/parts/reading-tools"
import { usePreferences } from "@/parts/preferences"
import { Activity, lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from "react"
import { Bookmark, BookmarkCheck, Bot, ExternalLink, ListPlus, Search, X } from "lucide-react"
import { call, useAction, useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { toast } from "@/components/ui/toast"
import { AgentFields, useTaskAgent } from "@/parts/agent-switcher"
import { ago, count } from "@/lib/words"
import { Citation, FOR_YOU, PostReader, Reader, ResearchNotice, Topics, type Paper, type Post, type ReadingList, type Saved, type SavedPost } from "@/parts/research"
import type { ResearchLaunch } from "@/parts/assistance"
import { ChangePlan } from "@/parts/change-plan"
import type { Trace } from "@/parts/trace"
import { at, go, useRoute } from "@/route"
import type { StudyRequest } from "@/parts/deep-research"
import type { StudySource } from "@/parts/research-report"
import { ProblemNote } from "@/parts/state"
import { useNativeWindows } from "@/platform"

const DeepResearch = lazy(() => import("@/parts/deep-research"))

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

export default function ResearchPage({ project, intent }: { project: string | null; intent?: ResearchLaunch }) {
  const last = useRef<ResearchLaunch | undefined>(undefined)
  const [proposal, setProposal] = useState<Saved>()
  const trace = useCall<Trace>(project && proposal && intent?.caseId ? "trace" : null, { project, id: intent?.caseId })
  const windows = useNativeWindows()
  const { data, reload, problem } = useCall<Saved[]>("paper_library")
  const saved = data ?? []
  const byId = new Map(saved.map(row => [row.id, row]))
  const mine = (paper: Paper) => byId.get(paper.id) ?? saved.find(row => same(row.id, paper.id))
  const { data: posts = [], reload: reloadPosts, problem: postsProblem } = useCall<SavedPost[]>("saved_posts")
  const mineToo = (post: Post) => posts.find(row => row.id === post.id)
  const { data: latest, reload: reloadLatest, problem: listProblem } = useCall<ReadingList>("reading_list")
  const topics = latest?.topics ?? []
  const { prefs } = usePreferences()
  const [tab, setTab] = useState<string>(prefs.researchTab)
  const [studying, setStudying] = useState(tab === "deep")
  const [request, setRequest] = useState<StudyRequest>()
  const [page, detail, reportId] = useRoute()
  const searchField = useRef<HTMLInputElement>(null)
  const [query, setQuery] = useState("")
  const [goal, setGoal] = useState("")
  const [guidedProject, setGuidedProject] = useState<string | null>()
  const enabled = !windows && guidedProject === project
  // Discover stays mounted while a paper, study or another workspace is open.
  const task = useTaskAgent(project ?? undefined)
  const { active: agent, ask, reset: resetAgent } = task
  const [results, setResults] = useState<Paper[]>()
  const [review, setReview] = useState<Paper[]>()
  const [searched, setSearched] = useState("")
  const [libraryTopic, setLibraryTopic] = useState("")
  const [filter, setFilter] = useState("")
  const [unread, setUnread] = useState(false)
  const [topic, setTopic] = useState("")
  const [kind, setKind] = useState("all")
  const [length, setLength] = useState(STEP)
  const [opened, setOpened] = useState<Paper | Post>()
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
  // A paper without a topic is only shown when it is close to the library.
  const forYou = topic === FOR_YOU
  const everything = [...kind === "blogs" ? [] : latest?.papers ?? [], ...kind === "papers" ? [] : latest?.posts ?? []]
  const feed = forYou ? everything.filter(row => row.near && !("ref" in row ? mine(row) : mineToo(row))).sort((a, b) => b.near!.score - a.near!.score)
    : everything.filter(row => topic ? row.topics.includes(topic) : row.topics.length).sort((a, b) => b.published.localeCompare(a.published))
  const terms = searched.toLowerCase().split(/\s+/).filter(Boolean)
  const matches = results && !needsLookup(searched) ? latest?.posts.filter(p => terms.every(word => [p.title, p.summary, p.source].join(" ").toLowerCase().includes(word))) ?? [] : []
  const visible = [...saved, ...posts].sort((a, b) => b.savedAt.localeCompare(a.savedAt))
    .filter(p => (!unread || !p.read) && (!libraryTopic || p.topics.includes(libraryTopic)) && [p.title, p.source, ...("ref" in p ? [...p.authors, p.abstract] : [p.summary]), p.id, p.notes].join(" ").toLowerCase().includes(filter.trim().toLowerCase()))

  useEffect(() => {
    if (!intent || intent === last.current || action.going || opened || (intent.paperId && !data)) return
    last.current = intent
    resetAgent()
    setProposal(undefined)
    if (intent.paperId) {
      const item = data?.find(p => p.id === intent.paperId)
      if (item) { setOpened(item); return }
    }
    const deep = prefs.researchTab === "deep"
    setTab(deep ? "deep" : "discover")
    if (deep) setStudying(true)
    setGuidedProject(intent.guided ? project : undefined)
    setQuery(intent.keywords)
    setGoal(intent.question)
    setResults(undefined)
    setReview(undefined)
    action.clear()
  }, [intent, action.going, action.clear, opened, data, project, prefs.researchTab, resetAgent])

  function study(next: StudyRequest) {
    setRequest(next)
    setStudying(true)
    setTab("deep")
    setProposal(undefined)
    window.scrollTo(0, 0)
  }

  useEffect(() => {
    if (page !== "research" || detail !== "report" || !reportId || opened) return
    study({ reportId })
    // Consume the link once. Back from a paper or a tab switch must not reopen the report.
    location.replace(at("research"))
  }, [page, detail, reportId, opened])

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
  function changed() {
    reload()
    reloadPosts()
    reloadLatest() // what is close to the library depends on what is in it
  }
  async function save(rows: Paper[]) {
    await call("save_papers", { refs: rows.map(p => p.ref) })
    changed()
    toast.success(rows.length === 1 ? "Saved to library" : `Saved ${rows.length} papers`)
  }
  async function savePost(post: Post) {
    await call("save_post", { id: post.id })
    changed()
    toast.success("Saved to library")
  }
  function refresh() {
    run("Reading the blogs and today’s papers…", async () => {
      await call("refresh_reading_list")
      reloadLatest()
    })
  }
  function open(row: Paper | Post) {
    height.current = window.scrollY
    setOpened(!("ref" in row) || byId.get(row.id) || row.guide ? row : mine(row) ?? row)
  }
  function list(rows: (Paper | Post | ReadingList["papers"][number])[]) {
    const library = tab === "library"
    return <ul className="divide-y divide-border">
      {rows.map(p => {
        const paper = "ref" in p ? p : undefined, post = "ref" in p ? undefined : p
        const item = paper && mine(paper), kept = post && mineToo(post)
        const done = kept || item && (!paper?.guide || item.ref === paper.ref)
        const more = "votes" in p ? [p.votes ? count(p.votes, "vote") : "", about(p.topics)] : library && item ? [about(item.topics)] : []
        const state = item ? [item.read ? "Read" : "Unread", item.hasPdf && (item.page > 1 ? `PDF, page ${item.page}` : "PDF"), item.hasText && "Offline text", item.guide && "Reading guide", item.notes && "Notes"]
          : kept ? [kept.read ? "Read" : "Unread", kept.hasPage && "Offline page", kept.notes && "Notes"] : []
        return <li key={paper?.ref ?? p.id} className="flex min-w-0 items-start gap-3 py-3">
          <button className="group grid min-w-0 flex-1 gap-1 rounded-sm text-left focus-ring" disabled={action.going} onClick={() => open(p)}>
            <span className="text-section leading-5 font-semibold tracking-[-0.01em] [overflow-wrap:anywhere] group-hover:underline">{p.title}</span>
            {paper ? <Citation paper={paper} short more={more.filter(Boolean)} />
              : post && <span className="text-xs leading-5 text-muted-foreground">{[post.published, post.source, about(post.topics)].filter(Boolean).join(" · ")}</span>}
            <span className="mt-0.5 line-clamp-2 text-sm leading-[1.55] text-foreground/80 [overflow-wrap:anywhere]">{paper ? paper.guide?.why ?? paper.abstract : post?.summary}</span>
            {library && <span className="mt-1 text-xs text-muted-foreground">{[...state, progressLabel((item || kept)?.readingPlace)].filter(Boolean).join(" · ")}</span>}
            {!library && !results && forYou && "near" in p && p.near && <span className="mt-1 text-xs text-muted-foreground [overflow-wrap:anywhere]">Similar to “{p.near.title}”</span>}
          </button>
          {item && project && intent?.caseId && <Button variant="outline" size="sm" onClick={() => setProposal(item)}>Use in plan</Button>}
          {(paper || kept && kept.summary.trim().length >= 12) && <Button size="icon-sm" variant="ghost" title="Add to study"
            aria-label={"Add to study · " + p.title} disabled={action.going}
            onClick={() => run("Adding source…", async () => {
              const source = await call<StudySource>("research_source", { ref: paper?.ref ?? "post:" + p.id })
              study({ source, from: library ? "Library" : "Discover" })
            })}><ListPlus /></Button>}
          {!library && <span className="flex shrink-0">
            {post && <Button variant="ghost" size="icon-sm" asChild><a href={post.url} target="_blank" rel="noreferrer" title="Open the original" aria-label={`Open the original of ${post.title}`}><ExternalLink /></a></Button>}
            {done ? <span className="grid size-control-sm shrink-0 place-items-center text-muted-foreground" title="Saved"><BookmarkCheck className="size-4" aria-label="Saved" /></span>
              : <Button variant="ghost" size="icon-sm" disabled={action.going} title={item ? "Save guide" : "Save to library"} aria-label={`Save ${p.title}`} onClick={() => run("Saving…", () => paper ? save([paper]) : savePost(p as Post))}><Bookmark /></Button>}
          </span>}
        </li>
      })}
    </ul>
  }
  return <>
  {opened && ("ref" in opened ? <Reader key={opened.ref} project={project} paper={opened} saved={byId.get(opened.id)} refresh={changed} save={save} back={() => setOpened(undefined)} />
    : <PostReader key={opened.id} post={opened} saved={mineToo(opened)} refresh={changed} save={savePost} back={() => setOpened(undefined)} />)}
  <Activity mode={opened ? "hidden" : "visible"}>
  <Tabs value={tab} onValueChange={next => { setTab(next); if (next === "deep") setStudying(true); action.clear() }} className="mx-auto min-w-0 max-w-workspace gap-5">
    <PageHeader title="Research" className="items-center" actions={<>
      <TabsList variant="segmented" aria-label="Research">
        <TabsTrigger value="discover">Discover</TabsTrigger>
        <TabsTrigger value="deep">Deep research</TabsTrigger>
        <TabsTrigger value="library">Library · {saved.length + posts.length}</TabsTrigger>
      </TabsList>
      {intent && <Button variant="ghost" size="sm" asChild><a href={intent.back}>Return to {intent.back.startsWith("#/home") ? "Home" : "cycle"}</a></Button>}
    </>} />
    {tab !== "deep" && intent?.caseId && <p className="text-xs leading-5 text-muted-foreground">Save a paper, then choose Use in plan to cite it. Private case data stays out of the search.</p>}
    {tab !== "deep" && intent?.question && !enabled && <p className="text-xm text-muted-foreground">{intent.question}</p>}
    <ProblemNote problem={trace.problem} />
    {proposal && trace.data && project && (trace.data.changeKind
      ? <p className="text-xm">This case has a plan. <a className="underline" href={at("eval", trace.data.id, "plan")}>Edit the plan</a> to choose a saved paper.</p>
      : <ChangePlan project={project} trace={trace.data} close={() => setProposal(undefined)} reload={() => go("eval", trace.data!.id)}
          suggestion={{ kind: "prompt", note: proposal.guide?.experiment ?? "", target: "", metric: "correctness", paper: { id: proposal.id, title: proposal.title } }} />)}
    <ProblemNote problem={problem ?? postsProblem} />
    <TabsContent value="discover" className="grid min-w-0 gap-5">
      <form className="grid min-w-0 gap-2" onSubmit={e => { e.preventDefault(); if (text && !action.going && (!enabled || agent)) search() }}>
        <div className="flex flex-wrap justify-between gap-2">
          <Input ref={searchField} type="search" size="sm" className="min-w-40 flex-1 max-sm:basis-full" autoComplete="off" aria-label="Paper search" aria-describedby="paper-search-help" maxLength={180}
            placeholder="Keywords, arXiv ID or link" value={query} disabled={action.going} onChange={e => setQuery(e.target.value)} />
          {!windows && <div className="flex min-w-0 max-w-full items-center gap-1">
            {enabled && <AgentFields label="Research" task={task} disabled={action.going} />}
            <Button type="button" size={enabled ? "icon-sm" : "sm"} variant="ghost" aria-pressed={enabled} aria-label="Use agent"
              title={enabled ? "Turn off agent reviews" : "Use agent"} disabled={action.going}
              onClick={() => { resetAgent(); setGuidedProject(enabled ? undefined : project) }}>
              {enabled ? <X aria-hidden="true" /> : <><Bot aria-hidden="true" />Use agent</>}
            </Button>
          </div>}
          <Button type="submit" size="sm" disabled={!text || action.going || enabled && !agent}>
            <Search aria-hidden="true" />{guided ? lookup ? "Find & review" : "Search & review" : lookup ? "Look up" : "Search"}
          </Button>
        </div>
        <p id="paper-search-help" className="text-xs leading-5 text-muted-foreground">Search sends {lookup ? "only the paper ID" : "keywords"} to arXiv, or to Hugging Face Papers if unavailable. {windows && "Use WSL 2 for agent reviews."}</p>
        {enabled && <div className="grid min-w-0 gap-3 border-y border-border py-4 text-xm">
          <ResearchNotice local={agent?.local} />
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
          <p className="text-xs text-muted-foreground">Check the keywords before searching. Your agent can suggest a test for up to four papers.</p>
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
        <Topics topics={topics} value={topic} onChange={next => { setTopic(next); setLength(STEP) }} forYou />
        {!feed.length && <p className="text-xm text-muted-foreground">{!forYou ? "Nothing on this topic yet." : saved.length + posts.length ? "Nothing new is close to your library yet." : "Save papers and posts that interest you. New ones close to them then appear here. The comparison runs on this computer."}</p>}
        {list(feed.slice(0, length))}
        {feed.length > length && <Button size="sm" variant="outline" className="justify-self-center" onClick={() => setLength(length + STEP)}>Show more</Button>}
      </section> : !action.going && <>
        <section className="min-w-0">
          <SectionHeader inlineDescription title="Starting points" description="Choose a paper to fill in its arXiv ID." />
          <ul className="@container mt-2">
            {examples.map(([title, id, reason]) => <li key={id}>
              <button className="group flex w-full items-center gap-3 rounded-sm py-2.5 text-left focus-ring hover:bg-control-hover" onClick={() => { setQuery(id); setGoal(""); action.clear(); searchField.current?.focus() }}>
                <span className="grid min-w-0 flex-1 gap-y-0.5 text-xm @[36rem]:grid-cols-[16rem_minmax(0,1fr)]"><span className="font-medium group-hover:underline">{title}</span><span className="text-muted-foreground">{reason}</span></span>
                <span className="text-xs text-muted-foreground tabular-nums">{id}</span>
              </button>
            </li>)}
          </ul>
        </section>
        <SectionHeader className="border-t border-border pt-4" title="Latest papers and posts" description={`Fetch public feeds from Hugging Face and ${latest.blogs} blogs without sending search terms or notes.`}
          actions={<Button size="sm" variant="outline" onClick={refresh}>Load latest</Button>} />
      </>)}
      {results && <>
        <div className="flex flex-wrap items-center justify-between gap-2 text-xm text-muted-foreground">
          <span className="[overflow-wrap:anywhere]">{results.length} {results.length === 1 ? "result" : "results"} for “{searched}”</span>
          <Button size="xs" variant="ghost" disabled={action.going} onClick={() => { setResults(undefined); setReview(undefined); action.clear(); setGoal(""); setQuery(""); resetAgent() }}>Clear results</Button>
        </div>
        {!results.length && <p className="text-sm">No matches. Try fewer keywords or paste an arXiv ID.</p>}
        {review && !picks.length && <p className="text-xm text-muted-foreground">Your agent found no strong match. The original results are below.</p>}
        {!!picks.length && <section className="min-w-0">
          <SectionHeader title="Agent picks" description="Based on abstracts. Open a paper to see the suggested experiment."
            actions={missing.length ? <Button size="sm" variant="outline" disabled={action.going} onClick={() => run("Saving picks…", () => save(missing))}>Save picks</Button> : undefined} />
          {list(picks)}
        </section>}
        {!!other.length && <section className="min-w-0">
          <SectionHeader title={picks.length ? "Other results" : "Search results"} description="Newest first" />
          {list(other)}
        </section>}
        {!!matches.length && <section className="min-w-0">
          <SectionHeader title="Blog posts" description="From the list you loaded" />
          {list(matches)}
        </section>}
      </>}
    </TabsContent>
    {studying && <TabsContent value="deep" forceMount className="min-w-0 data-[state=inactive]:hidden">
      <Activity mode={tab === "deep" ? "visible" : "hidden"}>
        <Suspense fallback={<p role="status" className="text-xm text-muted-foreground">Opening research…</p>}>
          <DeepResearch key={JSON.stringify([project, intent?.caseId, intent?.question, intent?.keywords])} project={project} caseId={intent?.caseId}
            request={request} consumed={() => setRequest(undefined)}
            openPaper={paper => { height.current = window.scrollY; setOpened(paper) }}
            question={intent?.question ?? ""} keywords={intent?.keywords ?? ""} papers={saved} refresh={changed} />
        </Suspense>
      </Activity>
    </TabsContent>}
    <TabsContent value="library" className="grid min-w-0 gap-3">
      <ProblemNote problem={action.problem} />
      {!saved.length && !posts.length && data && <div className="grid justify-items-start gap-2 border-t border-border pt-5">
        <SectionHeader title="Nothing saved" description="Save papers and posts from Discover. All projects on this computer share your library." />
        <Button variant="link" onClick={() => setTab("discover")}>Find papers and posts</Button>
      </div>}
      {saved.length + posts.length > 0 && <>
        <div className="flex flex-wrap items-center gap-3">
          <Input size="sm" type="search" aria-label="Search library" className="min-w-40 flex-1" value={filter} onChange={e => setFilter(e.target.value)} placeholder="Search titles, authors, summaries and notes" />
          <label className="flex items-center gap-2 text-xm"><input type="checkbox" checked={unread} onChange={e => setUnread(e.target.checked)} />Unread only</label>
        </div>
        <Topics topics={topics} value={libraryTopic} onChange={setLibraryTopic} />
        {!visible.length && <p className="text-xm text-muted-foreground">Nothing in the library matches your filters.</p>}
      </>}
      {list(visible)}
    </TabsContent>
  </Tabs>
  </Activity>
  </>
}
