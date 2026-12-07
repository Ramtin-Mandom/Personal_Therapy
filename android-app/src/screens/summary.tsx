import { useRouter } from 'expo-router';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '@/components/button';
import { MaxContentWidth, Radius, Spacing } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';
import { useReflection } from '@/state/reflection-store';

export function Summary() {
  const theme = useTheme();
  const router = useRouter();
  const { state, dispatch } = useReflection();
  const { session } = state;
  const hasUserText = session.messages.some((m) => m.speaker === 'you');

  const backToTalk = () => router.navigate('/');

  return (
    <SafeAreaView edges={['top']} style={[styles.screen, { backgroundColor: theme.background }]}>
      <ScrollView contentContainerStyle={styles.content}>
        <Text style={[styles.title, { color: theme.text }]}>Session summary</Text>
        <Text style={[styles.meta, { color: theme.textSecondary }]}>{session.title}</Text>

        {!session.ended || !session.summary ? (
          <View style={styles.group}>
            <Text style={[styles.body, { color: theme.text }]}>
              Ending a session works like a commit: a summary is written and what came out of the
              conversation is added to the contexts you picked. You can undo it afterwards.
            </Text>
            <Text style={[styles.meta, { color: theme.textSecondary }]}>
              {hasUserText
                ? 'This session is still open.'
                : 'Write at least one message on the Talk tab first.'}
            </Text>
            <View style={styles.row}>
              <Button
                label="End session"
                variant="primary"
                disabled={!hasUserText}
                onPress={() => dispatch({ type: 'endSession' })}
              />
              <Button label="Back to conversation" variant="quiet" onPress={backToTalk} />
            </View>
          </View>
        ) : (
          <View style={styles.group}>
            <Text style={[styles.status, { color: theme.accent }]}>
              Session saved: summary and {session.summary.contextEntries.length}{' '}
              {session.summary.contextEntries.length === 1 ? 'context update' : 'context updates'}
            </Text>

            {session.summary.paragraphs.map((p, i) => (
              <Text key={i} style={[styles.body, { color: theme.text }]}>
                {p}
              </Text>
            ))}

            <Text style={[styles.section, { color: theme.text }]}>Added to your contexts</Text>
            {session.summary.contextEntries.length === 0 ? (
              <Text style={[styles.meta, { color: theme.textSecondary }]}>
                No context was selected, so nothing was added.
              </Text>
            ) : (
              session.summary.contextEntries.map((e) => (
                <View
                  key={e.contextId}
                  style={[styles.entry, { backgroundColor: theme.backgroundElement }]}>
                  <Text style={[styles.entryName, { color: theme.text }]}>{e.contextName}</Text>
                  <Text style={[styles.body, { color: theme.text }]}>{e.entry}</Text>
                </View>
              ))
            )}

            {session.undo ? null : (
              <Text style={[styles.meta, { color: theme.textSecondary }]}>
                Changes to contexts and goals were undone.
              </Text>
            )}

            <View style={styles.row}>
              <Button
                label="Continue session"
                variant="primary"
                onPress={() => {
                  dispatch({ type: 'continueSession' });
                  backToTalk();
                }}
              />
              {session.undo ? (
                <Button
                  label="Undo changes to contexts and goals"
                  onPress={() => dispatch({ type: 'undoEnd' })}
                />
              ) : null}
              <Button
                label="New session"
                variant="quiet"
                onPress={() => {
                  dispatch({ type: 'newSession' });
                  backToTalk();
                }}
              />
            </View>
          </View>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
  },
  content: {
    padding: Spacing.three,
    gap: Spacing.three,
    maxWidth: MaxContentWidth,
    width: '100%',
    alignSelf: 'center',
  },
  title: {
    fontSize: 26,
    fontWeight: '600',
  },
  section: {
    fontSize: 18,
    fontWeight: '600',
    marginTop: Spacing.two,
  },
  meta: {
    fontSize: 14,
    lineHeight: 20,
  },
  status: {
    fontSize: 15,
    fontWeight: '600',
  },
  body: {
    fontSize: 17,
    lineHeight: 26,
  },
  group: {
    gap: Spacing.three,
  },
  row: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: Spacing.two,
  },
  entry: {
    borderRadius: Radius,
    padding: Spacing.three,
    gap: Spacing.one,
  },
  entryName: {
    fontSize: 15,
    fontWeight: '600',
  },
});
