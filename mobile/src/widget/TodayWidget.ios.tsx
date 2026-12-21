// The iPhone home screen and Lock Screen widget. Only the function body reaches the widget.
import { HStack, Link, Spacer, Text, VStack } from '@expo/ui/swift-ui';
import { containerBackground, font, foregroundStyle, frame, lineLimit, padding, widgetURL } from '@expo/ui/swift-ui/modifiers';
import { createWidget, type WidgetEnvironment } from 'expo-widgets';

import type { GlanceProps } from '../plan';

const TodayWidget = (props: GlanceProps, env: WidgetEnvironment) => {
  'widget';
  const INK = '#E8F9FF';
  const MUT = '#9FB3CF';
  const AC = '#00E5FF';
  const GOLD = '#D9B77A';
  const day = (props.days || [])[0];
  const head = !day ? 'ToDo It' : day.open ? day.open + ' left' : day.total ? 'All done' : 'Clear day';
  const next = day ? day.items[0] : undefined;
  const line = (i: { title: string; time: string }) => (i.time ? i.time + '  ' : '') + i.title;
  const navy = containerBackground({ type: 'linearGradient', colors: ['#0A3560', '#04182F', '#00050F'],
    startPoint: { x: 1, y: 0 }, endPoint: { x: 0, y: 1 } }, 'widget');
  const open = widgetURL('com.tdargenio.todoit://today');

  // Lock Screen: the system draws these in one color
  if (env.widgetFamily === 'accessoryInline') {
    return <Text modifiers={[navy, open]}>{next ? line(next) : head}</Text>;
  }
  if (env.widgetFamily === 'accessoryCircular') {
    return (
      <VStack modifiers={[navy, open]}>
        <Text modifiers={[font({ size: 22, weight: 'semibold' })]}>{day ? '' + day.open : '–'}</Text>
        <Text modifiers={[font({ size: 10 })]}>left</Text>
      </VStack>
    );
  }
  if (env.widgetFamily === 'accessoryRectangular') {
    return (
      <VStack alignment="leading" modifiers={[frame({ maxWidth: Infinity, alignment: 'leading' }), navy, open]}>
        <Text modifiers={[font({ size: 14, weight: 'semibold' })]}>{head}</Text>
        {day ? day.items.slice(0, 2).map((i, k) => (
          <Text key={k} modifiers={[font({ size: 13 }), lineLimit(1)]}>{line(i)}</Text>
        )) : null}
      </VStack>
    );
  }

  const small = env.widgetFamily === 'systemSmall';
  const rows = env.widgetFamily === 'systemLarge' ? 6 : 3;
  return (
    <VStack alignment="leading" spacing={small ? 3 : 5}
      modifiers={[frame({ maxWidth: Infinity, maxHeight: Infinity, alignment: 'topLeading' }), navy, open]}>
      <HStack>
        <VStack alignment="leading" spacing={1}>
          <Text modifiers={[font({ size: 11, weight: 'medium' }), foregroundStyle(GOLD), lineLimit(1)]}>
            {day ? day.name.toUpperCase() : 'SECOND BRAIN'}
          </Text>
          <Text modifiers={[font({ size: small ? 23 : 26, design: 'serif' }), foregroundStyle(day && day.open ? AC : INK), lineLimit(1)]}>
            {head}
          </Text>
        </VStack>
        <Spacer />
        {small ? null : (
          <Link destination="com.tdargenio.todoit://add">
            <Text modifiers={[font({ size: 28, weight: 'light' }), foregroundStyle(AC), padding({ leading: 12 })]}>+</Text>
          </Link>
        )}
      </HStack>
      {day ? day.items.slice(0, rows).map((i, k) => (
        <HStack key={k} spacing={6}>
          <Text modifiers={[font({ size: 11 }), foregroundStyle(i.gold ? GOLD : AC)]}>○</Text>
          <Text modifiers={[font({ size: small ? 13 : 14.5 }), foregroundStyle(INK), lineLimit(1)]}>{line(i)}</Text>
        </HStack>
      )) : <Text modifiers={[font({ size: 13 }), foregroundStyle(MUT)]}>Open ToDo It to see your day here.</Text>}
      <Spacer />
      {day && day.habits && !small ? (
        <Text modifiers={[font({ size: 12 }), foregroundStyle(GOLD), lineLimit(1)]}>
          {day.habits + (day.habits === 1 ? ' habit' : ' habits') + ' to check off'}
        </Text>
      ) : null}
    </VStack>
  );
};

export default createWidget<GlanceProps>('TodayWidget', TodayWidget, { days: [] });
