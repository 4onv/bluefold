import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from "react"
import { ArrowLeft, BookOpen, ExternalLink, NotebookPen, Trash2 } from "lucide-react"
import { call, useAction, useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { AgentFields, useAgentChoice } from "@/parts/agent-switcher"
import { Textarea } from "@/components/ui/textarea"
import { toast } from "@/components/ui/toast"
import { ProblemNote } from "@/parts/state"
import { useNativeWindows } from "@/platform"

type Guide = { agent: string; model: string | null; why: string; evidence: string; experiment: string; limitation: string }
export type Paper = {
  id: string; title: string; authors: string[]; abstract: string; published: string; source: string; ref: string; guide?: Guide
}
type Own = { id: string; notes: string; read: boolean; revision: number; savedAt: string }
export type Saved = Paper & Own & { hasText: boolean; hasPdf: boolean; page: number; topics: string[] }
export type Topic = { id: string; name: string }
export type Post = { id: string; url: string; title: string; source: string; published: string; summary: string; topics: string[]; near?: Near }
export type SavedPost = Post & Own & { hasPage: boolean }
/** The saved paper or post that a new one is closest to. */
type Near = { title: string; score: number } | null
export type ReadingList = { topics: Topic[]; blogs: number; updatedAt: string | null; failed: string[]; papers: (Paper & { votes: number; topics: string[]; near: Near })[]; posts: Post[] }
type Section = { heading: string; paragraphs: string[] }

// PDF.js and Defuddle are large, so they are only loaded when something is opened. After an update of Bluefold, a window that is still open asks for a file that is gone.
const Pdf = lazy<typeof import("@/parts/pdf").default>(() => import("@/parts/pdf").catch(() => ({
  default: ({ lead }) => <div className="flex items-center gap-1 px-3 py-1.5 text-xm">{lead}<span role="alert" className="shrink-0">Reload the window to read this paper.</span></div>,
})))
const Article = lazy<typeof import("@/parts/post").default>(() => import("@/parts/post").catch(() => ({ default: () => <p role="alert" className="text-xm">Reload the window to read this post.</p> })))

export function AgentChoice({ disabled }: { disabled: boolean }) {
  const { active } = useAgentChoice()
  return <div className="grid gap-2">
    <AgentFields label="Research" disabled={disabled} />
    <p className="text-xs leading-5 text-muted-foreground">
      {active?.local ? "Uses a local model." : "Uses your own agent sign-in. Your provider may charge for usage."} A review shares the topic, titles, IDs, dates and abstracts. Your notes, project files and full articles are excluded.
    </p>
  </div>
}

export function Citation({ paper, short = false, more = [] }: { paper: Paper; short?: boolean; more?: string[] }) {
  const names = short && paper.authors.length > 2 ? paper.authors[0] + " et al." : paper.authors.join(", ")
  return <span className="block text-xs leading-5 text-muted-foreground [overflow-wrap:anywhere]">
    {paper.published} · {names} · arXiv {paper.id}{paper.source !== "arXiv" && " via " + paper.source}{more.map(text => " · " + text)}
  </span>
}

/** Not a topic: what is close to the library. */
export const FOR_YOU = "for-you"

/** The six topics. The empty one stands for all of them. */
export function Topics({ topics, value, onChange, forYou = false }: { topics: Topic[]; value: string; onChange: (id: string) => void; forYou?: boolean }) {
  return <div role="group" aria-label="Topic" className="-ml-1.5 flex flex-wrap gap-x-0.5 gap-y-1">
    {[{ id: "", name: "All topics" }, ...forYou ? [{ id: FOR_YOU, name: "For you" }] : [], ...topics].map(({ id, name }) =>
      <Button key={id} type="button" size="xs" variant="ghost" aria-pressed={value === id} className="not-aria-pressed:text-muted-foreground" onClick={() => onChange(id)}>{name}</Button>)}
  </div>
}

function StudyGuide({ guide }: { guide: Guide }) {
  return <section className="grid gap-3 border-y border-border py-5 text-sm leading-6">
    <h2 className="font-semibold">Reading guide <span className="ml-1 text-xs font-normal text-muted-foreground">{guide.agent}{guide.model && " · " + guide.model} · Based on the abstract</span></h2>
    <p>{guide.why}</p>
    <blockquote className="border-l-2 border-border pl-4 text-muted-foreground">“{guide.evidence}”</blockquote>
    <div><h3 className="font-medium">Experiment to try</h3><p>{guide.experiment}</p></div>
    <div><h3 className="font-medium">What to verify</h3><p>{guide.limitation}</p></div>
    <p className="text-xs text-muted-foreground">Bluefold checked that the excerpt occurs in the abstract. The agent’s interpretation and proposed experiment need independent verification.</p>
  </section>
}

function ReadingCopy({ id }: { id: string }) {
  const { data, problem } = useCall<Section[]>("read_paper", { id })
  const start = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    if (data) start.current?.scrollIntoView({ block: "start" })
  }, [data])
  return <section className="grid gap-5 border-t border-border pt-5">
    <h2 ref={start} className="text-lg font-semibold">Reading copy</h2>
    <ProblemNote problem={problem} />
    {!data && !problem && <p>Opening text…</p>}
    {data && <>
      <p className="text-xm text-muted-foreground">Offline text from arXiv HTML. Check the PDF for figures, tables and mathematical notation.</p>
      <details className="text-xm">
        <summary className="cursor-pointer font-medium">Contents</summary>
        <ol className="mt-2 grid gap-1.5">
          {data.map((section, i) => <li key={i}><button className="text-left hover:underline" onClick={() => document.getElementById("paper-section-" + i)?.scrollIntoView()}>{section.heading || "Section " + (i + 1)}</button></li>)}
        </ol>
      </details>
      {data.map((section, i) => <section key={i} id={"paper-section-" + i} className="grid gap-3">
        <h3 className="text-base font-semibold">{section.heading}</h3>
        {section.paragraphs.map((paragraph, j) => <p className="text-[15px] leading-7" key={j}>{paragraph}</p>)}
      </section>)}
      <Button size="sm" variant="ghost" onClick={() => window.scrollTo(0, 0)}>Back to top</Button>
    </>}
  </section>
}

