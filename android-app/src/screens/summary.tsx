import { useRouter } from 'expo-router';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '@/components/button';
import { MaxContentWidth, Radius, Spacing } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';
import { useReflection } from '@/state/reflection-store';

/** End session for the session on the Talk tab, and what the commit on the PC saved. */
export function Summary() {
  const theme = useTheme();
  const router = useRouter();
  const store = useReflection();
  const { activeId, view, error } = store;
  const state = view?.session.state;
  const hasUserText = !!view?.turns.some((t) => t.role !== 'assistant');
  const commit = view?.commit;

  const backToTalk = () => router.navigate('/');

  let content;
  if (view?.session.mode === 'yapping') {
    content = (
      <View style={styles.group}>
        <Text style={[styles.body, { color: theme.text }]}>
          This is a yapping session. Closing it writes nothing: no summary and no changes to your contexts
          or goals.
        </Text>
        <View style={styles.row}>
          <Button label="Back to conversation" variant="quiet" onPress={backToTalk} />
        </View>
      </View>
    );
  } else if (!activeId || !view || state === 'open' || state === 'draft') {
    content = (
      <View style={styles.group}>
        <Text style={[styles.body, { color: theme.text }]}>
          Ending a session works like a commit: your PC writes a summary and brings the contexts and
          goals you talked about up to date. You can undo the changes afterwards.
        </Text>
        <Text style={[styles.meta, { color: theme.textSecondary }]}>
          {hasUserText ? 'This session is still open.' : 'Write at least one message on the Talk tab first.'}
        </Text>
        <View style={styles.row}>
          <Button
            label="End session"
            variant="primary"
            disabled={!hasUserText || !!view?.busy}
            onPress={store.endSession}
          />
          <Button label="Back to conversation" variant="quiet" onPress={backToTalk} />
        </View>
      </View>
    );
  } else if (state === 'ended') {
    content = (
      <View style={styles.group}>
        {view.review === 'failed' ? (
          <>
            <Text style={[styles.body, { color: theme.text }]}>The summary couldn&apos;t be written.</Text>
            <Button label="Try again" variant="primary" onPress={store.endSession} />
          </>
        ) : view.review === 'waiting' ? (
          <>
            <Text style={[styles.body, { color: theme.text }]}>
              This session ended but isn&apos;t saved yet.
            </Text>
            <Button label="Write the summary" variant="primary" onPress={store.endSession} />
          </>
        ) : (
          <Text style={[styles.body, { color: theme.text }]}>
            Your PC is writing the summary and updating your contexts and goals. This can take a little
            while…
          </Text>
        )}
      </View>
    );
  } else {
    content = (
      <View style={styles.group}>
        <Text style={[styles.status, { color: theme.accent }]}>
          Session saved: summary
          {commit && commit.contexts.length
            ? ` and ${commit.contexts.length} ${commit.contexts.length === 1 ? 'context update' : 'context updates'}`
            : ''}
        </Text>
        {(commit?.summary || 'No summary was written.').split(/\n\s*\n/).map((p, i) => (
          <Text key={i} style={[styles.body, { color: theme.text }]}>
            {p}
          </Text>
        ))}

        <Text style={[styles.section, { color: theme.text }]}>What changed</Text>
        <View style={[styles.entry, { backgroundColor: theme.backgroundElement }]}>
          <Text style={[styles.body, { color: theme.text }]}>
            {commit && commit.contexts.length
              ? `Contexts updated: ${commit.contexts.join(', ')}.`
              : 'No context was changed.'}
          </Text>
          {commit?.notes ? (
            <Text style={[styles.body, { color: theme.text }]}>Goal notes added: {commit.notes}.</Text>
          ) : null}
          {commit?.milestones ? (
            <Text style={[styles.body, { color: theme.text }]}>Milestones met: {commit.milestones}.</Text>
          ) : null}
        </View>
        {commit?.undone ? (
          <Text style={[styles.meta, { color: theme.textSecondary }]}>
            Changes to contexts and goals were undone. The summary stays.
          </Text>
        ) : null}

        <View style={styles.row}>
          <Button
            label="Continue session"
            variant="primary"
            onPress={() => {
              store.continueSession();
              backToTalk();
            }}
          />
          {commit && !commit.undone ? (
            <Button label="Undo changes to contexts and goals" onPress={store.undo} />
          ) : null}
          <Button
            label="New session"
            variant="quiet"
            onPress={() => {
              store.newSession();
              backToTalk();
            }}
          />
        </View>
      </View>
    );
  }

  return (
    <SafeAreaView edges={['top']} style={[styles.screen, { backgroundColor: theme.background }]}>
      <ScrollView contentContainerStyle={styles.content}>
        <Text style={[styles.title, { color: theme.text }]}>Session summary</Text>
        <Text style={[styles.meta, { color: theme.textSecondary }]}>
          {view?.session.title ?? 'New session'}
        </Text>
        {error ? <Text style={[styles.meta, { color: theme.text }]}>{error}</Text> : null}
        {content}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  content: {
    padding: Spacing.three,
    gap: Spacing.three,
    maxWidth: MaxContentWidth,
    width: '100%',
    alignSelf: 'center',
  },
  title: { fontSize: 26, fontWeight: '600' },
  section: { fontSize: 18, fontWeight: '600', marginTop: Spacing.two },
  meta: { fontSize: 14, lineHeight: 20 },
  status: { fontSize: 15, fontWeight: '600' },
  body: { fontSize: 17, lineHeight: 26 },
  group: { gap: Spacing.three },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.two },
  entry: { borderRadius: Radius, padding: Spacing.three, gap: Spacing.one },
});
