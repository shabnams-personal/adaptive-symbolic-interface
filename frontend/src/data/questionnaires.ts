/**
 * Clinical self-report instruments used during onboarding.
 * Scoring → psychology bands is deferred; this file is the item bank + scale UI metadata.
 */

export type ScaleKind = 'likert' | 'yes_no'

export interface ScaleOption {
  value: number | boolean
  label: string
  shortLabel?: string
}

export interface QuestionnaireItem {
  id: string
  text: string
  /** IAF reverse-scored items (applied later when scoring is wired). */
  reverse?: boolean
}

export interface QuestionnaireDef {
  id: 'gad7' | 'iaf' | 'pc_ptsd5' | 'tas'
  shortTitle: string
  title: string
  /** Maps to the engine psychology axis once scored. */
  mapsTo: 'anxiety' | 'autonomy' | 'dissociation' | 'absorption'
  instructions: string
  kind: ScaleKind
  options: ScaleOption[]
  items: QuestionnaireItem[]
  /** Optional gate question (PC-PTSD-5 trauma exposure). */
  gate?: {
    id: string
    prompt: string
    examples?: string[]
    yesLabel: string
    noLabel: string
  }
  citation?: string
}

export const GAD7_OPTIONS: ScaleOption[] = [
  { value: 0, label: 'Not at all', shortLabel: '0' },
  { value: 1, label: 'Several days', shortLabel: '1' },
  { value: 2, label: 'More than half the days', shortLabel: '2' },
  { value: 3, label: 'Nearly every day', shortLabel: '3' },
]

export const IAF_OPTIONS: ScaleOption[] = [
  { value: 1, label: 'Not at all true', shortLabel: '1' },
  { value: 2, label: 'A bit true', shortLabel: '2' },
  { value: 3, label: 'Somewhat true', shortLabel: '3' },
  { value: 4, label: 'Mostly true', shortLabel: '4' },
  { value: 5, label: 'Completely true', shortLabel: '5' },
]

/** Frequency version of TAS as shown in the provided form (Never ↔ Always). */
export const TAS_OPTIONS: ScaleOption[] = [
  { value: 0, label: 'Never', shortLabel: 'Never' },
  { value: 1, label: 'Rarely', shortLabel: 'Rarely' },
  { value: 2, label: 'Sometimes', shortLabel: 'Sometimes' },
  { value: 3, label: 'Often', shortLabel: 'Often' },
  { value: 4, label: 'Always', shortLabel: 'Always' },
]

export const YES_NO_OPTIONS: ScaleOption[] = [
  { value: true, label: 'Yes' },
  { value: false, label: 'No' },
]

