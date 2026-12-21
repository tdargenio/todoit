import React, { useMemo, useState } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { addDays, iso, parseLocal } from '../dates';
import { DayList } from '../DayList';
import { dayMap, inFilter, useStore } from '../store';
import { C, F, dot } from '../theme';
import { Eyebrow, Glass, Serif, tap } from '../ui';
import { FilterChips, Stale } from './Today';
import { Arrow, monday } from './Week';

const WD = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

export function CalendarScreen() {
  const { snap, filter, sync, syncing } = useStore();
  const insets = useSafeAreaInsets();
  const today = iso(new Date());
  const [month, setMonth] = useState(0); // 0 = this month, 1 = next
  const [picked, setPicked] = useState(today);
  const map = useMemo(() => (snap ? dayMap(snap) : {}), [snap]);
  if (!snap) return null;
  const now = new Date();
  const first = new Date(now.getFullYear(), now.getMonth() + month, 1);
  const lastDay = new Date(now.getFullYear(), now.getMonth() + month + 1, 0);
  const end = snap.cal?.end || snap.days[snap.days.length - 1]?.date || today;
  const canNext = iso(new Date(now.getFullYear(), now.getMonth() + month + 1, 1)) <= end;
  const gridStart = monday(first);
  const weeks = Math.ceil((((first.getDay() + 6) % 7) + lastDay.getDate()) / 7);
  const cells = Array.from({ length: weeks * 7 }, (_, k) => iso(addDays(gridStart, k)));
  const items = (d: string) => (map[d] || []).filter(inFilter(filter));
  const inMonth = (d: string) => parseLocal(d).getMonth() === first.getMonth();
  const sel = inMonth(picked) ? picked : month === 0 ? today : iso(first);
  const known = (d: string) => d >= (snap.cal?.start || today) && d <= end;
  const open = cells.filter((d) => inMonth(d) && d >= today).reduce((n, d) => n + items(d).filter((i) => !i.done).length, 0);
  const go = (k: number) => { tap(); setMonth(k); };

  return (
    <ScrollView contentContainerStyle={{ paddingTop: insets.top + 18, paddingHorizontal: 20, paddingBottom: 140 }}
      refreshControl={<RefreshControl refreshing={syncing} onRefresh={sync} tintColor={C.ac} />}>
      <Eyebrow>Calendar</Eyebrow>
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginTop: 10, marginBottom: 18 }}>
        <Serif style={{ fontSize: 40, lineHeight: 46 }}>
          {MONTHS[first.getMonth()]} <Text style={{ color: C.ac, fontFamily: F.serifItalic }}>{first.getFullYear()}</Text>
        </Serif>
        <View style={{ flexDirection: 'row', gap: 8 }}>
          <Arrow icon="chevron-left" off={month === 0} onPress={() => go(month - 1)} />
          <Arrow icon="chevron-right" off={!canNext} onPress={() => go(month + 1)} />
        </View>
      </View>
      <FilterChips />
      <Stale />
      <Glass style={{ marginBottom: 16, paddingHorizontal: 8, paddingVertical: 12 }}>
        <View style={{ flexDirection: 'row', marginBottom: 6 }}>
          {WD.map((w, k) => <Text key={k} style={s.wd}>{w}</Text>)}
        </View>
        {Array.from({ length: weeks }, (_, w) => (
          <View key={w} style={{ flexDirection: 'row' }}>
            {cells.slice(w * 7, w * 7 + 7).map((d) => {
              const list = items(d);
              const on = d === sel;
              const here = inMonth(d);
              const allDone = list.length > 0 && list.every((i) => i.done);
              return (
                <Pressable key={d} disabled={!here} onPress={() => { tap(); setPicked(d); }}
                  style={[s.cell, on && s.cellOn, d === today && !on && s.cellToday]}>
                  <Text style={[s.num, !here && { opacity: 0.18 }, d < today && here && !on && { color: C.dim },
                    on && { color: '#00151F', fontFamily: F.sansBold }]}>{parseLocal(d).getDate()}</Text>
                  <View style={s.dots}>
                    {here && known(d) ? list.slice(0, 3).map((i) => (
                      <View key={`${i.id}|${i.occ}`} style={[s.dot, { backgroundColor: on ? '#00151F' : allDone ? C.dim : dot(i.category) }]} />
                    )) : null}
                    {here && list.length > 3 ? <Text style={[s.more, on && { color: '#00151F' }]}>+</Text> : null}
                  </View>
                </Pressable>
              );
            })}
          </View>
        ))}
        <Text style={s.sum}>{open ? `${open} still to do in ${MONTHS[first.getMonth()]}` : `Nothing left in ${MONTHS[first.getMonth()]}`}</Text>
      </Glass>
      <DayList date={sel} today={today} items={items(sel)} />
    </ScrollView>
  );
}

const s = StyleSheet.create({
  wd: { flex: 1, textAlign: 'center', fontFamily: F.sansMed, fontSize: 11, color: C.mut, letterSpacing: 0.5 },
  cell: { flex: 1, aspectRatio: 0.9, alignItems: 'center', justifyContent: 'center', borderRadius: 12, margin: 1.5, gap: 4 },
  cellOn: { backgroundColor: C.ac },
  cellToday: { borderWidth: 1.5, borderColor: C.gold },
  num: { fontFamily: F.sansMed, fontSize: 15, color: C.ink },
  dots: { flexDirection: 'row', gap: 2, height: 6, alignItems: 'center' },
  dot: { width: 5, height: 5, borderRadius: 3 },
  more: { fontFamily: F.sansBold, fontSize: 9, color: C.mut, lineHeight: 10 },
  sum: { fontFamily: F.sans, color: C.mut, fontSize: 12.5, textAlign: 'center', marginTop: 8 },
});
