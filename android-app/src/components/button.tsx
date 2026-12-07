import { Pressable, StyleSheet, Text, type StyleProp, type ViewStyle } from 'react-native';

import { MinTarget, Radius, Spacing } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';

type Props = {
  label: string;
  onPress: () => void;
  /** primary: solid accent fill, used once per region. secondary: outlined. quiet: text only. */
  variant?: 'primary' | 'secondary' | 'quiet';
  disabled?: boolean;
  style?: StyleProp<ViewStyle>;
};

export function Button({ label, onPress, variant = 'secondary', disabled, style }: Props) {
  const theme = useTheme();
  const filled = variant === 'primary';
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.base,
        filled && { backgroundColor: theme.accent },
        variant === 'secondary' && { borderWidth: 1, borderColor: theme.border },
        pressed && { opacity: 0.7 },
        disabled && { opacity: 0.4 },
        style,
      ]}>
      <Text style={[styles.label, { color: filled ? theme.onAccent : theme.accent }]}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  base: {
    minHeight: MinTarget,
    paddingHorizontal: Spacing.three,
    borderRadius: Radius,
    alignItems: 'center',
    justifyContent: 'center',
  },
  label: {
    fontSize: 15,
    fontWeight: '600',
  },
});
