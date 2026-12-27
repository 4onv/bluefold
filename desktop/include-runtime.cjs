const fs = require("node:fs")
const path = require("node:path")

module.exports = async function includeRuntime(context) {
  const platform = context.electronPlatformName
  const resources = path.join(context.appOutDir,
    platform === "darwin" ? context.packager.appInfo.productFilename + ".app/Contents/Resources" : "resources")
  // Copy the complete runtime, including Python symlinks and third-party licenses.
  // electron-builder's default file filters exclude some Python files.
  const runtime = path.join(__dirname, "runtime")
  fs.accessSync(path.join(runtime, platform === "win32" ? "python.exe" : "bin/python3"))
  fs.cpSync(runtime, path.join(resources, "runtime"), { recursive: true, verbatimSymlinks: true })
  if (platform === "win32") {
    fs.copyFileSync(path.join(__dirname, "linux-runtime.tar.gz"), path.join(resources, "linux-runtime.tar.gz"))
  }
}
