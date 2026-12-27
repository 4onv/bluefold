import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { PreferencesProvider } from "@/parts/preferences"
import { App } from "@/app"
import "@/styles/app.css"

createRoot(document.getElementById("root")!).render(<StrictMode><PreferencesProvider><App /></PreferencesProvider></StrictMode>)
