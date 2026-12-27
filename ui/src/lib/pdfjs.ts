import * as pdfjs from "pdfjs-dist"

// The viewer part of PDF.js looks for the library here. Import this file before "pdfjs-dist/web/pdf_viewer.mjs".
Object.assign(globalThis, { pdfjsLib: pdfjs })
