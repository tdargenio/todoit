// Reminders on the phone, scheduled by the phone itself from the snapshot (no push server).
// Re-done after every sync. iOS keeps at most 64 pending, so this stays under that.
import * as Notifications from 'expo-notifications';
import { Platform } from 'react-native';

import { addDays, iso, parseLocal, time12 } from './dates';
import type { Prefs } from './store';
import type { Snapshot } from './types';

const MAX = 60;
const MORNINGS = 7;

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true, shouldShowList: true, shouldPlaySound: true, shouldSetBadge: false,
  }),
});

export async function askPermission(): Promise<boolean> {
  if (Platform.OS === 'web') return false;
  const cur = await Notifications.getPermissionsAsync();
  if (cur.granted) return true;
  const r = await Notifications.requestPermissionsAsync();
  return r.granted;
}

export async function scheduleAll(s: Snapshot | null, prefs: Prefs) {
  if (Platform.OS === 'web') return;
  await Notifications.cancelAllScheduledNotificationsAsync();
  if (!s) return;
  const perm = await Notifications.getPermissionsAsync();
  if (!perm.granted) return;
  if (Platform.OS === 'android') {
    await Notifications.setNotificationChannelAsync('reminders', {
      // eslint-disable-next-line import/namespace -- re-exported enum the import plugin can't see
      name: 'Reminders', importance: Notifications.AndroidImportance.HIGH,
    });
  }
  const now = Date.now();
  const jobs: { at: Date; title: string; body: string }[] = [];
  if (prefs.morning) {
    const [h, m] = prefs.morningAt.split(':').map(Number);
    for (let k = 0; k < MORNINGS; k++) {
      const day = addDays(new Date(), k);
      const at = new Date(day.getFullYear(), day.getMonth(), day.getDate(), h, m);
      if (at.getTime() <= now) continue;
      const items = s.days.find((d) => d.date === iso(day))?.items.filter((i) => !i.done) || [];
      if (!items.length) continue;
      const first = items.slice(0, 3).map((i) => (i.time ? `${time12(i.time)} ${i.title}` : i.title)).join(' · ');
      jobs.push({ at, title: items.length === 1 ? '1 thing today' : `${items.length} things today`, body: first });
    }
  }
  if (prefs.reminders) {
    for (const r of s.reminders) {
      const at = parseLocal(r.at);
      if (at.getTime() > now) jobs.push({ at, title: r.title, body: r.body });
    }
  }
  jobs.sort((a, b) => a.at.getTime() - b.at.getTime());
  for (const j of jobs.slice(0, MAX)) {
    await Notifications.scheduleNotificationAsync({
      content: { title: j.title, body: j.body },
      trigger: { type: Notifications.SchedulableTriggerInputTypes.DATE, date: j.at,
        ...(Platform.OS === 'android' ? { channelId: 'reminders' } : {}) },
    });
  }
}
