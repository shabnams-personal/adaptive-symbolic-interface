import { useState, useRef, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { patientApi, sessionApi } from '../services/api'
import QuestionnairePanel from '../components/questionnaire/QuestionnairePanel'
import {
  QUESTIONNAIRES,
  emptyAnswers,
  isQuestionnaireComplete,
  type QuestionnaireAnswers,
  type QuestionnaireId,
} from '../data/questionnaires'

const VOICES = [
  { id: 'aoede', label: 'Relaxed', desc: 'Light and easy, for calm sessions' },
  { id: 'leda', label: 'Gentle', desc: 'Soft and friendly' },
  { id: 'kore', label: 'Steady', desc: 'Grounded and reassuring' },
  { id: 'charon', label: 'Clear', desc: 'Measured, for step-by-step guidance' },
  { id: 'puck', label: 'Bright', desc: 'Lively; may feel less calming' },
  { id: 'fenrir', label: 'Energetic', desc: 'Most lively; least suited to relaxation' },
] as const
const VOICE_IDS = new Set<string>(VOICES.map((v) => v.id))
const GENDERS = ['Male', 'Female', 'Non-binary', 'Prefer not to say', 'Other']
const TONES = [
  {
    value: 'direct_informative',
    label: 'Direct & Informative',
    desc: 'Clear, factual guidance focused on what to do',
  },
  {
    value: 'balanced',
    label: 'Balanced',
    desc: 'A mix of practical information and emotional support',
  },
  {
    value: 'supportive_sustaining',
    label: 'Supportive & Sustaining',
    desc: 'Warm, encouraging language focused on how you feel',
  },
]

/** Major onboarding phases. Questionnaires are a nested sub-flow inside step 3. */
const PHASES = [
  { id: 'basics', label: 'About you' },
  { id: 'pain', label: 'Pain' },
  { id: 'assessment', label: 'Assessment' },
  { id: 'preferences', label: 'Preferences' },
  { id: 'review', label: 'Review' },
] as const

type PhaseId = (typeof PHASES)[number]['id']

interface FormData {
  first_name: string
  age: string
  gender: string
  pain_level_baseline: number
  tone_preference: string
  voice_preference: string
  communication_style: string
  /** Kept for API compatibility until scoring maps questionnaire → bands. */
  absorption: 'low' | 'high'
  anxiety: 'low' | 'high'
  autonomy: 'low' | 'high'
  dissociation: 'low' | 'high'
  questionnaire: QuestionnaireAnswers
}

const DEFAULT_FORM: FormData = {
  first_name: '',
  age: '',
  gender: '',
  pain_level_baseline: 5,
  tone_preference: 'balanced',
  voice_preference: 'leda',
  communication_style: '',
  absorption: 'low',
  anxiety: 'low',
  autonomy: 'low',
  dissociation: 'low',
  questionnaire: emptyAnswers(),
}

function getDraftKey(): string {
  let userId = 'anon'
  try {
    const token = localStorage.getItem('token')
    if (token) {
      const payload = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
      userId = JSON.parse(atob(payload)).sub ?? 'anon'
    }
  } catch {
    // fall back to the shared anonymous key
  }
  return `asi_onboarding_draft:${userId}`
}

function loadDraft(key: string): {
  form: FormData
  phase: PhaseId
  questionnaireIndex: number
} | null {
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return null
    const saved = JSON.parse(raw) as {
      form?: Partial<FormData>
      phase?: PhaseId
      step?: number
      questionnaireIndex?: number
    }
    // Migrate older drafts that used numeric `step` 1–4.
    let phase: PhaseId = 'basics'
    if (saved.phase && PHASES.some((p) => p.id === saved.phase)) {
      phase = saved.phase
    } else if (typeof saved.step === 'number') {
      const legacy: PhaseId[] = ['basics', 'pain', 'preferences', 'review']
      phase = legacy[Math.min(Math.max(saved.step, 1), 4) - 1] ?? 'basics'
    }
    const form: FormData = {
      ...DEFAULT_FORM,
      ...saved.form,
      questionnaire: {
        ...emptyAnswers(),
        ...(saved.form?.questionnaire ?? {}),
      },
    }
    if (!VOICE_IDS.has(form.voice_preference)) form.voice_preference = 'leda'
    const questionnaireIndex = Math.min(
      Math.max(Number(saved.questionnaireIndex) || 0, 0),
      QUESTIONNAIRES.length - 1
    )
    return { form, phase, questionnaireIndex }
  } catch {
    return null
  }
}

