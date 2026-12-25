import { useEffect, useState } from "react"
import { useLocation, useNavigationType, type Location } from "react-router"

import { videoIdOf } from "@/lib/nav"

// Kept per history entry for the tab's life, so a reload and the back button find it.
const storageKey = (location: Location) => `savetube.from.${location.key}`

interface Visit {
  location: Location
  // The list a video page was opened from, null on any other page and for a video
  // opened by its address.
  from: string | null
}

const stored = (location: Location): Visit => ({
  location,
  from: sessionStorage.getItem(storageKey(location)),
})

// The path and search of the page that led to the open video page. The layout holds it,
// because only the layout sees both pages.
export function useCameFrom(): string | null {
  const location = useLocation()
  const action = useNavigationType()
  const [visit, setVisit] = useState(() => stored(location))

  let shown = visit
  if (visit.location.key !== location.key) {
    if (action === "POP") shown = stored(location)
    else {
      const { pathname, search } = visit.location
      const from = videoIdOf(pathname) === null ? pathname + search : visit.from
      shown = { location, from: videoIdOf(location.pathname) === null ? null : from }
    }
    setVisit(shown)
  }

  useEffect(() => {
    if (shown.from !== null) sessionStorage.setItem(storageKey(shown.location), shown.from)
  }, [shown.from, shown.location])
  return shown.from
}
