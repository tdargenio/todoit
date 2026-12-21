import type { GlanceProps } from '../plan';
import TodayWidget from './TodayWidget.android';

export const hasWidget: boolean = true;

/** Android has no timeline: it gets the week and shows today's page each time it is drawn. */
export async function updateWidget(p: GlanceProps) {
  TodayWidget.updateSnapshot(p);
}
