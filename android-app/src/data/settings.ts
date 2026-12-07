// Session settings as the phone shows them. The PC stores them in lowercase ("tired", "deep").

export type Feeling = 'Depressed' | 'Tired' | 'Lost' | 'Sad' | 'Ready';
export type Depth = 'Light' | 'Standard' | 'Deep';

export const FEELINGS: Feeling[] = ['Depressed', 'Tired', 'Lost', 'Sad', 'Ready'];
export const DEPTHS: Depth[] = ['Light', 'Standard', 'Deep'];

export function feelingFromPc(value: string | null | undefined): Feeling | undefined {
  return FEELINGS.find((f) => f.toLowerCase() === value);
}

export function depthFromPc(value: string | null | undefined): Depth {
  return DEPTHS.find((d) => d.toLowerCase() === value) ?? 'Standard';
}

export const toPc = (value: Feeling | Depth) => value.toLowerCase();
