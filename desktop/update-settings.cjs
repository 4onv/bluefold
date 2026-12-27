// Register these three operations only on the release window. The address must
// match the current service, including its random port. Routes use only hashes.
function bindUpdateSettings(web, origin, updates, checkbox) {
  function trusted(frame) {
    return !web.isDestroyed() && frame && frame === web.mainFrame && !frame.detached &&
      frame.url.split("#", 1)[0] === origin + "/"
  }
  function handle(channel, action) {
    web.ipc.handle(channel, (event, ...args) => {
      if (event.sender !== web || !trusted(event.senderFrame)) throw Error("Unavailable outside Bluefold")
      return action(...args)
    })
  }
  const read = () => ({ automatic: !!updates.store.state.automatic, busy: !!updates.request })
  let last
  function sync() {
    const state = read()
    if (checkbox.checked !== state.automatic) checkbox.checked = state.automatic
    if (last && state.automatic === last.automatic && state.busy === last.busy) return state
    if (!web.isDestroyed() && trusted(web.mainFrame)) {
      web.send("bluefold:updates-changed", state)
      last = state
    }
    return state
  }
  handle("bluefold:read-updates", read)
  handle("bluefold:set-automatic", value => {
    if (typeof value !== "boolean") throw Error("Expected a boolean")
    updates.automatic(value)
    return sync()
  })
  // The normal native confirmation is still required before any download.
  handle("bluefold:check-updates", () => updates.check())
  return sync
}

module.exports = { bindUpdateSettings }
