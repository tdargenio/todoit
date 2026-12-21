// The phone's state and sync. The computer is the source of truth: the phone shows its snapshot,
// and every tap becomes an action in this phone's own ops file. Until the computer has applied
// an action (its file is gone and a newer snapshot is in), the tap is shown on top of the snapshot.
import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Crypto from 'expo-crypto';
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { AppState, Platform } from 'react-native';

import { accessToken, signOut, signedInAccount } from './auth';
import { Cloud, SignedOut, demoCloud, devCloud, oneDrive } from './cloud';
import { iso, nowLocal } from './dates';
import { scheduleAll } from './notify';
import type { Batch, Filter, Habit, Item, PhoneOp, Snapshot } from './types';

export type Mode = 'none' | 'onedrive' | 'dev' | 'demo';

const K = { mode: 'todoit.mode', dev: 'todoit.devBase', snap: 'todoit.snap', batches: 'todoit.batches',
  phone: 'todoit.phoneId', filter: 'todoit.filter', prefs: 'todoit.prefs', last: 'todoit.lastSync' };
const SYNC_EVERY = 60_000;

export interface Prefs { morning: boolean; morningAt: string; reminders: boolean }
const DEFAULT_PREFS: Prefs = { morning: true, morningAt: '08:00', reminders: true };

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
}

const StoreCtx = createContext<Ctx | null>(null);
export const useStore = () => {
  const c = useContext(StoreCtx);
  if (!c) throw new Error('StoreProvider missing');
  return c;
};

async function getJSON<T>(k: string, d: T): Promise<T> {
  try {
    const v = await AsyncStorage.getItem(k);
    return v ? (JSON.parse(v) as T) : d;
  } catch {
    return d;
  }
}
const setJSON = (k: string, v: unknown) => AsyncStorage.setItem(k, JSON.stringify(v));

// ---------------------------------------------------------------- the overlay
function clone<T>(x: T): T {
  return JSON.parse(JSON.stringify(x));
}

export function overlay(base: Snapshot, batches: Batch[]): Snapshot {
  if (!batches.length) return base;
  const s = clone(base);
  const today = iso(new Date());
  const allItems = () => s.days.flatMap((d) => d.items);
  for (const b of batches) {
    for (const op of b.ops) {
      if (op.op === 'complete') {
        for (const it of allItems()) if (it.id === op.id && (it.occ ?? null) === (op.occ ?? null)) it.done = !!op.done;
        for (const list of Object.values(s.cal?.days || {}))
          for (const it of list) if (it.id === op.id && (it.occ ?? null) === (op.occ ?? null)) it.done = !!op.done;
        for (const w of [...s.work, ...s.past_due]) if (w.id === op.id) w.done = !!op.done;
      } else if (op.op === 'habit') {
        const h = s.habits.find((x) => x.id === op.id);
        if (h && (op.date ?? today) === today && h.done_today !== !!op.on) {
          h.done_today = !!op.on;
          h.log[h.log.length - 1] = !!op.on;
          h.streak = Math.max(0, h.streak + (op.on ? 1 : -1));
        }
      } else if (op.op === 'capture') {
        const day = s.days.find((d) => d.date === today) || s.days[0];
        const lines = op.split ? dumpLines(String(op.text)) : [String(op.text)];
        lines.forEach((title, k) => day?.items.push({
          id: `pending-${op.oid}-${k}`, occ: null, title, date: day.date, time: null, done: false,
          category: null, area: 'personal', priority: 0, overdue: false, recurring: false, rule_text: null,
          kind: null, steps_done: 0, steps_total: 0, notes: '', pending: true,
        }));
      } else if (op.op === 'move') {
        let moved: Item | undefined;
        for (const d of s.days) {
          const i = d.items.findIndex((it) => it.id === op.id && (it.occ ?? null) === (op.occ ?? null));
          if (i >= 0) moved = d.items.splice(i, 1)[0];
        }
        const to = s.days.find((d) => d.date === op.to);
        if (moved && to) to.items.push({ ...moved, date: to.date, pending: true, overdue: false });
      } else if (op.op === 'accept') {
        const i = s.inbox.findIndex((x) => x.id === op.id);
        if (i >= 0) {
          const e = s.inbox.splice(i, 1)[0];
          const to = s.days.find((d) => d.date === e.suggestion.date);
          to?.items.push({
            id: e.id, occ: null, title: e.title, date: to.date, time: null, done: false, category: e.category,
            area: 'personal', priority: 0, overdue: false, recurring: false, rule_text: null, kind: null,
            steps_done: 0, steps_total: 0, notes: '', pending: true,
          });
        }
      }
    }
  }
  return s;
}

