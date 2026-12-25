import { useEffect, useState } from "react"
import { useQueryClient } from "@tanstack/react-query"
import { ArchiveIcon } from "lucide-react"
import { Dialog as DialogPrimitive } from "radix-ui"

import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { AUTH_ERROR_PARAM, loginUrl } from "@/lib/api"

// What the user did not finish or should do next, keyed by the OAuth error
// the callback redirects with. The code itself stays visible for the logs.
const AUTH_ERROR_TEXT: Record<string, string> = {
  mismatching_state:
    "The login expired or another tab started a new one. Log in again from this tab.",
  invalid_request:
    "This login was already used, for example after going back or reloading. Log in again.",
  access_denied: "The login was cancelled or refused.",
  login_required: "The login session ended. Log in again.",
}
const AUTH_ERROR_FALLBACK = "The login did not complete. Log in again."

// Shown instead of the app while there is no session. The login starts only
// on a click, so one tab starts one login.
export function LoginWall() {
  const error = new URLSearchParams(window.location.search).get(AUTH_ERROR_PARAM)

  return (
    <div className="flex min-h-svh items-center justify-center bg-muted p-6">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-lg">
            <ArchiveIcon className="size-5" />
            savetube
          </CardTitle>
          <CardDescription>Log in to continue.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {error && (
            <p className="rounded-lg border border-destructive/50 p-3 text-sm text-destructive">
              {Object.hasOwn(AUTH_ERROR_TEXT, error)
                ? AUTH_ERROR_TEXT[error]
                : AUTH_ERROR_FALLBACK}{" "}
              <span className="font-mono text-xs opacity-70">({error})</span>
            </p>
          )}
          <Button asChild className="w-full">
            <a href={loginUrl()}>Log in</a>
          </Button>
        </CardContent>
      </Card>
    </div>
  )
}

// The wall over an app whose session ended. The app stays mounted with what the
// user typed, and comes back once a login in any tab renews the session. As a
// modal dialog the wall also takes over from a dialog the app had open.
export function LoginCover() {
  const queryClient = useQueryClient()
  // Read while rendering: once the app is inert, nothing in it has the focus.
  const [focused] = useState(() => document.activeElement)
  // Nobody can reach a player under the wall to stop it.
  useEffect(() => {
    for (const media of document.querySelectorAll<HTMLMediaElement>("video, audio")) media.pause()
  }, [])
  // The queries that failed without a session do not retry a 401 by themselves.
  useEffect(() => () => void queryClient.invalidateQueries(), [queryClient])
  return (
    <DialogPrimitive.Root open>
      <DialogPrimitive.Portal>
        {/* Radix locks the page's scroll in the overlay. */}
        <DialogPrimitive.Overlay className="fixed inset-0 z-50" />
        <DialogPrimitive.Content
          aria-describedby={undefined}
          className="fixed inset-0 z-50 overflow-y-auto outline-none"
          onCloseAutoFocus={(e) => {
            // Radix would focus the dialog's trigger, and the wall has none.
            e.preventDefault()
            if (focused instanceof HTMLElement) focused.focus()
          }}
        >
          <DialogPrimitive.Title className="sr-only">Log in</DialogPrimitive.Title>
          <LoginWall />
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  )
}
