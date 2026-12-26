const test = require("node:test")
const assert = require("node:assert/strict")
const crypto = require("node:crypto")
const fs = require("node:fs")
const os = require("node:os")
const path = require("node:path")
const feed = require("./update-feed.cjs")
const { chooseFile, UpdateController, UpdateStore } = require("./updates.cjs")
const { runtime } = require("./update-runtime.json")

function fixture(t, { version = "1.1.0", bundled = "1.0.0", generation = runtime, response = 0, broken = false } = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "bluefold updates "))
  t.after(() => fs.rmSync(root, { recursive: true, force: true }))
  const { publicKey, privateKey } = crypto.generateKeyPairSync("ed25519")
  const bytes = Buffer.from("package")
  const files = feed.names(version).map(name => ({
    name, size: bytes.length, sha256: crypto.hash("sha256", bytes)
  }))
  const manifest = { version, files, schema: 1, runtime: generation }
  const payload = Buffer.from(JSON.stringify(manifest))
  const raw = JSON.stringify({
    payload: payload.toString("base64"), signature: crypto.sign(null, payload, privateKey).toString("base64")
  })
  const requests = [], messages = [], errors = [], progress = [], installs = []
  t.mock.method(globalThis, "fetch", async url => {
    requests.push(url)
    if (url.endsWith("/latest")) return Response.json({ tag_name: "v" + version, draft: false, prerelease: false })
    if (url.endsWith("Bluefold-update.json")) return new Response(raw)
    return new Response(broken ? "invalid" : bytes)
  })
  const open = () => new UpdateStore(root, bundled, publicKey)
  const store = open()
  const controller = new UpdateController(store, bundled, {
    message: async (...args) => { messages.push(args); return { response } },
    status: (name, value) => progress.push(value),
    error: detail => errors.push(detail),
    restart: () => installs.push("restart"),
    install: file => installs.push(path.basename(file))
  })
  t.after(() => controller.close())
  return { store, controller, open, requests, messages, errors, progress, installs, manifest, root, raw, bytes }
}

test("0.0.1 ignores both active and pending packages signed for the previous release series", t => {
  const f = fixture(t, { version: "0.6.0", generation: 1, bundled: "0.0.1" })
  const dir = fs.mkdtempSync(path.join(f.root, "package-"))
  fs.writeFileSync(path.join(dir, "Bluefold-update.json"), f.raw)
  fs.writeFileSync(path.join(dir, "bluefold-0.6.0-py3-none-any.whl"), f.bytes)
  const id = path.basename(dir)
  f.store.save({ active: id, pending: id, automatic: true })
  const boot = f.open().boot()
  assert.ok(!boot.update && !boot.rejected)
  assert.equal(f.open().state.pending, null)
  assert.equal(f.open().state.automatic, true)
  assert.throws(() => chooseFile(f.manifest), /older desktop runtime/)
  assert.deepEqual(f.requests, [])
})

test("0.0.1 can install the next signed patch in its release series", async t => {
  const f = fixture(t, { version: "0.0.2", bundled: "0.0.1" })
  await f.controller.check()
  assert.deepEqual(f.installs, ["restart"])
  assert.equal(f.open().boot().update.version, "0.0.2")
})

test("manual approval installs the small package and promotes it only after startup", async t => {
  const f = fixture(t)
  await Promise.all([f.controller.check(), f.controller.check()])
  assert.equal(f.requests.length, 3)
  assert.match(f.requests[2], /bluefold-1\.1\.0-py3-none-any\.whl$/)
  assert.deepEqual(f.messages[0][2], ["Update", "Later"])
  assert.deepEqual(f.installs, ["restart"])
  assert.ok(f.progress.includes(1))
  assert.deepEqual(f.errors, [])
  const start = f.open()
  const { update, trial } = start.boot()
  assert.ok(trial)
  assert.equal(update.version, "1.1.0")
  assert.ok(!f.open().boot().update, "a crash must not try the candidate twice")
  start.save({ active: update.id })
  assert.equal(f.open().boot().update.version, "1.1.0")
  fs.writeFileSync(update.wheel, "changed")
  const recovery = f.open().boot()
  assert.ok(recovery.rejected && !recovery.update)
  assert.equal(f.requests.length, 3, "offline launches must not call GitHub")
})

test("a discarded second trial leaves the previously accepted package active", async t => {
  const f = fixture(t)
  await f.controller.check()
  const store = f.open()
  const { update } = store.boot()
  store.save({ active: update.id, pending: "package-000000" })
  const retry = f.open().boot()
  assert.equal(retry.update.version, "1.1.0")
  assert.equal(retry.rejected, true)
  assert.equal(f.open().boot().rejected, false)
  assert.ok(!new UpdateStore(f.root, "1.2.0", store.key).boot().update)
})

test("automatic checks are opt-in, throttled, persisted and never accept an update for the user", async t => {
  const f = fixture(t, { response: 1 })
  await f.controller.check(true)
  assert.deepEqual(f.requests, [])
  assert.equal(f.controller.automatic(true), true)
  assert.equal(f.open().state.automatic, true)
  await f.controller.check(true)
  assert.equal(f.requests.length, 2)
  assert.equal(f.messages.length, 1)
  assert.equal(f.installs.length, 0)
  assert.ok(Date.now() - f.open().state.checked < 10000)
  assert.equal(f.controller.automatic(false), false)
  assert.equal(f.open().state.automatic, false)
  await f.controller.check(true)
  assert.equal(f.requests.length, 2)
})

test("no update, cancellation and corrupt downloads leave the previous installation alone", async t => {
  const f = fixture(t, { broken: true })
  f.controller.current = "1.1.0"
  await f.controller.check()
  assert.equal(f.requests.length, 1)
  assert.match(f.messages[0][0], /up to date/)
  f.controller.current = "1.0.0"
  const checking = f.controller.check()
  f.controller.cancel()
  await checking
  assert.equal(f.errors.length, 0)
  await f.controller.check()
  assert.equal(f.errors.length, 1)
  assert.deepEqual(f.installs, [])
  assert.deepEqual(fs.readdirSync(f.root), [])
})

test("a runtime change selects the signed native installer for the platform", async t => {
  const f = fixture(t, { generation: runtime + 1 })
  for (const [platform, arch, image, end] of [
    ["darwin", "arm64", "", "mac-arm64.dmg"], ["darwin", "x64", "", "mac-x64.dmg"],
    ["win32", "x64", "", "win-x64.exe"], ["linux", "x64", "", "linux-x64.deb"],
    ["linux", "x64", "/local/Bluefold.AppImage", "linux-x64.AppImage"]
  ]) assert.equal(chooseFile(f.manifest, platform, arch, image).name, "Bluefold-1.1.0-" + end)
  assert.throws(() => chooseFile(f.manifest, "linux", "arm64"))
  await f.controller.check()
  assert.deepEqual(f.installs, [chooseFile(f.manifest).name])
  assert.ok(!f.open().boot().update)
})
