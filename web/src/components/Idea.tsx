import { useEffect, useState, type FormEvent } from 'react'
import {
  ApiError,
  api,
  type CurriculumCandidate,
  type IdeaAnswer,
  type IdeaMatch,
  type IdeaTurn,
  type RelatedIdeas,
} from '../api'
import { clock, duration } from '../format'
import { linkProps } from '../router'

/** A stretch of some analyzed video to play: a matching section, or a moment an explanation cites. */
export interface IdeaClip {
  analysis_id: string
  video_id: string
  start_s: number
  end_s: number
  title: string
  video_title: string
}

const OPEN_KEY = 'curio.idea.open'

/**
 * More on this idea: where else the library teaches what the part playing teaches, an
 * explanation drawn from all of it, and videos on YouTube for the idea.
 */
export function MoreOnThisIdea(props: {
  analysisId: string
  sectionIds: string[]
  title: string
  onPlay: (clip: IdeaClip) => void
}) {
  const { analysisId } = props
  const sectionKey = props.sectionIds.join(',')
  const [open, setOpen] = useState(() => localStorage.getItem(OPEN_KEY) === '1')
  const key = `${analysisId}:${sectionKey}`
  // What the library holds for a part, kept with the part it is for.
  const [result, setResult] = useState<{ key: string; related?: RelatedIdeas; err?: string } | null>(null)
  const related = result?.key === key ? (result.related ?? null) : null
  const err = result?.key === key ? (result.err ?? '') : ''

  useEffect(() => {
    if (!open || !sectionKey) return
    let stopped = false
    api.relatedIdeas(analysisId, sectionKey.split(',')).then(
      (r) => !stopped && setResult({ key, related: r }),
      (e) => !stopped && setResult({ key, err: e instanceof ApiError ? e.message : 'Could not search your library.' }),
    )
    return () => {
      stopped = true
    }
  }, [open, analysisId, sectionKey, key])

  const toggle = () => {
    localStorage.setItem(OPEN_KEY, open ? '0' : '1')
    setOpen(!open)
  }

  return (
    <section className="idea" aria-label="More on this idea">
      <button type="button" className="idea__toggle" aria-expanded={open} onClick={toggle}>
        <span>More on this idea</span>
        <span className="muted">{props.title}</span>
      </button>
      {open && (
        <div className="idea__body">
          {err && (
            <p className="form-error" role="alert">
              {err}
            </p>
          )}
          {!related && !err && <p className="muted">Looking through your library…</p>}
          {related && <Related related={related} onPlay={props.onPlay} />}
          {related && <Explain key={`${analysisId}:${sectionKey}`} related={related} onPlay={props.onPlay} />}
          {related && <FindOnYouTube key={`yt:${sectionKey}`} related={related} />}
        </div>
      )}
    </section>
  )
}

function Related({ related, onPlay }: { related: RelatedIdeas; onPlay: (clip: IdeaClip) => void }) {
  const play = (m: IdeaMatch, videoTitle: string) =>
    onPlay({ ...m, video_title: videoTitle, title: m.title })
  const nothing = related.elsewhere.length === 0 && related.here.length === 0
  return (
    <>
      {nothing && (
        <p className="muted">
          Nothing else in your library ({related.videos_searched} videos) teaches this. Ask Curio to explain it, or
          look for videos on YouTube below.
        </p>
      )}
      {related.elsewhere.length > 0 && (
        <>
          <h3 className="idea__heading">In your other videos</h3>
          <ul className="idea__sources">
            {related.elsewhere.map((src) => (
              <li key={src.analysis_id}>
                <p className="idea__video">
                  {src.title}
                  {src.courses.length > 0 && <span className="muted"> ({src.courses.join(', ')})</span>}
                </p>
                <MatchList matches={src.matches} onPlay={(m) => play(m, src.title)} />
              </li>
            ))}
          </ul>
        </>
      )}
      {related.here.length > 0 && (
        <>
          <h3 className="idea__heading">Also in this video</h3>
          <MatchList matches={related.here} onPlay={(m) => play(m, '')} />
        </>
      )}
      {!nothing && (
        <p className="hint">
          {related.search === 'semantic'
            ? `Matched by meaning across ${related.videos_searched} videos.`
            : `Matched by shared words across ${related.videos_searched} videos (the embedding model isn't available, so this is rougher).`}
        </p>
      )}
    </>
  )
}

