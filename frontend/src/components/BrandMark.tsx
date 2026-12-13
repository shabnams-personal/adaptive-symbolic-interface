interface Props {
  size?: 'sm' | 'md' | 'lg'
  className?: string
}

const SIZES = {
  sm: 'w-8 h-8',
  md: 'w-12 h-12',
  lg: 'w-16 h-16',
} as const

/** Soft concentric mark — calm clinical cue without a generic shield. */
export default function BrandMark({ size = 'md', className = '' }: Props) {
  return (
    <div
      className={`relative inline-flex items-center justify-center ${SIZES[size]} ${className}`}
      aria-hidden
    >
      <span className="absolute inset-0 rounded-full bg-sea-soft/80" />
      <span className="absolute inset-[18%] rounded-full border border-sea/25" />
      <span className="absolute inset-[34%] rounded-full bg-gradient-to-br from-sea-glow to-sea shadow-[0_6px_16px_rgba(47,122,107,0.28)]" />
      <span className="absolute inset-[46%] rounded-full bg-white/35" />
    </div>
  )
}
