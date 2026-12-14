import { useState, useEffect, useCallback } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { sessionApi, patientApi } from '../services/api'
import type { RitualSession, PatientProfile } from '../types'
import BrandMark from '../components/BrandMark'

const STATUS_CONFIG: Record<string, { label: string; chip: string }> = {
  ready: {
    label: 'Ready when you are',
    chip: 'bg-success-soft text-success',
  },
  generating: {
    label: 'Preparing your session…',
    chip: 'bg-sea-soft text-sea-deep',
  },
  in_progress: {
    label: 'In progress',
    chip: 'bg-apricot-soft text-apricot',
  },
  completed: {
    label: 'Completed today',
    chip: 'bg-mist text-ink-soft',
  },
  failed: {
    label: 'Generation failed',
    chip: 'bg-danger-soft text-danger',
  },
  scheduled: {
    label: 'Scheduled',
    chip: 'bg-mist text-ink-soft',
  },
  skipped: {
    label: 'Skipped',
    chip: 'bg-mist text-ink-soft',
  },
}

function greetingForNow() {
  const h = new Date().getHours()
  if (h < 12) return 'Good morning'
  if (h < 17) return 'Good afternoon'
  return 'Good evening'
}

export default function Dashboard() {
  const navigate = useNavigate()
  const [profile, setProfile] = useState<PatientProfile | null>(null)
  const [session, setSession] = useState<RitualSession | null>(null)
  const [loading, setLoading] = useState(true)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState('')

  const loadData = useCallback(async () => {
    try {
      const [profileRes, sessionRes] = await Promise.allSettled([
        patientApi.getProfile(),
        sessionApi.getCurrent(),
      ])
      if (profileRes.status === 'fulfilled') {
        setProfile(profileRes.value.data)
      } else {
        navigate('/onboarding')
        return
      }
      if (sessionRes.status === 'fulfilled') {
        setSession(sessionRes.value.data)
      }
    } catch {
      navigate('/onboarding')
    } finally {
      setLoading(false)
    }
  }, [navigate])

  useEffect(() => {
    loadData()
  }, [loadData])

  useEffect(() => {
    if (session?.status !== 'generating') return
    const interval = setInterval(async () => {
      try {
        const { data } = await sessionApi.getCurrent()
        setSession(data)
        if (data.status !== 'generating') clearInterval(interval)
      } catch {
        clearInterval(interval)
      }
    }, 5000)
    return () => clearInterval(interval)
  }, [session?.status])

  async function handleStartSession() {
    setGenerating(true)
    setError('')
    try {
      const { data } = await sessionApi.generate()
      setSession(data)
      if (data.status === 'ready' || data.status === 'in_progress') {
        navigate(`/session/${data.id}`)
      }
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ??
        'Failed to start session generation'
      setError(msg)
    } finally {
      setGenerating(false)
    }
  }

  function handleOpenSession() {
    if (session) navigate(`/session/${session.id}`)
  }

  function handleSignOut() {
    localStorage.removeItem('token')
    localStorage.removeItem('role')
    navigate('/login')
  }

  if (loading) {
    return (
      <div className="app-shell flex items-center justify-center">
        <div className="text-center">
          <div className="mx-auto mb-3 h-9 w-9 animate-spin rounded-full border-2 border-sea border-t-transparent" />
          <p className="text-sm text-ink-soft">Settling in…</p>
        </div>
      </div>
    )
  }

  const statusConf = session ? (STATUS_CONFIG[session.status] ?? STATUS_CONFIG.scheduled) : null

  return (
    <div className="app-shell">
      <header className="sticky top-0 z-20 border-b border-line/60 bg-foam/75 px-4 py-3 backdrop-blur-md">
        <div className="mx-auto flex max-w-lg items-center justify-between">
          <div className="flex items-center gap-2.5">
            <BrandMark size="sm" />
            <span className="font-display text-base font-semibold text-ink">Psymedics</span>
          </div>
          <button
            onClick={handleSignOut}
            className="text-xs font-medium text-ink-soft transition-colors hover:text-ink"
          >
            Sign out
          </button>
        </div>
      </header>

      <main className="mx-auto max-w-lg space-y-6 px-4 py-7 animate-fade-up">
        <section>
          <p className="text-sm text-ink-soft">{greetingForNow()}</p>
          <h1 className="font-display mt-1 text-3xl font-semibold tracking-tight text-ink">
            {profile?.first_name}
          </h1>
          <p className="mt-2 max-w-sm text-sm leading-relaxed text-ink-soft">
            Your personalised comfort session is here when you need a quiet moment.
          </p>
        </section>

        {error && (
          <div className="rounded-2xl border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger">
            {error}
          </div>
        )}

        {/* Today's focus — Comfort Talk style: one clear action */}
        <section className="relative overflow-hidden rounded-[1.75rem] bg-gradient-to-br from-ocean via-ocean-mid to-sea-deep p-6 text-white shadow-[0_24px_50px_rgba(12,47,44,0.28)]">
          <div
            className="pointer-events-none absolute -right-8 -top-10 h-40 w-40 rounded-full bg-sea-glow/25 blur-2xl"
            aria-hidden
          />
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-white/55">
            Today&apos;s session
          </p>

          {!session ? (
            <div className="relative mt-5">
              <h2 className="font-display text-2xl font-semibold">Begin when you feel ready</h2>
              <p className="mt-2 text-sm text-white/65">
                We&apos;ll prepare a short guided practice tailored to you.
              </p>
              <button
                onClick={handleStartSession}
                disabled={generating}
                className="asi-btn asi-btn-warm mt-6 w-full"
              >
                {generating ? 'Preparing…' : 'Prepare my session'}
              </button>
            </div>
          ) : (
            <div className="relative mt-5">
              <span className={`asi-chip mb-4 ${statusConf?.chip}`}>{statusConf?.label}</span>

              {session.status === 'generating' && (
                <div className="mt-2 flex items-center gap-3">
                  <div className="h-5 w-5 shrink-0 animate-spin rounded-full border-2 border-white/80 border-t-transparent" />
                  <p className="text-sm text-white/70">
                    Crafting your audio — this can take a few minutes. Stay on this page or come back
                    shortly.
                  </p>
                </div>
              )}

              {session.status === 'failed' && (
                <div className="mt-3">
                  {session.error_message && (
                    <p className="mb-3 text-sm text-red-200">{session.error_message}</p>
                  )}
                  <button
                    onClick={handleStartSession}
                    disabled={generating}
                    className="asi-btn w-full bg-white/15 text-white hover:bg-white/25"
                  >
                    Try again
                  </button>
                </div>
              )}

              {(session.status === 'ready' || session.status === 'in_progress') && (
                <>
                  <h2 className="font-display text-2xl font-semibold">
                    {session.status === 'in_progress' ? 'Continue your practice' : 'Your session is ready'}
                  </h2>
                  <p className="mt-2 text-sm text-white/65">
                    Find a comfortable position, then listen at your own pace.
                  </p>
                  <button onClick={handleOpenSession} className="asi-btn asi-btn-warm mt-6 w-full">
                    {session.status === 'in_progress' ? 'Continue listening' : 'Start listening'}
                  </button>
                </>
              )}

              {session.status === 'completed' && (
                <div className="mt-2">
                  <h2 className="font-display text-2xl font-semibold">Nice work today</h2>
                  <p className="mt-2 text-sm text-white/65">
                    Your session is complete. Come back tomorrow for the next one.
                  </p>
                </div>
              )}
            </div>
          )}
        </section>

        <section className="grid grid-cols-2 gap-3">
          <div className="rounded-2xl border border-line/80 bg-white/55 px-4 py-4 text-center backdrop-blur-sm">
            <p className="font-display text-2xl font-semibold text-sea">
              {session?.session_number ?? 0}
            </p>
            <p className="mt-1 text-xs text-ink-soft">Sessions so far</p>
          </div>
          <div className="rounded-2xl border border-line/80 bg-white/55 px-4 py-4 text-center backdrop-blur-sm">
            <p className="font-display text-2xl font-semibold text-apricot">
              {profile?.pain_level_baseline ?? '—'}
            </p>
            <p className="mt-1 text-xs text-ink-soft">Baseline pain /10</p>
          </div>
        </section>

        <nav className="divide-y divide-line/70 overflow-hidden rounded-2xl border border-line/80 bg-white/55 backdrop-blur-sm">
          <Link
            to="/history"
            className="flex items-center justify-between px-4 py-3.5 transition-colors hover:bg-white/70"
          >
            <span className="text-sm font-medium text-ink">Session history</span>
            <svg className="h-4 w-4 text-ink-soft" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
            </svg>
          </Link>
          <Link
            to="/onboarding"
            className="flex items-center justify-between px-4 py-3.5 transition-colors hover:bg-white/70"
          >
            <span className="text-sm font-medium text-ink">Voice & preferences</span>
            <svg className="h-4 w-4 text-ink-soft" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
            </svg>
          </Link>
        </nav>
      </main>
    </div>
  )
}
