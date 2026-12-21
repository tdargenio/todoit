// What to say and when, worked out from the snapshot. No phone APIs here.
import { addDays, iso, parseLocal, time12 } from './dates';
import type { Prefs } from './engine';
import type { Filter, Item, Snapshot } from './types';

export interface TaskRef { id: string; occ: string | null; title: string }
export interface Job { at: Date; title: string; body: string; task?: TaskRef }
export interface Snooze extends TaskRef { at: number }

const DAYS = 7; // summaries are planned a week ahead, and again on every sync
const MAX = 60; // iOS keeps at most 64
const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const names = (list: Item[]) => list.slice(0, 3).map((i) => (i.time ? `${time12(i.time)} ${i.title}` : i.title)).join(' · ');

const byTime = (a: Item, b: Item) => (a.time || '99').localeCompare(b.time || '99');

export const inArea = (f: Filter) => (x: { area?: string }) => f === 'all' || (x.area || 'personal') === f;

export function plan(s: Snapshot, prefs: Prefs, filter: Filter, snoozes: Snooze[], now = new Date()): Job[] {
  const jobs: Job[] = [];
  const at = (day: Date, hm: string) => {
    const [h, m] = hm.split(':').map(Number);
    return new Date(day.getFullYear(), day.getMonth(), day.getDate(), h, m);
  };
  for (let k = 0; k < DAYS; k++) {
    const day = addDays(now, k);
    const open = (s.days.find((d) => d.date === iso(day))?.items || []).filter((i) => !i.done).filter(inArea(filter)).sort(byTime);
    if (prefs.morning && open.length) {
      jobs.push({ at: at(day, prefs.morningAt), title: `${count(open.length, 'thing', 'things')} today`, body: names(open) });
    }
    const fresh = s.today === iso(now) && k === 0;
    const habits = filter === 'work' ? [] : s.habits.filter((h) => !(fresh && h.done_today));
    if (prefs.evening && (open.length || habits.length)) {
      const h = habits.length ? `${count(habits.length, 'habit', 'habits')} to check off` : '';
      jobs.push({
        at: at(day, prefs.eveningAt),
        title: open.length ? `${count(open.length, 'thing', 'things')} still open today` : 'Before the day ends',
        body: [open.length ? names(open) : '', h].filter(Boolean).join(' · '),
      });
    }
  }
  const done = new Set(s.days.flatMap((d) => d.items).filter((i) => i.done).map((i) => `${i.id}|${i.occ ?? ''}`));
  const over = (t: { id?: string; occ?: string | null }) => done.has(`${t.id}|${t.occ ?? ''}`);
  if (prefs.reminders) {
    for (const r of s.reminders) {
      if (over(r)) continue;
      jobs.push({ at: parseLocal(r.at), title: r.title, body: r.body,
        task: r.id ? { id: r.id, occ: r.occ ?? null, title: r.title } : undefined });
    }
  }
  for (const z of snoozes) {
    if (over(z)) continue;
    jobs.push({ at: new Date(z.at), title: z.title, body: 'You asked to be reminded again',
      task: { id: z.id, occ: z.occ, title: z.title } });
  }
  return jobs.filter((j) => j.at.getTime() > now.getTime())
    .sort((a, b) => a.at.getTime() - b.at.getTime()).slice(0, MAX);
}

// ---------------------------------------------------------------- the widget
export interface GlanceItem { title: string; time: string; gold: boolean }
export interface GlanceDay {
  date: string;
  weekday: number; // 0 is Sunday
  label: string;   // "December 20"
  open: number;
  total: number;
  face: string;    // the picture in the cell: a number, or a check mark
  arc: number;     // how much of the cell's edge is lit, 0 to 12
  habits: boolean[];
  items: GlanceItem[];
}
export interface GlanceProps { days: GlanceDay[]; art?: string }

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
  'November', 'December'];
const BEADS = 8; // habits shown on the widget

/** The next week for the widget, so it's right after midnight even if the phone hasn't synced yet. */
export function glance(s: Snapshot | null, filter: Filter, now = new Date()): GlanceProps {
  if (!s) return { days: [] };
  const today = iso(now);
  return {
    days: s.days.filter((d) => d.date >= today).slice(0, DAYS).map((d) => {
      const all = d.items.filter(inArea(filter));
      const open = all.filter((i) => !i.done).sort(byTime);
      const day = parseLocal(d.date);
      return {
        date: d.date, weekday: day.getDay(), label: `${MONTHS[day.getMonth()]} ${day.getDate()}`,
        open: open.length, total: all.length,
        face: open.length ? `w_n${Math.min(open.length, 31)}` : all.length ? 'w_done' : 'w_clear',
        arc: !all.length ? 0 : open.length ? Math.min(11, Math.ceil((12 * (all.length - open.length)) / all.length)) : 12,
        habits: filter === 'work' ? []
          : s.habits.map((h) => d.date === s.today && h.done_today).sort((a, b) => Number(b) - Number(a)).slice(0, BEADS),
        items: open.slice(0, 6).map((i) => ({ title: i.title, time: time12(i.time), gold: i.priority > 0 })),
      };
    }),
  };
}
