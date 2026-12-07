// App state, backed by the Reflection desktop app's phone server. Everything lives on the PC: this store keeps
// the login, the session on the Talk tab and the last fetched goals in memory only, and forgets them when the
// app closes.

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';

import { depthFromPc, feelingFromPc, toPc, type Depth, type Feeling } from '@/data/settings';
import * as pc from '@/pc/client';

/** Options chosen for a new session before its first message creates it on the PC. */
type NewSettings = { feeling?: Feeling; depth: Depth; contextIds: string[] };

type Store = {
  connection: pc.PcConnection | null;
  login: (address: string, username: string, password: string) => Promise<void>;
  logout: () => void;

  /** The session on the Talk tab: a PC session ID, or null for a new one not yet sent. */
  activeId: string | null;
  view: pc.PcSessionView | null;
  newSettings: NewSettings;
  openSession: (id: string) => void;
  newSession: () => void;

  planning: pc.PcPlanning | null;
  refreshPlanning: () => Promise<void>;

  sending: boolean;
  /** The last problem talking to the PC, shown where the user acted. */
  error: string;
  clearError: () => void;

  send: (text: string) => Promise<boolean>;
  stop: () => void;
  setFeeling: (feeling: Feeling) => void;
  setDepth: (depth: Depth) => void;
  toggleContext: (contextId: string) => void;
  endSession: () => void;
  undo: () => void;
  continueSession: () => void;
  toggleMilestone: (milestoneId: string, met: boolean) => void;
};

