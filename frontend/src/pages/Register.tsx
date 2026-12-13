import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { authApi } from '../services/api'
import Layout from '../components/Layout'

export default function Register() {
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState<'patient' | 'clinician'>('patient')
  const [inviteCode, setInviteCode] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      await authApi.register({
        email,
        password,
        role,
        invite_code: role === 'clinician' ? inviteCode : undefined,
      })
      const { data: tokenData } = await authApi.login({ email, password })
      localStorage.setItem('token', tokenData.access_token)
      localStorage.setItem('role', role)
      if (role === 'clinician') {
        navigate('/clinician')
      } else {
        navigate('/onboarding')
      }
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ??
        'Registration failed. Please try again.'
      setError(msg)
    } finally {
      setLoading(false)
    }
  }

  return (
    <Layout brandSubtitle="Set up your personalised comfort practice">
      <div className="asi-surface p-7 sm:p-8">
        <h2 className="font-display text-xl font-semibold text-ink mb-1">Create your space</h2>
        <p className="text-sm text-ink-soft mb-6">
          A few details so we can tailor your sessions to you.
        </p>

        {error && (
          <div className="mb-4 rounded-2xl border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="mb-2 block text-sm font-medium text-ink">I am a</label>
            <div className="grid grid-cols-2 gap-2">
              {(['patient', 'clinician'] as const).map((r) => (
                <button
                  key={r}
                  type="button"
                  onClick={() => setRole(r)}
                  className={`rounded-2xl border px-3 py-3 text-sm font-semibold transition-all ${
                    role === r
                      ? 'border-sea bg-sea-soft text-sea-deep shadow-sm'
                      : 'border-line bg-white/50 text-ink-soft hover:border-sea/40'
                  }`}
                >
                  {r.charAt(0).toUpperCase() + r.slice(1)}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="mb-1.5 block text-sm font-medium text-ink">Email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="asi-input"
              placeholder="you@example.com"
              autoComplete="email"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-sm font-medium text-ink">Password</label>
            <input
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="asi-input"
              placeholder="Minimum 8 characters"
              autoComplete="new-password"
            />
          </div>

          {role === 'clinician' && (
            <div>
              <label className="mb-1.5 block text-sm font-medium text-ink">
                Clinician invite code
              </label>
              <input
                type="text"
                required
                value={inviteCode}
                onChange={(e) => setInviteCode(e.target.value)}
                className="asi-input"
                placeholder="Provided by the study coordinator"
              />
            </div>
          )}

          <button type="submit" disabled={loading} className="asi-btn asi-btn-primary w-full mt-2">
            {loading ? 'Creating account…' : 'Continue'}
          </button>
        </form>

        <p className="mt-6 text-center text-sm text-ink-soft">
          Already registered?{' '}
          <Link to="/login" className="font-semibold text-sea hover:text-sea-deep">
            Sign in
          </Link>
        </p>
      </div>

      <p className="mt-6 text-center text-xs leading-relaxed text-ink-soft/80">
        Research prototype supporting medical treatment. It does not replace clinical care.
      </p>
    </Layout>
  )
}
