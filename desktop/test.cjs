const test = require("node:test")
const assert = require("node:assert/strict")
const path = require("node:path")
const { handshake, command } = require("./backend.cjs")
const { version } = require("./package.json")

test("local service supplies its version, random port and secret", () => {
  const url = "http://127.0.0.1:45678/?key=" + "a".repeat(32)
  const read = data => handshake(JSON.stringify({ version, url, owned: true, ...data }), version)
  assert.equal(read({}).url.port, "45678")
  assert.equal(read({ owned: false }).owned, false)
  for (const bad of [url.replace("127.0.0.1", "example.org"), url + "#leak", "file:///tmp/index.html", "http://127.0.0.1:1/", ""]) {
    assert.throws(() => read({ url: bad }))
  }
  assert.throws(() => read({ version: "0.0.1" }))
})
test("launch the bundled interpreter with a path containing spaces", () => {
  const root = path.resolve("Bluefold App")
  const { exe, args, env } = command(root, false)
  assert.equal(path.relative(root, exe).split(path.sep)[0], "runtime")
  assert.equal(args.at(-1), "bluefold.desktop")
  assert.ok(args.includes("-I"))
  assert.equal(env.PYTHONPATH, undefined)
})
