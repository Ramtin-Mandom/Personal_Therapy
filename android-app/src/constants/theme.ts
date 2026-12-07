/**
 * Reflection colors from `UI design.md` (Appearance and input), so the phone sample
 * matches the desktop app in light and dark mode.
 */

export const Colors = {
  light: {
    text: '#173638',
    background: '#FCFEFE',
    backgroundElement: '#EAF6F6',
    backgroundSelected: '#D5ECEC',
    textSecondary: '#466467',
    border: '#718D8F',
    accent: '#00676B',
    onAccent: '#FCFEFE',
    focus: '#0058A3',
  },
  dark: {
    text: '#E5F5F4',
    background: '#102426',
    backgroundElement: '#193335',
    backgroundSelected: '#24464A',
    textSecondary: '#ABC5C4',
    border: '#799597',
    accent: '#84DFDB',
    onAccent: '#102426',
    focus: '#B3D6FF',
  },
} as const;

export type ThemeColor = keyof typeof Colors.light & keyof typeof Colors.dark;

/** 4 px grid: controls 8 apart, groups 16 apart, speaker turns 24 apart. */
export const Spacing = {
  half: 2,
  one: 4,
  two: 8,
  three: 16,
  four: 24,
  five: 32,
  six: 64,
} as const;

export const Radius = 6;
export const MinTarget = 44;
export const MaxContentWidth = 720;
