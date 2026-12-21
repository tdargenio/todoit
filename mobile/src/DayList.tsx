// One day's tasks in a glass card (Week and Calendar).
import React from 'react';
import { Text, View } from 'react-native';

import { dayLabel, longDate } from './dates';
import { C, F } from './theme';
import { TaskRow } from './TaskRow';
import type { Item } from './types';
import { Glass, Serif } from './ui';

export function DayList({ date, today, items }: { date: string; today: string; items: Item[] }) {
  const open = items.filter((i) => !i.done);
  const done = items.filter((i) => i.done);
  return (
    <Glass style={{ marginBottom: 16, paddingVertical: 14 }}>
      <View style={{ flexDirection: 'row', alignItems: 'baseline', justifyContent: 'space-between' }}>
        <Serif style={{ fontSize: 26, lineHeight: 30 }}>{dayLabel(date, today)}</Serif>
        <Text style={{ fontFamily: F.sans, color: C.dim, fontSize: 12.5 }}>
          {items.length ? `${open.length} to do${done.length ? ` · ${done.length} done` : ''}` : ''}
        </Text>
      </View>
      {dayLabel(date, today) !== longDate(date) ? (
        <Text style={{ fontFamily: F.sans, color: C.mut, fontSize: 12.5, marginTop: 2 }}>{longDate(date)}</Text>
      ) : null}
      {!items.length ? (
        <Text style={{ fontFamily: F.sans, color: C.mut, fontSize: 14.5, marginTop: 12 }}>Nothing planned. Enjoy the space.</Text>
      ) : null}
      {[...open, ...done].map((i) => <TaskRow key={`${i.id}|${i.occ}`} it={i} />)}
    </Glass>
  );
}
