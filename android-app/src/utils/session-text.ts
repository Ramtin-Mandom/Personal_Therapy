// Session titles and the sample End session summary, built on the phone without a model.

import type { Context, Feeling } from '@/data/sample';

const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

function partOfDay(hour: number): string {
  if (hour < 5) return 'night';
  if (hour < 12) return 'morning';
  if (hour < 17) return 'afternoon';
  if (hour < 22) return 'evening';
  return 'night';
}

/** Short local-time title such as "Monday evening". Never derived from what was written. */
export function sessionTitle(date: Date): string {
  return `${DAYS[date.getDay()]} ${partOfDay(date.getHours())}`;
}

export function dayName(date: Date): string {
  return DAYS[date.getDay()];
}

function clip(text: string, max = 90): string {
  const clean = text.trim().replace(/\s+/g, ' ');
  return clean.length > max ? `${clean.slice(0, max - 1)}…` : clean;
}

export type ContextEntry = { contextId: string; contextName: string; entry: string };

export type SessionSummary = {
  paragraphs: string[];
  contextEntries: ContextEntry[];
};

export function buildSummary(
  userMessages: string[],
  feeling: Feeling | undefined,
  contexts: Context[],
  date: Date,
): SessionSummary {
  const first = userMessages[0] ?? '';
  const last = userMessages[userMessages.length - 1] ?? '';
  const count = userMessages.length;
  const paragraphs = [
    `You checked in feeling ${feeling ? feeling.toLowerCase() : 'unsure'} and wrote ${count} ${
      count === 1 ? 'message' : 'messages'
    }.`,
    `You started with “${clip(first)}”`,
  ];
  if (count > 1) {
    paragraphs.push(`The last thing you said was “${clip(last)}”`);
  }
  const contextEntries = contexts.map((context) => ({
    contextId: context.id,
    contextName: context.name,
    entry: `${dayName(date)}: ${clip(last, 120)}`,
  }));
  return { paragraphs, contextEntries };
}