/** A brain dump's pieces, as the phone previews them (the computer does the real split). */
export function dumpLines(text: string): string[] {
  return text.split(/\n+/).map((l) => l.replace(/^\s*([-*•]|\d+[.)])\s*/, '').trim()).filter(Boolean);
}

/** Every day the phone knows: full items for the next two weeks, calendar items around them. */
export function dayMap(s: Snapshot): Record<string, Item[]> {
  const out: Record<string, Item[]> = {};
  for (const [date, list] of Object.entries(s.cal?.days || {})) {
    out[date] = list.map((c) => ({
      ...c, date, priority: 0, overdue: false, rule_text: null, kind: null, steps_done: 0, steps_total: 0, notes: '',
    }));
  }
  for (const d of s.days) out[d.date] = d.items;
  return out;
}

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
      // 1. send this phone's taps
      let b = batchesRef.current;
      for (const batch of b) {
        if (batch.sentAt || c.kind === 'demo') continue;
        await c.write(batch.file, JSON.stringify({ phone: phoneId.current, ops: batch.ops }));
        const sentAt = nowLocal();
        b = batchesRef.current.map((x) => (x.file === batch.file ? { ...x, sentAt } : x));
        saveBatches(b);
      }
      // 2. the computer's latest day
      const raw = await c.read('snapshot.json');
      let snap = baseRef.current;
      if (raw) {
        const fresh = JSON.parse(raw) as Snapshot;
        if (c.kind === 'demo') {
          snap = snap && snap.computer === 'Demo' && snap.today === fresh.today && snap.cal ? snap : fresh;
        } else if (!snap || fresh.generated_at >= snap.generated_at || snap.computer !== fresh.computer) {
          snap = fresh;
        }
      }
      // 3. forget taps the computer has applied (file gone, newer snapshot in)
      if (c.kind === 'demo' && snap) {
        snap = overlay(snap, b);
        b = [];
      } else if (snap) {
        const still = new Set(await c.listOps());
        b = b.filter((x) => !x.sentAt || still.has(x.file.replace(/^ops\//, '')) || snap!.generated_at < x.sentAt);
      }
      saveBatches(b);
      if (snap) {
        baseRef.current = snap;
        setBase(snap);
        setJSON(K.snap, snap);
        scheduleAll(overlay(snap, b), prefsRef.current).catch(() => {});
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
    const b = [...batchesRef.current];
    const last = b[b.length - 1];
    if (last && !last.sentAt) last.ops = [...last.ops, op];
    else b.push({ file: `ops/${phoneId.current}-${Date.now()}-${b.length}.json`, ops: [op] });
    saveBatches(b);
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
    await AsyncStorage.multiRemove([K.mode, K.snap, K.batches, K.last]);
    cloud.current = null;
    baseRef.current = null;
    setBase(null);
    saveBatches([]);
    setAccount(null);
    setLastSync(null);
    setMode('none');
    scheduleAll(null, prefsRef.current).catch(() => {});
  }, [mode, saveBatches]);

  const setFilter = useCallback((f: Filter) => {
    setFilterS(f);
    AsyncStorage.setItem(K.filter, f);
  }, []);

  const setPrefs = useCallback((p: Partial<Prefs>) => {
    const next = { ...prefsRef.current, ...p };
    prefsRef.current = next;
    setPrefsS(next);
    setJSON(K.prefs, next);
    if (baseRef.current) scheduleAll(overlay(baseRef.current, batchesRef.current), next).catch(() => {});
  }, []);

  const snap = useMemo(() => (base ? overlay(base, batches) : null), [base, batches]);
  const waiting = batches.reduce((n, b) => n + b.ops.length, 0);

  const value: Ctx = { ready, mode, account, snap, filter, prefs, syncing, lastSync, error, waiting,
    setFilter, setPrefs, connect, disconnect, sync, act };
  return <StoreCtx.Provider value={value}>{children}</StoreCtx.Provider>;
}

function errText(e: unknown) {
  const m = e instanceof Error ? e.message : String(e);
  return /network|fetch/i.test(m) ? 'No connection. Your taps are saved and will be sent when you’re back online.' : m;
}

export const inFilter = (f: Filter) => (x: { area?: string }) => f === 'all' || (x.area || 'personal') === f;
export type { Habit, Item };
