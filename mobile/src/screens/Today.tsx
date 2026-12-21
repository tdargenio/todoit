import { Feather, MaterialCommunityIcons } from '@expo/vector-icons';
import { LinearGradient } from 'expo-linear-gradient';
import React, { useContext } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { CaptureCtx } from '../Capture';
import { ago, greeting, iso, longDate, parseLocal } from '../dates';
import { Nudge } from '../Nudge';
import { inFilter, useStore } from '../store';
import { C, F } from '../theme';
import { TaskRow } from '../TaskRow';
import { Body, Chip, Eyebrow, Glass, Serif, habitIcon, tap } from '../ui';

export function FilterChips() {
  const { filter, setFilter } = useStore();
  return (
    <View style={{ flexDirection: 'row', gap: 8, marginBottom: 16 }}>
      <Chip label="Personal" icon="home" on={filter === 'personal'} onPress={() => setFilter('personal')} />
      <Chip label="All" on={filter === 'all'} onPress={() => setFilter('all')} />
      <Chip label="Work" icon="briefcase" on={filter === 'work'} onPress={() => setFilter('work')} />
    </View>
  );
}

export function Stale() {
  const { snap, error, waiting, lastSync } = useStore();
  if (!snap) return null;
  // eslint-disable-next-line react-hooks/purity -- 'how old is this' is meant to be read at render time
  const old = (Date.now() - parseLocal(snap.generated_at).getTime()) / 3600000 > 12;
  const msg = error || (old ? `Last update from ${snap.computer} was ${ago(snap.generated_at)}. Open ToDo It on your computer to refresh.` : null);
  return (
    <>
      {msg ? (
        <Glass style={{ marginBottom: 14, padding: 14 }} gold>
          <Text style={{ fontFamily: F.sans, color: C.ink, fontSize: 13.5, lineHeight: 19 }}>{msg}</Text>
        </Glass>
      ) : null}
      {!snap.premium ? (
        <Glass style={{ marginBottom: 14, padding: 14 }} gold>
          <Text style={{ fontFamily: F.sans, color: C.ink, fontSize: 13.5, lineHeight: 19 }}>
            Premium isn’t active in ToDo It on {snap.computer}. You can still see your day and check things off.
          </Text>
        </Glass>
      ) : null}
      {waiting && !error ? (
        <Text style={s.waiting}><Feather name="upload-cloud" size={12} /> {waiting} change{waiting === 1 ? '' : 's'} waiting for {snap.computer}</Text>
      ) : lastSync ? null : null}
    </>
  );
}

