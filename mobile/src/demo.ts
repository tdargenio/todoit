// Sample day for "Look around first" (and for App Review): no account, nothing leaves the phone.
import type { CalItem, Item, Snapshot } from './types';
import { iso, addDays } from './dates';

let n = 0;
function item(date: string, title: string, extra: Partial<Item> = {}): Item {
  n += 1;
  return {
    id: `demo${n}`, occ: null, title, date, time: null, done: false, category: 'Home', area: 'personal',
    priority: 0, overdue: false, recurring: false, rule_text: null, kind: 'flexible',
    steps_done: 0, steps_total: 0, notes: '', ...extra,
  };
}

export function demoSnapshot(): Snapshot {
  n = 0;
  const t = new Date();
  const d = (k: number) => iso(addDays(t, k));
  const days = Array.from({ length: 14 }, (_, k) => ({ date: d(k), items: [] as Item[] }));
  days[0].items = [
    item(d(0), 'Morning walk', { time: '07:30', done: true, category: 'Health', recurring: true, rule_text: 'Every day' }),
    item(d(0), 'Call Mom', { time: '12:30', category: 'People', recurring: true, rule_text: 'Every week' }),
    item(d(0), 'Pick up dry cleaning', { time: '17:00', category: 'Errand' }),
    item(d(0), 'Plan weekend trip', { category: 'Home', steps_done: 1, steps_total: 3 }),
    item(d(0), 'Quarterly report', { time: '15:00', category: 'Work', area: 'work', priority: 2 }),
  ];
  days[1].items = [
    item(d(1), 'Dentist', { time: '14:00', category: 'Health' }),
    item(d(1), 'Pay rent', { time: '09:00', category: 'Money', recurring: true, rule_text: 'Every month on the 1st' }),
  ];
  days[2].items = [item(d(2), 'Gym', { time: '18:00', category: 'Health', recurring: true, rule_text: 'Every Mon, Wed and Fri' })];
  days[3].items = [item(d(3), 'Water the plants', { category: 'Home', recurring: true, rule_text: 'Every week' })];
  days[5].items = [item(d(5), 'Birthday gift for Sam', { category: 'People', priority: 1 })];
  // the month calendar: this month and next, with a few things further out
  const first = new Date(t.getFullYear(), t.getMonth(), 1);
  const last = new Date(t.getFullYear(), t.getMonth() + 2, 0);
  const cal: Record<string, CalItem[]> = {};
  const lite = (i: Item): CalItem => ({ id: i.id, occ: i.occ, title: i.title, time: i.time, done: i.done,
    category: i.category, area: i.area, recurring: i.recurring });
  for (const day of days) if (day.items.length) cal[day.date] = day.items.map(lite);
  const later: [number, string, string | null, string][] = [
    [16, 'Haircut', '11:00', 'Home'], [20, 'Dinner with Alex', '19:30', 'People'], [24, 'Car service', '08:30', 'Errand'],
    [30, 'Pay credit card', null, 'Money'], [38, 'Flight to Denver', '07:15', 'Home'],
  ];
  for (const [k, title, time, category] of later) {
    if (k >= 14 && addDays(t, k) <= last) (cal[d(k)] ||= []).push(lite(item(d(k), title, { time, category })));
  }
  const log = (p: number) => Array.from({ length: 35 }, (_, k) => (k * 7 + p) % 10 < 7);
  return {
    v: 1,
    generated_at: new Date().toISOString().slice(0, 19),
    today: d(0),
    computer: 'Demo',
    app_version: 'demo',
    premium: true,
    days,
    work: [],
    past_due: [],
    inbox: [{ id: 'demo-in1', title: 'Renew passport', category: 'Errand', suggestion: { date: d(6), label: 'Saturday' } }],
    habits: [
      { id: 'h1', name: 'Drink water', icon: 'ti-glass', category: 'Health', streak: 4, pct30: 87, done_today: false, log: log(1) },
      { id: 'h2', name: 'Read 20 minutes', icon: 'ti-book', category: 'Learning', streak: 1, pct30: 67, done_today: true, log: log(3) },
      { id: 'h3', name: 'Walk 8k steps', icon: 'ti-run', category: 'Health', streak: 0, pct30: 57, done_today: false, log: log(5) },
    ],
    reminders: [],
    notes: {
      notebooks: [{ id: 'nb1', name: 'Ideas', color: '#FBF3D5' }, { id: 'nb2', name: 'Home', color: '#DCEBFA' }],
      pages: [
        { id: 'pg1', nb: 'nb1', title: 'Weekend trip', paper: 'Cream', updated: `${d(0)}T09:00:00`, partial: false,
          lines: [{ text: 'Book the cabin', done: true }, { text: 'Check the tent', done: false }, { text: 'Ask Sam about the stove', done: false }] },
        { id: 'pg2', nb: 'nb2', title: 'Kitchen', paper: 'Sky', updated: `${d(-2)}T18:00:00`, partial: false,
          lines: [{ text: 'Measure the shelf', done: false }, { text: 'Paint: warm white', done: false }] },
      ],
      stickies: [{ id: 'st1', text: 'Wi-Fi for guests is on the fridge', color: '#FBE38E' }],
      left_out: 0,
    },
    cal: { start: iso(first), end: iso(last), days: cal },
  };
}