/** The notes on a saved paper or post, and the question before something is lost. */
function useNotes({ kind, saved, work, refresh, leave, dropped, contents }: {
  kind: "paper" | "post"; saved?: Own; work: ReturnType<typeof useAction>; refresh: () => void; leave: () => void; dropped: () => void; contents: string
}) {
  const [notes, setNotes] = useState(saved?.notes ?? "")
  const [read, setRead] = useState(saved?.read ?? false)
  const [confirm, setConfirm] = useState<"leave" | "delete" | null>(null)
  const changed = !!saved && (saved.notes !== notes || saved.read !== read)
  return {
    leave: () => changed ? setConfirm("leave") : leave(),
    bin: saved && <Button size="icon-sm" variant="ghost" disabled={work.going} aria-label="Remove from library" title="Remove from library" onClick={() => setConfirm("delete")}><Trash2 /></Button>,
    fields: (more?: ReactNode) => saved && <section className="grid gap-2 border-t border-border pt-4">
      <div className="flex items-center justify-between text-xm">
        <label htmlFor="reading-notes" className="font-medium">Private notes</label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={read} onChange={e => setRead(e.target.checked)} />Mark as read</label>
      </div>
      <Textarea id="reading-notes" maxLength={20000} value={notes} onChange={e => setNotes(e.target.value)} placeholder="What would you test in your project?" />
      <div className="flex flex-wrap items-center justify-between gap-2">
        {more ?? <span />}
        <Button size="sm" disabled={!changed || work.going} onClick={() => void work.run(async () => {
          await call("update_" + kind, { id: saved.id, revision: saved.revision, read, notes })
          refresh()
          toast.success("Reading progress saved")
        })}>Save notes</Button>
      </div>
    </section>,
    asking: <Dialog open={confirm !== null} onOpenChange={yes => { if (!yes) setConfirm(null) }}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{confirm === "delete" ? `Remove this ${kind}?` : "Discard unsaved notes?"}</DialogTitle>
          <DialogDescription>{confirm === "delete" ? `${contents} will be removed from this computer.` : "Your last saved notes and reading status will remain in the library."}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button size="sm" variant="outline" onClick={() => setConfirm(null)}>Cancel</Button>
          <Button size="sm" variant="destructive" onClick={() => {
            const remove = confirm === "delete"
            setConfirm(null)
            if (!remove || !saved) return leave()
            void work.run(async () => {
              await call("remove_" + kind, { id: saved.id, revision: saved.revision })
              refresh()
              dropped()
            })
          }}>{confirm === "delete" ? "Remove" : "Discard"}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>,
  }
}

const panel = "grid w-80 shrink-0 content-start gap-5 overflow-y-auto border-l border-border bg-background p-4 [overflow-wrap:anywhere] max-lg:absolute max-lg:inset-y-0 max-lg:right-0 max-lg:z-20 max-lg:max-w-full max-lg:shadow-dialog"
const pane = "flex h-[calc(100dvh-var(--bar-height))] min-w-0 flex-col"

