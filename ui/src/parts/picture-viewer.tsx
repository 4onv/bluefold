import { useLayoutEffect, useRef, useState } from "react"
import { Maximize, X, ZoomIn, ZoomOut } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogClose, DialogContent, DialogTitle } from "@/components/ui/dialog"

const steps = [1, 2, 3, 4, 6, 8]

/** Reuse the decoded picture without moving it or requesting its URL again. */
export function Picture({ image, vector = false, long = image.naturalHeight > image.naturalWidth * 1.5, close }: {
  image: HTMLImageElement; vector?: boolean; long?: boolean; close: () => void
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const drag = useRef<{ x: number; y: number } | null>(null)
  const center = useRef({ x: .5, y: .5 })
  const [step, setStep] = useState(0)
  const { naturalWidth: w, naturalHeight: h } = image
  // Give vector charts more detail, but bound the bitmap independently of zoom.
  const scale = Math.min(vector ? 4 : 1, 8192 / Math.max(w, h), Math.sqrt(16_000_000 / (w * h)))
  useLayoutEffect(() => {
    const surface = canvas.current!
    surface.getContext("2d")?.drawImage(image, 0, 0, surface.width, surface.height)
  }, [image, scale])

  function zoom(next: number) {
    if (next === step || next < 0 || next >= steps.length) return
    const view = canvas.current!.parentElement!
    // Keep the same part of the figure in view after panning. Start long
    // screenshots at the top the first time they are enlarged.
    center.current = {
      x: (view.scrollLeft + view.clientWidth / 2) / view.scrollWidth,
      y: !step && long ? 0 : (view.scrollTop + view.clientHeight / 2) / view.scrollHeight,
    }
    setStep(next)
  }
  useLayoutEffect(() => {
    const view = canvas.current!.parentElement!
    view.scrollLeft = view.scrollWidth * center.current.x - view.clientWidth / 2
    view.scrollTop = view.scrollHeight * center.current.y - view.clientHeight / 2
  }, [step])

  const fit = `min(100cqw, ${w / h * 100}cqh)`
  const enlarged = long ? `max(2 * ${fit}, min(100cqw, ${w}px))` : `(2 * ${fit})`
  const width = step ? `calc(${steps[step] / 2} * ${enlarged})` : fit
  return <Dialog open onOpenChange={open => { if (!open) close() }}>
    <DialogContent showCloseButton={false} aria-describedby={undefined}
      onKeyDown={event => {
        if (event.altKey || event.nativeEvent.isComposing) return
        if (event.key === "+" || event.key === "=") zoom(step + 1)
        else if (event.key === "-") zoom(step - 1)
        else if (event.key === "0") zoom(0)
        else return
        event.preventDefault()
        event.stopPropagation()
      }}
      className="h-[calc(100dvh-2rem)] w-[calc(100vw-2rem)] grid-rows-[auto_minmax(0,1fr)] gap-0 overflow-hidden p-0 sm:max-w-none">
      <div className="flex min-w-0 items-center gap-1 border-b px-3 py-2">
        <DialogTitle className="mr-auto truncate text-sm">{image.alt || "Image"}</DialogTitle>
        <Button variant="ghost" size="icon-sm" aria-label="Zoom out" title="Zoom out (−)" disabled={!step} onClick={() => zoom(step - 1)}><ZoomOut /></Button>
        <Button variant="ghost" size="icon-sm" aria-label="Zoom in" title="Zoom in (+)" disabled={step === steps.length - 1} onClick={() => zoom(step + 1)}><ZoomIn /></Button>
        <Button variant="ghost" size="icon-sm" aria-label="Fit image" title="Fit image (0)" disabled={!step} onClick={() => zoom(0)}><Maximize /></Button>
        <DialogClose asChild><Button variant="ghost" size="icon-sm" aria-label="Close image" title="Close (Esc)"><X /></Button></DialogClose>
      </div>
      <div tabIndex={0} className="reading-image-view focus-ring-inset"
        onPointerDown={event => {
          if (!step || event.button !== 0 || event.pointerType !== "mouse" || event.target !== canvas.current) return
          const view = event.currentTarget
          view.setPointerCapture(event.pointerId)
          drag.current = { x: event.clientX + view.scrollLeft, y: event.clientY + view.scrollTop }
        }}
        onPointerMove={event => {
          if (!drag.current || !event.currentTarget.hasPointerCapture(event.pointerId)) return
          event.currentTarget.scrollTo(drag.current.x - event.clientX, drag.current.y - event.clientY)
        }}
        onLostPointerCapture={() => { drag.current = null }}>
        <canvas ref={canvas} width={Math.max(1, Math.round(w * scale))} height={Math.max(1, Math.round(h * scale))}
          className={step ? "cursor-grab active:cursor-grabbing" : undefined}
          role="img" aria-label={image.alt || "Image"} style={{ width }} />
      </div>
    </DialogContent>
  </Dialog>
}
