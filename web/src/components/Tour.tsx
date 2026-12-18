import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { api } from '../api'
import { navigate } from '../router'
import { endTour, goToStep, skipTour, tourById, useTourState, type TourStep, type Where } from '../tours'

const WAIT_MS = 4000 // how long a step waits for its element (pages load their data first)

/** The page a step happens on: its own, or the last one an earlier step named. */
function whereOf(steps: TourStep[], i: number): Where | undefined {
  for (let j = i; j >= 0; j--) if (steps[j].at) return steps[j].at
  return undefined
}

/** A page for a "find" step: the newest analyzed video, a course with its playlist
 *  built, or a curriculum. Null when the library has none. */
async function resolve(where: Where): Promise<string | null> {
  if (typeof where === 'string') return where
  if (where.find === 'video') {
    const recent = await api.recent(1)
    return recent.length ? `/v/${recent[0].analysis_id}` : null
  }
  const courses = await api.courses()
  const built = (c: (typeof courses)[number]) => c.plan?.status === 'done'
  const pick =
    where.find === 'curriculum'
      ? (courses.find((c) => c.curriculum && built(c)) ?? courses.find((c) => c.curriculum))
      : (courses.find((c) => !c.curriculum && built(c)) ?? courses.find(built))
  return pick ? `/c/${pick.id}` : null
}

const visible = (el: Element) => el.getClientRects().length > 0

/** The tour running now: a card for each step, pointing at the part of the page it is
 *  about, across pages. Esc ends it; the page stays usable underneath. */
