interface YesNoItemProps {
  number?: number
  text: string
  value: boolean | null
  onChange: (value: boolean) => void
  yesLabel?: string
  noLabel?: string
  bare?: boolean
}

export default function YesNoItem({
  number,
  text,
  value,
  onChange,
  yesLabel = 'Yes',
  noLabel = 'No',
  bare = false,
}: YesNoItemProps) {
  return (
    <fieldset className={bare ? '' : 'border-b border-line/70 pb-5 last:border-0 last:pb-0'}>
      {text ? (
        <legend className="mb-3 w-full text-sm text-ink">
          {number != null && (
            <span className="mr-2 font-medium tabular-nums text-ink-soft">{number}.</span>
          )}
          {text}
        </legend>
      ) : null}
      <div className="grid grid-cols-2 gap-2">
        {(
          [
            { v: true, label: yesLabel },
            { v: false, label: noLabel },
          ] as const
        ).map(({ v, label }) => {
          const selected = value === v
          return (
            <button
              key={label}
              type="button"
              onClick={() => onChange(v)}
              className={`rounded-xl border px-4 py-3 text-sm font-medium transition-all ${
                selected
                  ? 'border-sea bg-sea-soft text-sea-deep shadow-sm ring-1 ring-sea/40'
                  : 'border-line text-ink-soft hover:border-sea/35 hover:bg-foam'
              }`}
            >
              {label}
            </button>
          )
        })}
      </div>
    </fieldset>
  )
}
