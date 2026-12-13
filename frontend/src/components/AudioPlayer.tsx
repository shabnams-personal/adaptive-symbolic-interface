import { useRef, useState, useEffect } from 'react'

interface Props {
  src: string
  onEnded?: () => void
  autoPlay?: boolean
}

function formatTime(secs: number): string {
  const m = Math.floor(secs / 60)
  const s = Math.floor(secs % 60)
  return `${m}:${s.toString().padStart(2, '0')}`
}

export default function AudioPlayer({ src, onEnded, autoPlay = false }: Props) {
  const audioRef = useRef<HTMLAudioElement>(null)
  const [playing, setPlaying] = useState(false)
  const [currentTime, setCurrentTime] = useState(0)
  const [duration, setDuration] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  // <audio src> cannot send the Authorization header, so download the file with
  // the login token and play it from a blob URL.
  useEffect(() => {
    const audio = audioRef.current
    if (!audio || !src) return
    let cancelled = false
    let objectUrl: string | null = null

    setCurrentTime(0)
    setDuration(0)
    setLoading(true)
    setPlaying(false)
    setError('')

    const token = localStorage.getItem('token')
    fetch(src, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
      .then((res) => {
        if (!res.ok) throw new Error(`Audio request failed (${res.status})`)
        return res.blob()
      })
      .then((blob) => {
        if (cancelled) return
        objectUrl = URL.createObjectURL(blob)
        audio.src = objectUrl
        if (autoPlay) {
          audio.play().catch(() => setPlaying(false))
        }
      })
      .catch((e: Error) => {
        if (cancelled) return
        setLoading(false)
        setError(e.message || 'Could not load audio')
      })

    return () => {
      cancelled = true
      audio.pause()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [src, autoPlay])

  useEffect(() => {
    const audio = audioRef.current
    if (!audio) return

    const handlers = {
      loadedmetadata: () => {
        setDuration(audio.duration)
        setLoading(false)
      },
      timeupdate: () => setCurrentTime(audio.currentTime),
      play: () => setPlaying(true),
      pause: () => setPlaying(false),
      ended: () => {
        setPlaying(false)
        onEnded?.()
      },
      waiting: () => setLoading(true),
      canplay: () => setLoading(false),
    }

    Object.entries(handlers).forEach(([event, handler]) =>
      audio.addEventListener(event, handler as EventListener)
    )
    return () => {
      Object.entries(handlers).forEach(([event, handler]) =>
        audio.removeEventListener(event, handler as EventListener)
      )
    }
  }, [onEnded])

  function togglePlay() {
    const audio = audioRef.current
    if (!audio) return
    if (playing) audio.pause()
    else audio.play().catch(() => setPlaying(false))
  }

  function handleSeek(e: React.ChangeEvent<HTMLInputElement>) {
    const audio = audioRef.current
    if (!audio) return
    const t = parseFloat(e.target.value)
    audio.currentTime = t
    setCurrentTime(t)
  }

  const progress = duration > 0 ? (currentTime / duration) * 100 : 0

  return (
    <div className="space-y-8">
      <audio ref={audioRef} preload="metadata" />
      {error && <p className="text-center text-sm text-red-200">{error}</p>}

      {/* Breathing focal point while listening */}
      <div className="breathing-orb" aria-hidden>
        <span className="breathing-orb__ring" />
        <span className="breathing-orb__ring breathing-orb__ring--delay" />
        <span className="breathing-orb__core" />
      </div>

      <div className="rounded-[1.75rem] border border-white/10 bg-white/8 px-5 py-6 backdrop-blur-md">
        <div className="flex justify-center mb-5">
          <button
            onClick={togglePlay}
            disabled={loading}
            aria-label={playing ? 'Pause' : 'Play'}
            className="flex h-16 w-16 items-center justify-center rounded-full bg-white text-sea shadow-[0_12px_30px_rgba(0,0,0,0.25)] transition-transform hover:scale-105 active:scale-95 disabled:opacity-50"
          >
            {loading ? (
              <div className="h-6 w-6 animate-spin rounded-full border-2 border-sea border-t-transparent" />
            ) : playing ? (
              <svg className="h-7 w-7" fill="currentColor" viewBox="0 0 24 24">
                <path d="M6 19h4V5H6v14zm8-14v14h4V5h-4z" />
              </svg>
            ) : (
              <svg className="ml-1 h-7 w-7" fill="currentColor" viewBox="0 0 24 24">
                <path d="M8 5v14l11-7z" />
              </svg>
            )}
          </button>
        </div>

        <div>
          <input
            type="range"
            min={0}
            max={duration || 100}
            step={0.1}
            value={currentTime}
            onChange={handleSeek}
            className="session-range"
            style={{
              background: `linear-gradient(to right, rgba(255,255,255,0.95) ${progress}%, rgba(255,255,255,0.22) ${progress}%)`,
            }}
          />
          <div className="mt-2 flex justify-between text-xs text-white/55">
            <span>{formatTime(currentTime)}</span>
            <span>{duration > 0 ? formatTime(duration) : '--:--'}</span>
          </div>
        </div>

        <p className="mt-4 text-center text-xs text-white/45">
          {playing ? 'Breathe with the rhythm…' : 'Press play when you feel settled'}
        </p>
      </div>
    </div>
  )
}
