import { addDays } from '../dates';
import type { GlanceProps } from '../plan';
import TodayWidget from './TodayWidget.ios';

export const hasWidget: boolean = true;

/** One entry per day, so the widget turns the page at midnight by itself. */
export function updateWidget(p: GlanceProps) {
  if (!p.days.length) return TodayWidget.updateSnapshot(p);
  const now = new Date();
  TodayWidget.updateTimeline([
    ...p.days.map((d, k) => ({ date: k ? addDays(now, k) : now, props: { days: [d] } })),
    { date: addDays(now, p.days.length), props: { days: [] } },
  ]);
}