function MatchList({ matches, onPlay }: { matches: IdeaMatch[]; onPlay: (m: IdeaMatch) => void }) {
  return (
    <ul className="idea__matches">
      {matches.map((m) => (
        <li key={`${m.analysis_id}:${m.section_id}`}>
          <button type="button" className="idea__match" onClick={() => onPlay(m)}>
            <span className="idea__time">{clock(m.start_s)}</span>
            <span>
              <span className="idea__title">{m.title}</span>
              {m.close && <span className="idea__close"> Close match</span>}
              <span className="idea__meta">
                {' '}
                {duration(m.end_s - m.start_s)}. {m.what_you_learn}
              </span>
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}

/** An explanation of the idea from the part and the library's other sections on it, with follow-ups. */
function Explain({ related, onPlay }: { related: RelatedIdeas; onPlay: (clip: IdeaClip) => void }) {
  const [answers, setAnswers] = useState<IdeaAnswer[]>([])
  const [pending, setPending] = useState('')
  const [question, setQuestion] = useState('')
  const [err, setErr] = useState('')
  const others = related.elsewhere.length

  const ask = async (q: string) => {
    if (pending) return
    setPending(q || 'Explain this idea')
    setErr('')
    setQuestion('')
    const history: IdeaTurn[] = answers.map((a) => ({
      question: a.question,
      answer: a.parts.map((p) => p.text).join(' '),
    }))
    try {
      const a = await api.explainIdea(related.analysis_id, related.section_ids, q, history)
      setAnswers((list) => [...list, a])
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Could not explain that.')
      setQuestion(q)
    } finally {
      setPending('')
    }
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (question.trim()) ask(question.trim())
  }

  return (
    <div className="idea__explain">
      <h3 className="idea__heading">Understand it better</h3>
      {answers.length === 0 && !pending && (
        <>
          <p className="muted">
            Curio reads this part{others ? ` and the matching sections of ${Math.min(others, 5)} other video${others === 1 ? '' : 's'}` : ''}{' '}
            and explains the idea step by step, saying what each adds. Anything not from your videos is marked.
          </p>
          <button type="button" className="button-primary" onClick={() => ask('')}>
            Explain it with my videos
          </button>
        </>
      )}
      {answers.map((a, i) => (
        <div key={i} className="qa">
          <p className="qa__question">{a.question}</p>
          <div className="qa__answer">
            {!a.covered && <p className="qa__notcovered">Your videos don't cover this.</p>}
            {a.parts.map((p) => (
              <p key={p.text}>
                {p.text}
                {p.citations.map((c) => {
                  const src = a.sources.find((s) => s.position === c.lecture)
                  const label = c.lecture === 1 ? clock(c.start_s) : `Source ${c.lecture}, ${clock(c.start_s)}`
                  return (
                    <span key={`${c.video_id}:${c.start_s}`}>
                      {' '}
                      <button
                        type="button"
                        className="timelink"
                        title={src?.title}
                        aria-label={`Watch ${src?.title ?? 'the video'} from ${clock(c.start_s)}`}
                        onClick={() =>
                          onPlay({
                            analysis_id: c.analysis_id,
                            video_id: c.video_id,
                            start_s: c.start_s,
                            end_s: c.start_s + 180,
                            title: '',
                            video_title: c.lecture === 1 ? '' : (src?.title ?? ''),
                          })
                        }
                      >
                        {label}
                      </button>
                    </span>
                  )
                })}
              </p>
            ))}
            {a.outside_knowledge && (
              <aside className="qa__outside" aria-label="Not from your videos">
                <strong>Not from your videos.</strong> {a.outside_knowledge}
              </aside>
            )}
            {a.sources.length > 1 && (
              <ol className="idea__read" aria-label="Sources read">
                {a.sources.map((s) => (
                  <li key={s.position} value={s.position}>
                    Source {s.position}: {s.title}
                    {s.position === 1 && <span className="muted"> (this part)</span>}
                  </li>
                ))}
              </ol>
            )}
            {a.warnings.length > 0 && (
              <ul className="qa__warnings">
                {a.warnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
      ))}
      {pending && (
        <div className="qa qa--pending" aria-live="polite">
          <p className="qa__question">{pending}</p>
          <p className="muted">Reading the sources… about half a minute with a local model.</p>
        </div>
      )}
      {err && (
        <p className="form-error" role="alert">
          {err}
        </p>
      )}
      {answers.length > 0 && (
        <form className="ask__form" onSubmit={submit}>
          <label htmlFor="idea-question" className="field-label">
            Ask about this idea
          </label>
          <div className="ask__row">
            <textarea
              id="idea-question"
              rows={2}
              maxLength={1000}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault()
                  if (question.trim()) ask(question.trim())
                }
              }}
              placeholder="Why does it… What happens when…"
              disabled={!!pending}
            />
            <button type="submit" className="button-primary" disabled={!!pending || !question.trim()}>
              Ask
            </button>
          </div>
        </form>
      )}
    </div>
  )
}

type Added = Record<string, 'now' | 'queued' | 'busy' | string>

/** Videos on YouTube that explain the idea, to analyze now or tonight. */
function FindOnYouTube({ related }: { related: RelatedIdeas }) {
  const [topic, setTopic] = useState(related.youtube_query)
  const [found, setFound] = useState<CurriculumCandidate[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [added, setAdded] = useState<Added>({})

  const find = async (e: FormEvent) => {
    e.preventDefault()
    if (!topic.trim() || busy) return
    setBusy(true)
    setErr('')
    try {
      setFound(await api.findIdeaVideos(topic.trim()))
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Could not search YouTube.')
    } finally {
      setBusy(false)
    }
  }

  const add = async (c: CurriculumCandidate, queue: boolean) => {
    setAdded((a) => ({ ...a, [c.id]: 'busy' }))
    try {
      const prefs = await api.defaultPreferences()
      const goal = { profile: prefs.profile, custom_objective: `Understand ${topic.trim()}`, target_minutes: null }
      const r = await api.analyze(`https://www.youtube.com/watch?v=${c.id}`, goal, false, queue)
      setAdded((a) => ({ ...a, [c.id]: queue ? 'queued' : `now:${r.analysis_id}` }))
    } catch (e) {
      setAdded((a) => ({ ...a, [c.id]: `error:${e instanceof ApiError ? e.message : 'That didn’t work.'}` }))
    }
  }

  return (
    <div className="idea__youtube">
      <h3 className="idea__heading">Find more on YouTube</h3>
      <form className="idea__search" onSubmit={find}>
        <label htmlFor="idea-topic" className="visually-hidden">
          What to look for
        </label>
        <input id="idea-topic" type="text" value={topic} maxLength={80} onChange={(e) => setTopic(e.target.value)} />
        <button type="submit" className="button-quiet" disabled={busy || !topic.trim()}>
          {busy ? 'Searching…' : 'Find videos'}
        </button>
      </form>
      <p className="hint">
        One YouTube search, judged by titles and channels (about half a minute). Results are kept for a week, and
        Curio searches at most 10 times a day so YouTube doesn't block this computer.
      </p>
      {err && (
        <p className="form-error" role="alert">
          {err}
        </p>
      )}
      {found && found.length === 0 && <p className="muted">YouTube found nothing worth watching for this.</p>}
      {found && found.length > 0 && (
        <ul className="idea__found">
          {found.map((c) => {
            const state = added[c.id] ?? ''
            return (
              <li key={c.id}>
                <a className="idea__title" href={`https://www.youtube.com/watch?v=${c.id}`} target="_blank" rel="noreferrer">
                  {c.title}
                </a>
                <span className="idea__meta"> {c.detail}</span>
                <p className="idea__reason">{c.reason}</p>
                {state === '' || state === 'busy' ? (
                  <div className="idea__add">
                    <button type="button" className="button-quiet" disabled={state === 'busy'} onClick={() => add(c, false)}>
                      Analyze now
                    </button>
                    <button type="button" className="button-quiet" disabled={state === 'busy'} onClick={() => add(c, true)}>
                      Queue for tonight
                    </button>
                  </div>
                ) : state === 'queued' ? (
                  <p className="hint">Queued for tonight, for “Understand {topic.trim()}”.</p>
                ) : state.startsWith('now:') ? (
                  <p className="hint">
                    Analyzing. <a {...linkProps(`/v/${state.slice(4)}`)}>Open its page</a>; it joins your library when done.
                  </p>
                ) : (
                  <p className="form-error">{state.slice(6)}</p>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