export function TourOverlay() {
  const state = useTourState()
  const tour = state ? tourById(state.id) : undefined
  const stepIndex = state?.step ?? 0
  const step = tour?.steps[stepIndex]
  // What the current step found: keyed by tour and step, so a new step starts blank.
  const key = state ? `${state.id}:${stepIndex}` : ''
  // absent: the element isn't there; noPage: the tour's page isn't (an empty library).
  const [found, setFound] = useState<{ key: string; el: Element | null; absent: boolean; noPage?: boolean } | null>(
    null,
  )
  const [rect, setRect] = useState<DOMRect | null>(null)
  const card = useRef<HTMLDivElement>(null)
  const pages = useRef(new Map<string, string | null>())

  // Go to the step's page, then wait for its element.
  useEffect(() => {
    if (!tour || !step) return
    let cancelled = false
    let timer = 0
    const run = async () => {
      const where = whereOf(tour.steps, stepIndex)
      if (where) {
        const k = typeof where === 'string' ? where : where.find
        if (!pages.current.has(k)) pages.current.set(k, await resolve(where).catch(() => null))
        const path = pages.current.get(k)
        if (cancelled) return
        if (path === null) {
          setFound({ key, el: null, absent: true, noPage: true })
          return
        }
        if (path && window.location.pathname !== path) navigate(path)
      }
      if (!step.target) {
        setFound({ key, el: null, absent: false })
        return
      }
      const selector = step.target
        .split('|')
        .map((t) => `[data-tour="${t}"]`)
        .join(', ')
      const started = Date.now()
      const look = () => {
        if (cancelled) return
        const el = [...document.querySelectorAll(selector)].find(visible)
        if (el) {
          // A fold it sits in is opened; one it is (or a tab) is pressed when the step says so.
          let fold = el.parentElement?.closest('details:not([open])')
          while (fold) {
            ;(fold as HTMLDetailsElement).open = true
            fold = fold.parentElement?.closest('details:not([open])') ?? null
          }
          if (step.click) {
            if (el instanceof HTMLDetailsElement) el.open = true
            else if (el instanceof HTMLButtonElement) el.click()
          }
          // On a phone the card sits at the bottom, so the element goes to the top.
          const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
          const behavior = reduce ? 'auto' : 'smooth'
          if (window.innerWidth < 640) {
            window.scrollTo({ top: el.getBoundingClientRect().top + window.scrollY - 16, behavior })
          } else el.scrollIntoView({ block: 'center', behavior })
          setFound({ key, el, absent: false })
        } else if (Date.now() - started < WAIT_MS) {
          timer = window.setTimeout(look, 120)
        } else {
          setFound({ key, el: null, absent: true })
        }
      }
      look()
    }
    run()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [tour, step, stepIndex, key])

  const current = found?.key === key ? found : null
  const el = current?.el ?? null

  // Follow the element as the page scrolls, resizes or loads more.
  useLayoutEffect(() => {
    if (!el) return
    let frame = 0
    const update = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => setRect(el.getBoundingClientRect()))
    }
    update()
    const ro = new ResizeObserver(update)
    ro.observe(el)
    window.addEventListener('scroll', update, true)
    window.addEventListener('resize', update)
    return () => {
      cancelAnimationFrame(frame)
      ro.disconnect()
      window.removeEventListener('scroll', update, true)
      window.removeEventListener('resize', update)
    }
  }, [el])

  // The card takes focus on each step, so a keyboard or screen reader follows the tour.
  useEffect(() => {
    if (current) card.current?.focus({ preventScroll: true })
  }, [current])

  useEffect(() => {
    if (!state) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') endTour(false)
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [state])

  // A new tour run looks its pages up again (the library may have changed).
  useEffect(() => {
    if (!state) pages.current.clear()
  }, [state])

  if (!state || !tour || !step) return null
  const last = stepIndex === tour.steps.length - 1
  const box = el && rect ? rect : null
  const absent = !!current?.absent
  const text = absent && step.missing ? step.missing : step.body
  const placement = placeCard(box)
  // A tour with no page to show yet says so once, and the next tour follows.
  if (current?.noPage) {
    return (
      <div className="tour">
        <div className="tour__dim" aria-hidden="true" />
        <div ref={card} className="tour__card tour__card--dock" role="dialog" aria-labelledby="tour-title" tabIndex={-1}>
          <p className="tour__where">
            Walkthrough{state.next.length > 0 && ` · ${state.next.length} more after this`}
          </p>
          <h2 id="tour-title" className="tour__title">
            {tour.title}: nothing to show yet
          </h2>
          <p className="tour__body">
            {step.missing} You can read it on the Walkthroughs page meanwhile.
          </p>
          <div className="tour__buttons">
            <button type="button" className="button-quiet" onClick={() => endTour(false)}>
              {state.next.length ? 'End the tours' : 'End the tour'}
            </button>
            <span className="tour__nav">
              <button type="button" className="button-primary" onClick={skipTour}>
                {state.next.length ? `Next: ${tourById(state.next[0])?.title}` : 'Done'}
              </button>
            </span>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="tour" aria-live="off">
      {box && (
        <div
          className="tour__spot"
          aria-hidden="true"
          style={{ top: box.top - 6, left: box.left - 6, width: box.width + 12, height: box.height + 12 }}
        />
      )}
      {!box && <div className="tour__dim" aria-hidden="true" />}
      <div
        ref={card}
        className={`tour__card tour__card--${placement.side}`}
        style={placement.style}
        role="dialog"
        aria-labelledby="tour-title"
        aria-describedby="tour-body"
        tabIndex={-1}
        onKeyDown={(e) => {
          if (e.key === 'ArrowRight' && !last) goToStep(stepIndex + 1)
          if (e.key === 'ArrowLeft' && stepIndex > 0) goToStep(stepIndex - 1)
        }}
      >
        <p className="tour__where">
          {tour.title}
          {state.next.length > 0 && ` · ${state.next.length} more after this`}
          <span className="tour__count">
            {stepIndex + 1} of {tour.steps.length}
          </span>
        </p>
        <h2 id="tour-title" className="tour__title">
          {step.title}
        </h2>
        <p id="tour-body" className="tour__body">
          {!current && step.target ? 'Finding it on the page…' : text}
        </p>
        <div className="tour__buttons">
          <button type="button" className="button-quiet" onClick={() => endTour(false)}>
            {state.next.length ? 'End the tours' : 'End the tour'}
          </button>
          <span className="tour__nav">
            {stepIndex > 0 && (
              <button type="button" className="button-quiet" onClick={() => goToStep(stepIndex - 1)}>
                Back
              </button>
            )}
            <button
              type="button"
              className="button-primary"
              onClick={() => (last ? endTour(true) : goToStep(stepIndex + 1))}
            >
              {!last ? 'Next' : state.next.length ? `Next: ${tourById(state.next[0])?.title}` : 'Done'}
            </button>
          </span>
        </div>
      </div>
    </div>
  )
}

const CARD_W = 360
const CARD_H = 240 // a generous guess at the card's height, to choose above or below

/** Below the element if it fits, else above, else (or with nothing to point at, or on a
 *  phone) at the bottom of the screen. */
function placeCard(box: DOMRect | null): { side: string; style: React.CSSProperties } {
  const vw = window.innerWidth
  const vh = window.innerHeight
  if (!box || vw < 640) return { side: 'dock', style: {} }
  const left = Math.min(Math.max(12, box.left), vw - CARD_W - 12)
  if (box.bottom + 14 + CARD_H < vh) return { side: 'below', style: { top: box.bottom + 14, left } }
  if (box.top - 14 - CARD_H > 0) return { side: 'above', style: { bottom: vh - box.top + 14, left } }
  return { side: 'dock', style: {} }
}
