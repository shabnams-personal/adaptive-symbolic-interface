import { useState, useEffect } from 'react'
import { Link } from 'react-router-dom'
import { sessionApi, feedbackApi } from '../services/api'
import type { RitualSession, SessionFeedback } from '../types'

const STATUS_BADGE: Record<string, string> = {
  completed: 'bg-success-soft text-success',
  in_progress: 'bg-apricot-soft text-apricot',
  generating: 'bg-sea-soft text-sea-deep',
  ready: 'bg-sea-soft text-sea-deep',
  failed: 'bg-danger-soft text-danger',
  skipped: 'bg-mist text-ink-soft',
  scheduled: 'bg-mist text-ink-soft',
}

function formatDate(dateStr: string) {
  return new Date(dateStr).toLocaleDateString('en-US', {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
  })
}

function RatingDot({ rating }: { rating: string }) {
  const color =
    rating === 'helping' ? 'bg-success' : rating === 'not_helping' ? 'bg-danger' : 'bg-ink-soft/40'
  return <span className={`inline-block h-2 w-2 rounded-full ${color}`} title={rating} />
}

export default function SessionHistory() {
  const [sessions, setSessions] = useState<RitualSession[]>([])
  const [feedbackMap, setFeedbackMap] = useState<Record<string, SessionFeedback[]>>({})
  const [loading, setLoading] = useState(true)
  const [expanded, setExpanded] = useState<string | null>(null)

  useEffect(() => {
    sessionApi
      .getHistory()
      .then(({ data }) => {
        setSessions(data)
        const completed = data.filter((s: RitualSession) => s.status === 'completed')
        Promise.all(
          completed.map((s: RitualSession) =>
            feedbackApi.getAll(s.id).then(({ data: fb }) => ({ id: s.id, fb }))
          )
        ).then((results) => {
          const map: Record<string, SessionFeedback[]> = {}
          results.forEach(({ id, fb }) => {
            map[id] = fb
          })
          setFeedbackMap(map)
        })
      })
      .finally(() => setLoading(false))
  }, [])

  if (loading) {
    return (
      <div className="app-shell flex items-center justify-center">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-sea border-t-transparent" />
      </div>
    )
  }

  return (
    <div className="app-shell">
      <header className="sticky top-0 z-20 border-b border-line/60 bg-foam/75 px-4 py-3 backdrop-blur-md">
        <div className="mx-auto flex max-w-lg items-center gap-3">
          <Link to="/dashboard" className="text-ink-soft transition-colors hover:text-ink">
            <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
            </svg>
          </Link>
          <h1 className="font-display text-lg font-semibold text-ink">Your journey</h1>
        </div>
      </header>

      <main className="mx-auto max-w-lg space-y-3 px-4 py-6 animate-fade-up">
        {sessions.length === 0 && (
          <div className="py-14 text-center">
            <p className="text-sm text-ink-soft">No sessions yet. Your first practice starts from home.</p>
            <Link to="/dashboard" className="mt-4 inline-block text-sm font-semibold text-sea">
              Go to dashboard →
            </Link>
          </div>
        )}

        {sessions.map((session) => {
          const feedback = feedbackMap[session.id] ?? []
          const overall = feedback.find((f) => f.phase === 'overall')
          const phaseRatings = feedback.filter((f) => f.in_session_rating && f.phase !== 'overall')
          const isExpanded = expanded === session.id

          return (
            <div
              key={session.id}
              className="overflow-hidden rounded-2xl border border-line/80 bg-white/65 backdrop-blur-sm"
            >
              <button
                className="w-full px-4 py-4 text-left"
                onClick={() => setExpanded(isExpanded ? null : session.id)}
              >
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-sm font-semibold text-ink">
                      Session {session.session_number}
                      <span className="font-normal text-ink-soft"> — {formatDate(session.session_date)}</span>
                    </p>
                    <div className="mt-2 flex items-center gap-2">
                      <span
                        className={`asi-chip ${STATUS_BADGE[session.status] ?? STATUS_BADGE.scheduled}`}
                      >
                        {session.status.replace('_', ' ')}
                      </span>
                      {phaseRatings.length > 0 && (
                        <div className="flex items-center gap-1">
                          {phaseRatings.map((f, i) => (
                            <RatingDot key={i} rating={f.in_session_rating!} />
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                  <svg
                    className={`h-4 w-4 text-ink-soft transition-transform ${isExpanded ? 'rotate-180' : ''}`}
                    fill="none"
                    viewBox="0 0 24 24"
                    stroke="currentColor"
                  >
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                  </svg>
                </div>
              </button>

              {isExpanded && (
                <div className="space-y-3 border-t border-line/60 px-4 py-4 text-sm">
                  <div className="grid grid-cols-2 gap-3">
                    <div className="rounded-xl bg-mist/70 p-3">
                      <p className="mb-1 text-xs text-ink-soft">Intervention</p>
                      <p className="text-xs font-medium text-ink">
                        {session.intervention_type.replace('_', ' ')}
                      </p>
                    </div>
                    <div className="rounded-xl bg-mist/70 p-3">
                      <p className="mb-1 text-xs text-ink-soft">Valence</p>
                      <p className="text-xs font-medium text-ink">
                        {(session.valence_dial * 100).toFixed(0)}%
                      </p>
                    </div>
                  </div>

                  {phaseRatings.length > 0 && (
                    <div>
                      <p className="mb-2 text-xs text-ink-soft">Phase feedback</p>
                      <div className="flex gap-2">
                        {phaseRatings.map((f, i) => (
                          <div key={i} className="flex-1 text-center">
                            <p className="text-xs capitalize text-ink-soft">{f.phase}</p>
                            <p
                              className={`mt-0.5 text-xs font-medium capitalize ${
                                f.in_session_rating === 'helping'
                                  ? 'text-success'
                                  : f.in_session_rating === 'not_helping'
                                    ? 'text-danger'
                                    : 'text-ink-soft'
                              }`}
                            >
                              {f.in_session_rating?.replace('_', ' ')}
                            </p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {overall && (
                    <div className="space-y-1 rounded-xl bg-sea-soft/60 p-3">
                      <p className="text-xs font-medium text-ink-soft">Post-session</p>
                      {overall.post_pain_level && (
                        <p className="text-xs text-ink">
                          Pain level:{' '}
                          <span className="font-semibold">{overall.post_pain_level}/10</span>
                        </p>
                      )}
                      {overall.perceived_benefit && (
                        <p className="text-xs text-ink">
                          Benefit:{' '}
                          <span className="font-semibold">{overall.perceived_benefit}/5</span>
                        </p>
                      )}
                      {overall.post_session_notes && (
                        <p className="mt-1 text-xs italic text-ink-soft">
                          &ldquo;{overall.post_session_notes}&rdquo;
                        </p>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          )
        })}
      </main>
    </div>
  )
}
