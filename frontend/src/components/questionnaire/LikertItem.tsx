import type { ScaleOption } from '../../data/questionnaires'

interface LikertItemProps {
  number: number
  text: string
  options: ScaleOption[]
  value: number | null
  onChange: (value: number) => void
  compact?: boolean
}

export default function LikertItem({
  number,
  text,
  options,
  value,
  onChange,
  compact = false,
}: LikertItemProps) {
  return (
    <fieldset className="border-b border-line/70 pb-5 last:border-0 last:pb-0">
      <legend className="mb-3 w-full text-sm text-ink">
        <span className="mr-2 font-medium tabular-nums text-ink-soft">{number}.</span>
        {text}
      </legend>
      <div
        className={`grid gap-1.5 ${
          options.length <= 4 ? 'grid-cols-2 sm:grid-cols-4' : 'grid-cols-1 sm:grid-cols-5'
        }`}
      >
        {options.map((opt) => {
          const selected = value === opt.value
          return (
            <button
              key={String(opt.value)}
              type="button"
              onClick={() => onChange(opt.value as number)}
              className={`rounded-xl border px-2 py-2.5 text-left transition-all ${
                selected
                  ? 'border-sea bg-sea-soft text-sea-deep shadow-sm ring-1 ring-sea/40'
                  : 'border-line text-ink-soft hover:border-sea/35 hover:bg-foam'
              } ${compact ? 'min-h-[2.75rem]' : ''}`}
            >
              <span className="mb-0.5 block text-[11px] uppercase tracking-wide text-ink-soft/80">
                {opt.shortLabel ?? opt.value}
              </span>
              <span className="block text-xs font-medium leading-snug">{opt.label}</span>
            </button>
          )
        })}
      </div>
    </fieldset>
  )
}
