import { Feather } from '@expo/vector-icons';
import React, { useMemo, useState } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { addDays, iso, parseLocal } from '../dates';
import { DayList } from '../DayList';
import { dayMap, inFilter, useStore } from '../store';
import { C, F, dot } from '../theme';
import { Eyebrow, Glass, Serif, tap } from '../ui';
import { FilterChips, Stale } from './Today';

const WD = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

export function monday(d: Date) {
  return addDays(d, -((d.getDay() + 6) % 7));
}

export function WeekScreen() {
  const { snap, filter, sync, syncing } = useStore();
  const insets = useSafeAreaInsets();
  const today = iso(new Date());
  const [week, setWeek] = useState(0);
  const [picked, setPicked] = useState(today);
  const map = useMemo(() => (snap ? dayMap(snap) : {}), [snap]);
  if (!snap) return null;
  const last = snap.cal?.end || snap.days[snap.days.length - 1]?.date || today;
  const start = addDays(monday(new Date()), week * 7);
  const dates = Array.from({ length: 7 }, (_, k) => iso(addDays(start, k)));
  const canNext = iso(addDays(start, 7)) <= last;
  const canBack = iso(addDays(start, -1)) >= (snap.cal?.start || today);
  const items = (d: string) => (map[d] || []).filter(inFilter(filter));
  const sel = dates.includes(picked) ? picked : dates.includes(today) ? today : dates[0];
  const total = dates.filter((d) => d >= today).reduce((n, d) => n + items(d).filter((i) => !i.done).length, 0);
  const most = Math.max(1, ...dates.map((d) => items(d).length));
  const title = week === 0 ? 'This week' : week === 1 ? 'Next week' : week === -1 ? 'Last week' : `Week of ${parseLocal(dates[0]).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}`;
  const go = (k: number) => { tap(); setWeek(k); };
  return (
    <ScrollView contentContainerStyle={{ paddingTop: insets.top + 18, paddingHorizontal: 20, paddingBottom: 140 }}
      refreshControl={<RefreshControl refreshing={syncing} onRefresh={sync} tintColor={C.ac} />}>
      <Eyebrow>Week</Eyebrow>
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginTop: 24, marginBottom: 18 }}>
        <Serif style={{ fontSize: 40, lineHeight: 46 }}>
          {title.split(' ')[0]} <Text style={{ color: C.ac, fontFamily: F.serifItalic }}>{title.split(' ').slice(1).join(' ')}</Text>
        </Serif>
        <View style={{ flexDirection: 'row', gap: 8 }}>
          <Arrow icon="chevron-left" off={!canBack} onPress={() => go(week - 1)} />
          <Arrow icon="chevron-right" off={!canNext} onPress={() => go(week + 1)} />
        </View>
      </View>
      <FilterChips />
      <Stale />
      <Glass style={{ marginBottom: 16, paddingHorizontal: 10, paddingVertical: 14 }}>
        <View style={{ flexDirection: 'row' }}>
          {dates.map((d, k) => {
            const list = items(d);
            const on = d === sel;
            const past = d < today;
            return (
              <Pressable key={d} onPress={() => { tap(); setPicked(d); }} style={[s.day, on && s.dayOn]}>
                <Text style={[s.wd, d === today && { color: C.gold }, on && { color: '#00151F' }]}>{WD[k]}</Text>
                <Text style={[s.num, on && { color: '#00151F' }, past && !on && { color: C.dim }]}>{parseLocal(d).getDate()}</Text>
                <View style={s.bars}>
                  <View style={[s.bar, { height: 4 + (26 * list.length) / most, backgroundColor: on ? 'rgba(0,21,31,0.35)' : 'rgba(0,229,255,0.18)' }]}>
                    <View style={[s.barDone, { flex: list.filter((i) => i.done).length, backgroundColor: on ? '#00151F' : C.ac }]} />
                    <View style={{ flex: list.filter((i) => !i.done).length }} />
                  </View>
                </View>
                <View style={{ flexDirection: 'row', gap: 2, height: 5 }}>
                  {list.slice(0, 3).map((i) => <View key={`${i.id}|${i.occ}`} style={[s.dot, { backgroundColor: on ? '#00151F' : dot(i.category) }]} />)}
                </View>
              </Pressable>
            );
          })}
        </View>
        <Text style={s.sum}>{total ? `${total} thing${total === 1 ? '' : 's'}${week === 0 ? ' left this week' : ' to do that week'}` : week < 0 ? 'That week is done.' : 'A clear week.'}</Text>
      </Glass>
      <DayList date={sel} today={today} items={items(sel)} />
    </ScrollView>
  );
}

export function Arrow({ icon, off, onPress }: { icon: 'chevron-left' | 'chevron-right'; off?: boolean; onPress: () => void }) {
  return (
    <Pressable disabled={off} onPress={onPress} hitSlop={8} style={[s.arrow, off && { opacity: 0.3 }]}>
      <Feather name={icon} size={20} color={C.ac} />
    </Pressable>
  );
}

const s = StyleSheet.create({
  day: { flex: 1, alignItems: 'center', paddingVertical: 8, borderRadius: 14, gap: 4 },
  dayOn: { backgroundColor: C.ac },
  wd: { fontFamily: F.sansMed, fontSize: 11, color: C.mut, letterSpacing: 0.5 },
  num: { fontFamily: F.serifBold, fontSize: 22, color: C.ink },
  bars: { height: 30, justifyContent: 'flex-end' },
  bar: { width: 8, borderRadius: 4, overflow: 'hidden', flexDirection: 'column-reverse' },
  barDone: { width: 8 },
  dot: { width: 5, height: 5, borderRadius: 3 },
  sum: { fontFamily: F.sans, color: C.mut, fontSize: 12.5, textAlign: 'center', marginTop: 10 },
  arrow: { width: 40, height: 40, borderRadius: 20, borderWidth: 1, borderColor: C.line2, alignItems: 'center', justifyContent: 'center',
    backgroundColor: 'rgba(0,229,255,0.05)' },
});
