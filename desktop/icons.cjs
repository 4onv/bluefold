// Keep the small browser mark and the folded sheet on the desktop tile in sync.
const fs = require("node:fs")
const { Resvg } = require("@resvg/resvg-js")
const logo = fs.readFileSync("../ui/public/icon.svg", "utf8")
const mark = logo.slice(logo.indexOf(">") + 1, logo.lastIndexOf("</svg>"))
const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="1024" height="1024">
  <defs>
    <linearGradient id="tile" x1="0.3" y1="0" x2="0.6" y2="1">
      <stop stop-color="#fff"/>
      <stop offset="1" stop-color="#e5eaf0"/>
    </linearGradient>
    <filter id="shadow" x="-30%" y="-30%" width="160%" height="160%" color-interpolation-filters="sRGB">
      <feGaussianBlur stdDeviation=".46"/>
    </filter>
    <path id="shape" d="M16 3H20C23.2 3 25.3 3.2 27 5S29 8.8 29 12V20C29 23.2 28.8 25.3 27 27S23.2 29 20 29H12C8.8 29 6.7 28.8 5 27S3 23.2 3 20V12C3 8.8 3.2 6.7 5 5S8.8 3 12 3Z"/>
  </defs>
  <use href="#shape" y=".42" fill="#142130" opacity=".25" filter="url(#shadow)"/>
  <use href="#shape" fill="url(#tile)" stroke="#68798d" stroke-opacity=".2" stroke-width=".06"/>
  <use href="#shape" fill="none" stroke="white" stroke-opacity=".75" stroke-width=".1" transform="translate(.17 .17) scale(.9894)"/>
  <g id="fold" transform="translate(5.2 5.2) scale(.9)">${mark}</g>
</svg>`
fs.mkdirSync("build", { recursive: true })
fs.writeFileSync("build/icon.png", new Resvg(svg).render().asPng())
