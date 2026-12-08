import { useRouter } from 'expo-router';
import { useRef, useState } from 'react';
import {
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  type ScrollViewInstance,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '@/components/button';
import { Chip } from '@/components/chip';
import { FeelingPicker } from '@/components/feeling-picker';
import { RemoteReview } from '@/components/remote-review';
import { MaxContentWidth, Radius, Spacing } from '@/constants/theme';
import { DEPTHS } from '@/data/settings';
import { useTheme } from '@/hooks/use-theme';
import type { PcTurn } from '@/pc/client';
import { useReflection, useSessionSettings } from '@/state/reflection-store';
import { dangerCue } from '@/utils/safety';

const SPEAKER = { user: 'You', journal: 'Journal', assistant: 'Reflection' } as const;

/** Turn IDs after which to offer Help: the reply to a message with a danger cue (or the message itself while
 * its reply is pending). The same check as on the PC, which also shapes the reply. */
function helpAfter(turns: PcTurn[]): Set<string> {
  const ids = new Set<string>();
  turns.forEach((t, i) => {
    if (t.role !== 'user' || !dangerCue(t.text)) return;
    const next = turns[i + 1];
    ids.add(next && next.role === 'assistant' ? next.id : t.id);
  });
  return ids;
}

export function Talk() {
  const theme = useTheme();
  const router = useRouter();
  const store = useReflection();
  const { activeId, view, planning, settings: pcSettings, sending, error } = store;
  const settings = useSessionSettings();
  const [draft, setDraft] = useState('');
  const [showOptions, setShowOptions] = useState(false);
  const scroll = useRef<ScrollViewInstance>(null);

  const loading = !!activeId && !view;
  const state = view?.session.state;
  const ended = state === 'ended' || state === 'reviewed';
  const turns = view?.turns ?? [];
  const busy = sending || !!view?.busy;
  const hasUserText = turns.some((t) => t.role !== 'assistant');
  const yap = settings.mode === 'yapping';
  const needsFeeling = !yap && !settings.feeling;
  const remote = view?.remote;
  const reviewing = !!remote && (remote.state === 'review' || remote.state === 'review_on_pc');
  const canSend = !!draft.trim() && !needsFeeling && !busy && !ended && !loading && !reviewing;
  const remoteInfo = pcSettings?.remote;
  const remoteLabel = remote?.provider || remoteInfo?.provider || 'remote model';
  const help = helpAfter(turns);
  const contexts = planning?.contexts ?? [];
  const approaches = pcSettings?.approaches ?? [];
  const approach = approaches.find((a) => a.id === settings.approach);
  const yapStyles = pcSettings?.yapping_styles ?? [];
  const yapStyle = yapStyles.find((s) => s.id === settings.style);

  const onSend = async () => {
    if (!canSend) return;
    const text = draft.trim();
    setDraft('');
    if (!(await store.send(text))) setDraft(text); // keep the words when the PC refused them
  };

  const onEnd = () => {
    store.endSession();
    if (!yap) router.navigate('/summary'); // closing a yapping session writes nothing to show there
  };

  return (
    <SafeAreaView edges={['top']} style={[styles.screen, { backgroundColor: theme.background }]}>
      {/* Android already resizes the window for the keyboard (softwareKeyboardLayoutMode: resize). */}
      <KeyboardAvoidingView style={styles.flex} enabled={Platform.OS === 'ios'} behavior="padding">
        {/* Header */}
        <View style={[styles.header, { borderBottomColor: theme.backgroundSelected }]}>
          <View style={styles.flex}>
            <Text style={[styles.title, { color: theme.text }]} numberOfLines={1}>
              {view?.session.title ?? (activeId ? 'Loading…' : 'New session')}
            </Text>
            <Text style={[styles.meta, { color: theme.textSecondary }]}>
              Saved on your PC · {settings.route === 'remote' ? `Remote: ${remoteLabel}` : 'Local model'} ·{' '}
              {settings.depth}
              {yap ? ` · Yapping: ${yapStyle?.label ?? ''}` : approach ? ` · ${approach.label}` : ''}
            </Text>
          </View>
          <Button label="Help" variant="quiet" onPress={() => router.push('/help')} />
          <Button
            label={yap ? 'Close session' : 'End session'}
            variant="secondary"
            disabled={!activeId || !hasUserText || ended || busy}
            onPress={onEnd}
          />
        </View>

        {/* Session options */}
        <Pressable
          accessibilityRole="button"
          accessibilityState={{ expanded: showOptions }}
          onPress={() => setShowOptions((v) => !v)}
          style={styles.optionsToggle}>
          <Text style={[styles.optionsLabel, { color: theme.accent }]}>
            Session options · Context ({settings.contextIds.length}) {showOptions ? '▴' : '▾'}
          </Text>
        </Pressable>
        {showOptions ? (
          <ScrollView style={styles.optionsScroll} contentContainerStyle={styles.options}>
            <Text style={[styles.groupLabel, { color: theme.textSecondary }]}>Replies from</Text>
            <View style={styles.wrapRow}>
              <Chip
                label="Local model on your PC"
                selected={settings.route !== 'remote'}
                disabled={ended || loading || busy || reviewing}
                onPress={() => store.setRoute('local')}
              />
              <Chip
                label={`Remote: ${remoteInfo?.provider || 'not set up'}`}
                selected={settings.route === 'remote'}
                disabled={ended || loading || busy || reviewing || (!remoteInfo?.available && settings.route !== 'remote')}
                onPress={() => store.setRoute('remote')}
              />
            </View>
            <Text style={[styles.meta, { color: theme.textSecondary }]}>
              {remoteInfo && !remoteInfo.available
                ? remoteInfo.reason
                : 'Remote: your PC sends the request to the provider. You review it here before the first send, and again whenever it would include something new.'}
            </Text>
            <Text style={[styles.groupLabel, { color: theme.textSecondary }]}>Depth</Text>
            <View style={styles.wrapRow}>
              {DEPTHS.map((depth) => (
                <Chip
                  key={depth}
                  label={depth}
                  selected={settings.depth === depth}
                  disabled={ended || loading}
                  onPress={() => store.setDepth(depth)}
                />
              ))}
            </View>
            {yap ? (
              <>
                <Text style={[styles.groupLabel, { color: theme.textSecondary }]}>
                  Yapping style · for your next message
                </Text>
                <View style={styles.wrapRow}>
                  {yapStyles.map((s) => (
                    <Chip
                      key={s.id}
                      label={s.label}
                      selected={settings.style === s.id}
                      disabled={ended || loading}
                      onPress={() => store.setStyle(s.id)}
                    />
                  ))}
                </View>
                {yapStyle ? (
                  <Text style={[styles.meta, { color: theme.textSecondary }]}>{yapStyle.description}</Text>
                ) : null}
              </>
            ) : (
              <>
                <Text style={[styles.groupLabel, { color: theme.textSecondary }]}>
                  Reflection approach · for your next message
                </Text>
                <View style={styles.wrapRow}>
                  {approaches.map((a) => (
                    <Chip
                      key={a.id}
                      label={a.label}
                      selected={settings.approach === a.id}
                      disabled={ended || loading}
                      onPress={() => store.setApproach(a.id)}
                    />
                  ))}
                </View>
                {approach ? (
                  <Text style={[styles.meta, { color: theme.textSecondary }]}>
                    {approach.term}. {approach.description} Guided reflection, not therapy; any exercise is
                    optional.
                  </Text>
                ) : null}
              </>
            )}
            <Text style={[styles.groupLabel, { color: theme.textSecondary }]}>
              Context ({settings.contextIds.length})
            </Text>
            {contexts.length === 0 ? (
              <Text style={[styles.meta, { color: theme.textSecondary }]}>
                No contexts yet. Create them in Reflection on the PC.
              </Text>
            ) : null}
            <View style={styles.wrapRow}>
              {contexts.map((context) => (
                <Chip
                  key={context.id}
                  label={context.name}
                  selected={settings.contextIds.includes(context.id)}
                  disabled={ended || loading}
                  onPress={() => store.toggleContext(context.id)}
                />
              ))}
            </View>
          </ScrollView>
        ) : null}

        {/* Transcript */}
        <ScrollView
          ref={scroll}
          style={styles.flex}
          contentContainerStyle={styles.transcript}
          keyboardShouldPersistTaps="handled"
          onContentSizeChange={() => scroll.current?.scrollToEnd({ animated: true })}>
          {loading ? (
            <Text style={[styles.meta, { color: theme.textSecondary }]}>Loading from your PC…</Text>
          ) : null}
          {!activeId ? (
            <View style={styles.empty}>
              <Text style={[styles.groupLabel, { color: theme.textSecondary }]}>
                Mode · fixed once you send the first message
              </Text>
              <View style={styles.wrapRow}>
                <Chip label="Formal" selected={!yap} onPress={() => store.setMode('formal')} />
                <Chip label="Yapping" selected={yap} onPress={() => store.setMode('yapping')} />
              </View>
              {yap ? (
                <>
                  <Text style={[styles.emptyTitle, { color: theme.text }]}>What shall we talk about?</Text>
                  <Text style={[styles.body, { color: theme.textSecondary }]}>
                    Pick any educational, political or historical topic and talk it through for fun.
                    Style: {yapStyle?.label ?? 'Explore'}. {yapStyle?.description ?? ''} Change it under
                    Session options, and add a context there if you want background.
                  </Text>
                  <Text style={[styles.meta, { color: theme.textSecondary }]}>
                    Replies come from the model on your PC. Closing a yapping session writes nothing to your
                    contexts or goals.
                  </Text>
                </>
              ) : (
                <>
                  <Text style={[styles.emptyTitle, { color: theme.text }]}>How are you feeling?</Text>
                  <Text style={[styles.body, { color: theme.textSecondary }]}>
                    Pick a feeling below, then write whatever is on your mind. For example: “I keep
                    putting off my practice sheet.”
                  </Text>
                  <Text style={[styles.meta, { color: theme.textSecondary }]}>
                    Replies come from the model on your PC, and the session is saved there. To continue an
                    earlier session, open it from Sessions.
                  </Text>
                </>
              )}
            </View>
          ) : null}

          {turns.map((t) => (
            <View key={t.id} style={styles.turn}>
              <Text style={[styles.speaker, { color: theme.textSecondary }]}>
                {SPEAKER[t.role]}
                {t.role === 'assistant' && t.route === 'remote' ? ` · ${remoteLabel}` : ''}
              </Text>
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
              {help.has(t.id) ? (
                <Button
                  label="Open Help"
                  variant="primary"
                  onPress={() => router.push('/help')}
                  style={styles.inlineAction}
                />
              ) : null}
            </View>
          ))}

          {view?.busy && !ended ? (
            <Text style={[styles.meta, { color: theme.textSecondary }]}>
              {remote?.state === 'preparing'
                ? 'Preparing the request on your PC…'
                : settings.route === 'remote'
                  ? `Waiting for ${remoteLabel}…`
                  : 'Preparing reply on your PC…'}
            </Text>
          ) : null}
          {remote?.state === 'review' && remote.request ? (
            <RemoteReview
              key={remote.request.text}
              provider={remote.provider}
              sections={remote.request.sections}
              onSend={(remove) => store.approveRemote(remove)}
              onCancel={async () => {
                const text = await store.declineRemote();
                if (text) setDraft(text); // nothing was sent: the words go back to the composer
              }}
            />
          ) : null}
          {remote?.state === 'review_on_pc' ? (
            <Text style={[styles.meta, { color: theme.textSecondary }]}>
              A remote request started on the PC is waiting for review there.
            </Text>
          ) : null}
          {remote?.error && !busy && !reviewing ? (
            <Text style={[styles.meta, { color: theme.text }]}>Not sent: {remote.error}</Text>
          ) : null}

          {ended ? (
            <View style={[styles.notice, { backgroundColor: theme.backgroundElement }]}>
              <Text style={[styles.body, { color: theme.text }]}>
                {yap
                  ? 'This yapping session is closed. Nothing was written to your contexts or goals. Continue it to keep talking.'
                  : state === 'reviewed'
                    ? 'This session is saved on your PC. Continue it to keep talking; what was saved stays saved.'
                    : 'Session ended. Your PC is saving it.'}
              </Text>
              <View style={styles.wrapRow}>
                {yap ? null : (
                  <Button label="Open summary" onPress={() => router.navigate('/summary')} />
                )}
                {state === 'reviewed' ? (
                  <Button label="Continue session" variant="quiet" onPress={store.continueSession} />
                ) : null}
              </View>
            </View>
          ) : null}
        </ScrollView>

        {/* Composer */}
        <View style={[styles.composer, { borderTopColor: theme.backgroundSelected }]}>
          {error ? (
            <Text style={[styles.meta, { color: theme.text }]} accessibilityLiveRegion="polite">
              {error}
            </Text>
          ) : null}
          {yap ? null : (
            <FeelingPicker
              value={settings.feeling}
              disabled={ended || loading}
              onChange={store.setFeeling}
            />
          )}
          <TextInput
            value={draft}
            onChangeText={setDraft}
            editable={!ended}
            placeholder={ended ? 'Continue the session to write more' : 'Write a message…'}
            placeholderTextColor={theme.textSecondary}
            multiline
            accessibilityLabel="Message"
            style={[
              styles.input,
              { color: theme.text, borderColor: theme.border, backgroundColor: theme.background },
            ]}
          />
          <View style={styles.sendRow}>
            <Text style={[styles.meta, styles.flex, { color: theme.textSecondary }]}>
              {needsFeeling && draft.trim() ? 'Choose a feeling to send.' : ' '}
            </Text>
            {view?.busy && !ended ? (
              <Button label="Stop" onPress={store.stop} />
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
  flex: { flex: 1 },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.two,
    paddingHorizontal: Spacing.three,
    paddingVertical: Spacing.two,
    borderBottomWidth: 1,
  },
  title: { fontSize: 20, fontWeight: '600' },
  meta: { fontSize: 14, lineHeight: 20 },
  optionsToggle: { paddingHorizontal: Spacing.three, paddingVertical: Spacing.two },
  optionsLabel: { fontSize: 15, fontWeight: '600' },
  optionsScroll: { maxHeight: 340, flexGrow: 0 },
  options: { paddingHorizontal: Spacing.three, paddingBottom: Spacing.two, gap: Spacing.two },
  groupLabel: { fontSize: 14, fontWeight: '600' },
  wrapRow: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.two },
  transcript: {
    padding: Spacing.three,
    gap: Spacing.four,
    maxWidth: MaxContentWidth,
    width: '100%',
    alignSelf: 'center',
  },
  empty: { gap: Spacing.two, paddingTop: Spacing.five },
  emptyTitle: { fontSize: 22, fontWeight: '600' },
  turn: { gap: Spacing.one, alignItems: 'flex-start' },
  speaker: { fontSize: 14, fontWeight: '600' },
  userPanel: { borderRadius: Radius, paddingHorizontal: Spacing.three, paddingVertical: Spacing.two },
  body: { fontSize: 17, lineHeight: 26 },
  inlineAction: { marginTop: Spacing.two },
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
