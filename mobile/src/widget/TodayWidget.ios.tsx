// The iPhone home screen and Lock Screen widget. Only the function body reaches the widget.
// Pictures come from tools/widget_art.py; art.ios.ts puts them where the widget can read them.
import { HStack, Image, Link, Rectangle, Spacer, Text, VStack, ZStack } from '@expo/ui/swift-ui';
import {
  accessibilityLabel, containerBackground, font, foregroundStyle, frame, layoutPriority, lineLimit, padding, resizable, strokeBorder,
  widgetURL,
} from '@expo/ui/swift-ui/modifiers';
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
  const navy = containerBackground({ type: 'linearGradient', colors: ['#06345C', '#041A34', '#00050F'],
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
  const large = env.widgetFamily === 'systemLarge';
  // tinted home screens turn pictures into flat shapes, so there it is only text
  const art = env.widgetRenderingMode && env.widgetRenderingMode !== 'fullColor' ? '' : props.art || '';
  const pic = (name: string, w: number, h: number) => (
    <Image uiImage={art + name + '.png'} modifiers={[resizable(), frame({ width: w, height: h })]} />
  );
  const cell = (side: number) => (art ? (
    <ZStack modifiers={[frame({ width: side, height: side }), accessibilityLabel(day ? head : 'ToDo It')]}>
      {pic('w_dial', side, side)}
      {pic('w_arc' + (day ? day.arc : 0), side, side)}
      {pic(day ? day.face : 'w_clear', side, side)}
    </ZStack>
  ) : (
    <VStack modifiers={[frame({ width: side })]}>
      <Text modifiers={[font({ size: side * 0.4, weight: 'medium', design: 'serif' }), foregroundStyle(AC)]}>{day ? '' + day.open : '–'}</Text>
      <Text modifiers={[font({ size: 11, weight: 'medium' }), foregroundStyle(GOLD)]}>LEFT</Text>
    </VStack>
  ));
  const names = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  const empty = !day ? 'Open ToDo It to see your day here.' : day.total ? 'Everything is done. Lovely.' : 'A clear day.';

  const heading = (
    <VStack alignment="leading" spacing={1}>
      {day && art ? pic('w_day' + day.weekday, 118, 30) : (
        <Text modifiers={[font({ size: 23, design: 'serif' }), foregroundStyle(INK), lineLimit(1)]}>{day ? names[day.weekday] : 'ToDo It'}</Text>
      )}
      <Text modifiers={[font({ size: 11, weight: 'medium' }), foregroundStyle(GOLD), lineLimit(1)]}>{day ? day.label : 'Second brain'}</Text>
    </VStack>
  );
  const list = (
    <VStack alignment="leading" spacing={large ? 9 : 5} modifiers={[frame({ maxWidth: Infinity, alignment: 'leading' })]}>
      <Rectangle modifiers={[foregroundStyle({ type: 'linearGradient', colors: ['#F6E2B4', '#0A2440'], startPoint: { x: 0, y: 0 }, endPoint: { x: 1, y: 0 } }), frame({ height: 0.8 })]} />
      {day && day.items.length ? day.items.slice(0, large ? 6 : 3).map((i, k) => (
        <HStack key={k} spacing={6}>
          {art ? pic(i.gold ? 'w_gemg' : 'w_gem', 12, 12) : null}
          {i.time ? <Text modifiers={[font({ size: 12 }), foregroundStyle(GOLD), lineLimit(1), layoutPriority(1)]}>{i.time}</Text> : null}
          <Text modifiers={[font({ size: large ? 15.5 : 14 }), foregroundStyle(INK), lineLimit(1)]}>{i.title}</Text>
        </HStack>
      )) : <Text modifiers={[font({ size: 13 }), foregroundStyle(MUT)]}>{empty}</Text>}
      {day && day.habits.length && art && (large || day.items.length < 3) ? (
        <HStack spacing={3} modifiers={[accessibilityLabel(day.habits.filter((on) => on).length + ' of ' + day.habits.length + ' habits done')]}>
          {day.habits.map((on, k) => <HStack key={k}>{pic(on ? 'w_on' : 'w_off', 12, 12)}</HStack>)}
        </HStack>
      ) : null}
    </VStack>
  );
  const plus = (
    <Link destination="com.tdargenio.todoit://add" modifiers={[accessibilityLabel('Add a task')]}>
      {art ? pic('w_add', 50, 50) : <Text modifiers={[font({ size: 28, weight: 'light' }), foregroundStyle(GOLD)]}>+</Text>}
    </Link>
  );
  const fill = frame({ maxWidth: Infinity, maxHeight: Infinity });

  return (
    <ZStack modifiers={[fill, navy, open]}>
      {art ? <Image uiImage={art + (small || large ? 'w_bgs' : 'w_bg') + '.png'} modifiers={[resizable(), fill]} /> : null}
      {art ? (
        <Spacer modifiers={[fill, strokeBorder({
          content: { type: 'linearGradient', colors: ['#FFF3D4', '#A67C3E', '#ECD098', '#8A6430'], startPoint: { x: 0, y: 0 }, endPoint: { x: 1, y: 1 } },
          style: { lineWidth: 1 }, shape: 'roundedRectangle', cornerRadius: 18,
        }), padding({ all: 5 })]} />
      ) : null}
      {small ? cell(124) : large ? (
        <VStack alignment="leading" spacing={12} modifiers={[padding({ all: 22 }), fill]}>
          <HStack spacing={14}>
            {cell(124)}
            {heading}
            <Spacer />
            <VStack>{plus}<Spacer /></VStack>
          </HStack>
          {list}
          <Spacer />
        </VStack>
      ) : (
        <ZStack alignment="topTrailing" modifiers={[fill]}>
          <HStack spacing={12} modifiers={[padding({ leading: 14, trailing: 16 }), fill]}>
            {cell(112)}
            <VStack alignment="leading" spacing={5}>
              {heading}
              {list}
            </VStack>
          </HStack>
          <HStack modifiers={[padding({ top: 9, trailing: 10 })]}>{plus}</HStack>
        </ZStack>
      )}
    </ZStack>
  );
};

export default createWidget<GlanceProps>('TodayWidget', TodayWidget, { days: [] });
