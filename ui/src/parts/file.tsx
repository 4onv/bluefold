import { useNativeWindows } from "@/platform"
import { useState, type ReactNode } from "react"
import { Upload } from "lucide-react"
import { call, upload } from "@/api"
import { Button } from "@/components/ui/button"
import { Dropzone, DropzoneDescription, DropzoneHeader, DropzoneTitle, DropzoneTrigger } from "@/components/ui/dropzone"
import { Input } from "@/components/ui/input"
import { cn } from "@/lib/utils"

export type Picked = { path: string; name: string }

/** One file: dropped, chosen, or read where it is by its path. A dropped file is copied into the project, because a browser does not say where it was. */
export function FilePick({ project, title, text, label, accept, going, chosen, small, onPick }: {
  project: string; title: ReactNode; text: ReactNode; label: string; accept?: string; going: boolean; chosen?: ReactNode; small?: boolean; onPick: (file: () => Promise<Picked>) => void
}) {
  return (
    <div className="grid min-w-0 content-start gap-2">
      <Dropzone disabled={going} accept={accept} inputLabel={label} onFiles={([file]) => onPick(() => upload(project, file))} className={chosen ? "min-h-0 flex-row justify-between gap-3 px-4 py-3 text-left" : small ? "min-h-36 gap-3 p-4" : ""}>
        {chosen ? <><span className="flex min-w-0 items-center gap-2 text-sm">{chosen}</span><DropzoneTrigger size="sm" loading={going}>Change</DropzoneTrigger></> : (
          <>
            {!small && <Upload aria-hidden="true" className="size-5 text-muted-foreground" />}
            <DropzoneHeader><DropzoneTitle>{going ? "Reading" : title}</DropzoneTitle><DropzoneDescription className={cn("max-w-md text-pretty", small && "text-xs")}>{text}</DropzoneDescription></DropzoneHeader>
            <DropzoneTrigger size={small ? "sm" : "default"} loading={going}>Choose a file</DropzoneTrigger>
          </>
        )}
      </Dropzone>
      <FilePath label={label} going={going} onPick={onPick} />
    </div>
  )
}

export function FilePath({ label, going, onPick }: {
  label: string; going: boolean; onPick: (file: () => Promise<Picked>) => void
}) {
  const windows = useNativeWindows()
  const [typing, setTyping] = useState(false)
  const [path, setPath] = useState("")
  return typing ? (
    <form className="flex min-w-0 flex-1 basis-52 gap-2" onSubmit={e => { e.preventDefault(); const p = path.trim(); if (p && !going) onPick(() => call<Picked>("find_file", { path: p })) }}>
      <Input autoFocus disabled={going} aria-label={`${label}, as a path`} autoComplete="off" spellCheck={false} value={path} onChange={e => setPath(e.target.value)} placeholder={windows ? "C:\\Results\\scores.csv" : "~/data/examples.jsonl"} />
      <Button type="submit" variant="outline" className="h-field" disabled={!path.trim() || going}>Read</Button>
    </form>
  ) : <button type="button" disabled={going} className="w-fit rounded-sm text-xs text-muted-foreground underline underline-offset-2 focus-ring hover:text-foreground" onClick={() => setTyping(true)}>Type its path instead</button>
}