export function Reader({ paper, saved, back, refresh, save }: {
  paper: Paper; saved?: Saved; back: () => void; refresh: () => void; save: (papers: Paper[]) => Promise<void>
}) {
  const windows = useNativeWindows()
  const [reading, setReading] = useState(false)
  const [details, setDetails] = useState(!!paper.guide && paper.ref !== saved?.ref) // a new guide is worth a look
  const [fetching, setFetching] = useState(false)
  const place = useRef(saved?.page ?? 1)
  const { active: agent, ask } = useAgentChoice()
  const [generated, setGenerated] = useState<Paper>()
  const [choosing, setChoosing] = useState(false)
  const [noGuide, setNoGuide] = useState(false)
  const work = useAction()
  const shown = generated ?? (paper.guide ? paper : saved ?? paper)
  const needsSave = !saved || shown.guide && shown.ref !== saved.ref
  const target = encodeURIComponent(paper.id)
  const id = saved?.id
  const pdf = !!saved?.hasPdf

  // Remember the page a moment after it stops changing, and at once when the paper is closed.
  const keep = useRef<ReturnType<typeof setTimeout>>(undefined)
  const kept = useRef(place.current)
  const store = useRef(async () => {})
  store.current = async () => {
    clearTimeout(keep.current)
    if (!id || kept.current === place.current) return
    kept.current = place.current
    await call("keep_place", { id, page: place.current }).catch(() => {})
  }
  useEffect(() => () => void store.current(), [])
  function turned(page: number) {
    place.current = page
    clearTimeout(keep.current)
    keep.current = setTimeout(() => void store.current(), 1000)
  }
  const { leave, bin, fields, asking } = useNotes({
    kind: "paper", saved, work, refresh, contents: "The saved abstract, guide, notes and any downloaded text or PDF",
    leave: () => {
      if (pdf) void store.current().then(refresh)
      back()
    },
    dropped: () => {
      kept.current = place.current // no page to remember any more
      back()
    },
  })
  const leaving = <Button variant="ghost" size="sm" disabled={work.going && !fetching} onClick={leave}><ArrowLeft />Back</Button>
  const links = <>
    <Button variant="ghost" size="sm" asChild><a href={"https://arxiv.org/abs/" + target} rel="noreferrer" target="_blank">arXiv<ExternalLink /></a></Button>
    <Button variant="ghost" size="sm" asChild><a href={"https://arxiv.org/pdf/" + target} rel="noreferrer" target="_blank">Original PDF<ExternalLink /></a></Button>
    {needsSave && <Button size="sm" variant="outline" disabled={work.going} onClick={() => void work.run(() => save([shown]))}>{saved ? "Save guide" : "Save to library"}</Button>}
    {bin}
  </>
  const top = <>
    <header className="grid gap-2">
      <h1 className={pdf ? "text-base leading-6 font-semibold" : "text-[22px] leading-7 font-semibold tracking-tight"}>{paper.title}</h1>
      <Citation paper={paper} />
    </header>
    {pdf ? <div className="-ml-2.5 flex flex-wrap items-center gap-1">{links}</div> : <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
      <Button loading={fetching} disabled={work.going && !fetching} onClick={() => void work.run(async () => {
        setFetching(true)
        try {
          if (!saved) await save([shown])
          await call("download_pdf", { id: id ?? paper.id })
          refresh()
        } finally { setFetching(false) }
      })}><BookOpen />Read PDF</Button>
      <p role="status" className="text-xs leading-5 text-muted-foreground">{fetching ? "Downloading the PDF from arXiv…" : `${saved ? "Downloads" : "Saves the paper and downloads"} the PDF from arXiv once. After that it opens offline.`}</p>
    </div>}
    <ProblemNote problem={work.problem} />
    {work.going && !fetching && <p role="status" className="text-xm text-muted-foreground">Working…</p>}
  </>
  const about = <>
    {shown.guide && <StudyGuide guide={shown.guide} />}
    <section className="grid gap-2">
      <h2 className="text-sm font-semibold">Abstract</h2>
      <p className={pdf ? "text-sm leading-6" : "text-[15px] leading-7"}>{paper.abstract}</p>
    </section>
    {!windows && !shown.guide && <details className="text-xm" onToggle={e => {
      setChoosing(e.currentTarget.open)
      if (e.currentTarget.open) setNoGuide(false)
    }}>
      <summary className="cursor-pointer font-medium">Create a reading guide with my agent</summary>
      <div className="mt-3 grid justify-items-start gap-2">
        {choosing && <AgentChoice disabled={work.going} />}
        <Button size="sm" disabled={!agent || work.going} onClick={() => void work.run(async () => {
          const [guide] = await ask<Paper[]>("recommend_papers", { refs: [paper.ref], topic: "Practical applications to agent evaluation and model post-training" })
          setGenerated(guide)
          setNoGuide(!guide)
          if (guide) window.scrollTo(0, 0)
        })}>Review abstract</Button>
        {noGuide && <p>No relevant application found in this abstract.</p>}
      </div>
    </details>}
  </>
  const own = fields(saved?.hasText && !pdf && <Button size="sm" variant="ghost" onClick={() => setReading(!reading)}>{reading ? "Close text" : "Read offline text"}</Button>)

  if (pdf) return <div data-pane="full" className={pane}>
    <Suspense fallback={<div className="flex items-center gap-3 px-3 py-1.5 text-xm text-muted-foreground">{leaving}<span role="status">Opening the paper…</span></div>}>
      <Pdf url={`/papers/${encodeURIComponent(saved.id)}.pdf`} title={paper.title} page={place.current} onPage={turned}
        lead={<>{leaving}<span className="min-w-0 truncate text-xm font-medium" title={paper.title}>{paper.title}</span></>}
        actions={<Button variant="ghost" size="sm" aria-pressed={details} onClick={() => setDetails(!details)}><NotebookPen />Notes</Button>}>
        {details && <aside aria-label="Notes and abstract" className={panel}>{top}{own}{about}</aside>}
      </Pdf>
    </Suspense>
    {asking}
  </div>
  return <article className="mx-auto grid min-w-0 max-w-[72ch] gap-5 [overflow-wrap:anywhere]">
    <div className="flex flex-wrap items-center justify-between gap-2">
      {leaving}
      <div className="flex flex-wrap items-center gap-2">{links}</div>
    </div>
    {top}
    {about}
    {own}
    {saved && reading && <ReadingCopy id={saved.id} />}
    {asking}
  </article>
}

