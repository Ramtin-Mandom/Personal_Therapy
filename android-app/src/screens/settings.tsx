import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '@/components/button';
import { Chip } from '@/components/chip';
import { MaxContentWidth, Radius, Spacing } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';
import type { PcSettings } from '@/pc/client';
import { useReflection } from '@/state/reflection-store';

const MODEL_STATUS: Record<PcSettings['model_status'], string> = {
  ready: 'Ready',
  checking: 'Checking…',
  unavailable: 'Ollama isn’t running on the PC',
  model_missing: 'This model isn’t installed in Ollama on the PC',
};

/** The settings the phone may change on the PC, plus the login. Everything else is set on the PC. */
export function Settings() {
  const theme = useTheme();
  const { connection, settings, refreshSettings, saveSettings, logout, error } = useReflection();
  const [refreshing, setRefreshing] = useState(false);
  const [notice, setNotice] = useState('');

  const refresh = useCallback(async () => {
    setRefreshing(true);
    await refreshSettings();
    setRefreshing(false);
  }, [refreshSettings]);

  // The model check on the PC takes a moment: fetch fresh settings whenever the tab is shown.
  useFocusEffect(
    useCallback(() => {
      setNotice('');
      void refreshSettings();
    }, [refreshSettings]),
  );

  // After a model change the PC checks it with Ollama; ask again once it has had a moment.
  const checking = settings?.model_status === 'checking';
  useEffect(() => {
    if (!checking) return;
    const timer = setTimeout(() => void refreshSettings(), 2000);
    return () => clearTimeout(timer);
  }, [checking, refreshSettings]);

  const save = async (changes: { default_approach?: string; model?: string }, message: string) => {
    setNotice('');
    if (await saveSettings(changes)) setNotice(message);
  };

  const chosen = settings?.approaches.find((a) => a.id === settings.default_approach);
  const models = settings
    ? Array.from(new Set([...settings.models, settings.model])).filter(Boolean)
    : [];

  return (
    <SafeAreaView edges={['top']} style={[styles.screen, { backgroundColor: theme.background }]}>
      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} />}>
        <Text style={[styles.title, { color: theme.text }]}>Settings</Text>
        <Text style={[styles.meta, { color: theme.textSecondary }]}>
          These are the PC&apos;s settings, changed from here. Everything else is set in Reflection on the PC.
        </Text>
        {error ? <Text style={[styles.meta, { color: theme.text }]}>{error}</Text> : null}
        {notice ? (
          <Text style={[styles.meta, { color: theme.accent }]} accessibilityLiveRegion="polite">
            {notice}
          </Text>
        ) : null}
        {!settings ? (
          <Text style={[styles.meta, { color: theme.textSecondary }]}>Loading from your PC…</Text>
        ) : (
          <>
            <Text style={[styles.section, { color: theme.text }]}>Default reflection approach</Text>
            <Text style={[styles.meta, { color: theme.textSecondary }]}>
              New sessions start with it, on the phone and on the PC. To change one session, use Session
              options on Talk.
            </Text>
            <View style={styles.wrapRow}>
              {settings.approaches.map((a) => (
                <Chip
                  key={a.id}
                  label={a.label}
                  selected={settings.default_approach === a.id}
                  onPress={() =>
                    save({ default_approach: a.id }, `New sessions will start with ${a.label}.`)
                  }
                />
              ))}
            </View>
            {chosen ? (
              <View style={[styles.card, { backgroundColor: theme.backgroundElement }]}>
                <Text style={[styles.body, { color: theme.text }]}>
                  {chosen.term}. {chosen.description}
                </Text>
                <Text style={[styles.meta, { color: theme.textSecondary }]}>
                  Guided reflection approaches shape the kind of questions you&apos;re asked. They are not
                  therapy, and any exercise stays optional.
                </Text>
              </View>
            ) : null}

            <Text style={[styles.section, { color: theme.text }]}>Local model</Text>
            <Text style={[styles.meta, { color: theme.textSecondary }]}>
              Replies, routing and summaries come from this Ollama model on the PC. Installing models is done
              in Ollama on the PC.
            </Text>
            <View style={styles.wrapRow}>
              {models.map((m) => (
                <Chip
                  key={m}
                  label={m}
                  selected={settings.model === m}
                  disabled={!settings.models.includes(m)}
                  onPress={() => save({ model: m }, `Model set to ${m}. The PC is checking it.`)}
                />
              ))}
            </View>
            <Text style={[styles.meta, { color: theme.textSecondary }]}>
              Status: {MODEL_STATUS[settings.model_status] ?? settings.model_status}
            </Text>
          </>
        )}

        {settings ? (
          <>
            <Text style={[styles.section, { color: theme.text }]}>Remote model</Text>
            <Text style={[styles.meta, { color: theme.textSecondary }]}>
              {settings.remote.available
                ? `${settings.remote.provider}. Choose it for a session under Session options on Talk; your PC sends the request after you review it here.`
                : settings.remote.reason}{' '}
              The provider is chosen on the PC under Settings → Providers.
            </Text>
          </>
        ) : null}

        <Text style={[styles.section, { color: theme.text }]}>Account</Text>
        <Text style={[styles.meta, { color: theme.textSecondary }]}>
          Logged in as {connection?.username} to {connection?.base}. Change the password on the PC under
          Settings → Phone access.
        </Text>
        <View style={styles.wrapRow}>
          <Button label="Log out" onPress={logout} />
        </View>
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
  body: { fontSize: 16, lineHeight: 24 },
  meta: { fontSize: 14, lineHeight: 20 },
  wrapRow: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.two },
  card: { borderRadius: Radius, padding: Spacing.three, gap: Spacing.two },
});
