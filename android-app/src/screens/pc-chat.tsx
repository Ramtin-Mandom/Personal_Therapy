import { useRouter } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import {
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  type ScrollViewInstance,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '@/components/button';
import { FeelingPicker } from '@/components/feeling-picker';
import { MaxContentWidth, Radius, Spacing } from '@/constants/theme';
import type { Feeling } from '@/data/sample';
import { useTheme } from '@/hooks/use-theme';
import { PcError, getSession, sendMessage, sessionAction, type PcSessionView } from '@/pc/client';
import { usePc } from '@/pc/pc-store';

const SPEAKER = { user: 'You', journal: 'Journal', assistant: 'Reflection' } as const;
const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** A session on the PC, brought to the phone: talk in it, then End session to commit it on the PC.
 * `id` is a session ID, or "new" for a new saved session that starts with the first message. */
export function PcChat({ id }: { id: string }) {
  const theme = useTheme();
  const router = useRouter();
  const { connection, cache, remember, handleError } = usePc();
  const [sessionId, setSessionId] = useState<string | null>(id === 'new' ? null : id);
  const [view, setView] = useState<PcSessionView | null>(sessionId ? (cache[sessionId] ?? null) : null);
  const [draft, setDraft] = useState('');
  const [feeling, setFeeling] = useState<Feeling | undefined>();
  const [sending, setSending] = useState(false);
  const [showHelp, setShowHelp] = useState(false);
  const [error, setError] = useState('');
  const scroll = useRef<ScrollViewInstance>(null);

  // Follow the session on the PC: the PC answers at once the first time, then holds each request until
  // something changes (a reply, the summary), for up to 20 seconds.
  useEffect(() => {
    if (!connection || !sessionId) return;
    let alive = true;
    (async () => {
      let since: number | undefined;
      while (alive) {
        try {
          const v = await getSession(connection, sessionId, since);
          if (!alive) break;
          setView(v);
          remember(v);
          setError('');
          since = v.version;
        } catch (e) {
          if (!alive) break;
          setError(handleError(e));
          if (e instanceof PcError && (e.status === 401 || e.status === 404)) break;
          await sleep(3000);
        }
      }
    })();
    return () => {
      alive = false;
    };
  }, [connection, sessionId, remember, handleError]);

  if (!connection) {
    return (
      <SafeAreaView style={[styles.screen, styles.center, { backgroundColor: theme.background }]}>
        <Text style={[styles.body, { color: theme.text }]}>You&apos;re logged out.</Text>
        <Button label="Back" onPress={() => router.back()} />
      </SafeAreaView>
    );
  }

  const state = view?.session.state;
  const ended = state === 'ended' || state === 'reviewed';
  const needsFeeling = !view?.session.feeling;
  const busy = sending || !!view?.busy;
  const hasUserText = !!view?.turns.some((t) => t.role !== 'assistant');
  const canSend = !!draft.trim() && !busy && !ended && (!needsFeeling || !!feeling);

  const run = async (fn: () => Promise<unknown>) => {
    setError('');
    try {
      await fn();
    } catch (e) {
      setError(handleError(e));
    }
  };

  const onSend = () =>
    run(async () => {
      if (!canSend) return;
      setSending(true);
      try {
        const r = await sendMessage(
          connection,
          sessionId,
          draft.trim(),
          needsFeeling && feeling ? feeling.toLowerCase() : undefined,
        );
        setDraft('');
        if (r.danger) setShowHelp(true);
        if (!sessionId) setSessionId(r.session_id);
      } finally {
        setSending(false);
      }
    });

  const act = (action: 'stop' | 'end' | 'continue') =>
    run(() => sessionAction(connection, sessionId as string, action));

  return (
    <SafeAreaView edges={['top']} style={[styles.screen, { backgroundColor: theme.background }]}>
      <KeyboardAvoidingView style={styles.flex} enabled={Platform.OS === 'ios'} behavior="padding">
        <View style={[styles.header, { borderBottomColor: theme.backgroundSelected }]}>
          <Button label="Back" variant="quiet" onPress={() => router.back()} />
          <View style={styles.flex}>
            <Text style={[styles.title, { color: theme.text }]} numberOfLines={1}>
              {view?.session.title ?? 'New chat'}
            </Text>
            <Text style={[styles.meta, { color: theme.textSecondary }]}>Saved on your PC · Local model</Text>
          </View>
          <Button
            label="End session"
            disabled={!sessionId || !hasUserText || ended || busy}
            onPress={() => act('end')}
          />
        </View>

        <ScrollView
          ref={scroll}
          style={styles.flex}
          contentContainerStyle={styles.transcript}
          keyboardShouldPersistTaps="handled"
          onContentSizeChange={() => scroll.current?.scrollToEnd({ animated: true })}>
          {sessionId && !view ? (
            <Text style={[styles.meta, { color: theme.textSecondary }]}>Loading from your PC…</Text>
          ) : null}
          {!sessionId ? (
            <Text style={[styles.body, { color: theme.textSecondary }]}>
              Pick a feeling, then write. The chat is saved on your PC as you go.
            </Text>
          ) : null}

          {(view?.turns ?? []).map((t) => (
            <View key={t.id} style={styles.turn}>
              <Text style={[styles.speaker, { color: theme.textSecondary }]}>{SPEAKER[t.role]}</Text>
              {t.role === 'assistant' ? (
                <Text style={[styles.body, { color: theme.text }]}>{t.text}</Text>
              ) : (
                <View style={[styles.userPanel, { backgroundColor: theme.backgroundElement }]}>
                  <Text style={[styles.body, { color: theme.text }]}>{t.text}</Text>
                </View>
              )}
              {t.delivery === 'unanswered' || t.delivery === 'stopped' ? (
                <Text style={[styles.meta, { color: theme.textSecondary }]}>
                  {t.delivery === 'stopped' ? 'Stopped. No reply.' : 'No reply. Retry it on the PC.'}
                </Text>
              ) : null}
            </View>
          ))}

          {showHelp ? (
            <Button label="Open Help" variant="primary" onPress={() => router.push('/help')} />
          ) : null}
          {view?.busy && !ended ? (
            <Text style={[styles.meta, { color: theme.textSecondary }]}>Preparing reply on your PC…</Text>
          ) : null}

          {state === 'ended' ? (
            <View style={[styles.notice, { backgroundColor: theme.backgroundElement }]}>
              {view?.review === 'failed' ? (
                <>
                  <Text style={[styles.body, { color: theme.text }]}>The summary couldn&apos;t be written.</Text>
                  <Button label="Try again" onPress={() => act('end')} />
                </>
              ) : view?.review === 'waiting' ? (
                <>
                  <Text style={[styles.body, { color: theme.text }]}>This session ended but isn&apos;t saved yet.</Text>
                  <Button label="Write the summary" onPress={() => act('end')} />
                </>
              ) : (
                <Text style={[styles.body, { color: theme.text }]}>
                  Session ended. Your PC is writing the summary and updating your contexts and goals…
                </Text>
              )}
            </View>
          ) : null}

          {state === 'reviewed' && view?.commit ? (
            <View style={[styles.notice, { backgroundColor: theme.backgroundElement }]}>
              <Text style={[styles.status, { color: theme.accent }]}>
                Saved on your PC: summary
                {view.commit.contexts.length ? `, ${view.commit.contexts.join(', ')} updated` : ''}
                {view.commit.notes ? `, ${view.commit.notes} goal note(s)` : ''}
                {view.commit.milestones ? `, ${view.commit.milestones} milestone(s) met` : ''}
              </Text>
              {view.commit.summary.split(/\n\s*\n/).map((p, i) => (
                <Text key={i} style={[styles.body, { color: theme.text }]}>
                  {p}
                </Text>
              ))}
              <Text style={[styles.meta, { color: theme.textSecondary }]}>
                {view.commit.undone
                  ? 'The changes to contexts and goals were undone on the PC.'
                  : 'You can undo the changes to contexts and goals on the PC.'}
              </Text>
              <Button label="Continue session" onPress={() => act('continue')} />
            </View>
          ) : null}
        </ScrollView>

        <View style={[styles.composer, { borderTopColor: theme.backgroundSelected }]}>
          {error ? <Text style={[styles.meta, { color: theme.text }]}>{error}</Text> : null}
          {needsFeeling && !ended ? <FeelingPicker value={feeling} onChange={setFeeling} /> : null}
          <TextInput
            value={draft}
            onChangeText={setDraft}
            editable={!ended}
            placeholder={ended ? 'Continue the session to write more' : 'Write a message…'}
            placeholderTextColor={theme.textSecondary}
            multiline
            accessibilityLabel="Message"
            style={[styles.input, { color: theme.text, borderColor: theme.border }]}
          />
          <View style={styles.sendRow}>
            <Text style={[styles.meta, styles.flex, { color: theme.textSecondary }]}>
              {needsFeeling && !feeling && draft.trim() ? 'Choose a feeling to send.' : ' '}
            </Text>
            {view?.busy && !ended ? (
              <Button label="Stop" onPress={() => act('stop')} />
            ) : (
              <Button
                label={sending ? 'Sending…' : 'Send'}
                variant="primary"
                disabled={!canSend}
                onPress={onSend}
              />
            )}
          </View>
        </View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  center: { alignItems: 'center', justifyContent: 'center', gap: Spacing.three },
  flex: { flex: 1 },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.two,
    paddingHorizontal: Spacing.two,
    paddingVertical: Spacing.two,
    borderBottomWidth: 1,
  },
  title: { fontSize: 20, fontWeight: '600' },
  meta: { fontSize: 14, lineHeight: 20 },
  status: { fontSize: 15, fontWeight: '600' },
  transcript: {
    padding: Spacing.three,
    gap: Spacing.four,
    maxWidth: MaxContentWidth,
    width: '100%',
    alignSelf: 'center',
  },
  turn: { gap: Spacing.one, alignItems: 'flex-start' },
  speaker: { fontSize: 14, fontWeight: '600' },
  userPanel: { borderRadius: Radius, paddingHorizontal: Spacing.three, paddingVertical: Spacing.two },
  body: { fontSize: 17, lineHeight: 26 },
  notice: { gap: Spacing.two, padding: Spacing.three, borderRadius: Radius },
  composer: { gap: Spacing.two, padding: Spacing.three, borderTopWidth: 1 },
  input: {
    minHeight: 56,
    maxHeight: 156,
    borderWidth: 1,
    borderRadius: Radius,
    paddingHorizontal: Spacing.three,
    paddingVertical: Spacing.two,
    fontSize: 17,
    lineHeight: 26,
    textAlignVertical: 'top',
  },
  sendRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two },
});
