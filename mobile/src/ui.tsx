// Shared pieces in ToDo It's navy glass style.
import { Feather, MaterialCommunityIcons } from '@expo/vector-icons';
import * as Haptics from 'expo-haptics';
import { LinearGradient } from 'expo-linear-gradient';
import React from 'react';
import { Platform, Pressable, StyleProp, StyleSheet, Text, TextStyle, View, ViewStyle } from 'react-native';

import { C, F, dot } from './theme';

export const tap = () => {
  if (Platform.OS !== 'web') Haptics.selectionAsync().catch(() => {});
};

/** Deep navy with soft cyan light and a scatter of stars, like the desktop. */
const STARS = (() => {
  let r = 7;
  const R = () => (r = (r * 9301 + 49297) % 233280) / 233280;
  return Array.from({ length: 70 }, () => ({ x: R() * 100, y: R() * 100, s: R() * 1.6 + 0.6, o: R() * 0.5 + 0.1 }));
})();

export function Backdrop() {
  const stars = STARS;
  return (
    <View style={StyleSheet.absoluteFill} pointerEvents="none">
      <LinearGradient colors={['#062447', C.bg, C.bg]} locations={[0, 0.45, 1]} style={StyleSheet.absoluteFill} />
      <LinearGradient colors={['rgba(0,229,255,0.10)', 'transparent']} start={{ x: 1, y: 0 }} end={{ x: 0.3, y: 0.5 }}
        style={StyleSheet.absoluteFill} />
      {stars.map((s, i) => (
        <View key={i} style={{ position: 'absolute', left: `${s.x}%`, top: `${s.y}%`, width: s.s, height: s.s,
          borderRadius: s.s, backgroundColor: `rgba(255,255,255,${s.o})` }} />
      ))}
    </View>
  );
}

export function Glass({ children, style, gold }: { children: React.ReactNode; style?: StyleProp<ViewStyle>; gold?: boolean }) {
  return (
    <View style={[styles.glass, gold ? { borderColor: 'rgba(217,183,122,0.35)' } : null, style]}>
      <LinearGradient colors={gold ? ['rgba(60,45,20,0.45)', 'rgba(10,22,40,0.6)'] : ['rgba(14,52,96,0.62)', 'rgba(5,22,44,0.62)']}
        style={[StyleSheet.absoluteFill, { borderRadius: 22 }]} />
      {children}
    </View>
  );
}

export function Eyebrow({ children, style }: { children: React.ReactNode; style?: StyleProp<TextStyle> }) {
  return <Text style={[styles.eyebrow, style]}>{children}</Text>;
}

export function Serif({ children, style, italic }: { children: React.ReactNode; style?: StyleProp<TextStyle>; italic?: boolean }) {
  return <Text style={[styles.serif, italic && { fontFamily: F.serifItalic }, style]}>{children}</Text>;
}

export function Body({ children, style, numberOfLines }: { children: React.ReactNode; style?: StyleProp<TextStyle>; numberOfLines?: number }) {
  return <Text numberOfLines={numberOfLines} style={[styles.body, style]}>{children}</Text>;
}

export function Chip({ label, on, onPress, icon }: { label: string; on?: boolean; onPress?: () => void; icon?: keyof typeof Feather.glyphMap }) {
  return (
    <Pressable onPress={() => { tap(); onPress?.(); }} style={[styles.chip, on && styles.chipOn]} hitSlop={6}>
      {icon ? <Feather name={icon} size={13} color={on ? C.ac : C.mut} style={{ marginRight: 6 }} /> : null}
      <Text style={[styles.chipText, on && { color: C.ac }]}>{label}</Text>
    </Pressable>
  );
}

