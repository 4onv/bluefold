import { Activity, ExternalLink, FolderOpen, FolderPlus, GitCompareArrows } from "lucide-react"
import { Button } from "@/components/ui/button"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { at } from "@/route"

export function WindowsTraining() {
  const desktop = navigator.userAgent.includes("BluefoldDesktop/")
  return (
    <section className="grid justify-items-start gap-2 border-t border-border pt-6">
      <SectionHeader title="Train with WSL 2" description="Training, model downloads and agent planning require a Linux or macOS backend. On Windows, you can run Bluefold inside Windows Subsystem for Linux (WSL 2)." />
      {desktop && <p className="text-sm">With WSL 2 set up, choose <strong>Bluefold → Restart with WSL 2</strong> in the app menu.</p>}
      <a href="https://github.com/bluefold-ai/bluefold/blob/main/docs/desktop.md#windows" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded-sm text-sm underline underline-offset-2 focus-ring">Windows setup guide<ExternalLink aria-hidden="true" className="size-3.5" /></a>
    </section>
  )
}

export function WindowsStart({ ready, page, onProject }: { ready: boolean; page: string; onProject: (kind: "new" | "open") => void }) {
  const prepare = page === "prepare", compare = page === "compare"
  return (
    <div className="grid gap-8">
      <PageHeader title={prepare ? "Prepare data" : compare ? "Compare results" : "Bluefold for Windows"} description={prepare ? "Create or open a project for your training, practice and test files." : compare ? "Create or open a project to save your comparisons on this computer." : "Prepare data, compare answers from two evaluations, watch training logs as they change, and keep runs in a local project."} />
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <section className="grid gap-4 rounded-(--radius-panel) border border-border p-panel">
          <GitCompareArrows aria-hidden="true" className="size-5 text-muted-foreground" />
          <SectionHeader title={ready ? "Compare results" : "Choose a project"} description={ready ? "Open two result files to see which answers changed and how the scores compare." : "Keep data files, comparisons and saved runs together in one folder."} />
          <div className="flex flex-wrap gap-2">
            {ready ? <>
              <Button asChild><a href={at("compare")}>Compare results</a></Button>
              <Button asChild variant="outline"><a href={at("prepare")}>Prepare data</a></Button>
            </> : <>
              <Button onClick={() => onProject("new")}><FolderPlus aria-hidden="true" />New project</Button>
              <Button variant="outline" onClick={() => onProject("open")}><FolderOpen aria-hidden="true" />Open a folder</Button>
            </>}
          </div>
        </section>
        <section className="grid gap-4 rounded-(--radius-panel) border border-border p-panel">
          <Activity aria-hidden="true" className="size-5 text-muted-foreground" />
          <SectionHeader title="Watch training" description="Open a log file or folder to follow loss, learning rate and other metrics. You can do this without a project." />
          <Button asChild variant="outline" className="w-fit"><a href={at("watch")}>Watch logs</a></Button>
        </section>
      </div>
      <WindowsTraining />
    </div>
  )
}
