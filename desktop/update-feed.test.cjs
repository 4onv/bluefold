const test = require("node:test")
const assert = require("node:assert/strict")
const fs = require("node:fs")
const os = require("node:os")
const path = require("node:path")
const crypto = require("node:crypto")
const { check, download, newer, names, verifyManifest } = require("./update-feed.cjs")

const { publicKey, privateKey } = crypto.generateKeyPairSync("ed25519")
const version = "0.10.0"
const stable = { tag_name: "v" + version, draft: false, prerelease: false }
const latest = "https://api.github.com/repos/bluefold-ai/bluefold/releases/latest"
const base = "https://github.com/bluefold-ai/bluefold/releases/download/v0.10.0/"
const bytes = Buffer.from("Bluefold")
const sha256 = crypto.createHash("sha256").update(bytes).digest("hex")
const files = names(version).map(name => ({ name, sha256, size: bytes.length }))
const wheel = files.find(f => f.name.endsWith(".whl"))
const payload = { schema: 1, version, runtime: 1, files }

function sign(data) {
  const buffer = Buffer.from(JSON.stringify(data))
  return JSON.stringify({
    payload: buffer.toString("base64"),
    signature: crypto.sign(null, buffer, privateKey).toString("base64")
  })
}

function target(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "Bluefold updates "))
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }))
  return path.join(dir, wheel.name)
}

test("compare stable versions numerically, refusing ambiguous tags", () => {
  assert.ok(newer(version, "0.9.99"))
  assert.ok(newer("1.0.0", version))
  assert.ok(newer("1.0.10", "1.0.9"))
  assert.equal(newer(version, version), false)
  for (const invalid of [null, 2, "v0.1.2", "01.2.3", "1.2", "1.2.3.4", "1.2.3\n", "1.0.0-beta", "1.0.0+meta", "9007199254740992.0.0"]) {
    assert.throws(() => newer(invalid, version))
    assert.throws(() => newer(version, invalid))
  }
})

test("verify signatures with the pinned key before accepting the payload", () => {
  const raw = sign(payload)
  const pem = publicKey.export({ type: "spki", format: "pem" })
  assert.deepEqual(verifyManifest(raw, pem, version), payload)
  assert.deepEqual(verifyManifest(Buffer.from(raw), publicKey), payload)
  assert.throws(() => verifyManifest(raw, publicKey, "0.10.1"))
  const other = crypto.generateKeyPairSync("ed25519").publicKey
  assert.throws(() => verifyManifest(raw, other), /signature/)
  const forged = JSON.parse(raw)
  forged.payload = JSON.parse(sign({ ...payload, version: "1.0.0" })).payload
  assert.throws(() => verifyManifest(JSON.stringify(forged), publicKey), /signature/)
  for (const invalid of ["", "{}", raw.repeat(100), JSON.stringify({ ...JSON.parse(raw), signature: "AA" })]) {
    assert.throws(() => verifyManifest(invalid, publicKey))
  }
})

test("a signed manifest must name the entire release exactly once and bound each file", () => {
  const bad = [{ schema: 2 }, { version: "1.0.0" }, { runtime: 0 }, { runtime: "1" }, { files: files.slice(1) }]
  for (const change of [{ size: 0 }, { size: 64 * 1024 * 1024 + 1 }, { size: 1.5 }, { sha256: "b" },
    { url: "https://example.com" }, { name: "../" + wheel.name }, { name: files[1].name }]) {
    bad.push({ files: files.map(f => f === wheel ? { ...f, ...change } : f) })
  }
  for (const change of bad) assert.throws(() => verifyManifest(sign({ ...payload, ...change }), publicKey))
  assert.equal(verifyManifest(sign({ ...payload, runtime: 2 }), publicKey).runtime, 2)
})

