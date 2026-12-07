import { DarkTheme, DefaultTheme, Stack, ThemeProvider } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

import { Colors } from '@/constants/theme';
import { useColorScheme } from '@/hooks/use-color-scheme';
import { PcProvider } from '@/pc/pc-store';
import { ReflectionProvider } from '@/state/reflection-store';

export default function RootLayout() {
  const scheme = useColorScheme() === 'dark' ? 'dark' : 'light';
  const base = scheme === 'dark' ? DarkTheme : DefaultTheme;
  const colors = Colors[scheme];
  const navTheme = {
    ...base,
    colors: {
      ...base.colors,
      background: colors.background,
      card: colors.background,
      text: colors.text,
      primary: colors.accent,
      border: colors.backgroundSelected,
    },
  };

  return (
    <ThemeProvider value={navTheme}>
      <ReflectionProvider>
        <PcProvider>
        <Stack screenOptions={{ headerShown: false }}>
          <Stack.Screen name="(tabs)" />
          <Stack.Screen name="pc/[id]" />
          <Stack.Screen
            name="help"
            options={{ presentation: 'modal', headerShown: true, title: 'Help' }}
          />
        </Stack>
        </PcProvider>
      </ReflectionProvider>
      <StatusBar style="auto" />
    </ThemeProvider>
  );
}
