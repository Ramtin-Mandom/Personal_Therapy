import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { MaxContentWidth, MinTarget, Radius, Spacing } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';
import { useReflection } from '@/state/reflection-store';

export function Goals() {
  const theme = useTheme();
  const { state, dispatch } = useReflection();
  const contextName = (id: string) => state.contexts.find((c) => c.id === id)?.name ?? id;

  return (
    <SafeAreaView edges={['top']} style={[styles.screen, { backgroundColor: theme.background }]}>
      <ScrollView contentContainerStyle={styles.content}>
        <Text style={[styles.title, { color: theme.text }]}>Goals</Text>
        <Text style={[styles.meta, { color: theme.textSecondary }]}>
          Sample goals. Tap a milestone to mark it met.
        </Text>

        {state.goals.map((goal) => {
          const met = goal.milestones.filter((m) => m.met).length;
          const total = goal.milestones.length;
          return (
            <View
              key={goal.id}
              style={[styles.card, { backgroundColor: theme.backgroundElement }]}>
              <Text style={[styles.goalTitle, { color: theme.text }]}>{goal.title}</Text>
              <Text style={[styles.body, { color: theme.textSecondary }]}>{goal.outcome}</Text>
              <Text style={[styles.progress, { color: theme.accent }]}>
                {met} of {total} milestones met{met === total ? ' · ready to complete' : ''}
              </Text>

              <View style={styles.milestones}>
                {goal.milestones.map((milestone) => (
                  <Pressable
                    key={milestone.id}
                    accessibilityRole="checkbox"
                    accessibilityState={{ checked: milestone.met }}
                    onPress={() =>
                      dispatch({
                        type: 'toggleMilestone',
                        goalId: goal.id,
                        milestoneId: milestone.id,
                      })
                    }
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

              {goal.notes.length > 0 ? (
                <Text style={[styles.meta, { color: theme.textSecondary }]}>
                  Recent progress: {goal.notes[goal.notes.length - 1]}
                </Text>
              ) : null}
              <Text style={[styles.meta, { color: theme.textSecondary }]}>
                Contexts: {goal.contextIds.map(contextName).join(', ')}
              </Text>
            </View>
          );
        })}

        <Text style={[styles.section, { color: theme.text }]}>Contexts</Text>
        {state.contexts.map((context) => (
          <View key={context.id} style={[styles.card, { borderColor: theme.border, borderWidth: 1 }]}>
            <Text style={[styles.goalTitle, { color: theme.text }]}>{context.name}</Text>
            {context.entries.length === 0 ? (
              <Text style={[styles.meta, { color: theme.textSecondary }]}>No entries yet.</Text>
            ) : (
              context.entries.map((entry, i) => (
                <Text key={i} style={[styles.body, { color: theme.text }]}>
                  {entry}
                </Text>
              ))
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
