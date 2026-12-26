// Turn the project's vector mark into the rounded desktop application icon.
const fs = require("node:fs")
const { Resvg } = require("@resvg/resvg-js")
const logo = fs.readFileSync("../ui/public/icon.svg", "utf8")
const mark = logo.slice(logo.indexOf(">") + 1, logo.lastIndexOf("</svg>"))
const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="1024" height="1024">' +
  '<rect x="1" y="1" width="30" height="30" rx="7" fill="#f6faff"/>' +
  '<g transform="translate(4 3.5)">' + mark + '</g></svg>'
fs.mkdirSync("build", { recursive: true })
fs.writeFileSync("build/icon.png", new Resvg(svg).render().asPng())