export function Button({ label, onPress, kind = 'primary', icon, style, disabled }: {
  label: string; onPress?: () => void; kind?: 'primary' | 'gold' | 'ghost'; icon?: keyof typeof Feather.glyphMap;
  style?: StyleProp<ViewStyle>; disabled?: boolean;
}) {
  const colors: [string, string] = kind === 'gold' ? ['#E6C78C', '#B8914A'] : ['#26F0FF', '#00A9C9'];
  const ink = kind === 'ghost' ? C.ink : '#00151F';
  return (
    <Pressable disabled={disabled} onPress={() => { tap(); onPress?.(); }}
      style={({ pressed }) => [styles.btn, kind === 'ghost' && styles.btnGhost, { opacity: disabled ? 0.5 : pressed ? 0.85 : 1 }, style]}>
      {kind !== 'ghost' ? <LinearGradient colors={colors} style={[StyleSheet.absoluteFill, { borderRadius: 16 }]} /> : null}
      {icon ? <Feather name={icon} size={17} color={ink} style={{ marginRight: 8 }} /> : null}
      <Text style={[styles.btnText, { color: ink }]}>{label}</Text>
    </Pressable>
  );
}

export function Check({ done, onPress, pending }: { done: boolean; onPress?: () => void; pending?: boolean }) {
  return (
    <Pressable onPress={() => { tap(); onPress?.(); }} hitSlop={10}
      style={[styles.check, done && styles.checkOn, pending && { borderStyle: 'dashed' }]}>
      {done ? <Feather name="check" size={15} color="#00151F" /> : null}
    </Pressable>
  );
}

export function Dot({ category }: { category?: string | null }) {
  return <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: dot(category), marginRight: 10 }} />;
}

const HABIT_ICONS: Record<string, keyof typeof MaterialCommunityIcons.glyphMap> = {
  'ti-glass': 'cup-water', 'ti-glass-full': 'cup-water', 'ti-book': 'book-open-variant', 'ti-run': 'run',
  'ti-walk': 'walk', 'ti-device-mobile-off': 'cellphone-off', 'ti-moon': 'weather-night', 'ti-heart': 'heart',
  'ti-barbell': 'dumbbell', 'ti-apple': 'food-apple', 'ti-pencil': 'pencil', 'ti-music': 'music',
  'ti-yoga': 'yoga', 'ti-bed': 'bed', 'ti-pill': 'pill', 'ti-leaf': 'leaf', 'ti-sun': 'white-balance-sunny',
};
export const habitIcon = (icon?: string | null) => (icon && HABIT_ICONS[icon]) || 'star-four-points-outline';

export const styles = StyleSheet.create({
  glass: { borderRadius: 22, borderWidth: 1, borderColor: C.line, padding: 18, overflow: 'hidden',
    shadowColor: '#000', shadowOpacity: 0.35, shadowRadius: 24, shadowOffset: { width: 0, height: 14 }, elevation: 6 },
  eyebrow: { fontFamily: F.sansMed, fontSize: 11.5, letterSpacing: 2.4, color: C.gold, textTransform: 'uppercase' },
  serif: { fontFamily: F.serif, color: C.ink, fontSize: 30, lineHeight: 34 },
  body: { fontFamily: F.sans, color: C.ink, fontSize: 15.5, lineHeight: 21 },
  chip: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: 14, height: 34, borderRadius: 17,
    borderWidth: 1, borderColor: C.line, backgroundColor: 'rgba(255,255,255,0.03)' },
  chipOn: { borderColor: 'rgba(0,229,255,0.45)', backgroundColor: 'rgba(0,229,255,0.10)' },
  chipText: { fontFamily: F.sansMed, fontSize: 13, color: C.mut },
  btn: { height: 52, borderRadius: 16, flexDirection: 'row', alignItems: 'center', justifyContent: 'center',
    paddingHorizontal: 20, overflow: 'hidden', shadowColor: C.ac, shadowOpacity: 0.25, shadowRadius: 18, shadowOffset: { width: 0, height: 8 } },
  btnGhost: { borderWidth: 1, borderColor: C.line2, backgroundColor: 'rgba(255,255,255,0.04)', shadowOpacity: 0 },
  btnText: { fontFamily: F.sansBold, fontSize: 16 },
  check: { width: 26, height: 26, borderRadius: 9, borderWidth: 1.5, borderColor: C.line2, alignItems: 'center', justifyContent: 'center' },
  checkOn: { backgroundColor: C.ac, borderColor: C.ac },
});
