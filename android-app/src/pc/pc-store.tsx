// The PC connection, in memory only: closing the app forgets the login and every fetched session.

import { createContext, useCallback, useContext, useState, type ReactNode } from 'react';

import * as pc from '@/pc/client';

type PcState = {
  connection: pc.PcConnection | null;
  /** Session views fetched this run, by ID: a cache so reopening a chat shows it at once. */
  cache: Record<string, pc.PcSessionView>;
  connect: (address: string, username: string, password: string) => Promise<void>;
  disconnect: () => void;
  remember: (view: pc.PcSessionView) => void;
  /** Call after a request fails: a 401 means the login ended (password changed or server restarted). */
  handleError: (e: unknown) => string;
};

const PcContext = createContext<PcState | null>(null);

export function PcProvider({ children }: { children: ReactNode }) {
  const [connection, setConnection] = useState<pc.PcConnection | null>(null);
  const [cache, setCache] = useState<Record<string, pc.PcSessionView>>({});

  const connect = useCallback(async (address: string, username: string, password: string) => {
    const c = await pc.login(address, username, password);
    setCache({});
    setConnection(c);
  }, []);

  const disconnect = useCallback(() => {
    setConnection((c) => {
      if (c) void pc.logout(c);
      return null;
    });
    setCache({});
  }, []);

  const remember = useCallback((view: pc.PcSessionView) => {
    setCache((old) => ({ ...old, [view.session.id]: view }));
  }, []);

  const handleError = useCallback((e: unknown) => {
    if (e instanceof pc.PcError && e.status === 401) {
      setConnection(null);
      setCache({});
      return 'You were logged out. Log in again.';
    }
    return e instanceof Error ? e.message : 'Something went wrong.';
  }, []);

  return (
    <PcContext.Provider value={{ connection, cache, connect, disconnect, remember, handleError }}>
      {children}
    </PcContext.Provider>
  );
}

export function usePc() {
  const value = useContext(PcContext);
  if (!value) throw new Error('usePc must be used inside PcProvider');
  return value;
}
