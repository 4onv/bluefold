// Update checks and installation stay in the main process. The web page has
// no release URL input or access to installer paths or signed packages.
const fs = require("node:fs")
const path = require("node:path")
const crypto = require("node:crypto")
const feed = require("./update-feed.cjs")
const { runtime } = require("./update-runtime.json")
const day = 24 * 60 * 60 * 1000

function chooseFile(manifest, platform = process.platform, arch = process.arch, image = process.env.APPIMAGE) {
  const { version, files } = manifest
  let name
  if (manifest.runtime === runtime) name = "bluefold-" + version + "-py3-none-any.whl"
  else {
    if (manifest.runtime < runtime) throw Error("This update requires an older desktop runtime.")
    const suffix = {
      darwin: "mac-" + arch + ".dmg",
      win32: "win-" + arch + ".exe",
      linux: "linux-" + arch + (image ? ".AppImage" : ".deb")
    }[platform]
    name = "Bluefold-" + version + "-" + suffix
  }
  const file = files.find(item => item.name === name)
  if (!file) throw Error("No compatible update.")
  return file
}

// The JSON pointer is a preference, never the authority for what can run.
// Recheck the signature and local wheel before every launch, even offline.
class UpdateStore {
  constructor(root, bundled, publicKey) {
    this.root = root
    this.bundled = bundled
    this.key = publicKey
    this.state = {}
    this.file = path.join(root, "settings.json")
    try {
      const data = JSON.parse(fs.readFileSync(this.file, "utf8"))
      this.state = {
        automatic: data.automatic === true,
        checked: Number.isSafeInteger(data.checked) ? data.checked : 0,
        active: data.active, pending: data.pending
      }
    } catch { /* A missing or broken preference starts offline with the bundled app. */ }
  }

  save(changes) {
    fs.mkdirSync(this.root, { recursive: true, mode: 0o700 })
    const next = { ...this.state, ...changes }
    const tmp = this.file + "." + crypto.randomUUID()
    try {
      fs.writeFileSync(tmp, JSON.stringify(next), { flag: "wx", mode: 0o600, flush: true })
      fs.renameSync(tmp, this.file)
      this.state = next
    } finally {
      fs.rmSync(tmp, { force: true })
    }
  }

  read(id) {
    if (typeof id !== "string" || !/^package-[a-zA-Z0-9]{6}$/.test(id)) throw Error("Invalid package.")
    const dir = path.join(this.root, id)
    const nameOnDisk = path.join(dir, "Bluefold-update.json")
    const info = fs.lstatSync(nameOnDisk)
    if (!info.isFile() || info.size > 65536) throw Error("Invalid saved metadata.")
    const raw = fs.readFileSync(nameOnDisk, "utf8")
    const manifest = feed.verifyManifest(raw, this.key)
    const { version } = manifest
    if (manifest.runtime !== runtime || !feed.newer(version, this.bundled)) return null
    const { name, sha256, size } = chooseFile(manifest)
    const wheel = path.join(dir, name)
    const stat = fs.lstatSync(wheel)
    if (!stat.isFile() || stat.size !== size ||
        crypto.createHash("sha256").update(fs.readFileSync(wheel)).digest("hex") !== sha256) {
      throw Error("The saved package failed verification.")
    }
    return { id, wheel, sha256, version }
  }

  // Consume the candidate once. Until the new service AND interface have
  // started, another launch (including after a crash) uses the working copy.
  boot() {
    let active, rejected = false
    if (this.state.active) {
      try { active = this.read(this.state.active) } catch { rejected = true }
    }
    if (this.state.pending) {
      const id = this.state.pending
      try {
        this.save({ pending: null })
        const candidate = this.read(id)
        if (candidate && feed.newer(candidate.version, active?.version || this.bundled)) {
          return { update: candidate, trial: true }
        }
      } catch { rejected = true }
    }
    if (rejected && !active) {
      try { this.save({ active: null }) } catch { /* still use the bundled app */ }
    }
    return { update: active, rejected }
  }

