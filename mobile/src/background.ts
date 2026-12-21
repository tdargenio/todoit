// Keeps reminders and the widget fresh when the app isn't open. The phone decides when it runs.
import AsyncStorage from '@react-native-async-storage/async-storage';
import * as BackgroundTask from 'expo-background-task';
import * as TaskManager from 'expo-task-manager';
import { AppState } from 'react-native';

import { accessToken } from './auth';
import { oneDrive } from './cloud';
import { nowLocal } from './dates';
import { DEFAULT_PREFS, K, Prefs, getJSON, overlay, round, setJSON } from './engine';
import { publish } from './publish';
import type { Batch, Filter, Snapshot } from './types';

const TASK = 'todoit-refresh';
const isOpen = () => AppState.currentState === 'active';

TaskManager.defineTask(TASK, async () => {
  const { Success, Failed } = BackgroundTask.BackgroundTaskResult;
  try {
    if (isOpen()) return Success; // the app syncs itself
    const prefs = { ...DEFAULT_PREFS, ...(await getJSON<Partial<Prefs>>(K.prefs, {})) };
    const filter = ((await AsyncStorage.getItem(K.filter)) as Filter) || 'personal';
    let snap = await getJSON<Snapshot | null>(K.snap, null);
    let batches = await getJSON<Batch[]>(K.batches, []);
    let failed = false;
    if ((await AsyncStorage.getItem(K.mode)) === 'onedrive') {
      const q = { get: () => batches, set: (b: Batch[]) => { batches = b; }, sending: null };
      try {
        const phone = (await AsyncStorage.getItem(K.phone)) || 'phone';
        snap = await round(oneDrive(accessToken), phone, snap, q);
        if (isOpen()) return Success; // opened while this ran: the app has its own, newer queue
        await setJSON(K.batches, batches);
        if (snap) await setJSON(K.snap, snap);
        await AsyncStorage.setItem(K.last, nowLocal());
      } catch {
        failed = true; // offline: still move the widget and summaries on to today
      }
    }
    if (snap) await publish(overlay(snap, batches), prefs, filter);
    return failed ? Failed : Success;
  } catch {
    return Failed;
  }
});

export async function startBackground() {
  try {
    await BackgroundTask.registerTaskAsync(TASK, { minimumInterval: 60 });
  } catch {
    // not available (for example Background App Refresh is off): the app still syncs when opened
  }
}
