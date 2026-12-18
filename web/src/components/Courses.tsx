import { useState } from 'react'
import {
  ApiError,
  api,
  type Course,
  type CurriculumCandidate,
  type CurriculumOrder,
  type CurriculumSource,
  type RecentVideo,
} from '../api'
import { duration, shortTitle } from '../format'
import { linkProps, navigate } from '../router'

function courseLine(c: Course): string {
  const ready = c.lectures.filter((l) => l.analysis_id).length
  const waiting = c.lectures.filter((l) => l.state === 'queued' || l.state === 'analyzing' || l.pending_id).length
  const parts = [`${ready} of ${c.lectures.length} ${c.curriculum ? 'lectures and videos' : 'lectures'} analyzed`]
  if (waiting) parts.push(`${waiting} queued`)
  if (c.plan?.status === 'done') parts.push(`course playlist ${duration(c.plan.total_s)}`)
  return parts.join(', ') + '.'
}

/** Courses on the home page, and making one from videos already analyzed. */
export function CourseList({ courses, recent }: { courses: Course[]; recent: RecentVideo[] }) {
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [title, setTitle] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const empty = !courses.length && !recent.length

  const toggle = (id: string, on: boolean) =>
    setPicked((prev) => {
      const next = new Set(prev)
      if (on) next.add(id)
      else next.delete(id)
      return next
    })

  const make = async () => {
    setBusy(true)
    setErr('')
    try {
      const { course_id } = await api.groupCourse(title, [...picked])
      navigate(`/c/${course_id}`)
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Could not make the course.')
      setBusy(false)
    }
  }

  return (
    <section className="courses" aria-labelledby="courses-heading">
      {empty && <PlanCurriculum mode="start" tourId="plan" />}
      <h2 id="courses-heading">Courses</h2>
      {courses.length === 0 && (
        <p className="muted" data-tour="courses">
          {empty ? 'Or paste' : 'Paste'} a YouTube playlist link on the <a {...linkProps('/')}>first page</a> to add
          a whole course. Curio queues its lectures and builds one playlist from the best parts of all of them.
        </p>
      )}
      <ul className="courses__list" data-tour={courses.length ? 'courses' : undefined}>
        {courses.map((c) => (
          <li key={c.id}>
            <a className="courses__item" {...linkProps(`/c/${c.id}`)}>
              <span className="courses__title">
                {c.curriculum && <span className="courses__kind">Curriculum · </span>}
                {c.title}
              </span>
              <span className="courses__meta">{courseLine(c)}</span>
            </a>
          </li>
        ))}
      </ul>
      {!empty && <PlanCurriculum />}
      {courses.length >= 2 && <CombineCourses courses={courses} />}
      {recent.length >= 2 && (
        <details className="courses__group" data-tour="group">
          <summary>Make a course from videos you've analyzed</summary>
          <ul className="courses__pick">
            {recent.map((r) => (
              <li key={r.analysis_id}>
                <label className="checkbox">
                  <input
                    type="checkbox"
                    checked={picked.has(r.analysis_id)}
                    onChange={(e) => toggle(r.analysis_id, e.target.checked)}
                  />
                  {shortTitle(r.video.title)}
                </label>
              </li>
            ))}
          </ul>
          <div className="courses__group-row">
            <label className="visually-hidden" htmlFor="course-title">
              Course name
            </label>
            <input
              id="course-title"
              type="text"
              placeholder="Course name (optional)"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
            <button type="button" className="button-primary" onClick={make} disabled={busy || picked.size < 2}>
              {busy ? 'Making…' : `Make a course${picked.size >= 2 ? ` of ${picked.size} videos` : ''}`}
            </button>
          </div>
          {err && (
            <p className="form-error" role="alert">
              {err}
            </p>
          )}
        </details>
      )}
    </section>
  )
}

const isFound = (c: CurriculumCandidate) => c.kind === 'youtube_playlist' || c.kind === 'youtube_video'

function youtubeUrl(c: CurriculumCandidate): string {
  return c.kind === 'youtube_playlist'
    ? `https://www.youtube.com/playlist?list=${encodeURIComponent(c.id)}`
    : `https://www.youtube.com/watch?v=${encodeURIComponent(c.id)}`
}

/** A curriculum: one goal across courses and videos from the library. Curio suggests
 *  what to include; the learner confirms and picks how it's ordered. Two short forms
 *  search YouTube only: `start`, where a newcomer with an empty library begins, and
 *  `new`, for a topic the library doesn't cover yet. */