  async prepare({ manifest, raw }, options) {
    const file = chooseFile(manifest)
    fs.mkdirSync(this.root, { recursive: true, mode: 0o700 })
    const dir = fs.mkdtempSync(path.join(this.root, "package-"))
    const dest = path.join(dir, file.name)
    try {
      await feed.download(manifest.version, file, dest, options)
      options.signal.throwIfAborted()
      if (manifest.runtime !== runtime) return { installer: dest }
      fs.writeFileSync(path.join(dir, "Bluefold-update.json"), raw, { flag: "wx", mode: 0o600 })
      const id = path.basename(dir)
      if (this.read(id)?.version !== manifest.version) throw Error("Incompatible update.")
      this.save({ pending: id })
      return { restart: true }
    } catch (error) {
      fs.rmSync(dir, { recursive: true, force: true })
      throw error
    }
  }
}

class UpdateController {
  constructor(store, current, ui) {
    this.store = store
    this.current = current
    this.ui = ui
  }

  schedule() {
    clearTimeout(this.timer)
    if (!this.store.state.automatic || this.closed) return
    const age = Date.now() - (this.lastAttempt || this.store.state.checked || 0)
    const delay = age < 0 ? 0 : day - age
    this.timer = setTimeout(() => this.check(true), Math.max(delay, 15000))
    this.timer.unref()
  }

  automatic(value) {
    try { this.store.save({ automatic: value }) }
    catch { this.ui.error("Could not save your update preference.") }
    if (!value && this.background) this.cancel()
    this.schedule()
    return !!this.store.state.automatic
  }

  cancel() { this.request?.abort() }
  close() {
    this.closed = true
    clearTimeout(this.timer)
    this.cancel()
  }

  async check(background = false) {
    if (this.closed || this.request || (background && !this.store.state.automatic)) return
    const request = new AbortController()
    this.request = request
    this.background = background
    const { signal } = request
    const ui = this.ui
    let phase = "check"
    try {
      clearTimeout(this.timer)
      this.lastAttempt = Date.now()
      if (this.store.state.automatic) this.store.save({ checked: this.lastAttempt })
      ui.status("Checking for Updates…", -1)
      const release = await feed.check(this.current, this.store.key, { signal })
      signal.throwIfAborted()
      ui.status("Check for Updates…", -1, false)
      if (!release) {
        if (!background) await ui.message("Bluefold is up to date", "You’re running Bluefold " + this.current + ".")
        return
      }
      const { manifest } = release
      const file = chooseFile(manifest)
      const compatible = manifest.runtime === runtime
      const action = file.name.endsWith(".AppImage") ? "show the file so you can replace your AppImage" : "open the system installer"
      const detail = "You have " + this.current + ". The download is " +
        (file.size / 1048576).toFixed(1) + " MB.\n\n" +
        (compatible ? "Save your work first. Bluefold will download the update, verify it and restart." :
          "This version needs a new desktop runtime. Bluefold will verify the download and " + action + ". Save your work and stop any local training first.")
      const result = await ui.message("Bluefold " + manifest.version + " is available", detail, ["Update", "Later"])
      if (result.response !== 0 || signal.aborted) return
      this.background = false
      phase = "install"
      ui.status("Downloading Update…", 0)
      const ready = await this.store.prepare(release, {
        signal,
        onProgress: (bytes, total) => {
          if (signal.aborted) return
          const percent = Math.floor(bytes * 100 / total)
          if (this.percent === percent) return
          this.percent = percent
          ui.status("Downloading Update… " + percent + "%", percent / 100)
        }
      })
      if (ready.restart) ui.restart()
      else if (!signal.aborted) await ui.install(ready.installer)
    } catch {
      if (!signal.aborted && (!background || phase !== "check")) {
        ui.error(phase === "check" ?
          "Could not check for a verified update. Check your connection and try again later." :
          "Could not install the update. Your current version is still available. Check your connection and free space, then try again.")
      }
    } finally {
      this.request = undefined
      this.percent = undefined
      if (!this.closed) {
        ui.status(null, -1)
        this.schedule()
      }
    }
  }
}

module.exports = { chooseFile, UpdateStore, UpdateController }
