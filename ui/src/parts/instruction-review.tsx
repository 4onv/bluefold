import { CopyButton } from "@/components/ui/copy-button"

// Show the differing span in context without altering the text sent or copied.
// Work on code points so a changed emoji is never split across two elements.
export function InstructionReview({ current, candidate }: { current: string; candidate: string }) {
  const a = Array.from(current), b = Array.from(candidate)
  const size = Math.min(a.length, b.length)
  let start = 0, end = 0
  while (start < size && a[start] === b[start]) start++
  while (start + end < size && a[a.length - end - 1] === b[b.length - end - 1]) end++
  return <dl className="grid min-w-0 gap-3 border-y py-3 sm:grid-cols-2 sm:gap-5">
    {[a, b].map((values, i) => {
      const title = i ? "Candidate" : "Control"
      const text = i ? candidate : current
      const stop = values.length - end
      return <div key={title} className="min-w-0">
        <dt className="mb-1 flex min-h-6 items-center gap-1 font-medium">
          {title}{text && <CopyButton size="icon-xs" label={"Copy " + title.toLowerCase() + " instruction"} value={text} />}
        </dt>
        <dd className="max-h-40 overflow-auto whitespace-pre-wrap [overflow-wrap:anywhere]">
          {!text ? "Task only. No additional instruction." : !size || !start && !end || stop === start ? text :
            <>{values.slice(0, start).join("")}<mark className={i ? "bg-success-surface text-foreground" : "bg-destructive-soft text-foreground"}>
              {values.slice(start, stop).join("")}</mark>{values.slice(stop).join("")}</>}
        </dd>
      </div>
    })}
  </dl>
}
