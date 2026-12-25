import * as React from "react"

const MOBILE_BREAKPOINT = 768
// The narrowest window where the widest table fits beside the open sidebar.
const TABLE_BREAKPOINT = 1280

function useIsBelow(breakpoint: number) {
  const [isBelow, setIsBelow] = React.useState(() => window.innerWidth < breakpoint)

  React.useEffect(() => {
    const mql = window.matchMedia(`(max-width: ${breakpoint - 1}px)`)
    const onChange = () => {
      setIsBelow(window.innerWidth < breakpoint)
    }
    mql.addEventListener("change", onChange)
    return () => mql.removeEventListener("change", onChange)
  }, [breakpoint])

  return isBelow
}

export const useIsMobile = () => useIsBelow(MOBILE_BREAKPOINT)

// True while a list shows stacked rows in place of its table, so that its state
// and actions never sit in a part of the table that is scrolled away.
export const useIsStacked = () => useIsBelow(TABLE_BREAKPOINT)
