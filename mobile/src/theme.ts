// ToDo It's Ambiance look: deep navy glass, cyan light, gold accents. Never flat, never purple.
export const C = {
  bg: '#00050F',
  bg2: '#00152C',
  panel: 'rgba(10, 40, 75, 0.55)',
  panelHi: 'rgba(16, 58, 104, 0.62)',
  line: 'rgba(140, 200, 255, 0.14)',
  line2: 'rgba(140, 200, 255, 0.24)',
  ink: '#E8F9FF',
  mut: '#9FB3CF',
  dim: '#6F86A6',
  ac: '#00E5FF',
  ac2: '#00BCD4',
  gold: '#D9B77A',
  goldDeep: '#A8823A',
  red: '#FF7A8A',
  green: '#5FF0C0',
};

export const F = {
  serif: 'CormorantGaramond_500Medium',
  serifItalic: 'CormorantGaramond_500Medium_Italic',
  serifBold: 'CormorantGaramond_600SemiBold',
  sans: 'Inter_400Regular',
  sansMed: 'Inter_500Medium',
  sansBold: 'Inter_600SemiBold',
  hand: 'Caveat_500Medium',
};

// category dots, matching the desktop palette closely
const DOTS: Record<string, string> = {
  Work: '#7FA8FF', Focus: '#00E5FF', Home: '#E0A35C', Health: '#5FF0C0', Errand: '#9AA7FF',
  People: '#FF8FA3', Money: '#D9B77A', Learning: '#7FE3FF',
};
export const dot = (category?: string | null) => DOTS[category || ''] || C.ac2;