export function TodayScreen() {
  const { snap, filter, sync, syncing, act } = useStore();
  const insets = useSafeAreaInsets();
  const openCapture = useContext(CaptureCtx);
  if (!snap) return null;
  const today = iso(new Date());
  const day = snap.days.find((d) => d.date === today) || snap.days[0];
  const items = (day?.items || []).filter(inFilter(filter));
  const open = items.filter((i) => !i.done);
  const done = items.filter((i) => i.done);
  const timed = open.filter((i) => i.time).sort((a, b) => (a.time! < b.time! ? -1 : 1));
  const anytime = open.filter((i) => !i.time);
  const pct = items.length ? Math.round((100 * done.length) / items.length) : 0;
  const late = snap.past_due.filter(inFilter(filter)).filter((c) => !c.done);
  const work = snap.work.filter(inFilter(filter)).filter((c) => !c.done);
  const inbox = filter === 'work' ? [] : snap.inbox;
  const habits = filter === 'work' ? [] : snap.habits;
  const left = open.length;

  return (
    <ScrollView contentContainerStyle={{ paddingTop: insets.top + 18, paddingHorizontal: 20, paddingBottom: 140 }}
      refreshControl={<RefreshControl refreshing={syncing} onRefresh={sync} tintColor={C.ac} />}>
      <Eyebrow>{longDate(today)}</Eyebrow>
      <Serif style={{ fontSize: 40, lineHeight: 44, marginTop: 10 }}>{greeting()}.</Serif>
      <Serif style={{ fontSize: 40, lineHeight: 46, marginBottom: 18 }}>
        {left ? (
          <><Text style={{ color: C.ac, fontFamily: F.serifItalic }}>{left} thing{left === 1 ? '' : 's'}</Text> left today.</>
        ) : items.length ? (
          <Text style={{ color: C.gold, fontFamily: F.serifItalic }}>All done. Lovely.</Text>
        ) : (
          <Text style={{ color: C.mut, fontFamily: F.serifItalic }}>A clear day.</Text>
        )}
      </Serif>

      <FilterChips />
      <Stale />
      <Nudge />

      <Pressable onPress={() => openCapture('dump')} style={s.dumpBtn}>
        <Feather name="cloud-drizzle" size={16} color={C.gold} />
        <Text numberOfLines={1} style={s.dumpText}>Brain dump</Text>
        <Text numberOfLines={1} style={s.dumpSub}>empty your head, line by line</Text>
        <Feather name="chevron-right" size={16} color={C.dim} style={{ marginLeft: 'auto' }} />
      </Pressable>

      <Glass style={{ marginBottom: 16 }}>
        <View style={{ flexDirection: 'row', alignItems: 'flex-end', justifyContent: 'space-between' }}>
          <View>
            <Eyebrow style={{ color: C.mut }}>Today</Eyebrow>
            <Serif style={{ fontSize: 44, lineHeight: 50, marginTop: 4 }}>{pct}%</Serif>
          </View>
          <Text style={{ fontFamily: F.sans, color: C.mut, fontSize: 13.5, marginBottom: 10 }}>
            {done.length} of {items.length} complete
          </Text>
        </View>
        <View style={s.track}>
          <LinearGradient colors={['#00BCD4', '#26F0FF']} start={{ x: 0, y: 0 }} end={{ x: 1, y: 0 }}
            style={[s.fill, { width: `${Math.max(pct, items.length ? 3 : 0)}%` }]} />
        </View>
      </Glass>

      {late.length ? (
        <Section title="Past due" icon="alert-triangle" color={C.red}>
          {late.map((c) => (
            <Card key={`${c.id}|${c.occ}`} title={c.title} sub={c.due ? `Was due ${c.due}` : ''} color={C.red}
              onDone={() => act({ op: 'complete', id: c.id, occ: c.occ, done: true })} />
          ))}
        </Section>
      ) : null}

      {timed.length ? (
        <Section title="On the clock" icon="clock">{timed.map((i) => <TaskRow key={`${i.id}|${i.occ}`} it={i} />)}</Section>
      ) : null}
      {anytime.length ? (
        <Section title="Anytime today" icon="sun">{anytime.map((i) => <TaskRow key={`${i.id}|${i.occ}`} it={i} />)}</Section>
      ) : null}

      {work.length ? (
        <Section title="Working on" icon="tool">
          {work.map((c) => (
            <Card key={`${c.id}|${c.occ}`} title={c.title}
              sub={[c.next_step ? `Next: ${c.next_step}` : null, c.steps_total ? `${c.steps_done}/${c.steps_total} steps` : null, c.due ? `due ${c.due}` : null].filter(Boolean).join('  ·  ')}
              onDone={() => act({ op: 'complete', id: c.id, occ: c.occ, done: true })} />
          ))}
        </Section>
      ) : null}

      {habits.length ? (
        <Section title="Habits" icon="activity">
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 10, paddingTop: 4 }}>
            {habits.map((h) => (
              <Pressable key={h.id} onPress={() => { tap(); act({ op: 'habit', id: h.id, date: today, on: !h.done_today }); }}
                style={[s.habit, h.done_today && s.habitOn]}>
                <MaterialCommunityIcons name={habitIcon(h.icon)} size={18} color={h.done_today ? '#00151F' : C.ac} />
                <Text style={[s.habitText, h.done_today && { color: '#00151F' }]} numberOfLines={1}>{h.name}</Text>
              </Pressable>
            ))}
          </View>
        </Section>
      ) : null}

      {inbox.length ? (
        <Section title="Not planned yet" icon="inbox">
          {inbox.map((e) => (
            <View key={e.id} style={s.inboxRow}>
              <Body style={{ flex: 1 }} numberOfLines={2}>{e.title}</Body>
              {e.suggestion.date ? (
                <Pressable onPress={() => { tap(); act({ op: 'accept', id: e.id }); }} style={s.sugg}>
                  <Feather name="calendar" size={13} color={C.ac} />
                  <Text style={s.suggText}>{e.suggestion.label}</Text>
                </Pressable>
              ) : null}
            </View>
          ))}
        </Section>
      ) : null}

      {done.length ? (
        <Section title={`Done · ${done.length}`} icon="check-circle" color={C.green}>
          {done.map((i) => <TaskRow key={`${i.id}|${i.occ}`} it={i} />)}
        </Section>
      ) : null}

      <Text style={s.foot}>From {snap.computer} · updated {ago(snap.generated_at)} · hold a task for more</Text>
    </ScrollView>
  );
}

