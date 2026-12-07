import { useRouter } from 'expo-router';
import { ScrollView, StyleSheet, Text, View } from 'react-native';

import { Button } from '@/components/button';
import { Radius, Spacing } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';
import { HELP_TEXT, HELP_TITLE } from '@/utils/safety';

export default function HelpScreen() {
  const theme = useTheme();
  const router = useRouter();
  return (
    <ScrollView
      style={{ backgroundColor: theme.background }}
      contentContainerStyle={styles.content}>
      <View style={[styles.card, { backgroundColor: theme.backgroundElement }]}>
        <Text style={[styles.title, { color: theme.text }]}>{HELP_TITLE}</Text>
        {HELP_TEXT.map((p, i) => (
          <Text key={i} style={[styles.body, { color: theme.text }]}>
            {p}
          </Text>
        ))}
      </View>
      <Text style={[styles.meta, { color: theme.textSecondary }]}>
        This sample app is not a therapist or a medical service. Its replies are pre-written, and it
        never contacts anyone or sends anything off this phone.
      </Text>
      <Button label="Back to conversation" variant="primary" onPress={() => router.back()} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  content: {
    padding: Spacing.three,
    gap: Spacing.three,
  },
  card: {
    borderRadius: Radius,
    padding: Spacing.three,
    gap: Spacing.three,
  },
  title: {
    fontSize: 20,
    fontWeight: '600',
  },
  body: {
    fontSize: 17,
    lineHeight: 26,
  },
  meta: {
    fontSize: 14,
    lineHeight: 20,
  },
});
