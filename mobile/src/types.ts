// The snapshot the computer writes (todoit/core/phonesync.py: build_snapshot). Keep in step with it.
export type Area = 'personal' | 'work';

export interface Item {
  id: string;
  occ: string | null;
  title: string;
  date: string | null;
  time: string | null;
  done: boolean;
  category: string | null;
  area: Area;
  priority: number;
  overdue: boolean;
  recurring: boolean;
  rule_text: string | null;
  kind: string | null;
  steps_done: number;
  steps_total: number;
  notes: string;
  pending?: boolean; // added on the phone, not on the computer yet
}

export interface WorkCard {
  id: string;
  occ: string | null;
  title: string;
  due: string | null;
  area: Area;
  category: string | null;
  overdue: boolean;
  done: boolean;
  steps_done: number;
  steps_total: number;
  next_step: string | null;
}

export interface Habit {
  id: string;
  name: string;
  icon: string | null;
  category: string | null;
  streak: number;
  pct30: number;
  done_today: boolean;
  log: boolean[]; // oldest first, last = today
}

export interface Reminder {
  key: string;
  id?: string; // which task (older desktop versions don't send it)
  occ?: string | null;
  at: string; // local time, "2026-12-17T14:00"
  title: string;
  body: string;
  area: Area;
}

export interface Snapshot {
  v: number;
  generated_at: string;
  today: string;
  computer: string;
  app_version: string;
  premium: boolean;
  days: { date: string; items: Item[] }[];
  work: WorkCard[];
  past_due: WorkCard[];
  inbox: { id: string; title: string; category: string | null; suggestion: { date: string | null; label: string | null } }[];
  habits: Habit[];
  reminders: Reminder[];
  notes?: Notes;
  acked?: string[]; // newest actions the computer has applied
  cal?: Cal; // older desktop versions don't send it
}

export interface Line { text: string; done: boolean }

export interface Page {
  id: string;
  nb: string | null;
  title: string;
  lines: Line[];
  paper: string | null;
  updated: string;
  partial: boolean; // shortened for the phone: read-only here
  pending?: boolean;
}

export interface Notes {
  notebooks: { id: string; name: string; color: string | null }[];
  pages: Page[]; // newest first
  stickies: { id: string; text: string; color: string | null }[];
  left_out: number;
}

/** Lighter items for the month calendar: the first of this month to the end of next month. */
export interface CalItem {
  id: string;
  occ: string | null;
  title: string;
  time: string | null;
  done: boolean;
  category: string | null;
  area: Area;
  recurring: boolean;
}

export interface Cal {
  start: string;
  end: string;
  days: Record<string, CalItem[]>;
}

// What the phone sends (todoit/core/phonesync.py: _apply_one)
export interface PhoneOp {
  oid: string;        // this action's own id (the computer skips one it has applied before)
  ts: string;
  id?: string;        // the task, habit or inbox entry it acts on
  op: 'capture' | 'complete' | 'habit' | 'move' | 'accept' | 'note';
  [k: string]: unknown;
}

export interface Batch {
  file: string;       // ops/<phone>-<time>-<n>.json
  ops: PhoneOp[];
  sentAt?: string;    // uploaded at (local time)
}

export type Filter = 'personal' | 'all' | 'work';
