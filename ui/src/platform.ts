import { createContext, useContext } from "react"

// A Windows browser can be talking to a Linux process in WSL. The server decides which features are available.
export type Platform = "windows" | "macos" | "linux"
export const NativeWindows = createContext(false)
export const useNativeWindows = () => useContext(NativeWindows)
