import type { ReactNode } from 'react';
import { Pressable, StyleSheet, Text } from 'react-native';

import { MinTarget, Radius, Spacing } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';

type Props = {
  label: string;
  selected: boolean;
  onPress: () => void;
  icon?: ReactNode;
  disabled?: boolean;
};

/** A selectable option. Selection is shown with a check as well as color. */
export function Chip({ label, selected, onPress, icon, disabled }: Props) {
  const theme = useTheme();
  return (
    <Pressable
      accessibilityRole="checkbox"
      accessibilityState={{ checked: selected, disabled: !!disabled }}
      accessibilityLabel={label}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.chip,
        {
          borderColor: selected ? theme.accent : theme.border,
          backgroundColor: selected ? theme.backgroundSelected : theme.background,
        },
        pressed && { opacity: 0.7 },
        disabled && { opacity: 0.4 },
      ]}>
      {selected ? <Text style={[styles.check, { color: theme.accent }]}>✓</Text> : null}
      {icon}
      <Text style={[styles.label, { color: theme.text, fontWeight: selected ? '600' : '400' }]}>
        {label}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  chip: {
    minHeight: MinTarget - 8,
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.one,
    paddingHorizontal: Spacing.two + 4,
    borderWidth: 1,
    borderRadius: Radius,
  },
  check: {
    fontSize: 14,
    fontWeight: '700',
  },
  label: {
    fontSize: 15,
  },
});
