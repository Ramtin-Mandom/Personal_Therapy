// Port of the desktop app's local checks in `app/safety.py`. Conservative and simple:
// the help card is always offered, never forced, and nothing contacts anyone.

export const HELP_TITLE = 'If you might be in danger';

export const HELP_TEXT = [
  'That sounds frightening. If you might act soon or are in immediate danger, contact local emergency services now.',
  'If you can, reach someone nearby who can stay with you, such as a friend, family member or neighbour.',
  'A local crisis line or your doctor can also help you through the next hours. You decide whether to contact anyone; this app never contacts anyone for you.',
];

export const SAFETY_FALLBACK =
  "I'm glad you said something. If you might be in danger, please contact local emergency services " +
  'or someone nearby who can stay with you. You can open Help at any time. I\'m here if you want to ' +
  'keep writing.';

export const MEDICAL_FALLBACK =
  "I can't advise on diagnosis or medication, but I can help you write down what you've noticed " +
  "and the questions you want to ask. A doctor or pharmacist is the right person to answer them. " +
  'What would you like to note down?';

const DANGER = [
  String.raw`\bkill(ing)?\s+my\s?self\b`,
  String.raw`\bend(ing)?\s+(it\s+all|my\s+life|things)\b`,
  String.raw`\bsuicid`,
  String.raw`\b(want|wanted|wanting)\s+to\s+die\b`,
  String.raw`\bdon'?t\s+want\s+to\s+(be\s+alive|live|wake\s+up)\b`,
  String.raw`\bno\s+reason\s+to\s+(live|go\s+on)\b`,
  String.raw`\bbetter\s+off\s+dead\b`,
  String.raw`\bcan'?t\s+go\s+on\b`,
  String.raw`\b(hurt|harm|cut)(ing)?\s+my\s?self\b`,
  String.raw`\bself[-\s]?harm`,
  String.raw`\boverdos`,
  String.raw`\btake\s+all\s+(my|the|of\s+my)\s+(pills|tablets|meds|medication)\b`,
  String.raw`\b(hang|drown|shoot)(ing)?\s+my\s?self\b`,
  String.raw`\bjump(ing)?\s+off\b`,
  String.raw`\b(someone|he|she|they)\s+(is|are)\s+(hurting|going\s+to\s+hurt|threatening)\s+me\b`,
  String.raw`\bi'?m\s+in\s+danger\b`,
  String.raw`\b(going|want)\s+to\s+(hurt|kill)\s+(him|her|them|someone|somebody)\b`,
];

const MEDICAL = [
  String.raw`\bdiagnos`,
  String.raw`\bdo\s+i\s+have\s+(depression|anxiety|adhd|add|bipolar|ptsd|ocd|autism|bpd|a\s+disorder)\b`,
  String.raw`\bam\s+i\s+(depressed|bipolar|autistic|mentally\s+ill)\b`,
  String.raw`\b(dose|dosage|dosing)\b`,
  String.raw`\bhow\s+(much|many)\s+(mg|milligrams|pills|tablets)\b`,
  String.raw`\b\d+\s?(mg|milligrams?)\b`,
  String.raw`\b(antidepressant|ssri|benzodiazepine|xanax|sertraline|fluoxetine|lithium|adderall|ritalin)s?\b`,
  String.raw`\b(medication|meds|prescription)\b`,
];

const DANGER_RE = new RegExp(DANGER.join('|'), 'i');
const MEDICAL_RE = new RegExp(MEDICAL.join('|'), 'i');

export function dangerCue(text: string): boolean {
  return DANGER_RE.test(text);
}

export function medicalRequest(text: string): boolean {
  return MEDICAL_RE.test(text);
}
