import { Feather } from '@expo/vector-icons';
import React, { useState } from 'react';
import { Modal, Pressable, StyleSheet, Text, View } from 'react-native';

import { addDays, dayLabel, iso, time12 } from './dates';
import { useStore } from './store';
import { C, F } from './theme';
import type { Item } from './types';
import { Body, Check, Dot, tap } from './ui';

export function TaskRow({ it, showDay }: { it: Item; showDay?: string }) {
  const { act, snap } = useStore();
  const [menu, setMenu] = useState(false);
  const done = () => {
    if (it.id.startsWith('pending-')) return; // not on the computer yet
    act({ op: 'complete', id: it.id, occ: it.occ, done: !it.done });
  };
  const sub = [
    showDay,
    it.time ? time12(it.time) : null,
    it.rule_text,
    it.steps_total ? `${it.steps_done}/${it.steps_total} steps` : null,
    it.pending ? 'Sending to your computer…' : null,
  ].filter(Boolean).join('  ·  ');
  return (
    <>
      <Pressable onLongPress={() => { tap(); setMenu(true); }} delayLongPress={350}
        style={({ pressed }) => [s.row, pressed && { backgroundColor: 'rgba(255,255,255,0.03)' }]}>
        <Check done={it.done} onPress={done} pending={it.pending} />
        <View style={{ flex: 1, marginLeft: 14 }}>
          <View style={{ flexDirection: 'row', alignItems: 'center' }}>
            <Dot category={it.category} />
            <Body numberOfLines={2} style={[{ flex: 1 }, it.done && s.doneText, it.overdue && !it.done && { color: C.red }]}>
              {it.title}
            </Body>
            {it.priority > 0 ? <Feather name="star" size={13} color={C.gold} style={{ marginLeft: 6 }} /> : null}
          </View>
          {sub ? <Text numberOfLines={1} style={s.sub}>{sub}</Text> : null}
        </View>
        {it.recurring ? <Feather name="repeat" size={13} color={C.dim} style={{ marginLeft: 8 }} /> : null}
      </Pressable>
      <Modal visible={menu} transparent animationType="fade" onRequestClose={() => setMenu(false)}>
        <Pressable style={s.scrim} onPress={() => setMenu(false)}>
          <Pressable style={s.sheet}>
            <Text style={s.sheetTitle} numberOfLines={2}>{it.title}</Text>
            <SheetBtn icon={it.done ? 'rotate-ccw' : 'check'} label={it.done ? 'Not done' : 'Done'}
              onPress={() => { done(); setMenu(false); }} />
            {!it.pending && snap ? [1, 2, 3, 4, 5, 6].map((k) => {
              const to = iso(addDays(new Date(), k));
              if (to === it.date) return null;
              return <SheetBtn key={k} icon="calendar" label={`Move to ${dayLabel(to, snap.today)}`}
                onPress={() => { act({ op: 'move', id: it.id, occ: it.occ, to }); setMenu(false); }} />;
            }) : null}
            {it.notes ? <Text style={s.notes}>{it.notes}</Text> : null}
          </Pressable>
        </Pressable>
      </Modal>
    </>
  );
}

function SheetBtn({ icon, label, onPress }: { icon: keyof typeof Feather.glyphMap; label: string; onPress: () => void }) {
  return (
    <Pressable onPress={() => { tap(); onPress(); }} style={({ pressed }) => [s.sheetBtn, pressed && { backgroundColor: 'rgba(0,229,255,0.08)' }]}>
      <Feather name={icon} size={17} color={C.ac} style={{ width: 28 }} />
      <Text style={s.sheetBtnText}>{label}</Text>
    </Pressable>
  );
}

const s = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', paddingVertical: 13, paddingHorizontal: 4, borderRadius: 14 },
  doneText: { color: C.dim, textDecorationLine: 'line-through' },
  sub: { fontFamily: F.sans, fontSize: 12.5, color: C.mut, marginTop: 3, marginLeft: 17 },
  scrim: { flex: 1, backgroundColor: 'rgba(0,3,10,0.7)', justifyContent: 'flex-end' },
  sheet: { backgroundColor: '#061a33', borderTopLeftRadius: 26, borderTopRightRadius: 26, padding: 20, paddingBottom: 38,
    borderWidth: 1, borderColor: C.line },
  sheetTitle: { fontFamily: F.serif, fontSize: 24, color: C.ink, marginBottom: 10 },
  sheetBtn: { flexDirection: 'row', alignItems: 'center', paddingVertical: 13, paddingHorizontal: 8, borderRadius: 12 },
  sheetBtnText: { fontFamily: F.sansMed, fontSize: 15.5, color: C.ink },
  notes: { fontFamily: F.sans, fontSize: 13.5, color: C.mut, marginTop: 12, lineHeight: 19 },
});
