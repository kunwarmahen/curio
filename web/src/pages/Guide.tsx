import { TOURS, startAllTours, startTour, useToursDone } from '../tours'

/** Every walkthrough: take one again, take them all, or read one without the tour. */
export function GuidePage() {
  const done = useToursDone()
  const steps = TOURS.reduce((n, t) => n + t.steps.length, 0)
  return (
    <main className="page guide">
      <h1>Walkthroughs</h1>
      <p className="muted page__lede">
        Short tours of Curio that point at each part of a page and say what it is for. Take them as often as you
        like; your own videos and courses are used, and nothing is changed. Each can also be read here instead.
      </p>
      <div className="guide__all">
        <button type="button" className="button-primary" onClick={startAllTours}>
          Tour the whole site
        </button>
        <span className="muted">
          All {TOURS.length} walkthroughs, one after another: {steps} steps, about {Math.round(steps / 4)} minutes.
        </span>
      </div>
      <ol className="guide__list">
        {TOURS.map((t) => (
          <li key={t.id} className="guide__tour">
            <div className="guide__head">
              <h2 className="guide__title">
                {t.title}
                {done.includes(t.id) && <span className="guide__done">Taken</span>}
              </h2>
              <button type="button" className="button-quiet" onClick={() => startTour(t.id)}>
                {done.includes(t.id) ? 'Take it again' : 'Start'}
              </button>
            </div>
            <p className="muted">
              {t.blurb} {t.steps.length} step{t.steps.length === 1 ? '' : 's'}.
            </p>
            <details className="guide__read">
              <summary>Read it instead</summary>
              <ol>
                {t.steps.map((s) => (
                  <li key={s.title}>
                    <strong>{s.title}.</strong> {s.body}
                  </li>
                ))}
              </ol>
            </details>
          </li>
        ))}
      </ol>
    </main>
  )
}
