// The Android home screen widget. Only the function body reaches the widget: no outside constants.
// Pictures are drawables drawn by tools/widget_art.py and copied by plugins/withWidgetArt.js.
import { Box, Column, Image, Row, Spacer, Text } from '@expo/ui/jetpack-compose';
import { background, cornerRadius, fillMaxSize, fillMaxWidth, height, openURL, padding, size, width } from '@expo/ui/jetpack-compose/modifiers';
import { createWidget } from 'expo-widgets';

import type { GlanceProps } from '../plan';

const TodayWidget = (props: GlanceProps) => {
  'widget';
  const INK = '#E8F9FF';
  const MUT = '#9FB3CF';
  const GOLD = '#D9B77A';
  const CELL = 118;
  const d = new Date();
  const two = (n: number) => (n < 10 ? '0' + n : '' + n);
  const today = d.getFullYear() + '-' + two(d.getMonth() + 1) + '-' + two(d.getDate());
  const day = (props.days || []).filter((x) => x.date === today)[0];
  const says = !day ? 'ToDo It' : day.open ? day.open + ' left today' : day.total ? 'All done today' : 'Nothing planned today';
  const kept = day ? day.habits.filter((on) => on).length : 0;
  return (
    <Box contentAlignment="center" modifiers={[openURL('com.tdargenio.todoit://today'), fillMaxSize(), background('#020C1E'), cornerRadius(28)]}>
      <Image source={{ uri: 'w_bg' }} contentScale="crop" modifiers={[fillMaxSize()]} />
      <Image source={{ uri: 'w_frame' }} contentScale="fillBounds" modifiers={[fillMaxSize()]} />
      <Row verticalAlignment="center" modifiers={[fillMaxSize(), padding(15, 0, 18, 0)]}>
        <Box contentAlignment="center" modifiers={[size(CELL, CELL)]}>
          <Image source={{ uri: 'w_dial' }} modifiers={[size(CELL, CELL)]} />
          <Image source={{ uri: 'w_arc' + (day ? day.arc : 0) }} modifiers={[size(CELL, CELL)]} />
          <Image source={{ uri: day ? day.face : 'w_clear' }} contentDescription={says} modifiers={[size(CELL, CELL)]} />
        </Box>
        <Spacer modifiers={[width(13)]} />
        <Column modifiers={[fillMaxWidth()]}>
          <Image source={{ uri: 'w_day' + d.getDay() }} modifiers={[size(118, 30)]} />
          <Text color={GOLD} maxLines={1} style={{ fontSize: 11 }}>{day ? day.label : 'Second brain'}</Text>
          <Spacer modifiers={[height(5)]} />
          <Image source={{ uri: 'w_rule' }} contentScale="fillBounds" modifiers={[fillMaxWidth(), height(2)]} />
          <Spacer modifiers={[height(4)]} />
          {!day ? <Text color={MUT} style={{ fontSize: 13 }}>Open ToDo It to see your day here.</Text> : null}
          {day && !day.items.length ? (
            <Text color={MUT} style={{ fontSize: 13 }}>{day.total ? 'Everything is done. Lovely.' : 'A clear day.'}</Text>
          ) : null}
          {day ? day.items.slice(0, 3).map((i, k) => (
            <Row key={k} verticalAlignment="center" modifiers={[fillMaxWidth(), padding(0, 2, 0, 2)]}>
              <Image source={{ uri: i.gold ? 'w_gemg' : 'w_gem' }} modifiers={[size(12, 12)]} />
              <Spacer modifiers={[width(7)]} />
              {i.time ? <Text color={GOLD} maxLines={1} style={{ fontSize: 12 }}>{i.time + '  '}</Text> : null}
              <Text color={INK} maxLines={1} style={{ fontSize: 14 }}>{i.title}</Text>
            </Row>
          )) : null}
          {day && day.habits.length ? (
            <Row verticalAlignment="center" modifiers={[padding(0, 5, 0, 0)]}>
              {day.habits.map((on, k) => (
                <Image key={k} source={{ uri: on ? 'w_on' : 'w_off' }} modifiers={[size(14, 12)]}
                  contentDescription={k ? null : kept + ' of ' + day.habits.length + ' habits done'} />
              ))}
            </Row>
          ) : null}
        </Column>
      </Row>
      <Box contentAlignment="topEnd" modifiers={[fillMaxSize(), padding(0, 10, 11, 0)]}>
        <Image source={{ uri: 'w_add' }} contentDescription="Add a task"
          modifiers={[openURL('com.tdargenio.todoit://add'), size(54, 54)]} />
      </Box>
    </Box>
  );
};

export default createWidget<GlanceProps>('TodayWidget', TodayWidget, { days: [] });
