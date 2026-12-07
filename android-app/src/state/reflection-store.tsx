// In-memory app state for the sample. Everything resets when the app reloads.

import { createContext, useContext, useEffect, useReducer, useRef, type ReactNode } from 'react';

import {
  SAMPLE_CONTEXTS,
  SAMPLE_GOALS,
  type Context,
  type Depth,
  type Feeling,
  type Goal,
} from '@/data/sample';
import { mockReply } from '@/utils/mock-reply';
import { buildSummary, sessionTitle, type SessionSummary } from '@/utils/session-text';

export type Message = {
  id: string;
  speaker: 'you' | 'reflection';
  text: string;
  showHelp?: boolean;
};

type Session = {
  title: string;
  feeling?: Feeling;
  depth: Depth;
  contextIds: string[];
  messages: Message[];
  pending: boolean;
  ended: boolean;
  summary?: SessionSummary;
  /** Contexts and goals as they were before End session, for Undo. */
  undo?: { contexts: Context[]; goals: Goal[] };
};

type State = {
  contexts: Context[];
  goals: Goal[];
  session: Session;
};

type Action =
  | { type: 'setFeeling'; feeling: Feeling }
  | { type: 'setDepth'; depth: Depth }
  | { type: 'toggleContext'; contextId: string }
  | { type: 'send'; text: string }
  | { type: 'reply'; text: string; showHelp: boolean }
  | { type: 'stop' }
  | { type: 'toggleMilestone'; goalId: string; milestoneId: string }
  | { type: 'endSession' }
  | { type: 'undoEnd' }
  | { type: 'continueSession' }
  | { type: 'newSession' };

let nextId = 0;
const newId = () => `m${++nextId}`;

function freshSession(): Session {
  return {
    title: sessionTitle(new Date()),
    depth: 'Standard',
    contextIds: ['study'],
    messages: [],
    pending: false,
    ended: false,
  };
}

function reducer(state: State, action: Action): State {
  const { session } = state;
  switch (action.type) {
    case 'setFeeling':
      return { ...state, session: { ...session, feeling: action.feeling } };
    case 'setDepth':
      return { ...state, session: { ...session, depth: action.depth } };
    case 'toggleContext': {
      const has = session.contextIds.includes(action.contextId);
      const contextIds = has
        ? session.contextIds.filter((id) => id !== action.contextId)
        : [...session.contextIds, action.contextId];
      return { ...state, session: { ...session, contextIds } };
    }
    case 'send':
      return {
        ...state,
        session: {
          ...session,
          pending: true,
          messages: [...session.messages, { id: newId(), speaker: 'you', text: action.text }],
        },
      };
    case 'reply':
      if (!session.pending) return state;
      return {
        ...state,
        session: {
          ...session,
          pending: false,
          messages: [
            ...session.messages,
            { id: newId(), speaker: 'reflection', text: action.text, showHelp: action.showHelp },
          ],
        },
      };
    case 'stop':
      return { ...state, session: { ...session, pending: false } };
    case 'toggleMilestone':
      return {
        ...state,
        goals: state.goals.map((goal) =>
          goal.id !== action.goalId
            ? goal
            : {
                ...goal,
                milestones: goal.milestones.map((m) =>
                  m.id === action.milestoneId ? { ...m, met: !m.met } : m,
                ),
              },
        ),
      };
    case 'endSession': {
      const userText = session.messages.filter((m) => m.speaker === 'you').map((m) => m.text);
      if (userText.length === 0) return state;
      const selected = state.contexts.filter((c) => session.contextIds.includes(c.id));
      const summary = buildSummary(userText, session.feeling, selected, new Date());
      const contexts = state.contexts.map((context) => {
        const added = summary.contextEntries.find((e) => e.contextId === context.id);
        return added ? { ...context, entries: [...context.entries, added.entry] } : context;
      });
      return {
        ...state,
        contexts,
        session: {
          ...session,
          pending: false,
          ended: true,
          summary,
          undo: { contexts: state.contexts, goals: state.goals },
        },
      };
    }
    case 'undoEnd':
      if (!session.undo) return state;
      return {
        ...state,
        contexts: session.undo.contexts,
        goals: session.undo.goals,
        session: { ...session, undo: undefined },
      };
    case 'continueSession':
      return { ...state, session: { ...session, ended: false } };
    case 'newSession':
      return { ...state, session: freshSession() };
  }
}

type Store = {
  state: State;
  dispatch: (action: Action) => void;
  send: (text: string) => void;
  stop: () => void;
};

const StoreContext = createContext<Store | null>(null);

export function ReflectionProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reducer, undefined, () => ({
    contexts: SAMPLE_CONTEXTS,
    goals: SAMPLE_GOALS,
    session: freshSession(),
  }));
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const stop = () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    dispatch({ type: 'stop' });
  };

  const send = (text: string) => {
    const { session } = state;
    if (!session.feeling || session.pending || session.ended) return;
    const turn = session.messages.filter((m) => m.speaker === 'you').length;
    const reply = mockReply(text, session.feeling, session.depth, turn);
    dispatch({ type: 'send', text });
    timer.current = setTimeout(() => {
      timer.current = null;
      dispatch({ type: 'reply', ...reply });
    }, 900);
  };

  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );

  return (
    <StoreContext.Provider value={{ state, dispatch, send, stop }}>{children}</StoreContext.Provider>
  );
}

export function useReflection(): Store {
  const store = useContext(StoreContext);
  if (!store) throw new Error('useReflection must be used inside ReflectionProvider');
  return store;
}
