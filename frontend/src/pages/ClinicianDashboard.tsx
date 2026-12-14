import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { clinicianApi } from '../services/api'
import type { PatientSummary, AdaptationLog, TreatmentOption, TreatmentSettings } from '../types'
import BrandMark from '../components/BrandMark'

const MIN_DURATION = 5
const MAX_DURATION = 40

interface PatientDetail {
  patient_id: string
  first_name: string
  email: string
  age: number
  gender: string
  pain_type: string
  pain_level_baseline: number
  current_valence_dial: number
  current_intervention_type: string
  treatment: TreatmentSettings
  adaptation_logs: AdaptationLog[]
}

interface SessionSummary {
  id: string
  session_number: number
  session_date: string
  status: string
  valence_dial: number
  intervention_type: string
  phase_ratings: string[]
  post_pain_level: number | null
  perceived_benefit: number | null
}

export default function ClinicianDashboard() {
  const navigate = useNavigate()
  const [patients, setPatients] = useState<PatientSummary[]>([])
  const [selectedPatient, setSelectedPatient] = useState<PatientDetail | null>(null)
  const [patientSessions, setPatientSessions] = useState<SessionSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [detailLoading, setDetailLoading] = useState(false)
  const [view, setView] = useState<'list' | 'detail'>('list')
  const [treatments, setTreatments] = useState<TreatmentOption[]>([])
  const [treatmentType, setTreatmentType] = useState('')
  const [durationInput, setDurationInput] = useState('')
  const [savingSettings, setSavingSettings] = useState(false)
  const [settingsMessage, setSettingsMessage] = useState<{ ok: boolean; text: string } | null>(null)

  useEffect(() => {
    clinicianApi
      .getPatients()
      .then(({ data }) => setPatients(data))
      .catch(() => navigate('/login'))
      .finally(() => setLoading(false))
    clinicianApi
      .getTreatments()
      .then(({ data }) => setTreatments(data))
      .catch(() => setTreatments([]))
  }, [navigate])

  async function openPatient(patientId: string) {
    setDetailLoading(true)
    try {
      const [summaryRes, sessionsRes] = await Promise.all([
        clinicianApi.getPatientSummary(patientId),
        clinicianApi.getPatientSessions(patientId),
      ])
      setSelectedPatient(summaryRes.data)
      setPatientSessions(sessionsRes.data)
      setTreatmentType(summaryRes.data.treatment.treatment_type)
      setDurationInput(String(summaryRes.data.treatment.treatment_duration_min))
      setSettingsMessage(null)
      setView('detail')
    } finally {
      setDetailLoading(false)
    }
  }

  async function saveTreatmentSettings() {
    if (!selectedPatient) return
    const minutes = Number(durationInput)
    if (!Number.isInteger(minutes) || minutes < MIN_DURATION || minutes > MAX_DURATION) {
      setSettingsMessage({
        ok: false,
        text: `Duration must be a whole number from ${MIN_DURATION} to ${MAX_DURATION} minutes.`,
      })
      return
    }
    setSavingSettings(true)
    setSettingsMessage(null)
    try {
      const { data } = await clinicianApi.updatePatientSettings(selectedPatient.patient_id, {
        treatment_type: treatmentType,
        treatment_duration_min: minutes,
      })
      setSelectedPatient({ ...selectedPatient, treatment: data })
      setDurationInput(String(data.treatment_duration_min))
      setSettingsMessage({
        ok: true,
        text: 'Treatment settings saved. They apply to the next session generated.',
      })
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      setSettingsMessage({ ok: false, text: detail ?? 'Could not save settings.' })
    } finally {
      setSavingSettings(false)
    }
  }

  function handleSignOut() {
    localStorage.removeItem('token')
    localStorage.removeItem('role')
    navigate('/login')
  }

  return (
    <div className="app-shell">
      <header className="sticky top-0 z-20 border-b border-line/60 bg-foam/80 px-4 py-3 backdrop-blur-md">
        <div className="mx-auto flex max-w-3xl items-center justify-between">
          <div className="flex items-center gap-3">
            {view === 'detail' && (
              <button
                onClick={() => setView('list')}
                className="text-ink-soft transition-colors hover:text-ink"
              >
                <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
                </svg>
              </button>
            )}
            <div className="flex items-center gap-2.5">
              <BrandMark size="sm" />
              <div>
                <span className="font-display text-sm font-semibold text-ink">Psymedics Clinician</span>
                {view === 'detail' && selectedPatient && (
                  <span className="ml-2 text-xs text-ink-soft">— {selectedPatient.first_name}</span>
                )}
              </div>
            </div>
          </div>
          <button
            onClick={handleSignOut}
            className="text-xs font-medium text-ink-soft transition-colors hover:text-ink"
          >
            Sign out
          </button>
        </div>
      </header>

      <main className="mx-auto max-w-3xl px-4 py-6 animate-fade-up">
        {view === 'list' && (
          <div>
            <div className="mb-5 flex items-center justify-between">
              <h2 className="font-display text-xl font-semibold text-ink">Patients</h2>
              <span className="asi-chip bg-mist text-ink-soft">{patients.length} enrolled</span>
            </div>

            {loading ? (
              <div className="flex justify-center py-12">
                <div className="h-8 w-8 animate-spin rounded-full border-2 border-sea border-t-transparent" />
              </div>
            ) : patients.length === 0 ? (
              <div className="py-12 text-center">
                <p className="text-sm text-ink-soft">No patients enrolled yet.</p>
              </div>
            ) : (
              <div className="space-y-3">
                {patients.map((p) => (
                  <button
                    key={p.patient_id}
                    onClick={() => openPatient(p.patient_id)}
                    disabled={detailLoading}
                    className="asi-surface w-full p-4 text-left transition-all hover:border-sea/35 hover:shadow-md"
                  >
                    <div className="flex items-center justify-between">
                      <div>
                        <p className="font-semibold text-ink">{p.first_name}</p>
                        <p className="mt-0.5 text-xs text-ink-soft">{p.email}</p>
                      </div>
                      <svg
                        className="h-4 w-4 text-ink-soft"
                        fill="none"
                        viewBox="0 0 24 24"
                        stroke="currentColor"
                      >
                        <path
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          strokeWidth={2}
                          d="M9 5l7 7-7 7"
                        />
                      </svg>
                    </div>
                    <div className="mt-3 grid grid-cols-3 gap-2">
                      <div className="text-center">
                        <p className="font-display text-lg font-semibold text-sea">
                          {p.sessions_completed}
                        </p>
                        <p className="text-xs text-ink-soft">completed</p>
                      </div>
                      <div className="text-center">
                        <p className="font-display text-lg font-semibold text-apricot">
                          {(p.adherence_rate * 100).toFixed(0)}%
                        </p>
                        <p className="text-xs text-ink-soft">adherence</p>
                      </div>
                      <div className="text-center">
                        <p className="font-display text-lg font-semibold text-ink">
                          {p.avg_pain_post != null ? p.avg_pain_post.toFixed(1) : '—'}
                        </p>
                        <p className="text-xs text-ink-soft">avg pain post</p>
                      </div>
                    </div>
                    {p.last_session_date && (
                      <p className="mt-2 text-xs text-ink-soft">
                        Last session: {p.last_session_date}
                      </p>
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {view === 'detail' && selectedPatient && (
          <div className="space-y-5">
            <div className="asi-surface p-5">
              <h3 className="font-display mb-3 font-semibold text-ink">
                {selectedPatient.first_name}&apos;s profile
              </h3>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
                {[
                  ['Email', selectedPatient.email],
                  ['Age / Gender', `${selectedPatient.age} / ${selectedPatient.gender}`],
                  ['Pain type', selectedPatient.pain_type || '—'],
                  ['Baseline pain', `${selectedPatient.pain_level_baseline}/10`],
                  ['Current valence', `${(selectedPatient.current_valence_dial * 100).toFixed(0)}%`],
                  [
                    'Intervention type',
                    selectedPatient.current_intervention_type.replace('_', ' '),
                  ],
                ].map(([label, value]) => (
                  <div key={label}>
                    <dt className="text-xs text-ink-soft">{label}</dt>
                    <dd className="font-medium text-ink">{value}</dd>
                  </div>
                ))}
              </dl>
            </div>

            <div className="asi-surface p-5">
              <h3 className="font-display mb-1 font-semibold text-ink">Treatment settings</h3>
              <p className="mb-4 text-xs text-ink-soft">Used when the next session is generated.</p>
              <div className="space-y-4">
                <div>
                  <label className="mb-1.5 block text-sm font-medium text-ink">Treatment type</label>
                  <select
                    value={treatmentType}
                    onChange={(e) => setTreatmentType(e.target.value)}
                    className="asi-input"
                  >
                    {treatments.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1.5 block text-sm font-medium text-ink">
                    Duration (minutes)
                  </label>
                  <input
                    type="number"
                    min={MIN_DURATION}
                    max={MAX_DURATION}
                    step={1}
                    value={durationInput}
                    onChange={(e) => setDurationInput(e.target.value)}
                    className="asi-input"
                  />
                  <p className="mt-1 text-xs text-ink-soft">
                    {MIN_DURATION}–{MAX_DURATION} minutes. Audio runs 2 minutes shorter than the
                    treatment.
                  </p>
                  {Number(durationInput) > 0 &&
                    (Number(durationInput) < 15 || Number(durationInput) > 25) && (
                      <p className="mt-1 text-xs text-apricot">
                        The script engine currently has a template only for 15–25 minutes. Sessions
                        outside that range will fail to generate.
                      </p>
                    )}
                </div>
                {settingsMessage && (
                  <div
                    className={`rounded-2xl border px-4 py-3 text-sm ${
                      settingsMessage.ok
                        ? 'border-success/20 bg-success-soft text-success'
                        : 'border-danger/20 bg-danger-soft text-danger'
                    }`}
                  >
                    {settingsMessage.text}
                  </div>
                )}
                <button
                  onClick={saveTreatmentSettings}
                  disabled={savingSettings || !treatmentType}
                  className="asi-btn asi-btn-primary"
                >
                  {savingSettings ? 'Saving…' : 'Save settings'}
                </button>
              </div>
            </div>

            {selectedPatient.adaptation_logs.length > 0 && (
              <div className="asi-surface p-5">
                <h3 className="font-display mb-3 font-semibold text-ink">Adaptation history</h3>
                <div className="space-y-3">
                  {selectedPatient.adaptation_logs.map((log) => (
                    <div key={log.id} className="rounded-xl bg-foam p-3 text-xs">
                      <div className="mb-1 flex flex-wrap items-center gap-2">
                        <span className="text-ink-soft">
                          {new Date(log.created_at).toLocaleDateString()}
                        </span>
                        <span className="text-sea">
                          Valence: {(log.old_valence * 100).toFixed(0)}% →{' '}
                          {(log.new_valence * 100).toFixed(0)}%
                        </span>
                        {log.old_intervention_type !== log.new_intervention_type && (
                          <span className="text-apricot">
                            {log.old_intervention_type.replace('_', ' ')} →{' '}
                            {log.new_intervention_type.replace('_', ' ')}
                          </span>
                        )}
                      </div>
                      <p className="text-ink-soft">{log.trigger_reason}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="asi-surface p-5">
              <h3 className="font-display mb-3 font-semibold text-ink">Sessions</h3>
              {patientSessions.length === 0 ? (
                <p className="text-sm text-ink-soft">No sessions yet.</p>
              ) : (
                <div className="space-y-2">
                  {patientSessions.map((s) => (
                    <div
                      key={s.id}
                      className="flex items-center justify-between border-b border-line/70 py-2.5 text-sm last:border-0"
                    >
                      <div>
                        <span className="font-medium text-ink">#{s.session_number}</span>
                        <span className="ml-2 text-ink-soft">{s.session_date}</span>
                      </div>
                      <div className="flex items-center gap-3 text-xs text-ink-soft">
                        {s.post_pain_level && <span>Pain: {s.post_pain_level}/10</span>}
                        {s.perceived_benefit && <span>Benefit: {s.perceived_benefit}/5</span>}
                        <span
                          className={`asi-chip ${
                            s.status === 'completed'
                              ? 'bg-success-soft text-success'
                              : 'bg-mist text-ink-soft'
                          }`}
                        >
                          {s.status}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </main>
    </div>
  )
}
