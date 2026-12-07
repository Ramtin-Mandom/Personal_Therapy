import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { MaxContentWidth, MinTarget, Radius, Spacing } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';
import { useReflection } from '@/state/reflection-store';

/** Active goals and contexts from the PC. Ticking a milestone saves it on the PC. */
export function Goals() {
  const theme = useTheme();
  const { planning, refreshPlanning, toggleMilestone, error } = useReflection();
  const [refreshing, setRefreshing] = useState(false);
  const contexts = planning?.contexts ?? [];
  const goals = planning?.goals ?? [];
  const contextName = (id: string) => contexts.find((c) => c.id === id)?.name ?? '';

  const refresh = useCallback(async () => {
    setRefreshing(true);
    await refreshPlanning();
    setRefreshing(false);
  }, [refreshPlanning]);

  useFocusEffect(
    useCallback(() => {
      void refreshPlanning();
    }, [refreshPlanning]),
  );

  return (
    <SafeAreaView edges={['top']} style={[styles.screen, { backgroundColor: theme.background }]}>
      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} />}>
        <Text style={[styles.title, { color: theme.text }]}>Goals</Text>
        <Text style={[styles.meta, { color: theme.textSecondary }]}>
          From your PC. Tap a milestone to mark it met; edit goals and contexts in Reflection on the PC.
        </Text>
        {error ? <Text style={[styles.meta, { color: theme.text }]}>{error}</Text> : null}
        {!planning ? (
          <Text style={[styles.meta, { color: theme.textSecondary }]}>Loading from your PC…</Text>
        ) : null}
        {planning && goals.length === 0 ? (
          <Text style={[styles.body, { color: theme.textSecondary }]}>No active goals.</Text>
        ) : null}

        {goals.map((goal) => {
          const met = goal.milestones.filter((m) => m.met).length;
          const total = goal.milestones.length;
          const latest = goal.notes[0];
          return (
            <View key={goal.id} style={[styles.card, { backgroundColor: theme.backgroundElement }]}>
              <Text style={[styles.goalTitle, { color: theme.text }]}>
                {goal.title}
                {goal.status === 'paused' ? ' (paused)' : ''}
              </Text>
              {goal.outcome ? (
                <Text style={[styles.body, { color: theme.textSecondary }]}>{goal.outcome}</Text>
              ) : null}
              <Text style={[styles.progress, { color: theme.accent }]}>
                {total ? `${met} of ${total} milestones met` : 'No milestones yet'}
                {total && met === total ? ' · complete it on the PC' : ''}
              </Text>

              <View style={styles.milestones}>
                {goal.milestones.map((milestone) => (
                  <Pressable
                    key={milestone.id}
                    accessibilityRole="checkbox"
                    accessibilityState={{ checked: milestone.met }}
                    accessibilityHint={milestone.criteria || undefined}
                    onPress={() => toggleMilestone(milestone.id, !milestone.met)}
                    style={({ pressed }) => [styles.milestone, pressed && { opacity: 0.7 }]}>
                    <View
                      style={[
                        styles.box,
                        {
                          borderColor: milestone.met ? theme.accent : theme.border,
                          backgroundColor: milestone.met ? theme.accent : 'transparent',
                        },
                      ]}>
                      {milestone.met ? (
                        <Text style={[styles.tick, { color: theme.onAccent }]}>✓</Text>
                      ) : null}
                    </View>
                    <Text style={[styles.body, styles.flex, { color: theme.text }]}>
                      {milestone.title}
                    </Text>
                  </Pressable>
                ))}
              </View>

              {latest ? (
                <Text style={[styles.meta, { color: theme.textSecondary }]}>
                  Latest {latest.kind === 'setback' ? 'setback' : 'note'} ({latest.date}): {latest.note}
                </Text>
              ) : null}
              {goal.context_ids.length ? (
                <Text style={[styles.meta, { color: theme.textSecondary }]}>
                  Contexts: {goal.context_ids.map(contextName).filter(Boolean).join(', ')}
                </Text>
              ) : null}
            </View>
          );
        })}

        <Text style={[styles.section, { color: theme.text }]}>Contexts</Text>
        {planning && contexts.length === 0 ? (
          <Text style={[styles.meta, { color: theme.textSecondary }]}>No contexts yet.</Text>
        ) : null}
        {contexts.map((context) => (
          <View key={context.id} style={[styles.card, { borderColor: theme.border, borderWidth: 1 }]}>
            <Text style={[styles.goalTitle, { color: theme.text }]}>{context.name}</Text>
            {context.body.trim() ? (
              context.body
                .trim()
                .split(/\n\s*\n/)
                .map((entry, i) => (
                  <Text key={i} style={[styles.body, { color: theme.text }]}>
                    {entry}
                  </Text>
                ))
            ) : (
              <Text style={[styles.meta, { color: theme.textSecondary }]}>Nothing written yet.</Text>
            )}
          </View>
        ))}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
  },
  flex: {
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
    fontSize: 20,
    fontWeight: '600',
    marginTop: Spacing.two,
  },
  meta: {
    fontSize: 14,
    lineHeight: 20,
  },
  card: {
    borderRadius: Radius,
    padding: Spacing.three,
    gap: Spacing.two,
  },
  goalTitle: {
    fontSize: 18,
    fontWeight: '600',
  },
  body: {
    fontSize: 16,
    lineHeight: 24,
  },
  progress: {
    fontSize: 15,
    fontWeight: '600',
  },
  milestones: {
    gap: Spacing.one,
  },
  milestone: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.two,
    minHeight: MinTarget,
  },
  box: {
    width: 24,
    height: 24,
    borderWidth: 2,
    borderRadius: 4,
    alignItems: 'center',
    justifyContent: 'center',
  },
  tick: {
    fontSize: 14,
    fontWeight: '700',
  },
});
