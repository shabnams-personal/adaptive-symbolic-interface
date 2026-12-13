import { useState, useEffect } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { sessionApi, feedbackApi } from '../services/api'
import type { RitualSession as Session } from '../types'
import AudioPlayer from '../components/AudioPlayer'

type AppPhase = 'loading' | 'session' | 'post_session' | 'done'

export default function RitualSession() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()

  const [session, setSession] = useState<Session | null>(null)
  const [appPhase, setAppPhase] = useState<AppPhase>('loading')
  const [postPainLevel, setPostPainLevel] = useState(5)
  const [perceivedBenefit, setPerceivedBenefit] = useState<number | null>(null)
  const [postNotes, setPostNotes] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!id) return
    sessionApi
      .getById(id)
      .then(({ data }) => {
        setSession(data)
        sessionApi.updateSession(id, { status: 'in_progress' })
        setAppPhase('session')
      })
      .catch(() => navigate('/dashboard'))
  }, [id, navigate])

  async function handlePostSessionSubmit() {
    if (!id || perceivedBenefit === null) return
    setSubmitting(true)
    setError('')
    try {
      await feedbackApi.submit(id, {
        phase: 'overall',
        post_pain_level: postPainLevel,
        perceived_benefit: perceivedBenefit,
        post_session_notes: postNotes || undefined,
      })
      await sessionApi.updateSession(id, { status: 'completed' })
      setAppPhase('done')
    } catch (err: unknown) {
      setError(
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ??
          'Failed to submit feedback'
      )
    } finally {
      setSubmitting(false)
    }
  }

  const audioUrl = session ? sessionApi.getAudioUrl(session.id) : ''

  if (appPhase === 'loading' || !session) {
    return (
      <div className="session-shell flex items-center justify-center">
        <div className="text-center">
          <div className="mx-auto mb-3 h-8 w-8 animate-spin rounded-full border-2 border-white border-t-transparent" />
          <p className="text-sm text-white/60">Preparing your quiet space…</p>
        </div>
      </div>
    )
  }

  return (
    <div className="session-shell flex flex-col">
      <div className="px-4 pt-4">
        <div className="mx-auto flex max-w-md items-center justify-between">
          <button
            onClick={() => navigate('/dashboard')}
            className="flex items-center gap-1 text-sm text-white/55 transition-colors hover:text-white"
          >
            <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
            </svg>
            Leave
          </button>
          <span className="text-xs tracking-wide text-white/45">Session {session.session_number}</span>
        </div>
      </div>

      <div className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center px-4 py-8">
        {appPhase === 'session' && (
          <div className="animate-fade-up space-y-8">
            <div className="text-center">
              <p className="mb-2 text-xs font-semibold uppercase tracking-[0.2em] text-white/45">
                Listen & settle
              </p>
              <h2 className="font-display text-2xl font-semibold text-white">
                Follow along at your pace
              </h2>
            </div>

            <AudioPlayer src={audioUrl} autoPlay onEnded={() => setAppPhase('post_session')} />

            {session.script_text && (
              <details className="rounded-[1.5rem] border border-white/10 bg-white/8 p-5 text-white/90 backdrop-blur-md open:pb-5">
                <summary className="cursor-pointer select-none text-sm font-medium text-white/75">
                  Read along
                </summary>
                <div className="mt-4 max-h-72 space-y-3 overflow-y-auto pr-1 text-sm leading-relaxed text-white/80">
                  {session.script_text
                    .split(/\n\s*\n/)
                    .map((paragraph) => paragraph.trim())
                    .filter(Boolean)
                    .map((paragraph, i) => (
                      <p key={i}>{paragraph}</p>
                    ))}
                </div>
              </details>
            )}

            <button
              type="button"
              onClick={() => setAppPhase('post_session')}
              className="w-full text-center text-xs text-white/40 underline-offset-2 hover:text-white/70 hover:underline"
            >
              Skip to check-in
            </button>
          </div>
        )}

        {appPhase === 'post_session' && (
          <div className="animate-fade-up rounded-[1.75rem] bg-white p-6 shadow-2xl space-y-5">
            <div className="text-center">
              <h2 className="font-display text-xl font-semibold text-ink">How was that?</h2>
              <p className="mt-1 text-sm text-ink-soft">
                A quick check-in helps personalise what comes next.
              </p>
            </div>

            {error && (
              <div className="rounded-2xl border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger">
                {error}
              </div>
            )}

            <div>
              <label className="mb-2 block text-sm font-medium text-ink">
                Current pain level:{' '}
                <span className="font-semibold text-sea">{postPainLevel}/10</span>
              </label>
              <input
                type="range"
                min={1}
                max={10}
                value={postPainLevel}
                onChange={(e) => setPostPainLevel(parseInt(e.target.value))}
                className="asi-range"
              />
              <div className="mt-1 flex justify-between text-xs text-ink-soft">
                <span>1 — Mild</span>
                <span>10 — Severe</span>
              </div>
            </div>

            <div>
              <label className="mb-2 block text-sm font-medium text-ink">
                How beneficial was this session?
              </label>
              <div className="flex gap-2">
                {[1, 2, 3, 4, 5].map((n) => (
                  <button
                    key={n}
                    type="button"
                    onClick={() => setPerceivedBenefit(n)}
                    className={`flex-1 rounded-xl border py-2.5 text-sm font-semibold transition-all ${
                      perceivedBenefit === n
                        ? 'border-sea bg-sea text-white shadow-sm'
                        : 'border-line text-ink-soft hover:border-sea/40'
                    }`}
                  >
                    {n}
                  </button>
                ))}
              </div>
              <div className="mt-1 flex justify-between text-xs text-ink-soft">
                <span>Not helpful</span>
                <span>Very helpful</span>
              </div>
            </div>

            <div>
              <label className="mb-1.5 block text-sm font-medium text-ink">
                Any notes? <span className="font-normal text-ink-soft">(optional)</span>
              </label>
              <textarea
                value={postNotes}
                onChange={(e) => setPostNotes(e.target.value)}
                rows={2}
                className="asi-input resize-none"
                placeholder="How are you feeling?"
              />
            </div>

            <button
              onClick={handlePostSessionSubmit}
              disabled={submitting || perceivedBenefit === null}
              className="asi-btn asi-btn-primary w-full"
            >
              {submitting ? 'Saving…' : 'Finish session'}
            </button>
          </div>
        )}

        {appPhase === 'done' && (
          <div className="animate-fade-up space-y-7 text-center">
            <div className="breathing-orb" aria-hidden>
              <span className="breathing-orb__ring" />
              <span className="breathing-orb__core" />
            </div>
            <div>
              <h2 className="font-display text-3xl font-semibold text-white">Well done</h2>
              <p className="mx-auto mt-2 max-w-xs text-sm text-white/60">
                Your feedback helps shape tomorrow&apos;s guidance.
              </p>
            </div>
            <button
              onClick={() => navigate('/dashboard')}
              className="asi-btn w-full bg-white font-semibold text-sea-deep shadow-lg hover:bg-foam"
            >
              Return home
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
