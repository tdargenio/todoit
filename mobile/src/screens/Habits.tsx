import { MaterialCommunityIcons } from '@expo/vector-icons';
import React from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { iso } from '../dates';
import { useStore } from '../store';
import { C, F } from '../theme';
import { Eyebrow, Glass, Serif, habitIcon, tap } from '../ui';

export function HabitsScreen() {
  const { snap, act, sync, syncing } = useStore();
  const insets = useSafeAreaInsets();
  if (!snap) return null;
  const today = iso(new Date());
  return (
    <ScrollView contentContainerStyle={{ paddingTop: insets.top + 18, paddingHorizontal: 20, paddingBottom: 140 }}
      refreshControl={<RefreshControl refreshing={syncing} onRefresh={sync} tintColor={C.ac} />}>
      <Eyebrow>Habits</Eyebrow>
      <Serif style={{ fontSize: 40, lineHeight: 46, marginTop: 10, marginBottom: 18 }}>
        Small things, <Text style={{ color: C.ac, fontFamily: F.serifItalic }}>every day</Text>.
      </Serif>
      {!snap.habits.length ? (
        <Glass><Text style={{ fontFamily: F.sans, color: C.mut, fontSize: 14.5, lineHeight: 20 }}>
          No habits yet. Add them in ToDo It on your computer and they’ll show up here.</Text></Glass>
      ) : null}
      {snap.habits.map((h) => (
        <Glass key={h.id} style={{ marginBottom: 14 }}>
          <View style={{ flexDirection: 'row', alignItems: 'center' }}>
            <View style={s.icon}><MaterialCommunityIcons name={habitIcon(h.icon)} size={22} color={C.ac} /></View>
            <View style={{ flex: 1, marginLeft: 14 }}>
              <Text style={s.name} numberOfLines={1}>{h.name}</Text>
              <Text style={s.meta}>🔥 {h.streak}-day streak  ·  {h.pct30}% this month</Text>
            </View>
            <Pressable onPress={() => { tap(); act({ op: 'habit', id: h.id, date: today, on: !h.done_today }); }}
              style={[s.big, h.done_today && s.bigOn]} hitSlop={8}>
              <MaterialCommunityIcons name="check-bold" size={22} color={h.done_today ? '#00151F' : C.dim} />
            </Pressable>
          </View>
          <View style={s.grid}>
            {h.log.map((on, i) => (
              <View key={i} style={[s.cell, on && s.cellOn, i === h.log.length - 1 && s.cellToday]} />
            ))}
          </View>
        </Glass>
      ))}
      <Text style={{ fontFamily: F.sans, color: C.dim, fontSize: 12, textAlign: 'center' }}>The last five weeks, today on the right</Text>
    </ScrollView>
  );
}

const s = StyleSheet.create({
  icon: { width: 44, height: 44, borderRadius: 14, alignItems: 'center', justifyContent: 'center',
    backgroundColor: 'rgba(0,229,255,0.08)', borderWidth: 1, borderColor: 'rgba(0,229,255,0.25)' },
  name: { fontFamily: F.sansBold, color: C.ink, fontSize: 16.5 },
  meta: { fontFamily: F.sans, color: C.mut, fontSize: 12.5, marginTop: 3 },
  big: { width: 50, height: 50, borderRadius: 25, borderWidth: 1.5, borderColor: C.line2, alignItems: 'center', justifyContent: 'center' },
  bigOn: { backgroundColor: C.ac, borderColor: C.ac, shadowColor: C.ac, shadowOpacity: 0.5, shadowRadius: 14 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 5, marginTop: 16 },
  cell: { width: '12.2%', aspectRatio: 1.9, borderRadius: 5, backgroundColor: 'rgba(255,255,255,0.05)' },
  cellOn: { backgroundColor: 'rgba(0,229,255,0.75)' },
  cellToday: { borderWidth: 1.5, borderColor: C.gold },
});
