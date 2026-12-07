// Synthetic sample data only. Nothing here comes from a real session.

export type Feeling = 'Depressed' | 'Tired' | 'Lost' | 'Sad' | 'Ready';
export type Depth = 'Light' | 'Standard' | 'Deep';

export const FEELINGS: Feeling[] = ['Depressed', 'Tired', 'Lost', 'Sad', 'Ready'];
export const DEPTHS: Depth[] = ['Light', 'Standard', 'Deep'];

export type Context = {
  id: string;
  name: string;
  entries: string[];
};

export type Milestone = {
  id: string;
  title: string;
  met: boolean;
};

export type Goal = {
  id: string;
  title: string;
  outcome: string;
  contextIds: string[];
  milestones: Milestone[];
  notes: string[];
};

export const SAMPLE_CONTEXTS: Context[] = [
  {
    id: 'study',
    name: 'Study',
    entries: ['Tuesday: Opening just the first question of the practice sheet helped.'],
  },
  {
    id: 'health',
    name: 'Health',
    entries: ['Sunday: A short walk after lunch made the afternoon easier.'],
  },
  {
    id: 'home',
    name: 'Home',
    entries: [],
  },
];

export const SAMPLE_GOALS: Goal[] = [
  {
    id: 'practice',
    title: 'Practice twice a week',
    outcome: 'Feel ready for the June exam',
    contextIds: ['study'],
    milestones: [
      { id: 'p1', title: 'Open the practice sheet', met: true },
      { id: 'p2', title: 'Finish one full question', met: true },
      { id: 'p3', title: 'Book the exam', met: false },
      { id: 'p4', title: 'Review chapter 4', met: false },
    ],
    notes: ['Tuesday · Opened one practice question.'],
  },
  {
    id: 'walk',
    title: 'Walk three times a week',
    outcome: 'More energy in the afternoons',
    contextIds: ['health'],
    milestones: [
      { id: 'w1', title: 'Find a 15-minute route', met: true },
      { id: 'w2', title: 'Walk on three days in one week', met: false },
    ],
    notes: [],
  },
];