export const QUESTIONNAIRES: QuestionnaireDef[] = [
  {
    id: 'gad7',
    shortTitle: 'Anxiety',
    title: 'GAD-7',
    mapsTo: 'anxiety',
    instructions:
      'Over the last 2 weeks, how often have you been bothered by the following problems?',
    kind: 'likert',
    options: GAD7_OPTIONS,
    citation:
      'Spitzer, Williams, Kroenke et al. (Pfizer educational grant). No permission required to reproduce.',
    items: [
      { id: 'gad7_1', text: 'Feeling nervous, anxious or on edge' },
      { id: 'gad7_2', text: 'Not being able to stop or control worrying' },
      { id: 'gad7_3', text: 'Worrying too much about different things' },
      { id: 'gad7_4', text: 'Trouble relaxing' },
      { id: 'gad7_5', text: 'Being so restless that it is hard to sit still' },
      { id: 'gad7_6', text: 'Becoming easily annoyed or irritable' },
      { id: 'gad7_7', text: 'Feeling afraid as if something awful might happen' },
    ],
  },
  {
    id: 'iaf',
    shortTitle: 'Autonomy',
    title: 'Index of Autonomous Functioning (IAF)',
    mapsTo: 'autonomy',
    instructions:
      'Below is a collection of statements about your general experiences. Indicate how true each statement is of your experiences on the whole. There are no right or wrong answers — answer according to what really reflects your experience.',
    kind: 'likert',
    options: IAF_OPTIONS,
    citation:
      'Weinstein, Przybylski, & Ryan (2012). Journal of Research in Personality.',
    items: [
      { id: 'iaf_1', text: 'My decisions represent my most important values and feelings.' },
      {
        id: 'iaf_2',
        text: 'I do things in order to avoid feeling badly about myself.',
        reverse: true,
      },
      { id: 'iaf_3', text: 'I often reflect on why I react the way I do.' },
      { id: 'iaf_4', text: 'I strongly identify with the things that I do.' },
      {
        id: 'iaf_5',
        text: 'I am deeply curious when I react with fear or anxiety to events in my life.',
      },
      {
        id: 'iaf_6',
        text: 'I do a lot of things to avoid feeling ashamed.',
        reverse: true,
      },
      {
        id: 'iaf_7',
        text: 'I try to manipulate myself into doing certain things.',
        reverse: true,
      },
      { id: 'iaf_8', text: 'My actions are congruent with who I really am.' },
      { id: 'iaf_9', text: 'I am interested in understanding the reasons for my actions.' },
      { id: 'iaf_10', text: 'My whole self stands behind the important decisions I make.' },
      {
        id: 'iaf_11',
        text: 'I believe certain things so that others will like me.',
        reverse: true,
      },
      { id: 'iaf_12', text: 'I am interested in why I act the way I do.' },
      { id: 'iaf_13', text: 'I like to investigate my feelings.' },
      { id: 'iaf_14', text: 'I often pressure myself.', reverse: true },
      {
        id: 'iaf_15',
        text: 'My decisions are steadily informed by things I want or care about.',
      },
    ],
  },
  {
    id: 'pc_ptsd5',
    shortTitle: 'Trauma screen',
    title: 'Primary Care PTSD Screen (PC-PTSD-5)',
    mapsTo: 'dissociation',
    instructions:
      'In the past month, have you experienced any of the following in relation to that event?',
    kind: 'yes_no',
    options: YES_NO_OPTIONS,
    citation:
      'Prins et al. (2015). National Center for PTSD. Available from ptsd.va.gov.',
    gate: {
      id: 'pc_ptsd5_exposure',
      prompt:
        'Sometimes things happen to people that are unusually or especially frightening, horrible, or traumatic. Have you ever experienced this kind of event?',
      examples: [
        'a serious accident or fire',
        'a physical or sexual assault or abuse',
        'an earthquake or flood',
        'a war',
        'seeing someone be killed or seriously injured',
        'having a loved one die through homicide or suicide',
      ],
      yesLabel: 'Yes',
      noLabel: 'No',
    },
    items: [
      {
        id: 'pc_ptsd5_1',
        text: 'Had nightmares about the event(s) or thought about the event(s) when you did not want to?',
      },
      {
        id: 'pc_ptsd5_2',
        text: 'Tried hard not to think about the event(s) or went out of your way to avoid situations that reminded you of the event(s)?',
      },
      {
        id: 'pc_ptsd5_3',
        text: 'Been constantly on guard, watchful, or easily startled?',
      },
      {
        id: 'pc_ptsd5_4',
        text: 'Felt numb or detached from people, activities, or your surroundings?',
      },
      {
        id: 'pc_ptsd5_5',
        text: 'Felt guilty or unable to stop blaming yourself or others for the event(s) or any problems the event(s) may have caused?',
      },
    ],
  },
  {
    id: 'tas',
    shortTitle: 'Absorption',
    title: 'Tellegen Absorption Scale (TAS)',
    mapsTo: 'absorption',
    instructions:
      'Below is a list of experiences you may have in daily life. How often do you have these experiences when you are not under the influence of alcohol or drugs? If unsure, choose the answer that seems most appropriate.',
    kind: 'likert',
    options: TAS_OPTIONS,
    citation: 'Tellegen Absorption Scale (TAS).',
    items: [
      {
        id: 'tas_1',
        text: 'Sometimes I feel and experience things as I did when I was a child.',
      },
      { id: 'tas_2', text: 'I can be greatly moved by eloquent or poetic language.' },
      {
        id: 'tas_3',
        text: 'While watching a movie, a TV show, or a play, I may become so involved that I may forget about myself and my surroundings and experience the story as if it were real and as if I were taking part in it.',
      },
      {
        id: 'tas_4',
        text: 'If I stare at a picture and then look away from it, I can sometimes “see” an image of the picture almost as if I were still looking at it.',
      },
      { id: 'tas_5', text: 'Sometimes I feel as if my mind could envelop the whole world.' },
      { id: 'tas_6', text: 'I like to watch cloud shapes change in the sky.' },
      {
        id: 'tas_7',
        text: 'If I want I can imagine or daydream things so vividly that they hold my attention as a good movie or story does.',
      },
      {
        id: 'tas_8',
        text: 'I think I really know what some people mean when they talk about mystical experiences.',
      },
      {
        id: 'tas_9',
        text: 'I sometimes “step outside” my usual self and experience an entirely different state of being.',
      },
      {
        id: 'tas_10',
        text: 'Textures — such as wool, sand, wood — sometimes remind me of colors or music.',
      },
      { id: 'tas_11', text: 'Sometimes I experience things as if they were doubly real.' },
      {
        id: 'tas_12',
        text: 'When I listen to music I can get so caught up in it that I don’t notice anything else.',
      },
      {
        id: 'tas_13',
        text: 'If I want I can imagine that my body is so heavy that I could not move it if I wanted to.',
      },
      {
        id: 'tas_14',
        text: 'I can often somehow sense the presence of another person before I actually see or hear them.',
      },
      {
        id: 'tas_15',
        text: 'The crack and flames of a wood fire stimulate my imagination.',
      },
      {
        id: 'tas_16',
        text: 'It is sometimes possible for me to be completely immersed in nature or in art and to feel as if my whole state of consciousness has somehow been temporarily altered.',
      },
      {
        id: 'tas_17',
        text: 'Different colors have distinctive and special meanings for me.',
      },
      {
        id: 'tas_18',
        text: 'I am able to wander off into my thoughts while doing a routine task and actually forget that I am doing the task, and then find a few minutes later that I have completed it.',
      },
      {
        id: 'tas_19',
        text: 'I can sometimes recollect certain past experiences in my life with such clarity and vividness that it is almost like living them.',
      },
      {
        id: 'tas_20',
        text: 'Things that might seem meaningless to others often make sense to me.',
      },
      {
        id: 'tas_21',
        text: 'If I were acting in a play I think I could really feel the emotions of the character and “become” her/him for the time being, forgetting both myself and the audience.',
      },
      {
        id: 'tas_22',
        text: 'My thoughts often don’t occur as words but as visual images.',
      },
      {
        id: 'tas_23',
        text: 'I often take delight in small things (like the five-pointed star shape that appears when you cut an apple across the core or the colors in soap bubbles).',
      },
      {
        id: 'tas_24',
        text: 'When listening to organ music or other powerful music I sometimes feel as if I am being lifted into the air.',
      },
      {
        id: 'tas_25',
        text: 'Sometimes I can change noise into music by the way I listen to it.',
      },
      {
        id: 'tas_26',
        text: 'Some of my most vivid memories are called up by scents and smells.',
      },
      { id: 'tas_27', text: 'Some music reminds me of changing color patterns.' },
      {
        id: 'tas_28',
        text: 'I often know what someone is going to say before he or she says it.',
      },
      {
        id: 'tas_29',
        text: 'I often have “physical memories” — for example, after I have been swimming I may still feel as if I am in the water.',
      },
      {
        id: 'tas_30',
        text: 'The sound of a voice can be so fascinating to me that I can just go on listening to it.',
      },
      {
        id: 'tas_31',
        text: 'At times I somehow feel the presence of someone who is not physically there.',
      },
      {
        id: 'tas_32',
        text: 'Sometimes thoughts and images come to me without the slightest effort on my part.',
      },
      { id: 'tas_33', text: 'I find that different odors have different colors.' },
      { id: 'tas_34', text: 'I can be deeply moved by a sunset.' },
    ],
  },
]

