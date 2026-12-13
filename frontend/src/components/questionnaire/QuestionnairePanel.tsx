import {
  answeredCount,
  type QuestionnaireAnswers,
  type QuestionnaireDef,
} from '../../data/questionnaires'
import LikertItem from './LikertItem'
import YesNoItem from './YesNoItem'

interface QuestionnairePanelProps {
  def: QuestionnaireDef
  answers: QuestionnaireAnswers
  onChange: (itemId: string, value: number | boolean) => void
}

export default function QuestionnairePanel({
  def,
  answers,
  onChange,
}: QuestionnairePanelProps) {
  const { answered, total } = answeredCount(def, answers)
  const exposure = def.gate ? answers[def.gate.id] : null
  const showItems = !def.gate || exposure === true
  const skippedAfterGate = def.gate && exposure === false

  return (
    <div>
      <div className="mb-1 flex items-start justify-between gap-3">
        <div>
          <p className="mb-1 text-xs font-semibold uppercase tracking-[0.14em] text-sea">
            {def.shortTitle}
          </p>
          <h2 className="font-display text-xl font-semibold text-ink">{def.title}</h2>
        </div>
        <div className="shrink-0 text-right">
          <p className="text-xs tabular-nums text-ink-soft">
            {answered}/{total}
          </p>
          <div className="asi-progress mt-1.5 w-16">
            <span style={{ width: `${total ? (answered / total) * 100 : 0}%` }} />
          </div>
        </div>
      </div>

      {def.gate && (
        <div className="mt-5 mb-6 rounded-2xl border border-line bg-foam/80 p-4">
          <p className="mb-3 text-sm text-ink">{def.gate.prompt}</p>
          {def.gate.examples && (
            <ul className="mb-4 list-disc space-y-1 pl-4 text-xs text-ink-soft">
              {def.gate.examples.map((ex) => (
                <li key={ex}>{ex}</li>
              ))}
            </ul>
          )}
          <YesNoItem
            text=""
            bare
            value={(answers[def.gate.id] as boolean | null) ?? null}
            onChange={(v) => onChange(def.gate!.id, v)}
            yesLabel={def.gate.yesLabel}
            noLabel={def.gate.noLabel}
          />
        </div>
      )}

      {skippedAfterGate && (
        <div className="rounded-2xl border border-sea/20 bg-sea-soft px-4 py-3 text-sm text-sea-deep">
          Thanks — you can continue. No further questions in this section.
        </div>
      )}

      {showItems && (
        <>
          <p className="mb-5 text-sm leading-relaxed text-ink-soft">{def.instructions}</p>
          <div className="space-y-5">
            {def.kind === 'likert' &&
              def.items.map((item, idx) => (
                <LikertItem
                  key={item.id}
                  number={idx + 1}
                  text={item.text}
                  options={def.options}
                  value={(answers[item.id] as number | null) ?? null}
                  onChange={(v) => onChange(item.id, v)}
                />
              ))}
            {def.kind === 'yes_no' &&
              def.items.map((item, idx) => (
                <YesNoItem
                  key={item.id}
                  number={idx + 1}
                  text={item.text}
                  value={(answers[item.id] as boolean | null) ?? null}
                  onChange={(v) => onChange(item.id, v)}
                />
              ))}
          </div>
        </>
      )}

      {def.citation && (
        <p className="mt-6 text-[11px] leading-relaxed text-ink-soft/75">{def.citation}</p>
      )}
    </div>
  )
}