export default function Onboarding() {
  const navigate = useNavigate()
  const [draftKey] = useState(getDraftKey)
  const [draft] = useState(() => loadDraft(draftKey))
  const [phase, setPhase] = useState<PhaseId>(draft?.phase ?? 'basics')
  const [questionnaireIndex, setQuestionnaireIndex] = useState(draft?.questionnaireIndex ?? 0)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [playingVoice, setPlayingVoice] = useState<string | null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const topRef = useRef<HTMLDivElement | null>(null)

  const [form, setForm] = useState<FormData>(draft?.form ?? DEFAULT_FORM)

  const phaseIndex = PHASES.findIndex((p) => p.id === phase)
  const currentQuestionnaire = QUESTIONNAIRES[questionnaireIndex]

  useEffect(() => {
    localStorage.setItem(
      draftKey,
      JSON.stringify({ form, phase, questionnaireIndex })
    )
  }, [draftKey, form, phase, questionnaireIndex])

  useEffect(() => {
    topRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [phase, questionnaireIndex])

  function update(field: keyof FormData, value: string | number) {
    setForm((prev) => ({ ...prev, [field]: value }))
  }

  function setAnswer(itemId: string, value: number | boolean) {
    setForm((prev) => {
      const nextAnswers = { ...prev.questionnaire, [itemId]: value }
      // If trauma exposure is No, clear follow-up PC-PTSD items.
      if (itemId === 'pc_ptsd5_exposure' && value === false) {
        for (const item of QUESTIONNAIRES.find((q) => q.id === 'pc_ptsd5')!.items) {
          nextAnswers[item.id] = null
        }
      }
      return { ...prev, questionnaire: nextAnswers }
    })
  }

  function playVoiceSample(voice: string) {
    if (audioRef.current) {
      audioRef.current.pause()
    }
    if (playingVoice === voice) {
      setPlayingVoice(null)
      return
    }
    const audio = new Audio(`/voice-samples/${voice}.mp3`)
    audioRef.current = audio
    audio.play().catch(() => {
      /* samples may not exist yet in dev */
    })
    setPlayingVoice(voice)
    audio.onended = () => setPlayingVoice(null)
  }

  async function handleSubmit() {
    if (!form.first_name.trim()) {
      setError('Please enter your first name.')
      setPhase('basics')
      return
    }
    setLoading(true)
    setError('')
    try {
      const { questionnaire: _questionnaire, ...profile } = form
      // Raw questionnaire answers stay in the draft until scoring → bands is wired.
      // For now we still submit the existing low/high band fields the engine expects.
      // Age/gender/questionnaires are optional in the UI; fill API-safe defaults when blank.
      const ageParsed = parseInt(form.age, 10)
      await patientApi.createProfile({
        ...profile,
        age: Number.isFinite(ageParsed) ? ageParsed : 30,
        gender: form.gender.trim() || 'Prefer not to say',
        pain_level_baseline: form.pain_level_baseline,
      })
      localStorage.removeItem(draftKey)
      sessionApi.generate().catch(() => {
        /* retried from Dashboard */
      })
      navigate('/dashboard')
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ??
        'Failed to save profile. Please try again.'
      setError(msg)
    } finally {
      setLoading(false)
    }
  }

  function goNext() {
    setError('')
    if (phase === 'basics') {
      if (!form.first_name.trim()) {
        setError('Please enter your first name.')
        return
      }
      setPhase('pain')
      return
    }
    if (phase === 'pain') {
      setPhase('assessment')
      setQuestionnaireIndex(0)
      return
    }
    if (phase === 'assessment') {
      // Questionnaire items are optional for now — allow skipping unfinished sections.
      if (questionnaireIndex < QUESTIONNAIRES.length - 1) {
        setQuestionnaireIndex((i) => i + 1)
        return
      }
      setPhase('preferences')
      return
    }
    if (phase === 'preferences') {
      setPhase('review')
    }
  }

  function goBack() {
    setError('')
    if (phase === 'assessment' && questionnaireIndex > 0) {
      setQuestionnaireIndex((i) => i - 1)
      return
    }
    if (phase === 'assessment') {
      setPhase('pain')
      return
    }
    if (phase === 'pain') {
      setPhase('basics')
      return
    }
    if (phase === 'preferences') {
      setPhase('assessment')
      setQuestionnaireIndex(QUESTIONNAIRES.length - 1)
      return
    }
    if (phase === 'review') {
      setPhase('preferences')
    }
  }

  const progressPct = (phaseIndex / (PHASES.length - 1)) * 100
  const assessmentProgressLabel =
    phase === 'assessment'
      ? `Assessment ${questionnaireIndex + 1} of ${QUESTIONNAIRES.length}`
      : null

  const completedIds = QUESTIONNAIRES.filter((q) =>
    isQuestionnaireComplete(q, form.questionnaire)
  ).map((q) => q.id as QuestionnaireId)

  return (
    <div className="app-shell" ref={topRef}>
      <div className="fixed top-0 left-0 right-0 z-20 px-0">
        <div className="asi-progress h-1 rounded-none bg-line/50">
          <span style={{ width: `${progressPct}%` }} />
        </div>
      </div>

      <div className="mx-auto max-w-lg px-4 pb-16 pt-10 animate-fade-up">
        <div className="mb-8 pt-2 text-center">
          <p className="text-sm text-ink-soft">
            {assessmentProgressLabel ??
              `Step ${phaseIndex + 1} of ${PHASES.length} — ${PHASES[phaseIndex].label}`}
          </p>
          <div className="mt-3 flex flex-wrap justify-center gap-1.5">
            {PHASES.map((p, i) => (
              <div
                key={p.id}
                title={p.label}
                className={`h-2 rounded-full transition-all ${
                  i <= phaseIndex ? 'bg-sea' : 'bg-line'
                } ${p.id === 'assessment' ? 'w-14' : 'w-7'}`}
              />
            ))}
          </div>
          {phase === 'assessment' && (
            <div className="mt-2 flex justify-center gap-1.5">
              {QUESTIONNAIRES.map((q, i) => (
                <div
                  key={q.id}
                  title={q.shortTitle}
                  className={`h-1.5 w-6 rounded-full transition-colors ${
                    i < questionnaireIndex
                      ? 'bg-apricot'
                      : i === questionnaireIndex
                        ? 'bg-sea'
                        : 'bg-line'
                  }`}
                />
              ))}
            </div>
          )}
        </div>

        <div className="asi-surface p-6 sm:p-7">
          {phase === 'basics' && (
            <div>
              <h2 className="font-display mb-1 text-2xl font-semibold text-ink">Welcome to Psymedics</h2>
              <p className="mb-6 text-sm text-ink-soft">
                Let&apos;s start with a few basics so sessions feel made for you.
              </p>
              <div className="mb-6 rounded-2xl border border-sea/20 bg-sea-soft/70 px-4 py-3 text-xs leading-relaxed text-sea-deep">
                This is a research prototype supporting your medical treatment. It does not replace
                clinical care.
              </div>
              <p className="mb-4 text-xs text-ink-soft">
                Only your first name is required for now — everything else is optional.
              </p>
              <div className="space-y-4">
                <div>
                  <label className="mb-1.5 block text-sm font-medium text-ink">
                    First name <span className="text-danger">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    value={form.first_name}
                    onChange={(e) => update('first_name', e.target.value)}
                    className="asi-input"
                    placeholder="Your first name"
                  />
                </div>
                <div>
                  <label className="mb-1.5 block text-sm font-medium text-ink">
                    Age <span className="font-normal text-ink-soft">(optional)</span>
                  </label>
                  <input
                    type="number"
                    min={18}
                    max={120}
                    value={form.age}
                    onChange={(e) => update('age', e.target.value)}
                    className="asi-input"
                    placeholder="Your age"
                  />
                </div>
                <div>
                  <label className="mb-1.5 block text-sm font-medium text-ink">
                    Gender <span className="font-normal text-ink-soft">(optional)</span>
                  </label>
                  <select
                    value={form.gender}
                    onChange={(e) => update('gender', e.target.value)}
                    className="asi-input"
                  >
                    <option value="">Select…</option>
                    {GENDERS.map((g) => (
                      <option key={g} value={g}>
                        {g}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            </div>
          )}

          {phase === 'pain' && (
            <div>
              <h2 className="font-display mb-1 text-2xl font-semibold text-ink">Your pain profile</h2>
              <p className="mb-6 text-sm text-ink-soft">
                This helps us personalise your sessions to your situation.
              </p>
              <div>
                <label className="mb-2 block text-sm font-medium text-ink">
                  Baseline pain level:{' '}
                  <span className="font-semibold text-sea">{form.pain_level_baseline}/10</span>
                </label>
                <input
                  type="range"
                  min={1}
                  max={10}
                  value={form.pain_level_baseline}
                  onChange={(e) => update('pain_level_baseline', parseInt(e.target.value))}
                  className="asi-range"
                />
                <div className="mt-1 flex justify-between text-xs text-ink-soft">
                  <span>1 — Mild</span>
                  <span>10 — Severe</span>
                </div>
              </div>
              <div className="mt-8 rounded-2xl border border-line bg-foam/80 p-4">
                <p className="mb-1 text-sm font-medium text-ink">Next: a short assessment</p>
                <p className="text-xs leading-relaxed text-ink-soft">
                  You&apos;ll answer four brief questionnaires about anxiety, autonomy, trauma
                  history, and how easily you get absorbed in imagery. Together they take about
                  8–12 minutes. There are no right or wrong answers.
                </p>
                <ul className="mt-3 space-y-1.5">
                  {QUESTIONNAIRES.map((q) => (
                    <li
                      key={q.id}
                      className="flex items-center justify-between text-xs text-ink-soft"
                    >
                      <span className="text-ink">{q.shortTitle}</span>
                      <span>
                        {q.gate ? `1 + ${q.items.length}` : q.items.length} items
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          )}

          {phase === 'assessment' && (
            <QuestionnairePanel
              def={currentQuestionnaire}
              answers={form.questionnaire}
              onChange={setAnswer}
            />
          )}

          {phase === 'preferences' && (
            <div>
              <h2 className="font-display mb-1 text-2xl font-semibold text-ink">Your preferences</h2>
              <p className="mb-6 text-sm text-ink-soft">
                Choose the tone and voice that feels right — like Comfort Talk, you stay in control.
              </p>
              <div className="space-y-5">
                <div>
                  <label className="mb-2 block text-sm font-medium text-ink">
                    Communication tone
                  </label>
                  <div className="space-y-2">
                    {TONES.map((t) => (
                      <button
                        key={t.value}
                        type="button"
                        onClick={() => update('tone_preference', t.value)}
                        className={`w-full rounded-2xl border px-4 py-3 text-left transition-all ${
                          form.tone_preference === t.value
                            ? 'border-sea bg-sea-soft shadow-sm'
                            : 'border-line hover:border-sea/35'
                        }`}
                      >
                        <p
                          className={`text-sm font-medium ${
                            form.tone_preference === t.value ? 'text-sea-deep' : 'text-ink'
                          }`}
                        >
                          {t.label}
                        </p>
                        <p className="mt-0.5 text-xs text-ink-soft">{t.desc}</p>
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <label className="mb-2 block text-sm font-medium text-ink">
                    Voice preference{' '}
                    <span className="text-xs font-normal text-ink-soft">(tap to preview)</span>
                  </label>
                  <div className="grid grid-cols-3 gap-2">
                    {VOICES.map((v) => (
                      <button
                        key={v.id}
                        type="button"
                        onClick={() => {
                          update('voice_preference', v.id)
                          playVoiceSample(v.id)
                        }}
                        className={`flex items-center justify-center gap-1 rounded-xl border px-3 py-2.5 text-sm font-medium transition-all ${
                          form.voice_preference === v.id
                            ? 'border-sea bg-sea-soft text-sea-deep'
                            : 'border-line text-ink-soft hover:border-sea/35'
                        }`}
                      >
                        {playingVoice === v.id ? (
                          <span className="text-sea">▶</span>
                        ) : (
                          <span className="text-ink-soft/60">♪</span>
                        )}
                        {v.label}
                      </button>
                    ))}
                  </div>
                  <p className="mt-2 text-xs text-ink-soft">
                    {VOICES.find((v) => v.id === form.voice_preference)?.desc}
                  </p>
                </div>

                <div>
                  <label className="mb-1.5 block text-sm font-medium text-ink">
                    Anything else about how you&apos;d like to be spoken to?{' '}
                    <span className="font-normal text-ink-soft">(optional)</span>
                  </label>
                  <textarea
                    value={form.communication_style}
                    onChange={(e) => update('communication_style', e.target.value)}
                    maxLength={300}
                    rows={2}
                    className="asi-input resize-none"
                    placeholder="e.g. Keep it brief, avoid medical jargon"
                  />
                </div>
              </div>
            </div>
          )}

          {phase === 'review' && (
            <div>
              <h2 className="font-display mb-1 text-2xl font-semibold text-ink">
                Review your profile
              </h2>
              <p className="mb-6 text-sm text-ink-soft">
                Confirm these details look right before we begin.
              </p>
              <dl className="space-y-1 text-sm">
                {[
                  ['Name', form.first_name],
                  ['Age', form.age],
                  ['Gender', form.gender],
                  ['Baseline pain', `${form.pain_level_baseline}/10`],
                  [
                    'Tone preference',
                    TONES.find((t) => t.value === form.tone_preference)?.label ??
                      form.tone_preference,
                  ],
                  [
                    'Voice',
                    VOICES.find((v) => v.id === form.voice_preference)?.label ??
                      form.voice_preference,
                  ],
                ].map(([label, value]) => (
                  <div
                    key={label}
                    className="flex justify-between border-b border-line/70 py-2.5"
                  >
                    <dt className="text-ink-soft">{label}</dt>
                    <dd className="max-w-[200px] text-right font-medium text-ink">{value}</dd>
                  </div>
                ))}
              </dl>

              <div className="mt-6">
                <p className="mb-2 text-sm font-medium text-ink">Assessment</p>
                <ul className="space-y-2">
                  {QUESTIONNAIRES.map((q) => {
                    const done = completedIds.includes(q.id)
                    return (
                      <li
                        key={q.id}
                        className="flex items-center justify-between rounded-xl border border-line/80 px-3 py-2.5 text-sm"
                      >
                        <span className="text-ink">
                          {q.shortTitle}
                          <span className="ml-2 text-xs text-ink-soft">{q.title}</span>
                        </span>
                        <span
                          className={`text-xs font-medium ${
                            done ? 'text-success' : 'text-ink-soft'
                          }`}
                        >
                          {done ? 'Completed' : 'Skipped'}
                        </span>
                      </li>
                    )
                  })}
                </ul>
                <p className="mt-3 text-xs text-ink-soft/80">
                  Assessment answers are optional for now. Any answers you gave are saved with your
                  onboarding draft until scoring is connected.
                </p>
              </div>
            </div>
          )}
        </div>

        {error && (
          <div className="mt-4 rounded-2xl border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger">
            {error}
          </div>
        )}

        <div className="mt-4 flex gap-3">
          {phase !== 'basics' && (
            <button onClick={goBack} className="asi-btn asi-btn-secondary flex-1">
              Back
            </button>
          )}
          {phase !== 'review' ? (
            <button onClick={goNext} className="asi-btn asi-btn-primary flex-1">
              {phase === 'assessment' &&
              !isQuestionnaireComplete(currentQuestionnaire, form.questionnaire)
                ? 'Skip / continue'
                : 'Continue'}
            </button>
          ) : (
            <button
              onClick={handleSubmit}
              disabled={loading || !form.first_name.trim()}
              className="asi-btn asi-btn-primary flex-1"
            >
              {loading ? 'Saving…' : 'Confirm & start'}
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