export function PlanCurriculum({
  mode = 'library',
  tourId = mode,
}: {
  mode?: 'library' | 'start' | 'new'
  tourId?: string
}) {
  const start = mode !== 'library' // YouTube only
  const [goal, setGoal] = useState('')
  const [title, setTitle] = useState('')
  const [order, setOrder] = useState<CurriculumOrder>('lectures')
  const [cands, setCands] = useState<CurriculumCandidate[] | null>(null)
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [busy, setBusy] = useState<'' | 'suggest' | 'list' | 'make' | 'goal' | 'find'>('')
  const [err, setErr] = useState('')
  const [fuller, setFuller] = useState('')

  const key = (c: CurriculumCandidate) => `${c.kind}:${c.id}`
  const load = async (how: 'suggest' | 'list') => {
    setBusy(how)
    setErr('')
    try {
      const got = how === 'suggest' ? await api.suggestCurriculum(goal) : await api.curriculumCandidates()
      setCands(got)
      setPicked(new Set(got.filter((c) => c.suggested).map(key)))
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Could not look through your library.')
    } finally {
      setBusy('')
    }
  }
  // Found on YouTube: listed above the library, not ticked (ticking one queues a whole course).
  const find = async () => {
    setBusy('find')
    setErr('')
    try {
      const found = await api.findCurriculum(goal)
      const library = start ? [] : (cands ?? (await api.curriculumCandidates())).filter((c) => !isFound(c))
      setCands([...found, ...library])
      if (!cands) setPicked(new Set())
      if (!found.length) setErr('YouTube had nothing worth adding for this goal.')
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Could not search YouTube.')
    } finally {
      setBusy('')
    }
  }
  const toggle = (k: string, on: boolean) =>
    setPicked((prev) => {
      const next = new Set(prev)
      if (on) next.add(k)
      else next.delete(k)
      return next
    })
  const chosen = (): CurriculumSource[] =>
    (cands ?? [])
      .filter((c) => picked.has(key(c)))
      .map((c) => (isFound(c) ? { kind: c.kind, id: c.id, title: c.title, duration_s: c.duration_s } : { kind: c.kind, id: c.id }))
  const foundPicked = (cands ?? []).some((c) => isFound(c) && picked.has(key(c)))
  const suggestGoal = async () => {
    setBusy('goal')
    setErr('')
    try {
      const got = await api.fullerGoal(goal, chosen())
      setFuller(got.goal.trim() === goal.trim() ? '' : got.goal)
      if (got.goal.trim() === goal.trim()) setErr('Your goal already names its ideas.')
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Could not suggest a goal.')
    } finally {
      setBusy('')
    }
  }
  const make = async () => {
    setBusy('make')
    setErr('')
    try {
      const sources = chosen()
      const { course_id } = await api.createCurriculum(goal, sources, order, title)
      navigate(`/c/${course_id}`)
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Could not make the curriculum.')
      setBusy('')
    }
  }

  const intro =
    mode === 'new' ? (
      <>
        <h2 id="new-heading">Learn something new</h2>
        <p className="hint">
          A topic your videos don’t cover yet? Say what you want to learn and Curio finds courses and long lectures
          on YouTube; the ones you tick become a curriculum, in order from the basics up.
        </p>
      </>
    ) : mode === 'start' ? (
    <>
      <h2 id="start-heading">Don’t know where to start?</h2>
      <p className="hint">
        Say what you want to learn and press <strong>Find on YouTube</strong>. Curio finds courses and long lectures
        on it and says why each is worth watching. Tick the ones you like and make a curriculum: their lectures are
        analyzed tonight, and it puts them in one playlist, from the basics up. Name what you want and how (for
        example “Python for data analysis, from zero, with practice”).
      </p>
    </>
  ) : (
    <p className="hint">
        Say what you want to learn. Curio suggests courses and videos from your library, you choose, and it puts them in
        the order they build on each other: one playlist that leaves out repeats and what you've already watched.
        The playlist is picked for this goal, so name the ideas you want and how (for example “deep learning from the
        math up: linear algebra, how networks learn, building them in code”). <strong>Find on YouTube</strong> looks
        for courses and lectures you don't have yet.
    </p>
  )
  const body = (
    <>
      {intro}
      <form
        className="courses__group-row"
        onSubmit={(e) => {
          e.preventDefault()
          if (busy || !goal.trim()) return
          if (start) find()
          else load('suggest')
        }}
      >
        <label className="visually-hidden" htmlFor="curriculum-goal">
          What do you want to learn?
        </label>
        <input
          id="curriculum-goal"
          type="text"
          placeholder="What do you want to learn? (e.g. build AI agents)"
          value={goal}
          onChange={(e) => setGoal(e.target.value)}
        />
        {!start && (
          <>
            <button type="submit" className="button-primary" disabled={!!busy || !goal.trim()}>
              {busy === 'suggest' ? 'Looking through your library…' : 'Suggest'}
            </button>
            <button type="button" className="button-quiet" disabled={!!busy} onClick={() => load('list')}>
              {busy === 'list' ? 'Loading…' : 'Pick them myself'}
            </button>
          </>
        )}
        <button
          type={start ? 'submit' : 'button'}
          className={start ? 'button-primary' : 'button-quiet'}
          disabled={!!busy || !goal.trim()}
          onClick={start ? undefined : find}
        >
          {busy === 'find' ? 'Searching YouTube… (about half a minute)' : 'Find on YouTube'}
        </button>
      </form>
      {cands && (
        <>
          {cands.length === 0 ? (
            <p className="muted">{start ? 'Nothing found yet.' : 'Nothing in your library yet.'}</p>
          ) : (
            <ul className="courses__pick curriculum__pick">
              {cands.map((c) => (
                <li key={key(c)}>
                  <label className="checkbox">
                    <input
                      type="checkbox"
                      checked={picked.has(key(c))}
                      onChange={(e) => toggle(key(c), e.target.checked)}
                    />
                    <span>
                      {c.kind === 'course' ? 'Course: ' : ''}
                      {c.kind === 'youtube_playlist' && 'On YouTube, course: '}
                      {c.kind === 'youtube_video' && 'On YouTube: '}
                      {isFound(c) ? (
                        <a href={youtubeUrl(c)} target="_blank" rel="noreferrer">
                          {shortTitle(c.title)}
                        </a>
                      ) : (
                        shortTitle(c.title)
                      )}{' '}
                      <span className="muted">{c.detail}</span>
                      {c.reason && <span className="curriculum__reason">{c.reason}</span>}
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          )}
          {foundPicked && (
            <p className="hint">
              What you picked from YouTube joins your library, and its lectures are queued for tonight's analysis. The
              curriculum fills in as they're analyzed.
              {start && ' To start on the first lecture sooner, open the Queue in the menu and analyze it now.'}
            </p>
          )}
          <div className="curriculum__goal-help">
            <button
              type="button"
              className="button-quiet"
              disabled={!!busy || !goal.trim() || picked.size === 0}
              onClick={suggestGoal}
            >
              {busy === 'goal' ? 'Reading the lectures…' : 'Suggest a fuller goal'}
            </button>
            <span className="muted">
              The playlist is checked against the ideas your goal names; this names them from what you picked.
            </span>
          </div>
          {fuller && (
            <p className="hint curriculum__fuller" role="status">
              Suggested goal: “{fuller}”{' '}
              <button
                type="button"
                className="button-quiet"
                onClick={() => {
                  setGoal(fuller)
                  setFuller('')
                }}
              >
                Use it
              </button>
            </p>
          )}
          <div className="curriculum__order">
            <span className="muted">Order:</span>
            <fieldset className="segmented">
              <legend className="visually-hidden">Order</legend>
              <label className="segmented__option">
                <input type="radio" name="new-curriculum-order" checked={order === 'lectures'} onChange={() => setOrder('lectures')} />
                <span>Whole lectures</span>
              </label>
              <label className="segmented__option">
                <input type="radio" name="new-curriculum-order" checked={order === 'sections'} onChange={() => setOrder('sections')} />
                <span>Section by section</span>
              </label>
            </fieldset>
          </div>
          <div className="courses__group-row">
            <label className="visually-hidden" htmlFor="curriculum-title">
              Curriculum name
            </label>
            <input
              id="curriculum-title"
              type="text"
              placeholder="Name (optional)"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
            <button
              type="button"
              className="button-primary"
              disabled={!!busy || !goal.trim() || picked.size === 0}
              onClick={make}
            >
              {busy === 'make' ? 'Making…' : `Make the curriculum${picked.size ? ` (${picked.size})` : ''}`}
            </button>
          </div>
        </>
      )}
      {err && (
        <p className="form-error" role="alert">
          {err}
        </p>
      )}
    </>
  )
  return start ? (
    <section className={`start start--${mode}`} aria-labelledby={`${mode}-heading`} data-tour={tourId}>
      {body}
    </section>
  ) : (
    <details className="courses__group" data-tour="plan">
      <summary>Plan a curriculum</summary>
      {body}
    </details>
  )
}

/** A learning path: several courses as one, in the order picked. */
function CombineCourses({ courses }: { courses: Course[] }) {
  const [order, setOrder] = useState<string[]>([])
  const [title, setTitle] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  const toggle = (id: string, on: boolean) => setOrder((o) => (on ? [...o, id] : o.filter((x) => x !== id)))

  const make = async () => {
    setBusy(true)
    setErr('')
    try {
      const { course_id } = await api.combineCourses(title, order)
      navigate(`/c/${course_id}`)
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Could not combine the courses.')
      setBusy(false)
    }
  }

  return (
    <details className="courses__group" data-tour="combine">
      <summary>Combine courses into a learning path</summary>
      <p className="hint">
        Tick courses in the order to take them. The path is a course of its own: one playlist across all their
        lectures that leaves out what one teaches again, its checklist, questions and quiz.
      </p>
      <ul className="courses__pick">
        {courses.map((c) => (
          <li key={c.id}>
            <label className="checkbox">
              <input type="checkbox" checked={order.includes(c.id)} onChange={(e) => toggle(c.id, e.target.checked)} />
              {order.includes(c.id) && <span className="menu__count">{order.indexOf(c.id) + 1}</span>}
              {c.title}
            </label>
          </li>
        ))}
      </ul>
      <div className="courses__group-row">
        <label className="visually-hidden" htmlFor="path-title">
          Learning path name
        </label>
        <input
          id="path-title"
          type="text"
          placeholder="Name (optional)"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
        <button type="button" className="button-primary" onClick={make} disabled={busy || order.length < 2}>
          {busy ? 'Combining…' : 'Make the learning path'}
        </button>
      </div>
      {err && (
        <p className="form-error" role="alert">
          {err}
        </p>
      )}
    </details>
  )
}
