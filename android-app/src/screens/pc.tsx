import { useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '@/components/button';
import { MaxContentWidth, MinTarget, Radius, Spacing } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';
import { listSessions, type PcSessionSummary } from '@/pc/client';
import { usePc } from '@/pc/pc-store';

const STATE_LABEL: Record<PcSessionSummary['state'], string> = {
  open: 'Open',
  ended: 'Being saved',
  reviewed: 'Saved',
};

/** The PC tab: log in to the desktop app's phone server, then pick one of its sessions by name. */
export function Pc() {
  const { connection } = usePc();
  return connection ? <SessionList /> : <Login />;
}

function Login() {
  const theme = useTheme();
  const { connect } = usePc();
  const [address, setAddress] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const canLogin = !!address.trim() && !!username.trim() && !!password && !busy;
  const onLogin = async () => {
    if (!canLogin) return;
    setBusy(true);
    setError('');
    try {
      await connect(address, username, password);
      setPassword('');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Login failed.');
    } finally {
      setBusy(false);
    }
  };

  const field = [styles.input, { color: theme.text, borderColor: theme.border }];
  return (
    <SafeAreaView edges={['top']} style={[styles.screen, { backgroundColor: theme.background }]}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <Text style={[styles.title, { color: theme.text }]}>Your PC</Text>
        <Text style={[styles.body, { color: theme.textSecondary }]}>
          Use the sessions saved in Reflection on your computer. On the PC, open Settings → Phone
          access and press Start phone server, then enter the address it shows.
        </Text>
        <Text style={[styles.label, { color: theme.text }]}>PC address</Text>
        <TextInput
          value={address}
          onChangeText={setAddress}
          placeholder="192.168.1.20:8765"
          placeholderTextColor={theme.textSecondary}
          autoCapitalize="none"
          autoCorrect={false}
          keyboardType="url"
          accessibilityLabel="PC address"
          style={field}
        />
        <Text style={[styles.label, { color: theme.text }]}>Username</Text>
        <TextInput
          value={username}
          onChangeText={setUsername}
          autoCapitalize="none"
          autoCorrect={false}
          textContentType="username"
          accessibilityLabel="Username"
          style={field}
        />
        <Text style={[styles.label, { color: theme.text }]}>Password</Text>
        <TextInput
          value={password}
          onChangeText={setPassword}
          secureTextEntry
          textContentType="password"
          accessibilityLabel="Password"
          onSubmitEditing={onLogin}
          style={field}
        />
        {error ? <Text style={[styles.body, { color: theme.text }]}>{error}</Text> : null}
        <Button
          label={busy ? 'Logging in…' : 'Log in'}
          variant="primary"
          disabled={!canLogin}
          onPress={onLogin}
        />
        <Text style={[styles.meta, { color: theme.textSecondary }]}>
          Nothing is saved on this phone: the login and the chats you open are forgotten when the app
          closes. The connection isn&apos;t encrypted, so use it on your own Wi-Fi or through Tailscale.
        </Text>
      </ScrollView>
    </SafeAreaView>
  );
}

function SessionList() {
  const theme = useTheme();
  const router = useRouter();
  const { connection, disconnect, handleError } = usePc();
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
      setError(handleError(e));
    } finally {
      setLoading(false);
    }
  }, [connection, handleError]);

  // Refresh each time the tab is shown (after a chat, the list has changed).
  useFocusEffect(
    useCallback(() => {
      void load();
    }, [load]),
  );

  return (
    <SafeAreaView edges={['top']} style={[styles.screen, { backgroundColor: theme.background }]}>
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.headerRow}>
          <View style={styles.flex}>
            <Text style={[styles.title, { color: theme.text }]}>Sessions on your PC</Text>
            <Text style={[styles.meta, { color: theme.textSecondary }]}>
              {connection?.username} · {connection?.base}
            </Text>
          </View>
          <Button label="Log out" variant="quiet" onPress={disconnect} />
        </View>
        <View style={styles.row}>
          <Button label="New chat" variant="primary" onPress={() => router.push('/pc/new')} />
          <Button label={loading ? 'Refreshing…' : 'Refresh'} disabled={loading} onPress={load} />
        </View>
        {error ? <Text style={[styles.body, { color: theme.text }]}>{error}</Text> : null}
        {sessions && sessions.length === 0 ? (
          <Text style={[styles.body, { color: theme.textSecondary }]}>
            No saved sessions on the PC yet. Start a new chat.
          </Text>
        ) : null}
        {(sessions ?? []).map((s) => (
          <Pressable
            key={s.id}
            accessibilityRole="button"
            accessibilityLabel={`${s.title}, ${STATE_LABEL[s.state]}`}
            onPress={() => router.push({ pathname: '/pc/[id]', params: { id: s.id } })}
            style={({ pressed }) => [
              styles.item,
              { backgroundColor: theme.backgroundElement },
              pressed && { opacity: 0.7 },
            ]}>
            <Text style={[styles.itemTitle, { color: theme.text }]}>{s.title}</Text>
            <Text style={[styles.meta, { color: theme.textSecondary }]}>
              {STATE_LABEL[s.state]} · {new Date(s.updated_utc).toLocaleString()}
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
  title: { fontSize: 22, fontWeight: '600' },
  label: { fontSize: 15, fontWeight: '600', marginBottom: -Spacing.two },
  body: { fontSize: 17, lineHeight: 26 },
  meta: { fontSize: 14, lineHeight: 20 },
  input: {
    minHeight: MinTarget,
    borderWidth: 1,
    borderRadius: Radius,
    paddingHorizontal: Spacing.three,
    fontSize: 17,
  },
  item: { borderRadius: Radius, padding: Spacing.three, gap: Spacing.one },
  itemTitle: { fontSize: 17, fontWeight: '600' },
});
