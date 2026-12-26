import { useEffect, useState } from "react"
import { Check, Download, FileUp, FlaskConical } from "lucide-react"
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
  return <li className="flex items-start gap-2">{done ? <Check aria-label="Done:" className="mt-0.5 size-4 shrink-0 text-success" /> : <Download aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-muted-foreground" />}<span>{children}</span></li>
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
    <div className="grid gap-8">
      <PageHeader title="Train a model on your own examples" description="Give Bluefold examples of the right answer. It trains a small addition to an open model, plans better runs from the numbers, and checks at the end whether the result really is better." />
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <section className="grid gap-4 rounded-(--radius-panel) border border-border p-panel">
          <FlaskConical aria-hidden="true" className="size-5 text-muted-foreground" />
          <div>
            <h2 className="text-lg font-medium">Try the sample</h2>
            <p className="mt-1 text-sm text-pretty text-muted-foreground">220 made-up messages to a shop, each with the one team that should answer it. A very small model learns to sort them.</p>
          </div>
          {tools && !tool ? <ProblemNote problem={{ message: "No training tool runs on this computer", detail: null, link: null }}><a className="underline underline-offset-2" href={at("computers")}>Connect one with a graphics card</a></ProblemNote> : tool && (
            <ul className="grid gap-1.5 text-sm">
              <Step done={tool.installed}>{tool.installed ? `${tool.name} is installed` : `Installs ${tool.name}, about ${size(tool.needs ?? 0)}`}</Step>
              <Step done={here}>{here ? `${shortModel(sample?.model ?? null)} is here` : `Downloads ${shortModel(sample?.model ?? null)}, 272 MB`}</Step>
            </ul>
          )}
          {running ? <TaskLine task={task} onCancel={() => setId(null)} /> : <Button className="w-fit" loading={going} disabled={!tool || !sample} onClick={start}>Train on the sample</Button>}
          <ProblemNote problem={problem ?? (task?.state === "failed" ? { message: task.reason, detail: task.detail, link: task.link } : null)} />
        </section>
        <section className="grid gap-4 rounded-(--radius-panel) border border-border p-panel">
          <FileUp aria-hidden="true" className="size-5 text-muted-foreground" />
          <div>
            <h2 className="text-lg font-medium">Use your own files</h2>
            <p className="mt-1 text-sm text-pretty text-muted-foreground">One example per line, with a question and its right answer. Bluefold keeps some of them back, to test the model on questions it has never seen.</p>
          </div>
          <Button variant="outline" className="w-fit" disabled={running || false} onClick={() => run(async () => { if (!project) { await call("make_project", { name: "My project" }); onChange() } go("new") })}>Choose files</Button>
        </section>
      </div>
      <section className="grid gap-3 border-t border-border pt-6">
        <SectionHeader title="Continue from Eval" description="Choose cases you corrected in Eval and bring them into a new run. After training, check the model on a separate regression set." actions={<Button variant="outline" asChild><a href={at("examples")}>Training examples</a></Button>} />
      </section>
      <section className="grid gap-3 border-t border-border pt-6">
        <SectionHeader title="Plan the next run" description="Once a run finishes, open Improve to use a fixed plan or to let your own agent suggest settings. You control what it sees, how many runs to try and when to stop." actions={<Button variant="outline" asChild><a href={at("agents")}>Connect an agent</a></Button>} />
      </section>
    </div>
  )
}
