import { useEffect, useState } from "react"
import { Check, Download } from "lucide-react"
import { call, ended, useAction, useCall, useTask, type Model, type Settings, type Tool } from "@/api"
import { Button } from "@/components/ui/button"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { shortModel, size } from "@/lib/words"
import { ProblemNote, TaskLine } from "@/parts/state"
import { at, go } from "@/route"

type Sample = { files: Record<"train" | "practice" | "test", string>; system: string; settings: Partial<Settings>; model: string; revision: string }

/** The tool to start with: one that is here already, otherwise the one that needs less space. */
export const firstTool = (tools: Tool[] | undefined) => tools?.filter(t => t.runs.sft?.canRun).sort((a, b) => Number(b.installed) - Number(a.installed) || (a.needs ?? 0) - (b.needs ?? 0))[0]

function Step({ done, children }: { done: boolean; children: React.ReactNode }) {
  return <li className="flex items-start gap-2">{done ? <Check aria-label="Done:" className="mt-0.5 size-3.5 shrink-0" /> : <Download aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />}<span>{children}</span></li>
}

export function StartPage({ project, onChange }: { project: string | null; onChange: () => void }) {
  const { data: sample } = useCall<Sample>("sample")
  const { data: tools } = useCall<Tool[]>("tools")
  const { data: models } = useCall<Model[]>("models")
  const { going, problem, run } = useAction()
  const [id, setId] = useState<string | null>(null)
  const { data: task } = useTask<{ run: string }>(id)
  const tool = firstTool(tools)
  const here = models?.some(m => m.name === sample?.model && m.revision === sample?.revision) ?? false
  const running = task && !ended(task.state)
  const made = task?.state === "done" ? task.result?.run : undefined
  useEffect(() => { if (made) { onChange(); go("runs", made) } }, [made])

  const start = () => run(async () => {
    const folder = project ?? (await call<{ folder: string }>("make_project", { name: `Sample ${new Date().toLocaleDateString("en-CA")}` })).folder
    const { id } = await call<{ id: string }>("begin", { project: folder, tool: tool!.id, ...sample })
    setId(id)
    onChange()
  })

  return (
    <div className="mx-auto grid w-full min-w-0 max-w-3xl gap-5">
      <PageHeader title="Train a model" description="Fine-tune an open model and test it on held-out examples." />
      <SectionHeader className="border-t border-border pt-5" title="Use your own files"
        description="Add one question and answer per line. Bluefold reserves some examples for testing."
        actions={<Button disabled={!!running} onClick={() => run(async () => {
          if (!project) { await call("make_project", { name: "My project" }); onChange() }
          go("new")
        })}>Choose files</Button>} />
      <SectionHeader className="border-t border-border pt-5" title="Continue from Eval"
        description="Train on corrected answers. Keep regression cases separate."
        actions={<Button variant="ghost" asChild><a href={at("examples")}>Training examples</a></Button>} />
      <section className="grid min-w-0 gap-3 border-t border-border pt-5">
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-3">
          <div className="grid min-w-0 flex-1 basis-60 gap-2">
            <SectionHeader title="Try the sample" description="Teach a small model to route 220 sample messages to the right support team." />
            {tools && !tool ? <ProblemNote problem={{ message: "No training tool runs on this computer", detail: null, link: null }}><a className="underline underline-offset-2" href={at("computers")}>Connect one with a graphics card</a></ProblemNote> : tool && (
              <ul className="grid gap-1 text-xm text-muted-foreground">
                <Step done={tool.installed}>{tool.installed ? `${tool.name} is installed` : `Installs ${tool.name}, about ${size(tool.needs ?? 0)}`}</Step>
                <Step done={here}>{here ? `${shortModel(sample?.model ?? null)} is here` : `Downloads ${shortModel(sample?.model ?? null)}, 272 MB`}</Step>
              </ul>
            )}
          </div>
          {!running && <Button variant="outline" loading={going} disabled={!tool || !sample} onClick={start}>Train on the sample</Button>}
        </div>
        {running && <TaskLine task={task} onCancel={() => setId(null)} />}
        <ProblemNote problem={problem ?? (task?.state === "failed" ? { message: task.reason, detail: task.detail, link: task.link } : null)} />
      </section>
      <SectionHeader className="border-t border-border pt-5" title="Plan the next run"
        description="After a run, open Improve to use a fixed plan or ask your agent for settings. You control what it sees and when training stops."
        actions={<Button variant="ghost" asChild><a href={at("agents")}>Connect an agent</a></Button>} />
    </div>
  )
}
