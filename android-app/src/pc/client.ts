// Client for the Reflection desktop app's phone server (Settings → Phone access on the PC).
// Nothing is stored on the phone: the address, username and login token live in memory only.

export type PcTurn = {
  id: string;
  seq: number;
  role: 'user' | 'assistant' | 'journal';
  text: string;
  delivery: 'pending' | 'answered' | 'unanswered' | 'stopped' | 'reply' | 'journal';
  created_utc: string;
};

export type PcSessionSummary = {
  id: string;
  title: string;
  state: 'open' | 'ended' | 'reviewed';
  updated_utc: string;
  summary: string;
};

export type PcSessionView = {
  session: {
    id: string;
    title: string;
    state: 'draft' | 'open' | 'ended' | 'reviewed';
    feeling: string | null;
    depth: string;
    approach: string;
    updated_utc: string;
    context_ids: string[];
  };
  turns: PcTurn[];
  busy: boolean;
  /** For an ended session: the summary is being written, failed, or waits to be started again. */
  review: 'drafting' | 'failed' | 'waiting' | null;
  commit: {
    summary: string;
    contexts: string[];
    notes: number;
    milestones: number;
    undone: boolean;
  } | null;
  version: number;
};

export type PcConnection = { base: string; username: string; token: string };

export type PcContext = { id: string; name: string; body: string; updated_utc: string };

export type PcProgress = { met: number; total: number; all_met: boolean; label: string };

export type PcGoal = {
  id: string;
  title: string;
  outcome: string;
  status: 'active' | 'paused';
  pinned: boolean;
  context_ids: string[];
  milestones: { id: string; title: string; criteria: string; met: boolean }[];
  notes: { id: string; kind: 'note' | 'progress' | 'setback'; note: string; date: string }[];
  progress: PcProgress;
};

export type PcPlanning = { contexts: PcContext[]; goals: PcGoal[] };

export class PcError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** "192.168.1.20:8765" or "http://192.168.1.20:8765/" → "http://192.168.1.20:8765". */
export function normalizeAddress(input: string): string {
  let address = input.trim().replace(/\/+$/, '');
  if (!/^https?:\/\//i.test(address)) {
    address = `http://${address}`;
  }
  if (!/:\d+$/.test(address.replace(/^https?:\/\//i, ''))) {
    address += ':8765';
  }
  return address;
}

async function request<T>(
  base: string,
  method: 'GET' | 'POST',
  path: string,
  token: string | null,
  body?: object,
  timeoutMs = 15000,
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let response: Response;
  try {
    response = await fetch(base + path, {
      method,
      headers: {
        ...(body ? { 'Content-Type': 'application/json' } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
  } catch {
    throw new PcError(0, "Can't reach the PC. Check the address, that the phone server is on, and your network.");
  } finally {
    clearTimeout(timer);
  }
  let data: { error?: string } = {};
  try {
    data = await response.json();
  } catch {
    // not JSON: handled below by status
  }
  if (!response.ok) {
    throw new PcError(response.status, data.error ?? `The PC answered with error ${response.status}.`);
  }
  return data as T;
}

export async function login(address: string, username: string, password: string): Promise<PcConnection> {
  const base = normalizeAddress(address);
  const r = await request<{ token: string; username: string }>(base, 'POST', '/api/login', null, {
    username,
    password,
  });
  return { base, username: r.username, token: r.token };
}

export function logout(c: PcConnection) {
  return request<object>(c.base, 'POST', '/api/logout', c.token, {}).catch(() => undefined);
}

export async function listSessions(c: PcConnection): Promise<PcSessionSummary[]> {
  const r = await request<{ sessions: PcSessionSummary[] }>(c.base, 'GET', '/api/sessions', c.token);
  return r.sessions;
}

/** With `since`, the PC holds the answer for up to `waitSeconds` until something changes. */
export function getSession(
  c: PcConnection,
  id: string,
  since?: number,
  waitSeconds = 20,
): Promise<PcSessionView> {
  const query = since === undefined ? '' : `?since=${since}&wait=${waitSeconds}`;
  return request<PcSessionView>(
    c.base,
    'GET',
    `/api/sessions/${encodeURIComponent(id)}${query}`,
    c.token,
    undefined,
    (waitSeconds + 10) * 1000,
  );
}

export type PcOptions = { feeling?: string; depth?: string; context_ids?: string[] };

export function sendMessage(
  c: PcConnection,
  id: string | null,
  text: string,
  options: PcOptions = {},
): Promise<{ session_id: string; turn_id: string; danger: boolean }> {
  return request(c.base, 'POST', `/api/sessions/${id ? encodeURIComponent(id) : 'new'}/messages`, c.token, {
    text,
    ...options,
  });
}

export function setOptions(c: PcConnection, id: string, options: PcOptions) {
  return request<object>(c.base, 'POST', `/api/sessions/${encodeURIComponent(id)}/options`, c.token, options);
}

export function sessionAction(c: PcConnection, id: string, action: 'stop' | 'end' | 'continue' | 'undo') {
  return request<object>(c.base, 'POST', `/api/sessions/${encodeURIComponent(id)}/${action}`, c.token, {});
}

export function getPlanning(c: PcConnection): Promise<PcPlanning> {
  return request<PcPlanning>(c.base, 'GET', '/api/planning', c.token);
}

export function setMilestone(c: PcConnection, id: string, met: boolean): Promise<PcProgress> {
  return request<PcProgress>(c.base, 'POST', `/api/milestones/${encodeURIComponent(id)}`, c.token, { met });
}
