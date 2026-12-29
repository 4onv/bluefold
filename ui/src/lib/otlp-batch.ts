export type TraceChoice = { text: string; steps: number; errors: number }

// Keep batches in memory. The existing preview and import endpoints validate one
// complete trace each. Scope and resource attributes are unused by those readers.
export function splitOTLP(text: string): TraceChoice[] | undefined {
  let data
  try { data = JSON.parse(text) } catch { return } // JSONL follows the standard import path.
  if (!Array.isArray(data?.resourceSpans)) return
  type Span = { traceId: string; status?: { code?: number | string } }
  const groups = new Map<string, Span[]>()
  let count = 0, unsafe = false
  for (const resource of data.resourceSpans) {
    if (!Array.isArray(resource?.scopeSpans)) throw Error("Check the OTLP scopeSpans arrays.")
    for (const scope of resource.scopeSpans) {
      if (!Array.isArray(scope?.spans)) throw Error("Check the OTLP spans arrays.")
      for (const span of scope.spans) {
        if (++count > 5000) throw Error("Choose a file with at most 5,000 spans in total.")
        if (typeof span?.traceId !== "string" || !/^[0-9a-f]{32}$/i.test(span.traceId) || /^0+$/.test(span.traceId)) {
          throw Error("The OTLP file needs a valid traceId for each span.")
        }
        for (const value of [span.startTimeUnixNano, span.endTimeUnixNano]) {
          if (typeof value === "number" && !Number.isSafeInteger(value)) unsafe = true
        }
        const id = span.traceId.toLowerCase()
        if (!groups.has(id)) groups.set(id, [])
        if (groups.size > 100) throw Error("Choose an OTLP export with up to 100 traces.")
        groups.get(id)!.push(span)
      }
    }
  }
  if (groups.size < 2) return
  if (unsafe) throw Error("Export nanosecond timestamps as strings to keep their precision when splitting traces.")
  return [...groups.values()].map(spans => ({
    text: JSON.stringify({ resourceSpans: [{ scopeSpans: [{ spans }] }] }),
    steps: spans.length,
    errors: spans.filter(s => [2, "2", "ERROR", "STATUS_CODE_ERROR"].includes(s.status?.code ?? "")).length,
  }))
}