export function Section({ title, icon, color, children }: { title: string; icon: keyof typeof Feather.glyphMap; color?: string; children: React.ReactNode }) {
  return (
    <Glass style={{ marginBottom: 16, paddingVertical: 14 }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', marginBottom: 4 }}>
        <Feather name={icon} size={14} color={color || C.ac} style={{ marginRight: 8 }} />
        <Eyebrow style={{ color: color || C.ac, fontSize: 11 }}>{title}</Eyebrow>
      </View>
      {children}
    </Glass>
  );
}

function Card({ title, sub, onDone, color }: { title: string; sub?: string; onDone: () => void; color?: string }) {
  return (
    <View style={s.inboxRow}>
      <View style={{ flex: 1 }}>
        <Body numberOfLines={2} style={color ? { color } : undefined}>{title}</Body>
        {sub ? <Text style={{ fontFamily: F.sans, color: C.mut, fontSize: 12.5, marginTop: 3 }} numberOfLines={1}>{sub}</Text> : null}
      </View>
      <Pressable onPress={() => { tap(); onDone(); }} style={s.sugg}>
        <Feather name="check" size={13} color={C.ac} />
        <Text style={s.suggText}>Done</Text>
      </Pressable>
    </View>
  );
}

const s = StyleSheet.create({
  track: { height: 8, borderRadius: 4, backgroundColor: 'rgba(255,255,255,0.06)', marginTop: 12, overflow: 'hidden' },
  fill: { height: 8, borderRadius: 4 },
  habit: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 12, height: 40, borderRadius: 14,
    borderWidth: 1, borderColor: C.line2, backgroundColor: 'rgba(0,229,255,0.05)', maxWidth: '100%' },
  habitOn: { backgroundColor: C.ac, borderColor: C.ac },
  habitText: { fontFamily: F.sansMed, color: C.ink, fontSize: 13.5, flexShrink: 1 },
  inboxRow: { flexDirection: 'row', alignItems: 'center', paddingVertical: 12, gap: 10 },
  sugg: { flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 12, height: 34, borderRadius: 12,
    borderWidth: 1, borderColor: 'rgba(0,229,255,0.35)', backgroundColor: 'rgba(0,229,255,0.07)' },
  suggText: { fontFamily: F.sansMed, color: C.ac, fontSize: 13 },
  waiting: { fontFamily: F.sans, color: C.mut, fontSize: 12.5, marginBottom: 12 },
  dumpBtn: { flexDirection: 'row', alignItems: 'center', gap: 10, height: 48, borderRadius: 16, paddingHorizontal: 16, marginBottom: 14,
    borderWidth: 1, borderColor: 'rgba(217,183,122,0.35)', backgroundColor: 'rgba(217,183,122,0.07)' },
  dumpText: { flexShrink: 0, fontFamily: F.sansBold, color: C.gold, fontSize: 14.5 },
  dumpSub: { fontFamily: F.sans, color: C.mut, fontSize: 12.5, flexShrink: 1 },
  foot: { fontFamily: F.sans, color: C.dim, fontSize: 12, textAlign: 'center', marginTop: 6 },
});
