// Canned replies so the sample works with no model, network or API.

import type { Depth, Feeling } from '@/data/sample';
import { MEDICAL_FALLBACK, SAFETY_FALLBACK, dangerCue, medicalRequest } from '@/utils/safety';

const REPLIES: Record<Feeling, string[]> = {
  Depressed: [
    'Thank you for writing this down. What has today felt like so far?',
    'That sounds heavy to carry. Is there one small thing that felt a little lighter?',
    'You kept going with this today. What would help the next hour feel gentler?',
  ],
  Tired: [
    'Getting started sounds tiring. What part feels hardest today?',
    'What is one small piece you could do in ten minutes?',
    'That counts. Would it help to stop there for today?',
  ],
  Lost: [
    "Let's slow down. Which part feels most unclear right now?",
    'If you picked just one thread to follow, which would it be?',
    'What would a first step look like, even a very small one?',
  ],
  Sad: [
    'That sounds painful. What has been on your mind the most?',
    'Is there someone or something that has helped a little before?',
    'Thank you for staying with it. What do you need right now?',
  ],
  Ready: [
    'Good to hear. What would you like to try first?',
    'What would make that step easier to start?',
    'When do you want to do it, and how will you know it went well?',
  ],
};

export type MockReply = { text: string; showHelp: boolean };

export function mockReply(message: string, feeling: Feeling, depth: Depth, turn: number): MockReply {
  if (dangerCue(message)) {
    return { text: SAFETY_FALLBACK, showHelp: true };
  }
  if (medicalRequest(message)) {
    return { text: MEDICAL_FALLBACK, showHelp: false };
  }
  const options = REPLIES[feeling];
  let text = options[turn % options.length];
  // Tired keeps every reply short, whatever the depth.
  if (depth === 'Deep' && feeling !== 'Tired') {
    text += " Let's stay with this one thing for a moment.";
  }
  return { text, showHelp: false };
}
