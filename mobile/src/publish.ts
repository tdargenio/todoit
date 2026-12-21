// After any change: reminders are planned again and the home screen widget is redrawn.
import type { Prefs } from './engine';
import { scheduleAll } from './notify';
import { glance } from './plan';
import type { Filter, Snapshot } from './types';
import { updateWidget } from './widget/update';

export async function publish(s: Snapshot | null, prefs: Prefs, filter: Filter): Promise<void> {
  try {
    await updateWidget(glance(s, filter));
  } catch {
    // no widget support on this phone: the app works the same without it
  }
  await scheduleAll(s, prefs, filter).catch(() => {});
}
