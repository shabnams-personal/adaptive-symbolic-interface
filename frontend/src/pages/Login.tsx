import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { authApi } from '../services/api'
import Layout from '../components/Layout'

export default function Login() {
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      const { data: tokenData } = await authApi.login({ email, password })
      localStorage.setItem('token', tokenData.access_token)
      const { data: me } = await authApi.me()
      localStorage.setItem('role', me.role)
      if (me.role === 'clinician') {
        navigate('/clinician')
      } else {
        navigate('/dashboard')
      }
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ??
        'Login failed. Please try again.'
      setError(msg)
    } finally {
      setLoading(false)
    }
  }

  return (
    <Layout brandSubtitle="Gentle guidance for pain management">
      <div className="asi-surface p-7 sm:p-8">
        <h2 className="font-display text-xl font-semibold text-ink mb-1">Welcome back</h2>
        <p className="text-sm text-ink-soft mb-6">
          Sign in when you&apos;re ready for today&apos;s session.
        </p>

        {error && (
          <div className="mb-4 rounded-2xl border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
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
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="asi-input"
              placeholder="••••••••"
              autoComplete="current-password"
            />
          </div>
          <button type="submit" disabled={loading} className="asi-btn asi-btn-primary w-full mt-2">
            {loading ? 'Signing in…' : 'Sign in'}
          </button>
        </form>

        <p className="mt-6 text-center text-sm text-ink-soft">
          New here?{' '}
          <Link to="/register" className="font-semibold text-sea hover:text-sea-deep">
            Create an account
          </Link>
        </p>
      </div>

      <p className="mt-6 text-center text-xs leading-relaxed text-ink-soft/80">
        Authorised research participants only. This supports treatment — it does not replace clinical care.
      </p>
    </Layout>
  )
}
