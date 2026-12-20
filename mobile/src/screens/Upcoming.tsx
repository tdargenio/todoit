import React from 'react';
import { RefreshControl, ScrollView, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { dayLabel, iso } from '../dates';
import { inFilter, useStore } from '../store';
import { C, F } from '../theme';
import { TaskRow } from '../TaskRow';
import { Eyebrow, Glass, Serif } from '../ui';
import { FilterChips, Stale } from './Today';

export function UpcomingScreen() {
  const { snap, filter, sync, syncing } = useStore();
  const insets = useSafeAreaInsets();
  if (!snap) return null;
  const today = iso(new Date());
  const days = snap.days.filter((d) => d.date > today).map((d) => ({ ...d, items: d.items.filter(inFilter(filter)) }));
  const total = days.reduce((n, d) => n + d.items.filter((i) => !i.done).length, 0);
  return (
    <ScrollView contentContainerStyle={{ paddingTop: insets.top + 18, paddingHorizontal: 20, paddingBottom: 140 }}
      refreshControl={<RefreshControl refreshing={syncing} onRefresh={sync} tintColor={C.ac} />}>
      <Eyebrow>Coming up</Eyebrow>
      <Serif style={{ fontSize: 40, lineHeight: 46, marginTop: 10, marginBottom: 18 }}>
        The next <Text style={{ color: C.ac, fontFamily: F.serifItalic }}>two weeks</Text>.
      </Serif>
      <FilterChips />
      <Stale />
      {total === 0 ? (
        <Glass><Text style={{ fontFamily: F.sans, color: C.mut, fontSize: 14.5 }}>Nothing planned. Enjoy the space.</Text></Glass>
      ) : null}
      {days.filter((d) => d.items.length).map((d) => (
        <View key={d.date} style={{ marginBottom: 16 }}>
          <Glass style={{ paddingVertical: 14 }}>
            <View style={{ flexDirection: 'row', alignItems: 'baseline', justifyContent: 'space-between', marginBottom: 2 }}>
              <Serif style={{ fontSize: 24, lineHeight: 28 }}>{dayLabel(d.date, today)}</Serif>
              <Text style={{ fontFamily: F.sans, color: C.dim, fontSize: 12.5 }}>{d.items.filter((i) => !i.done).length} to do</Text>
            </View>
            {d.items.map((i) => <TaskRow key={`${i.id}|${i.occ}`} it={i} />)}
          </Glass>
        </View>
      ))}
    </ScrollView>
  );
}