/** A blog post in the window. The page is downloaded once, and a saved post stays on this computer. */
export function PostReader({ post, saved, back, refresh, save }: {
  post: Post; saved?: SavedPost; back: () => void; refresh: () => void; save: (post: Post) => Promise<void>
}) {
  const [page, setPage] = useState<string>()
  const [details, setDetails] = useState(false)
  const loading = useAction()
  const work = useAction()
  const load = () => void loading.run(async () => setPage((await call<{ html: string }>("read_post", { id: post.id })).html))
  const scroller = useRef<HTMLDivElement>(null)
  useEffect(() => { // the page of one post: another one gets a new reader
    scroller.current?.focus({ preventScroll: true }) // so that the keys scroll it, as in a paper
    load()
  }, [])
  const { leave, bin, fields, asking } = useNotes({ kind: "post", saved, work, refresh, leave: back, dropped: back, contents: "Your notes and the saved page with its pictures" })
  return <div data-pane="full" className={pane}>
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border px-3 py-1.5">
      <div className="flex min-w-40 flex-1 items-center gap-1">
        <Button variant="ghost" size="sm" disabled={work.going} onClick={leave}><ArrowLeft />Back</Button>
        <span className="min-w-0 truncate text-xm font-medium" title={post.title}>{post.title}</span>
      </div>
      <div className="flex items-center gap-1">
        <Button variant="ghost" size="sm" asChild><a href={post.url} target="_blank" rel="noreferrer">Original<ExternalLink /></a></Button>
        {saved ? <Button variant="ghost" size="sm" aria-pressed={details} onClick={() => setDetails(!details)}><NotebookPen />Notes</Button>
          : <Button variant="outline" size="sm" disabled={work.going} onClick={() => void work.run(() => save(post))}>Save to library</Button>}
      </div>
    </div>
    <div className="relative flex min-h-0 flex-1">
      <div ref={scroller} tabIndex={0} role="region" aria-label={post.title} className="min-w-0 flex-1 overflow-y-auto outline-hidden focus-visible:inset-ring focus-visible:inset-ring-ring/50">
        <article className="mx-auto grid max-w-[68ch] grid-cols-1 gap-6 px-5 pt-8 pb-20">
          <header className="grid gap-2 [overflow-wrap:anywhere]">
            <h1 className="text-2xl font-semibold tracking-tight text-balance">{post.title}</h1>
            <p className="text-xm text-muted-foreground">{post.published} · {post.source}</p>
          </header>
          {!details && <ProblemNote problem={work.problem} />}
          <ProblemNote problem={loading.problem}><button type="button" className="rounded-sm underline underline-offset-2 focus-ring" onClick={load}>Try again</button></ProblemNote>
          {loading.going && <p role="status" className="text-xm text-muted-foreground">Opening the post…</p>}
          {page && <Suspense><Article html={page} id={post.id} url={post.url} failed={<p className="text-sm">Bluefold found no article in this page. Use Original to read it in the browser.</p>} /></Suspense>}
        </article>
      </div>
      {saved && details && <aside aria-label="Notes" className={panel}>
        <div className="flex items-start justify-between gap-2"><h2 className="text-base leading-6 font-semibold">{post.title}</h2>{bin}</div>
        <ProblemNote problem={work.problem} />
        {fields()}
      </aside>}
    </div>
    {asking}
  </div>
}
