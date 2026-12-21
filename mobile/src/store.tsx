// The phone's state for the screens. How sync works is in engine.ts.
import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Crypto from 'expo-crypto';
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { AppState, Platform } from 'react-native';

import { accessToken, signOut, signedInAccount } from './auth';
import { Cloud, SignedOut, demoCloud, devCloud, oneDrive } from './cloud';
import { nowLocal } from './dates';
import { DEFAULT_PREFS, K, Prefs, Queue, getJSON, overlay, queue, round, setJSON } from './engine';
import { onNotificationAction, snooze } from './notify';
import { inArea } from './plan';
import { publish } from './publish';
import type { Batch, Filter, Habit, Item, PhoneOp, Snapshot } from './types';

export { dayMap, dumpLines } from './engine';

export type Mode = 'none' | 'onedrive' | 'dev' | 'demo';

const SYNC_EVERY = 60_000;

interface Ctx {
  ready: boolean;
  mode: Mode;
  account: string | null;
  snap: Snapshot | null;          // with this phone's not-yet-applied taps shown
  filter: Filter;
  prefs: Prefs;
  syncing: boolean;
  lastSync: string | null;
  error: string | null;
  waiting: number;                // taps the computer hasn't picked up yet
  setFilter(f: Filter): void;
  setPrefs(p: Partial<Prefs>): void;
  connect(mode: Mode, opts?: { devBase?: string; account?: string }): Promise<void>;
  disconnect(): Promise<void>;
  sync(): Promise<void>;
  act(op: Omit<PhoneOp, 'oid' | 'ts'>): void;
  republish(): void;              // plan reminders and redraw the widget now
}

const StoreCtx = createContext<Ctx | null>(null);
export const useStore = () => {
  const c = useContext(StoreCtx);
  if (!c) throw new Error('StoreProvider missing');
  return c;
};

