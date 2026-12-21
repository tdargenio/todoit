// Reminders on the phone, scheduled by the phone itself from the snapshot: no push server, so
// nothing about anyone's day is sent anywhere. Planned again after every change (see plan.ts).
import * as Notifications from 'expo-notifications';
import { Platform } from 'react-native';

import { K, Prefs, getJSON, setJSON } from './engine';
import { Snooze, TaskRef, plan } from './plan';
import type { Filter, Snapshot } from './types';

const CATEGORY = 'task';
const HOUR = 3_600_000;
const web = Platform.OS === 'web';

if (!web) {
  Notifications.setNotificationHandler({
    handleNotification: async () => ({
      shouldShowBanner: true, shouldShowList: true, shouldPlaySound: true, shouldSetBadge: false,
    }),
  });
}

export async function allowed(): Promise<boolean> {
  return web ? false : (await Notifications.getPermissionsAsync()).granted;
}

export async function askPermission(): Promise<boolean> {
  if (web) return false;
  return (await allowed()) || (await Notifications.requestPermissionsAsync()).granted;
}

let chain: Promise<void> = Promise.resolve();
let latest = 0;

/** One at a time, newest wins: two runs at once would leave every reminder scheduled twice. */
export function scheduleAll(s: Snapshot | null, prefs: Prefs, filter: Filter): Promise<void> {
  if (web) return Promise.resolve();
  const mine = ++latest;
  chain = chain.catch(() => {}).then(() => (mine === latest ? schedule(s, prefs, filter) : undefined));
  return chain;
}

async function schedule(s: Snapshot | null, prefs: Prefs, filter: Filter) {
  await Notifications.cancelAllScheduledNotificationsAsync();
  if (!s || !(await allowed())) return;
  if (Platform.OS === 'android') {
    await Notifications.setNotificationChannelAsync('reminders', {
      // eslint-disable-next-line import/namespace -- re-exported enum the import plugin can't see
      name: 'Reminders', importance: Notifications.AndroidImportance.HIGH,
    });
  }
  await Notifications.setNotificationCategoryAsync(CATEGORY, [
    { identifier: 'done', buttonTitle: 'Done', options: { opensAppToForeground: true } },
    { identifier: 'later', buttonTitle: 'In 1 hour', options: { opensAppToForeground: true } },
  ]);
  const snoozes = (await getJSON<Snooze[]>(K.snoozes, [])).filter((z) => z.at > Date.now());
  for (const j of plan(s, prefs, filter, snoozes)) {
    await Notifications.scheduleNotificationAsync({
      content: { title: j.title, body: j.body, ...(j.task ? { categoryIdentifier: CATEGORY, data: { ...j.task } } : {}) },
      trigger: { type: Notifications.SchedulableTriggerInputTypes.DATE, date: j.at,
        ...(Platform.OS === 'android' ? { channelId: 'reminders' } : {}) },
    });
  }
}

export async function snooze(t: TaskRef) {
  const rest = (await getJSON<Snooze[]>(K.snoozes, [])).filter((z) => z.at > Date.now() && z.id !== t.id);
  await setJSON(K.snoozes, [...rest, { ...t, at: Date.now() + HOUR }]);
}

/** Buttons pressed on a reminder, including the press that opened the app. */
export function onNotificationAction(cb: (what: 'done' | 'later', task: TaskRef) => void): () => void {
  if (web) return () => {};
  const handle = (r: Notifications.NotificationResponse | null) => {
    if (!r) return;
    const d = r.notification.request.content.data as Partial<TaskRef>;
    const what = r.actionIdentifier;
    Notifications.clearLastNotificationResponse(); // handled once, also after a restart
    if (!d?.id || (what !== 'done' && what !== 'later')) return;
    Notifications.dismissNotificationAsync(r.notification.request.identifier).catch(() => {});
    cb(what, { id: d.id, occ: d.occ ?? null, title: d.title || '' });
  };
  handle(Notifications.getLastNotificationResponse());
  const sub = Notifications.addNotificationResponseReceivedListener(handle);
  return () => sub.remove();
}
