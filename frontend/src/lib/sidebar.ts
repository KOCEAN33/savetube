// Whether the sidebar is open is a per-browser viewing preference, so it lives in
// localStorage and not in the database.
const KEY = "savetube.sidebar"

export function getSidebarOpen(): boolean {
  return localStorage.getItem(KEY) !== "closed"
}

export function setSidebarOpen(open: boolean) {
  localStorage.setItem(KEY, open ? "open" : "closed")
}
