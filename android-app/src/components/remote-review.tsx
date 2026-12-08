import { useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { Button } from '@/components/button';
import { Radius, Spacing } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';
import type { PcRequestSection } from '@/pc/client';

const PREVIEW_CHARS = 400;

type Props = {
  provider: string;
  sections: PcRequestSection[];
  onSend: (remove: string[]) => Promise<unknown>;
  onCancel: () => Promise<unknown>;
};

/** The exact request the PC will send to the remote provider, for the user to approve on the phone. Removable
 * blocks (contexts, goals, earlier conversation) can be left out; the message itself always goes. */
export function RemoteReview({ provider, sections, onSend, onCancel }: Props) {
  const theme = useTheme();
  const [excluded, setExcluded] = useState<string[]>([]);
  const [expanded, setExpanded] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);

  const toggle = (list: string[], key: string) =>
    list.includes(key) ? list.filter((k) => k !== key) : [...list, key];

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await fn();
    } finally {
      setBusy(false);
    }
  };

  return (
    <View
      style={[styles.card, { borderColor: theme.accent, backgroundColor: theme.backgroundElement }]}
      accessibilityLabel={`Review before sending to ${provider}`}>
      <Text style={[styles.title, { color: theme.text }]}>Review before sending to {provider}</Text>
      <Text style={[styles.meta, { color: theme.textSecondary }]}>
        Your PC sends this as you wrote it, names and details included. Leave out anything you don&apos;t want
        to share. What you send becomes part of this session&apos;s conversation with the provider.
      </Text>
      {sections.map((s) => {
        const left = excluded.includes(s.key);
        const open = expanded.includes(s.key);
        const long = s.text.length > PREVIEW_CHARS;
        return (
          <View key={s.key} style={[styles.section, { borderColor: theme.border, opacity: left ? 0.5 : 1 }]}>
            <View style={styles.sectionHead}>
              <Text style={[styles.sectionTitle, styles.flex, { color: theme.text }]}>
                {s.key === 'settings' ? 'Session settings (from the app)' : s.title}
              </Text>
              {s.removable ? (
                <Pressable
                  accessibilityRole="checkbox"
                  accessibilityState={{ checked: !left }}
                  accessibilityLabel={`Include ${s.title}`}
                  onPress={() => setExcluded((l) => toggle(l, s.key))}
                  style={styles.include}>
                  <Text style={[styles.includeText, { color: theme.accent }]}>
                    {left ? '☐ Left out' : '☑ Included'}
                  </Text>
                </Pressable>
              ) : null}
            </View>
            {left ? null : (
              <>
                <Text style={[styles.body, { color: theme.text }]}>
                  {open || !long ? s.text : `${s.text.slice(0, PREVIEW_CHARS)}…`}
                </Text>
                {long ? (
                  <Pressable onPress={() => setExpanded((l) => toggle(l, s.key))} accessibilityRole="button">
                    <Text style={[styles.includeText, { color: theme.accent }]}>
                      {open ? 'Show less' : 'Show all'}
                    </Text>
                  </Pressable>
                ) : null}
              </>
            )}
          </View>
        );
      })}
      <View style={styles.row}>
        <Button
          label={busy ? 'Sending…' : 'Send'}
          variant="primary"
          disabled={busy}
          onPress={() => run(() => onSend(excluded))}
        />
        <Button label="Cancel" disabled={busy} onPress={() => run(onCancel)} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { borderWidth: 2, borderRadius: Radius, padding: Spacing.three, gap: Spacing.two },
  flex: { flex: 1 },
  title: { fontSize: 17, fontWeight: '600' },
  meta: { fontSize: 14, lineHeight: 20 },
  section: { borderWidth: 1, borderRadius: Radius, padding: Spacing.two, gap: Spacing.one },
  sectionHead: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two },
  sectionTitle: { fontSize: 14, fontWeight: '600' },
  include: { paddingVertical: Spacing.one },
  includeText: { fontSize: 14, fontWeight: '600' },
  body: { fontSize: 15, lineHeight: 22 },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.two },
});
