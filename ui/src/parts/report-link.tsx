import { BookOpen } from "lucide-react"
import { at } from "@/route"

/** The local report ID is the only research metadata carried by a project. */
export function ReportLink({ id }: { id: string }) {
  return <a href={at("research", "report", id)} className="inline-flex w-fit items-center gap-1.5 rounded-sm text-xm underline underline-offset-2 focus-ring">
    <BookOpen className="size-3.5" />Open research report
  </a>
}