const StoreContext = createContext<Store | null>(null);
const FRESH: NewSettings = { depth: 'Standard', contextIds: [] };
const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export function ReflectionProvider({ children }: { children: ReactNode }) {
  const [connection, setConnection] = useState<pc.PcConnection | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [view, setView] = useState<pc.PcSessionView | null>(null);
  const [newSettings, setNewSettings] = useState<NewSettings>(FRESH);
  const [planning, setPlanning] = useState<pc.PcPlanning | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');

  const forget = useCallback(() => {
    setConnection(null);
    setActiveId(null);
    setView(null);
    setNewSettings(FRESH);
    setPlanning(null);
    setError('');
  }, []);

  /** Turns a failed request into a message; an ended login (401) logs out. */
  const fail = useCallback(
    (e: unknown) => {
      if (e instanceof pc.PcError && e.status === 401) {
        forget();
        return;
      }
      setError(e instanceof Error ? e.message : 'Something went wrong.');
    },
    [forget],
  );

  const login = useCallback(
    async (address: string, username: string, password: string) => {
      const c = await pc.login(address, username, password);
      forget();
      setConnection(c);
      // contexts for Session options and the Goals tab; a failure here shows up there
      pc.getPlanning(c).then(setPlanning, () => undefined);
    },
    [forget],
  );

  const logout = useCallback(() => {
    if (connection) void pc.logout(connection);
    forget();
  }, [connection, forget]);

  const refreshPlanning = useCallback(async () => {
    if (!connection) return;
    try {
      setPlanning(await pc.getPlanning(connection));
    } catch (e) {
      fail(e);
    }
  }, [connection, fail]);

  // Follow the active session on the PC: the first request answers at once, later ones are held by the PC
  // until something changes (a reply, the summary, a change made on the PC), for up to 20 seconds.
  useEffect(() => {
    if (!connection || !activeId) return;
    let alive = true;
    (async () => {
      let since: number | undefined;
      while (alive) {
        try {
          const v = await pc.getSession(connection, activeId, since);
          if (!alive) break;
          setView((old) => {
            // A finished commit or undo changed contexts and goals.
            if (old && old.session.id === v.session.id && old.session.state !== v.session.state) {
              void refreshPlanning();
            }
            return v;
          });
          since = v.version;
        } catch (e) {
          if (!alive) break;
          fail(e);
          if (e instanceof pc.PcError && (e.status === 401 || e.status === 404)) break;
          await sleep(3000);
        }
      }
    })();
    return () => {
      alive = false;
    };
  }, [connection, activeId, fail, refreshPlanning]);

  const openSession = useCallback((id: string) => {
    setError('');
    setView((old) => (old?.session.id === id ? old : null));
    setActiveId(id);
  }, []);

  const newSession = useCallback(() => {
    setError('');
    setView(null);
    setActiveId(null);
    setNewSettings(FRESH);
  }, []);

  /** Runs a request against the active session; errors land in `error`. */
  const act = useCallback(
    async (fn: (c: pc.PcConnection, id: string) => Promise<unknown>) => {
      if (!connection || !activeId) return;
      setError('');
      try {
        await fn(connection, activeId);
      } catch (e) {
        fail(e);
      }
    },
    [connection, activeId, fail],
  );

  const send = useCallback(
    async (text: string) => {
      if (!connection) return false;
      setSending(true);
      setError('');
      try {
        const options: pc.PcOptions = activeId
          ? {}
          : {
              feeling: newSettings.feeling && toPc(newSettings.feeling),
              depth: toPc(newSettings.depth),
              context_ids: newSettings.contextIds,
            };
        if (activeId && view && !view.session.feeling && newSettings.feeling) {
          options.feeling = toPc(newSettings.feeling);
        }
        const r = await pc.sendMessage(connection, activeId, text, options);
        if (!activeId) setActiveId(r.session_id);
        return true;
      } catch (e) {
        fail(e);
        return false;
      } finally {
        setSending(false);
      }
    },
    [connection, activeId, view, newSettings, fail],
  );

  const setOption = useCallback(
    (options: pc.PcOptions, local: Partial<NewSettings>) => {
      if (activeId && view?.session.feeling) {
        void act((c, id) => pc.setOptions(c, id, options));
      } else {
        // a new session, or an old one that never had a feeling: kept until the first message
        setNewSettings((s) => ({ ...s, ...local }));
        if (activeId && !('feeling' in local)) void act((c, id) => pc.setOptions(c, id, options));
      }
    },
    [activeId, view, act],
  );

  const contextIds = useMemo(
    () => (activeId ? (view?.session.context_ids ?? []) : newSettings.contextIds),
    [activeId, view, newSettings],
  );

  const store = useMemo<Store>(
    () => ({
      connection,
      login,
      logout,
      activeId,
      view,
      newSettings,
      openSession,
      newSession,
      planning,
      refreshPlanning,
      sending,
      error,
      clearError: () => setError(''),
      send,
      stop: () => void act((c, id) => pc.sessionAction(c, id, 'stop')),
      setFeeling: (feeling) => setOption({ feeling: toPc(feeling) }, { feeling }),
      setDepth: (depth) => setOption({ depth: toPc(depth) }, { depth }),
      toggleContext: (contextId) => {
        const next = contextIds.includes(contextId)
          ? contextIds.filter((id) => id !== contextId)
          : [...contextIds, contextId];
        setOption({ context_ids: next }, { contextIds: next });
      },
      endSession: () => void act((c, id) => pc.sessionAction(c, id, 'end')),
      undo: () =>
        void act(async (c, id) => {
          await pc.sessionAction(c, id, 'undo');
          await refreshPlanning();
        }),
      continueSession: () => void act((c, id) => pc.sessionAction(c, id, 'continue')),
      toggleMilestone: (milestoneId, met) => {
        if (!connection) return;
        // Show the tick at once; the PC's answer follows.
        setPlanning((p) =>
          p && {
            ...p,
            goals: p.goals.map((g) => ({
              ...g,
              milestones: g.milestones.map((m) => (m.id === milestoneId ? { ...m, met } : m)),
            })),
          },
        );
        pc.setMilestone(connection, milestoneId, met)
          .then(() => refreshPlanning())
          .catch((e) => {
            fail(e);
            void refreshPlanning();
          });
      },
    }),
    [
      connection,
      login,
      logout,
      activeId,
      view,
      newSettings,
      openSession,
      newSession,
      planning,
      refreshPlanning,
      sending,
      error,
      send,
      act,
      setOption,
      contextIds,
      fail,
    ],
  );

  return <StoreContext.Provider value={store}>{children}</StoreContext.Provider>;
}

export function useReflection(): Store {
  const store = useContext(StoreContext);
  if (!store) throw new Error('useReflection must be used inside ReflectionProvider');
  return store;
}

/** The Talk tab's settings, whether the session is new or already on the PC. */
export function useSessionSettings() {
  const { activeId, view, newSettings } = useReflection();
  const fromPc = activeId && view ? feelingFromPc(view.session.feeling) : undefined;
  return {
    feeling: fromPc ?? newSettings.feeling,
    depth: activeId && view ? depthFromPc(view.session.depth) : newSettings.depth,
    contextIds: activeId ? (view?.session.context_ids ?? []) : newSettings.contextIds,
  };
}
