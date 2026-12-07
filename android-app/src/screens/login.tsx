import { useState } from 'react';
import { ScrollView, StyleSheet, Text, TextInput } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '@/components/button';
import { MaxContentWidth, MinTarget, Radius, Spacing } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';
import { useReflection } from '@/state/reflection-store';

/** Shown until the phone is logged in to the Reflection app on the PC. */
export function Login() {
  const theme = useTheme();
  const { login } = useReflection();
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
      await login(address, username, password);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Login failed.');
      setBusy(false);
    }
  };

  const field = [styles.input, { color: theme.text, borderColor: theme.border }];
  return (
    <SafeAreaView style={[styles.screen, { backgroundColor: theme.background }]}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <Text style={[styles.title, { color: theme.text }]}>Reflection</Text>
        <Text style={[styles.body, { color: theme.textSecondary }]}>
          Your sessions, contexts and goals stay on your computer. On the PC, open Settings → Phone
          access, press Start phone server, then enter the address it shows here.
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
          Nothing is saved on this phone: the login and everything you open are forgotten when the app
          closes. The connection isn&apos;t encrypted, so use it on your own Wi-Fi or through Tailscale.
        </Text>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  content: {
    padding: Spacing.three,
    paddingTop: Spacing.five,
    gap: Spacing.three,
    maxWidth: MaxContentWidth,
    width: '100%',
    alignSelf: 'center',
  },
  title: { fontSize: 26, fontWeight: '600' },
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
});
