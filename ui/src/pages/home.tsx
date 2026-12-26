import { ArrowRight, ChartNoAxesCombined, Layers, Radio, Upload } from "lucide-react"
import { Button } from "@/components/ui/button"
import { PageHeader } from "@/components/ui/page-header"
import { useNativeWindows } from "@/platform"
import { at } from "@/route"

export function HomePage() {
  const windows = useNativeWindows()
  return <div className="grid gap-8 py-4 lg:py-10">
    <PageHeader title={windows ? "Bluefold for Windows" : "Welcome to Bluefold"} description="Investigate your agents and improve your models in one local project." />
    <div className="grid gap-5 md:grid-cols-2">
      <section className="grid content-start gap-5 rounded-2xl border border-border bg-linear-to-br from-sky-500/5 to-blue-500/5 p-6">
        <ChartNoAxesCombined className="size-6 text-blue-600 dark:text-sky-400" />
        <div><h2 className="text-2xl font-medium">Eval</h2>
          <p className="mt-2 min-h-15 text-sm text-pretty text-muted-foreground">Trace an agent’s decisions, inspect tool failures and compare versions on the same tasks.</p></div>
        <div className="flex flex-wrap gap-2">
          <Button asChild><a href={at("eval")}>Open monitor<ArrowRight /></a></Button>
          <Button asChild variant="outline"><a href={at("import")}><Upload />Import trace</a></Button>
        </div>
        <a className="flex items-center gap-2 text-xm text-muted-foreground hover:text-foreground" href={at("live")}><Radio className="size-4" />Follow a live log</a>
      </section>
      <section className="grid content-start gap-5 rounded-2xl border border-border bg-linear-to-br from-teal-500/5 to-indigo-500/5 p-6">
        <Layers className="size-6 text-teal-700 dark:text-teal-400" />
        <div><h2 className="text-2xl font-medium">Train</h2>
          <p className="mt-2 min-h-15 text-sm text-pretty text-muted-foreground">Prepare examples, fine-tune a model and plan the next run with fixed settings or your own agent.</p></div>
        <div className="flex flex-wrap gap-2"><Button asChild><a href={at("runs")}>Open Train<ArrowRight /></a></Button>
          <Button asChild variant="outline"><a href={at("examples")}>Examples from Eval</a></Button></div>
        <a className="flex items-center gap-2 text-xm text-muted-foreground hover:text-foreground" href={at("tools")}>Browse training tools<ArrowRight className="size-4" /></a>
      </section>
    </div>
    <p className="text-sm text-pretty text-muted-foreground">Start without an account. Your data stays on this computer unless you choose an external connection. {windows && "For training and agent reviews, choose Bluefold → Restart with WSL 2 in the desktop app."}</p>
  </div>
}
