// The Android home screen widget. Only the function body reaches the widget: no outside constants.
import { Box, Column, Row, Spacer, Text } from '@expo/ui/jetpack-compose';
import { background, cornerRadius, fillMaxSize, fillMaxWidth, height, openURL, padding } from '@expo/ui/jetpack-compose/modifiers';
import { createWidget } from 'expo-widgets';

import type { GlanceProps } from '../plan';

const TodayWidget = (props: GlanceProps) => {
  'widget';
  const INK = '#E8F9FF';
  const MUT = '#9FB3CF';
  const AC = '#00E5FF';
  const GOLD = '#D9B77A';
  const d = new Date();
  const two = (n: number) => (n < 10 ? '0' + n : '' + n);
  const today = d.getFullYear() + '-' + two(d.getMonth() + 1) + '-' + two(d.getDate());
  const day = (props.days || []).filter((x) => x.date === today)[0];
  const head = !day ? 'ToDo It'
    : day.open ? day.open + (day.open === 1 ? ' thing left' : ' things left')
      : day.total ? 'All done. Lovely.' : 'A clear day.';
  return (
    <Column modifiers={[openURL('com.tdargenio.todoit://today'), fillMaxSize(), background('#04182F'), cornerRadius(24), padding(16, 14, 16, 12)]}>
      <Box contentAlignment="topEnd" modifiers={[fillMaxWidth()]}>
        <Column modifiers={[fillMaxWidth()]}>
          <Text color={GOLD} maxLines={1} style={{ fontSize: 11, fontWeight: '500' }}>{day ? day.name.toUpperCase() : 'SECOND BRAIN'}</Text>
          <Text color={day && day.open ? AC : INK} maxLines={1} style={{ fontSize: 22 }}>{head}</Text>
        </Column>
        <Text color="#00151F" modifiers={[openURL('com.tdargenio.todoit://add'), background(AC), cornerRadius(14), padding(12, 5, 12, 6)]}
          style={{ fontSize: 14, fontWeight: 'bold' }}>+ Add</Text>
      </Box>
      <Spacer modifiers={[height(8)]} />
      {day ? day.items.slice(0, 4).map((i, k) => (
        <Row key={k} verticalAlignment="center" modifiers={[fillMaxWidth(), padding(0, 3, 0, 3)]}>
          <Text color={i.gold ? GOLD : AC} style={{ fontSize: 13 }}>{'○  '}</Text>
          <Text color={INK} maxLines={1} style={{ fontSize: 14 }}>{(i.time ? i.time + '  ' : '') + i.title}</Text>
        </Row>
      )) : <Text color={MUT} style={{ fontSize: 13 }}>Open ToDo It to see your day here.</Text>}
      {day && day.habits ? (
        <Text color={GOLD} maxLines={1} modifiers={[padding(0, 6, 0, 0)]} style={{ fontSize: 12 }}>
          {day.habits + (day.habits === 1 ? ' habit' : ' habits') + ' to check off'}
        </Text>
      ) : null}
    </Column>
  );
};

export default createWidget<GlanceProps>('TodayWidget', TodayWidget, { days: [] });