test("only newer, published stable versions trigger a manifest request", async () => {
  const fetch = async address => { assert.equal(address, latest); return Response.json(stable) }
  for (const current of [version, "1.0.0"]) assert.equal(await check(current, publicKey, { fetch }), null)
  for (const invalid of [{ draft: true }, { prerelease: true }, { tag_name: "1.2.3" }, { tag_name: "v0.10.0-rc1" }]) {
    await assert.rejects(check("0.1.0", publicKey, { fetch: async () => Response.json({ ...stable, ...invalid }) }))
  }
  await assert.rejects(check("0.1.0", publicKey, { fetch: async () => new Response("denied", { status: 403 }) }), /403/)
  await assert.rejects(check("0.1.0", publicKey, { fetch: async () => new Response("x".repeat(512 * 1024 + 1)) }), /limit/)
})

test("requests are anonymous, confined to GitHub and bound to the release version", async () => {
  const cdn = "https://release-assets.githubusercontent.com/assets/1?token=temporary"
  const raw = sign(payload)
  const seen = []
  async function fetch(address, options) {
    seen.push(address)
    assert.equal(options.redirect, "manual")
    assert.equal(options.credentials, "omit")
    assert.ok(options.signal instanceof AbortSignal)
    assert.equal(new Headers(options.headers).has("Authorization"), false)
    if (address === latest) return Response.json({ ...stable, assets: [{ url: "https://example.org/" }] })
    if (address === cdn) return new Response(raw)
    return Response.redirect(cdn)
  }
  assert.deepEqual(await check("0.1.0", publicKey, { fetch }), { raw, manifest: payload })
  assert.deepEqual(seen, [latest, base + "Bluefold-update.json", cdn])
  const mismatch = async address => address === latest ? Response.json({ ...stable, tag_name: "v0.10.1" }) : new Response(raw)
  await assert.rejects(check("0.1.0", publicKey, { fetch: mismatch }), /does not match/)
})

test("refuse downgraded, credentialed, redirected and looping URLs", async () => {
  for (const location of ["http://release-assets.githubusercontent.com/file", "https://github.com/not-bluefold/",
    "https://release-assets.githubusercontent.com.example.org", "https://user:@release-assets.githubusercontent.com/",
    "https://release-assets.githubusercontent.com:8443/", "blob:https://release-assets.githubusercontent.com/id"]) {
    let count = 0
    async function fetch(address) {
      if (address === latest) return Response.json(stable)
      count++
      return Response.redirect(location)
    }
    await assert.rejects(check("0.1.0", publicKey, { fetch }), /redirect/)
    assert.equal(count, 1)
  }
  const loop = async address => address === latest ? Response.json(stable) : Response.redirect(address)
  await assert.rejects(check("0.1.0", publicKey, { fetch: loop }), /Too many/)
})

test("download verified bytes, report progress and never overwrite a file", async t => {
  const destination = target(t), totals = []
  const fetch = async address => {
    assert.equal(address, base + wheel.name)
    return new Response(new ReadableStream({ start(controller) {
      controller.enqueue(bytes.subarray(0, 2))
      controller.enqueue(bytes.subarray(2))
      controller.close()
    } }))
  }
  await download(version, wheel, destination, { fetch, onProgress: (n, total) => totals.push([n, total]) })
  assert.deepEqual(totals, [[2, bytes.length], [bytes.length, bytes.length]])
  await assert.rejects(download(version, wheel, destination, { fetch }), { code: "EEXIST" })
  assert.deepEqual(fs.readFileSync(destination), bytes)
})

test("reject and remove incomplete, oversized, modified and cancelled files", async t => {
  const destination = target(t)
  for (const data of ["short", "Bluefold!", "bluefold"]) {
    await assert.rejects(download(version, wheel, destination, { fetch: async () => new Response(data) }))
    assert.equal(fs.existsSync(destination), false)
  }
  const controller = new AbortController()
  let fetched = 0
  const options = {
    signal: controller.signal, fetch: async () => { fetched++; return new Response(bytes) },
    onProgress: () => controller.abort()
  }
  for (let i = 0; i < 2; i++) {
    await assert.rejects(download(version, wheel, destination, options), { name: "AbortError" })
    assert.equal(fs.existsSync(destination), false)
  }
  assert.equal(fetched, 1)
})
