import { useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useState } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '@/components/button';
import { MaxContentWidth, Radius, Spacing } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';
import { listSessions, PcError, type PcSessionSummary } from '@/pc/client';
import { useReflection } from '@/state/reflection-store';

const STATE_LABEL: Record<PcSessionSummary['state'], string> = {
  open: 'Open',
  ended: 'Being saved',
  reviewed: 'Saved',
};

/** The PC's saved sessions by name. Opening one brings it to the Talk tab. */
export function Sessions() {
  const theme = useTheme();
  const router = useRouter();
  const { connection, activeId, openSession, newSession, logout } = useReflection();
  const [sessions, setSessions] = useState<PcSessionSummary[] | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    if (!connection) return;
    setLoading(true);
    setError('');
    try {
      setSessions(await listSessions(connection));
    } catch (e) {
      if (e instanceof PcError && e.status === 401) logout();
      else setError(e instanceof Error ? e.message : 'The sessions could not be loaded.');
    } finally {
      setLoading(false);
    }
  }, [connection, logout]);

  // Reload whenever the tab is shown: chats change on the phone and on the PC.
  useFocusEffect(
    useCallback(() => {
      void load();
    }, [load]),
  );

  const open = (id: string) => {
    openSession(id);
    router.navigate('/');
  };

  return (
    <SafeAreaView edges={['top']} style={[styles.screen, { backgroundColor: theme.background }]}>
      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={<RefreshControl refreshing={loading} onRefresh={load} />}>
        <View style={styles.headerRow}>
          <View style={styles.flex}>
            <Text style={[styles.title, { color: theme.text }]}>Sessions</Text>
            <Text style={[styles.meta, { color: theme.textSecondary }]}>
              On your PC · {connection?.username} · {connection?.base}
            </Text>
          </View>
        </View>
        <View style={styles.row}>
          <Button
            label="New session"
            variant="primary"
            onPress={() => {
              newSession();
              router.navigate('/');
            }}
          />
        </View>
        {error ? <Text style={[styles.body, { color: theme.text }]}>{error}</Text> : null}
        {sessions && sessions.length === 0 ? (
          <Text style={[styles.body, { color: theme.textSecondary }]}>
            No saved sessions on the PC yet. Start a new one.
          </Text>
        ) : null}
        {(sessions ?? []).map((s) => (
          <Pressable
            key={s.id}
            accessibilityRole="button"
            accessibilityLabel={`${s.title}, ${STATE_LABEL[s.state]}`}
            accessibilityState={{ selected: s.id === activeId }}
            onPress={() => open(s.id)}
            style={({ pressed }) => [
              styles.item,
              {
                backgroundColor: s.id === activeId ? theme.backgroundSelected : theme.backgroundElement,
              },
              pressed && { opacity: 0.7 },
            ]}>
            <Text style={[styles.itemTitle, { color: theme.text }]}>
              {s.title}
              {s.id === activeId ? ' · on Talk' : ''}
            </Text>
            <Text style={[styles.meta, { color: theme.textSecondary }]}>
              {s.mode === 'yapping' ? `Yapping · ${s.state === 'reviewed' ? 'Closed' : STATE_LABEL[s.state]}` : STATE_LABEL[s.state]}{' '}
              · {new Date(s.updated_utc).toLocaleString()}
            </Text>
            {s.summary ? (
              <Text numberOfLines={2} style={[styles.meta, { color: theme.textSecondary }]}>
                {s.summary}
              </Text>
            ) : null}
          </Pressable>
        ))}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  flex: { flex: 1 },
  content: {
    padding: Spacing.three,
    gap: Spacing.three,
    maxWidth: MaxContentWidth,
    width: '100%',
    alignSelf: 'center',
  },
  headerRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.two },
  title: { fontSize: 26, fontWeight: '600' },
  body: { fontSize: 17, lineHeight: 26 },
  meta: { fontSize: 14, lineHeight: 20 },
  item: { borderRadius: Radius, padding: Spacing.three, gap: Spacing.one },
  itemTitle: { fontSize: 17, fontWeight: '600' },
});