// ---------------------------------------------------------------- provider
export function StoreProvider({ children }: { children: React.ReactNode }) {
  const [ready, setReady] = useState(false);
  const [mode, setMode] = useState<Mode>('none');
  const [account, setAccount] = useState<string | null>(null);
  const [base, setBase] = useState<Snapshot | null>(null);
  const [batches, setBatches] = useState<Batch[]>([]);
  const [filter, setFilterS] = useState<Filter>('personal');
  const [prefs, setPrefsS] = useState<Prefs>(DEFAULT_PREFS);
  const [syncing, setSyncing] = useState(false);
  const [lastSync, setLastSync] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const cloud = useRef<Cloud | null>(null);
  const phoneId = useRef('phone');
  const batchesRef = useRef<Batch[]>([]);
  const baseRef = useRef<Snapshot | null>(null);
  const prefsRef = useRef<Prefs>(DEFAULT_PREFS);
  const filterRef = useRef<Filter>('personal');
  const queueRef = useRef<Queue | null>(null);
  const busy = useRef(false);
  const flushT = useRef<ReturnType<typeof setTimeout> | null>(null);

  const saveBatches = useCallback((b: Batch[]) => {
    batchesRef.current = b;
    setBatches(b);
    setJSON(K.batches, b);
  }, []);

  const makeCloud = useCallback((m: Mode, devBase?: string): Cloud | null => {
    if (m === 'onedrive') return oneDrive(accessToken);
    if (m === 'dev') return devCloud(devBase || 'http://127.0.0.1:8766');
    if (m === 'demo') return demoCloud();
    return null;
  }, []);

  // load what this phone remembers
  useEffect(() => {
    (async () => {
      let pid = await AsyncStorage.getItem(K.phone);
      if (!pid) {
        pid = `${Platform.OS}-${Crypto.randomUUID().slice(0, 8)}`;
        await AsyncStorage.setItem(K.phone, pid);
      }
      phoneId.current = pid;
      const m = ((await AsyncStorage.getItem(K.mode)) as Mode) || 'none';
      const devBase = (await AsyncStorage.getItem(K.dev)) || undefined;
      const snap = await getJSON<Snapshot | null>(K.snap, null);
      const b = await getJSON<Batch[]>(K.batches, []);
      const f = ((await AsyncStorage.getItem(K.filter)) as Filter) || 'personal';
      const p = { ...DEFAULT_PREFS, ...(await getJSON<Partial<Prefs>>(K.prefs, {})) };
      baseRef.current = snap;
      batchesRef.current = b;
      prefsRef.current = p;
      filterRef.current = f;
      setBase(snap);
      setBatches(b);
      setFilterS(f);
      setPrefsS(p);
      setLastSync(await AsyncStorage.getItem(K.last));
      cloud.current = makeCloud(m, devBase);
      setMode(m);
      if (m === 'onedrive') setAccount(await signedInAccount());
      setReady(true);
    })();
  }, [makeCloud]);

  const sync = useCallback(async () => {
    const c = cloud.current;
    if (!c || busy.current) return;
    busy.current = true;
    setSyncing(true);
    try {
      const q = (queueRef.current ||= { get: () => batchesRef.current, set: saveBatches, sending: null });
      const snap = await round(c, phoneId.current, baseRef.current, q);
      if (cloud.current !== c) return; // signed out or switched meanwhile
      if (snap) {
        baseRef.current = snap;
        setBase(snap);
        setJSON(K.snap, snap);
      }
      const t = nowLocal();
      setLastSync(t);
      AsyncStorage.setItem(K.last, t);
      setError(null);
    } catch (e) {
      if (e instanceof SignedOut) setError('Your Microsoft sign-in expired. Sign in again in Settings.');
      else setError(errText(e));
    } finally {
      busy.current = false;
      setSyncing(false);
    }
  }, [saveBatches]);

  // sync when opened, when brought back, and every minute while open
  useEffect(() => {
    if (!ready || mode === 'none') return;
    sync();
    const timer = setInterval(sync, SYNC_EVERY);
    const sub = AppState.addEventListener('change', (st) => st === 'active' && sync());
    return () => {
      clearInterval(timer);
      sub.remove();
    };
  }, [ready, mode, sync]);

  const act = useCallback((o: Omit<PhoneOp, 'oid' | 'ts'>) => {
    const op = { ...o, oid: Crypto.randomUUID().replace(/-/g, ''), ts: nowLocal() } as PhoneOp;
    saveBatches(queue(batchesRef.current, op, phoneId.current, queueRef.current?.sending ?? null));
    if (flushT.current) clearTimeout(flushT.current);
    flushT.current = setTimeout(sync, 1500);
  }, [saveBatches, sync]);

  const connect = useCallback(async (m: Mode, opts?: { devBase?: string; account?: string }) => {
    await AsyncStorage.setItem(K.mode, m);
    if (opts?.devBase) await AsyncStorage.setItem(K.dev, opts.devBase);
    baseRef.current = null;
    setBase(null);
    saveBatches([]);
    await AsyncStorage.removeItem(K.snap);
    cloud.current = makeCloud(m, opts?.devBase);
    setAccount(opts?.account ?? null);
    setError(null);
    setMode(m);
  }, [makeCloud, saveBatches]);

  const disconnect = useCallback(async () => {
    if (mode === 'onedrive') await signOut();
    await AsyncStorage.multiRemove([K.mode, K.snap, K.batches, K.last, K.snoozes]);
    cloud.current = null;
    baseRef.current = null;
    setBase(null);
    saveBatches([]);
    setAccount(null);
    setLastSync(null);
    setMode('none');
    publish(null, prefsRef.current, 'personal');
  }, [mode, saveBatches]);

  const setFilter = useCallback((f: Filter) => {
    filterRef.current = f;
    setFilterS(f);
    AsyncStorage.setItem(K.filter, f);
  }, []);

  const setPrefs = useCallback((p: Partial<Prefs>) => {
    const next = { ...prefsRef.current, ...p };
    prefsRef.current = next;
    setPrefsS(next);
    setJSON(K.prefs, next);
  }, []);

  const snap = useMemo(() => (base ? overlay(base, batches) : null), [base, batches]);

  // reminders and the home screen widget follow every change
  const republish = useCallback(() => {
    if (baseRef.current) publish(overlay(baseRef.current, batchesRef.current), prefsRef.current, filterRef.current);
  }, []);
  useEffect(() => {
    if (!ready || !snap) return;
    const t = setTimeout(republish, 400);
    return () => clearTimeout(t);
  }, [ready, snap, prefs, filter, republish]);

  // "Done" or "In 1 hour" pressed on a reminder
  useEffect(() => {
    if (!ready || mode === 'none') return;
    return onNotificationAction((what, d) => {
      if (what === 'done') act({ op: 'complete', id: d.id, occ: d.occ, done: true });
      else snooze(d).then(republish);
    });
  }, [ready, mode, act, republish]);

  const waiting = batches.reduce((n, b) => n + b.ops.length, 0);

  const value: Ctx = { ready, mode, account, snap, filter, prefs, syncing, lastSync, error, waiting,
    setFilter, setPrefs, connect, disconnect, sync, act, republish };
  return <StoreCtx.Provider value={value}>{children}</StoreCtx.Provider>;
}

function errText(e: unknown) {
  const m = e instanceof Error ? e.message : String(e);
  return /network|fetch/i.test(m) ? 'No connection. Your taps are saved and will be sent when you’re back online.' : m;
}

export const inFilter = inArea;
export type { Habit, Item };
