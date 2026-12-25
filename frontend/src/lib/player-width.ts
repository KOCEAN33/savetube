// Whether the video page's player is wide is a per-browser viewing preference, so it
// lives in localStorage and not in the database. Without a choice the player is narrow.
const KEY = "savetube.player"

export function getPlayerWide(): boolean {
  return localStorage.getItem(KEY) === "wide"
}

export function setPlayerWide(wide: boolean) {
  localStorage.setItem(KEY, wide ? "wide" : "narrow")
}