export type QuestionnaireId = QuestionnaireDef['id']

/** Raw answers keyed by item id. Gate answers use boolean; Likert uses number. */
export type QuestionnaireAnswers = Record<string, number | boolean | null>

export function emptyAnswers(): QuestionnaireAnswers {
  const answers: QuestionnaireAnswers = {}
  for (const q of QUESTIONNAIRES) {
    if (q.gate) answers[q.gate.id] = null
    for (const item of q.items) answers[item.id] = null
  }
  return answers
}

export function isQuestionnaireComplete(
  def: QuestionnaireDef,
  answers: QuestionnaireAnswers
): boolean {
  if (def.gate) {
    const exposure = answers[def.gate.id]
    if (exposure === null || exposure === undefined) return false
    if (exposure === false) return true
  }
  return def.items.every((item) => {
    const v = answers[item.id]
    return v !== null && v !== undefined
  })
}

export function answeredCount(
  def: QuestionnaireDef,
  answers: QuestionnaireAnswers
): { answered: number; total: number } {
  if (def.gate) {
    const exposure = answers[def.gate.id]
    if (exposure === false) return { answered: 1, total: 1 }
    const itemTotal = def.items.length
    const itemAnswered = def.items.filter(
      (i) => answers[i.id] !== null && answers[i.id] !== undefined
    ).length
    const gateDone = exposure === true ? 1 : 0
    return { answered: gateDone + itemAnswered, total: 1 + itemTotal }
  }
  const total = def.items.length
  const answered = def.items.filter(
    (i) => answers[i.id] !== null && answers[i.id] !== undefined
  ).length
  return { answered, total }
}
