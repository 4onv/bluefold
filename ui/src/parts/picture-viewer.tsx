import { useLayoutEffect, useRef, useState } from "react"
import { Maximize, X, ZoomIn } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogClose, DialogContent, DialogTitle } from "@/components/ui/dialog"

/** Use the decoded picture without moving its place in the text or requesting its URL again. */
function PictureCanvas({ image, zoom, vector, long }: { image: HTMLImageElement; zoom: boolean; vector: boolean; long: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const { naturalWidth: w, naturalHeight: h } = image
  const ratio = w / h
  // Rasterize vector charts at a higher resolution for zoom, with the same
  // bitmap limits as screenshots. Raster images already have fixed detail.
  const scale = Math.min(vector ? 4 : 1, 8192 / Math.max(w, h), Math.sqrt(16_000_000 / (w * h)))
  useLayoutEffect(() => {
    const surface = canvas.current!
    surface.getContext("2d")?.drawImage(image, 0, 0, surface.width, surface.height)
  }, [image, scale])
  useLayoutEffect(() => {
    const viewport = canvas.current!.parentElement!
    viewport.scrollLeft = (viewport.scrollWidth - viewport.clientWidth) / 2
    viewport.scrollTop = long ? 0 : (viewport.scrollHeight - viewport.clientHeight) / 2
  }, [zoom, long])
  // A double-sized preview can still be a thin strip for a long screenshot.
  // Show at least its original width up to the viewport, starting at the top.
  const fit = `min(100cqw, ${ratio * 100}cqh)`
  const enlarged = long ? `max(2 * ${fit}, min(100cqw, ${w}px))` : `calc(2 * ${fit})`
  return <canvas ref={canvas} width={Math.max(1, Math.round(w * scale))} height={Math.max(1, Math.round(h * scale))}
    role="img" aria-label={image.alt || "Image"} style={{ width: zoom ? enlarged : fit }} />
}

export function Picture({ image, vector = false, long = false, close }: { image: HTMLImageElement; vector?: boolean; long?: boolean; close: () => void }) {
  const [zoom, setZoom] = useState(false)
  return <Dialog open onOpenChange={open => { if (!open) close() }}>
    <DialogContent showCloseButton={false} aria-describedby={undefined}
      className="h-[calc(100dvh-2rem)] w-[calc(100vw-2rem)] grid-rows-[auto_minmax(0,1fr)] gap-0 overflow-hidden p-0 sm:max-w-none">
      <div className="flex min-w-0 items-center gap-2 border-b px-3 py-2">
        <DialogTitle className="mr-auto truncate text-sm">{image.alt || "Image"}</DialogTitle>
        <Button variant="ghost" size="sm" onClick={() => setZoom(!zoom)}>{zoom ? <><Maximize />Fit image</> : <><ZoomIn />Zoom in</>}</Button>
        <DialogClose asChild><Button variant="ghost" size="icon-sm" aria-label="Close image"><X /></Button></DialogClose>
      </div>
      <div tabIndex={0} className="reading-image-view focus-ring-inset">
        <PictureCanvas image={image} zoom={zoom} vector={vector} long={long} />
      </div>
    </DialogContent>
  </Dialog>
}
