import { useCallback, useEffect, useRef, useState } from "react"
import { call, Problem } from "@/api"
import { toast } from "@/components/ui/toast"

type Login = {
  id: string; account: string
  state: "opening" | "waiting" | "verifying" | "done" | "failed" | "cancelled"
  message: string
}

export function signingIn(login: Login | null) {
  return login?.state === "opening" || login?.state === "waiting" || login?.state === "verifying"
}

/** Owned by the app, so navigating away from Agents doesn't interrupt browser authorization. */
export function useClaudeLogin(refresh: (agent: string, signedIn?: string) => Promise<void>) {
  const [claudeLogin, setLogin] = useState<Login | null>(null)
  const current = useRef<{ cancel: boolean } | null>(null)
  useEffect(() => () => { current.current = null }, [])

  const loginClaude = useCallback(async (account: string) => {
    if (current.current) return
    const operation = { cancel: false }
    current.current = operation
    let login: Login = { id: "", account, state: "opening", message: "Opening Claude Code sign-in…" }
    setLogin(login)
    try {
      login = await call<Login>("start_agent_login", { agent: "claude", account })
      let failures = 0
      while (current.current === operation && signingIn(login)) {
        const snapshot = login
        if (!operation.cancel) setLogin(old => old?.id === snapshot.id && old.state === snapshot.state && old.message === snapshot.message ? old : snapshot)
        if (!operation.cancel) await new Promise(resolve => setTimeout(resolve, 800 * (1 + failures)))
        if (current.current !== operation) return
        try {
          // A cancel click can arrive while a status request is in flight.
          const cancelling = operation.cancel
          login = await call<Login>(cancelling ? "cancel_agent_login" : "agent_login_status", { id: login.id })
          if (cancelling) operation.cancel = false
          failures = 0
        } catch (error) {
          failures++
          if (failures > 2 || error instanceof Problem && error.code === "not_found") throw error
          if (operation.cancel) await new Promise(resolve => setTimeout(resolve, 800))
        }
      }
      if (current.current !== operation) return
      if (login.state === "done") {
        // Keep the sign-in button hidden until the account row has caught up.
        await refresh("claude", account)
        toast.success(login.message)
      } else if (login.state === "cancelled") {
        // A browser callback can win a race with cancellation.
        void refresh("claude")
      }
      setLogin(login)
    } catch (error) {
      if (current.current === operation) setLogin({ ...login, state: "failed", message: error instanceof Problem
        ? error.message : "Could not check Claude Code sign-in. Check the account in Agents." })
    } finally {
      if (current.current === operation) current.current = null
    }
  }, [refresh])

  const cancelClaudeLogin = useCallback(() => {
    if (current.current) {
      current.current.cancel = true
      setLogin(old => old && { ...old, message: "Cancelling sign-in…" })
    }
  }, [])

  return { claudeLogin, loginClaude, cancelClaudeLogin }
}
