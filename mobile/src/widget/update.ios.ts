import { addDays } from '../dates';
import type { GlanceProps } from '../plan';
import { artPath } from './art.ios';
import TodayWidget from './TodayWidget.ios';

export const hasWidget: boolean = true;

let latest = 0;

/** One entry per day, so the widget turns the page at midnight by itself. */
export async function updateWidget(p: GlanceProps) {
  const mine = ++latest;
  const art = await artPath();
  if (mine !== latest) return; // something newer is on its way
  if (!p.days.length) return TodayWidget.updateSnapshot({ days: [], art });
  const now = new Date();
  TodayWidget.updateTimeline([
    ...p.days.map((d, k) => ({ date: k ? addDays(now, k) : now, props: { days: [d], art } })),
    { date: addDays(now, p.days.length), props: { days: [], art } },
  ]);
}
