// Sync, without any screens: used by the app while it's open and by the background refresh.
// The computer is the source of truth. Every tap is an action in this phone's own ops file, shown
// on top of the snapshot until the computer says it has applied it (its id is in `acked`).
import AsyncStorage from '@react-native-async-storage/async-storage';

import type { Cloud } from './cloud';
import { iso, nowLocal } from './dates';
import type { Batch, Item, Line, PhoneOp, Snapshot } from './types';

export const K = { mode: 'todoit.mode', dev: 'todoit.devBase', snap: 'todoit.snap', batches: 'todoit.batches',
  phone: 'todoit.phoneId', filter: 'todoit.filter', prefs: 'todoit.prefs', last: 'todoit.lastSync',
  snoozes: 'todoit.snoozes', nudge: 'todoit.nudgeSeen' };

export interface Prefs { morning: boolean; morningAt: string; evening: boolean; eveningAt: string; reminders: boolean }
export const DEFAULT_PREFS: Prefs = { morning: true, morningAt: '08:00', evening: true, eveningAt: '20:00', reminders: true };

export async function getJSON<T>(k: string, d: T): Promise<T> {
  try {
    const v = await AsyncStorage.getItem(k);
    return v ? (JSON.parse(v) as T) : d;
  } catch {
    return d;
  }
}
export const setJSON = (k: string, v: unknown) => AsyncStorage.setItem(k, JSON.stringify(v));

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

const plain = (id: string, title: string, date: string, category: string | null = null): Item => ({
  id, occ: null, title, date, time: null, done: false, category, area: 'personal', priority: 0, overdue: false,
  recurring: false, rule_text: null, kind: null, steps_done: 0, steps_total: 0, notes: '', pending: true,
});

/** The snapshot with this phone's not-yet-applied taps shown on top. */
export function overlay(base: Snapshot, batches: Batch[]): Snapshot {
  if (!batches.length) return base;
  const s: Snapshot = JSON.parse(JSON.stringify(base));
  const today = iso(new Date());
  const is = (it: { id: string; occ: string | null }, op: PhoneOp) =>
    it.id === op.id && (it.occ ?? null) === (op.occ ?? null);
  for (const op of batches.flatMap((b) => b.ops)) {
    if (op.op === 'complete') {
      for (const list of [...s.days.map((d) => d.items), ...Object.values(s.cal?.days || {})]) {
        for (const it of list) if (is(it, op)) it.done = !!op.done;
      }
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
      lines.forEach((title, k) => day?.items.push(plain(`pending-${op.oid}-${k}`, title, day.date)));
    } else if (op.op === 'move') {
      let moved: Item | undefined;
      for (const d of s.days) {
        const i = d.items.findIndex((it) => is(it, op));
        if (i >= 0) moved = d.items.splice(i, 1)[0];
      }
      const to = s.days.find((d) => d.date === op.to);
      if (moved && to) to.items.push({ ...moved, date: to.date, pending: true, overdue: false });
    } else if (op.op === 'accept') {
      const i = s.inbox.findIndex((x) => x.id === op.id);
      if (i >= 0) {
        const e = s.inbox.splice(i, 1)[0];
        const to = s.days.find((d) => d.date === e.suggestion.date);
        to?.items.push(plain(e.id, e.title, to.date, e.category));
      }
    } else if (op.op === 'note' && op.id) {
      const notes = (s.notes ||= { notebooks: [], pages: [], stickies: [], left_out: 0 });
      const old = notes.pages.find((p) => p.id === op.id);
      notes.pages = [{
        id: op.id, nb: old?.nb ?? ((op.nb as string) || null), title: String(op.title || ''), lines: op.lines as Line[],
        paper: old?.paper ?? null, updated: op.ts, partial: false, pending: true,
      }, ...notes.pages.filter((p) => p.id !== op.id)];
    }
  }
  return s;
}

/** Add an action to the queue. A batch being sent right now is left alone, so nothing slips past it;
 *  saves of the same note that haven't left the phone yet become one. */
export function queue(batches: Batch[], op: PhoneOp, phone: string, sending: string | null): Batch[] {
  const last = batches[batches.length - 1];
  if (!last || last.sentAt || last.file === sending) {
    return [...batches, { file: `ops/${phone}-${Date.now()}-${batches.length}.json`, ops: [op] }];
  }
  const prev = op.op === 'note' ? last.ops.find((o) => o.op === 'note' && o.id === op.id) : undefined;
  const ops = prev ? [...last.ops.filter((o) => o !== prev), { ...op, base: prev.base }] : [...last.ops, op];
  return [...batches.slice(0, -1), { ...last, ops }];
}

/** Demo only: what the overlay added becomes real, since there is no computer to confirm it. */
function settle(s: Snapshot): Snapshot {
  return JSON.parse(JSON.stringify(s, (k, v) => (k === 'pending' ? undefined
    : k === 'id' && typeof v === 'string' ? v.replace(/^pending-/, 'mine-') : v)));
}

export interface Queue {
  get(): Batch[];
  set(b: Batch[]): void;
  sending: string | null;
}

/** One sync round: send the queue, fetch the computer's snapshot, drop what it has applied. */
export async function round(c: Cloud, phone: string, base: Snapshot | null, q: Queue): Promise<Snapshot | null> {
  if (c.kind !== 'demo') {
    for (const batch of q.get().filter((b) => !b.sentAt)) {
      // take it as it is now: taps may have joined it while the one before was uploading
      const now = q.get().find((b) => b.file === batch.file);
      if (!now) continue;
      q.sending = now.file;
      try {
        await c.write(now.file, JSON.stringify({ phone, ops: now.ops }));
      } finally {
        q.sending = null;
      }
      const sentAt = nowLocal();
      q.set(q.get().map((b) => (b.file === now.file ? { ...b, sentAt } : b)));
    }
  }
  const raw = await c.read('snapshot.json');
  let snap = base;
  if (raw) {
    const fresh = JSON.parse(raw) as Snapshot;
    if (c.kind === 'demo') {
      snap = snap && snap.computer === 'Demo' && snap.today === fresh.today && snap.notes ? snap : fresh;
    } else if (!snap || fresh.generated_at >= snap.generated_at || snap.computer !== fresh.computer) {
      snap = fresh;
    }
  }
  if (!snap) return null;
  if (c.kind === 'demo') {
    snap = settle(overlay(snap, q.get()));
    q.set([]);
    return snap;
  }
  const waiting = q.get().some((b) => b.sentAt);
  const files = waiting ? new Set(await c.listOps()) : new Set<string>();
  const acked = new Set(snap.acked || []);
  const at = snap.generated_at;
  q.set(q.get().filter((b) => !b.sentAt || !(b.ops.every((o) => acked.has(o.oid))
    || (!files.has(b.file.replace(/^ops\//, '')) && at >= b.sentAt))));
  return snap;
}
