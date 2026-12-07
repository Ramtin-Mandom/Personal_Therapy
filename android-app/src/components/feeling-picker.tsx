import { Image } from 'expo-image';
import { ScrollView, StyleSheet } from 'react-native';

import { Chip } from '@/components/chip';
import { Spacing } from '@/constants/theme';
import { FEELINGS, type Feeling } from '@/data/settings';
import { useColorScheme } from '@/hooks/use-color-scheme';

// Icons from the repository's logos/emotions kit, light and dark variants.
const ICONS: Record<Feeling, { light: number; dark: number }> = {
  Depressed: {
    light: require('@/assets/images/feelings/depressed-light.png'),
    dark: require('@/assets/images/feelings/depressed-dark.png'),
  },
  Tired: {
    light: require('@/assets/images/feelings/tired-light.png'),
    dark: require('@/assets/images/feelings/tired-dark.png'),
  },
  Lost: {
    light: require('@/assets/images/feelings/lost-light.png'),
    dark: require('@/assets/images/feelings/lost-dark.png'),
  },
  Sad: {
    light: require('@/assets/images/feelings/sad-light.png'),
    dark: require('@/assets/images/feelings/sad-dark.png'),
  },
  Ready: {
    light: require('@/assets/images/feelings/ready-light.png'),
    dark: require('@/assets/images/feelings/ready-dark.png'),
  },
};

type Props = {
  value?: Feeling;
  onChange: (feeling: Feeling) => void;
  disabled?: boolean;
};

export function FeelingPicker({ value, onChange, disabled }: Props) {
  const scheme = useColorScheme() === 'dark' ? 'dark' : 'light';
  return (
    <ScrollView
      horizontal
      showsHorizontalScrollIndicator={false}
      contentContainerStyle={styles.row}
      keyboardShouldPersistTaps="handled">
      {FEELINGS.map((feeling) => (
        <Chip
          key={feeling}
          label={feeling}
          selected={value === feeling}
          disabled={disabled}
          onPress={() => onChange(feeling)}
          icon={<Image source={ICONS[feeling][scheme]} style={styles.icon} />}
        />
      ))}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  row: {
    gap: Spacing.two,
  },
  icon: {
    width: 20,
    height: 20,
  },
});
