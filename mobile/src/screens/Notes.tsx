// Your notebooks on the phone: read, tick, edit and write pages. Paper, like on the desktop.
import { Feather } from '@expo/vector-icons';
import * as Crypto from 'expo-crypto';
import { StatusBar } from 'expo-status-bar';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AppState, KeyboardAvoidingView, Modal, Platform, Pressable, RefreshControl, ScrollView, StyleSheet, Text, TextInput, View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useStore } from '../store';
import { C, F } from '../theme';
import type { Line, Page } from '../types';
import { Button, Chip, Eyebrow, Glass, Serif, tap } from '../ui';
import { Stale } from './Today';

const PAPERS: Record<string, string> = { Cream: '#FBF3D5', Mint: '#DDF3E6', Sky: '#DCEBFA', Blush: '#F8E1E1', Linen: '#F4EFE6' };
const paperOf = (p: Page) => PAPERS[p.paper || ''] || PAPERS.Cream;
const INK = '#2b2a33';
const SAVE_AFTER = 1500;

export function NotesScreen() {
  const { snap, sync, syncing } = useStore();
  const insets = useSafeAreaInsets();
  const [nb, setNb] = useState<string | null>(null);
  const [find, setFind] = useState('');
  const [open, setOpen] = useState<Page | null>(null);
  if (!snap) return null;
  const notes = snap.notes;
  const books = notes?.notebooks || [];
  const words = find.trim().toLowerCase();
  const pages = (notes?.pages || []).filter((p) => !nb || p.nb === nb)
    .filter((p) => !words || [p.title, ...p.lines.map((l) => l.text)].join('\n').toLowerCase().includes(words));
  const add = () => setOpen({
    id: Crypto.randomUUID().replace(/-/g, ''), nb: nb || books[0]?.id || null, title: '', lines: [],
    paper: 'Cream', updated: '', partial: false,
  });
  return (
    <>
      <ScrollView keyboardShouldPersistTaps="handled"
        contentContainerStyle={{ paddingTop: insets.top + 18, paddingHorizontal: 20, paddingBottom: 140 }}
        refreshControl={<RefreshControl refreshing={syncing} onRefresh={sync} tintColor={C.ac} />}>
        <Eyebrow>Notes</Eyebrow>
        <Serif style={{ fontSize: 40, lineHeight: 46, marginTop: 10, marginBottom: 18 }}>
          Your <Text style={{ color: C.ac, fontFamily: F.serifItalic }}>notes</Text>.
        </Serif>
        {!notes ? (
          <Glass><Text style={s.empty}>Update ToDo It on {snap.computer} to see your notes here.</Text></Glass>
        ) : (
          <>
            <View style={s.find}>
              <Feather name="search" size={16} color={C.dim} />
              <TextInput value={find} onChangeText={setFind} placeholder="Search your notes" placeholderTextColor={C.dim}
                style={s.findText} accessibilityLabel="Search your notes" />
            </View>
            {books.length > 1 ? (
              <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginHorizontal: -20, marginBottom: 14 }}
                contentContainerStyle={{ gap: 8, paddingHorizontal: 20 }}>
                <Chip label="All" on={!nb} onPress={() => setNb(null)} />
                {books.map((b) => <Chip key={b.id} label={b.name} on={nb === b.id} onPress={() => setNb(b.id)} />)}
              </ScrollView>
            ) : null}
            <Stale />
            <Button label="New page" icon="edit-3" onPress={add} style={{ marginBottom: 16 }} />
            {!pages.length ? (
              <Glass><Text style={s.empty}>{words ? 'No page has those words.' : 'No pages here yet.'}</Text></Glass>
            ) : null}
            <View style={s.grid}>
              {pages.map((p) => <PageCard key={p.id} p={p} book={nb ? undefined : books.find((b) => b.id === p.nb)?.name}
                onPress={() => { tap(); setOpen(p); }} />)}
            </View>
            {notes.left_out ? <Text style={s.foot}>{notes.left_out} older pages are only on {snap.computer}.</Text> : null}
            {!nb && !words && notes.stickies.length ? (
              <>
                <Eyebrow style={{ marginTop: 14, marginBottom: 10 }}>Sticky notes</Eyebrow>
                <View style={s.grid}>
                  {notes.stickies.map((t, k) => (
                    <View key={t.id} style={[s.sticky, { backgroundColor: t.color || '#FBE38E', transform: [{ rotate: `${[-1.5, 1.2, -0.8, 1][k % 4]}deg` }] }]}>
                      <Text style={s.hand}>{t.text}</Text>
                    </View>
                  ))}
                </View>
              </>
            ) : null}
          </>
        )}
      </ScrollView>
      <Modal visible={!!open} animationType="slide" onRequestClose={() => setOpen(null)}>
        {open ? <Editor page={open} onClose={() => setOpen(null)} /> : null}
      </Modal>
    </>
  );
}

function PageCard({ p, book, onPress }: { p: Page; book?: string; onPress: () => void }) {
  const lines = p.lines.filter((l) => l.text.trim());
  return (
    <Pressable onPress={onPress} accessibilityLabel={`Open ${p.title || 'untitled page'}`}
      style={({ pressed }) => [s.card, { backgroundColor: paperOf(p), opacity: pressed ? 0.9 : 1 }]}>
      <Text numberOfLines={2} style={s.cardTitle}>{p.title || lines[0]?.text || 'Untitled'}</Text>
      {(p.title ? lines : lines.slice(1)).slice(0, 5).map((l, k) => (
        <Text key={k} numberOfLines={1} style={[s.hand, l.done && s.struck]}>{l.text}</Text>
      ))}
      <View style={{ flex: 1 }} />
      <Text numberOfLines={1} style={s.cardFoot}>{p.pending ? 'Sending…' : book || ''}</Text>
    </Pressable>
  );
}

type Row = Line & { key: number };
let keys = 0;
const row = (l: Line): Row => ({ text: l.text, done: l.done, key: ++keys });
const strip = (rows: Row[]): Line[] => rows.map(({ text, done }) => ({ text, done }));

function Editor({ page, onClose }: { page: Page; onClose: () => void }) {
  const { act, snap } = useStore();
  const insets = useSafeAreaInsets();
  const [title, setTitle] = useState(page.title);
  const [rows, setRows] = useState<Row[]>(() => (page.lines.length ? page.lines : [{ text: '', done: false }]).map(row));
  const inputs = useRef<Record<number, { focus(): void } | null>>({});
  const focus = useRef<number | null>(null);
  // what the computer had (or was last sent), so it can tell if the page changed there too
  const saved = useRef<{ title: string; lines: Line[] }>({ title: page.title, lines: page.lines });
  const now = useRef({ title, rows });
  const fresh = useRef(!page.updated);

  const save = useCallback(() => {
    if (page.partial) return;
    const t = now.current.title;
    const lines = strip(now.current.rows);
    const blank = !t.trim() && lines.every((l) => !l.text.trim());
    if (fresh.current && blank) return;                         // never written on: nothing to keep
    const was = saved.current;
    const had = was.lines.length ? was.lines : [{ text: '', done: false }];
    if (t === was.title && JSON.stringify(lines) === JSON.stringify(had)) return;
    act({ op: 'note', id: page.id, nb: page.nb, title: t, lines, paper: page.paper, ...(fresh.current ? {} : { base: was }) });
    saved.current = { title: t, lines };
    fresh.current = false;
  }, [act, page]);

  useEffect(() => {
    now.current = { title, rows };
    const t = setTimeout(save, SAVE_AFTER);
    return () => clearTimeout(t);
  }, [title, rows, save]);

  // leaving the page or the app saves straight away
  useEffect(() => {
    const sub = AppState.addEventListener('change', (st) => { if (st !== 'active') save(); });
    return () => { sub.remove(); save(); };
  }, [save]);

  useEffect(() => {
    if (focus.current == null) return;
    inputs.current[focus.current]?.focus();
    focus.current = null;
  }, [rows]);

  // Enter (or pasted lines) splits into new lines
  const type = (k: number, text: string) => {
    const parts = text.split('\n');
    const next = [...rows];
    next[k] = { ...next[k], text: parts[0] };
    if (parts.length > 1) {
      const more = parts.slice(1).map((x) => row({ text: x, done: false }));
      next.splice(k + 1, 0, ...more);
      focus.current = more[more.length - 1].key;
    }
    setRows(next);
  };
  const back = (k: number) => {
    if (rows[k].text || rows.length < 2) return false;
    focus.current = rows[Math.max(0, k - 1)].key === rows[k].key ? rows[1].key : rows[k - 1].key;
    setRows(rows.filter((_, i) => i !== k));
    return true;
  };
  const lock = page.partial;
  return (
    <KeyboardAvoidingView behavior="padding" style={{ flex: 1, backgroundColor: paperOf(page) }}>
      <StatusBar style="dark" />
      <View style={[s.bar, { paddingTop: insets.top + 10 }]}>
        <Text numberOfLines={1} style={s.barText}>{snap?.notes?.notebooks.find((b) => b.id === page.nb)?.name || 'Notes'}</Text>
        <Pressable onPress={() => { tap(); save(); onClose(); }} hitSlop={10} style={s.doneBtn}>
          <Text style={s.doneText}>Done</Text>
        </Pressable>
      </View>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ paddingHorizontal: 20, paddingBottom: insets.bottom + 80 }}>
        {lock ? <Text style={s.lock}>This page is long, so the phone shows the beginning. Edit it on {snap?.computer}.</Text> : null}
        <TextInput value={title} onChangeText={setTitle} editable={!lock} placeholder="Title" placeholderTextColor="#a39d8a"
          autoFocus={!page.updated} style={s.title} returnKeyType="next" submitBehavior="submit"
          onSubmitEditing={() => inputs.current[rows[0].key]?.focus()} />
        {rows.map((r, k) => (
          <View key={r.key} style={s.line}>
            <Pressable disabled={lock} hitSlop={8} accessibilityLabel={r.done ? 'Untick line' : 'Tick line'}
              onPress={() => { tap(); setRows(rows.map((x) => (x.key === r.key ? { ...x, done: !x.done } : x))); }}
              style={[s.box, r.done && s.boxOn]}>
              {r.done ? <Feather name="check" size={13} color="#fff" /> : null}
            </Pressable>
            <TextInput ref={(el) => { inputs.current[r.key] = el; }} value={r.text} multiline scrollEnabled={false} editable={!lock}
              rows={1} onChangeText={(t) => type(k, t)} accessibilityLabel={`Line ${k + 1}`}
              onKeyPress={(e) => { if (e.nativeEvent.key === 'Backspace' && back(k)) e.preventDefault(); }}
              style={[s.lineText, r.done && s.struck]} />
          </View>
        ))}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const web = Platform.OS === 'web' ? ({ outlineStyle: 'none' } as object) : null;
const s = StyleSheet.create({
  empty: { fontFamily: F.sans, color: C.mut, fontSize: 14.5, lineHeight: 20 },
  foot: { fontFamily: F.sans, color: C.dim, fontSize: 12, textAlign: 'center', marginTop: 12 },
  find: { flexDirection: 'row', alignItems: 'center', gap: 10, height: 46, borderRadius: 16, borderWidth: 1, borderColor: C.line,
    paddingHorizontal: 14, marginBottom: 14, backgroundColor: 'rgba(255,255,255,0.03)' },
  findText: { flex: 1, height: 44, color: C.ink, fontFamily: F.sans, fontSize: 15.5, ...web },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 12 },
  card: { width: '48%', minHeight: 170, borderRadius: 14, padding: 14, shadowColor: '#000', shadowOpacity: 0.4, shadowRadius: 14,
    shadowOffset: { width: 0, height: 8 }, elevation: 5 },
  cardTitle: { fontFamily: F.serifBold, color: INK, fontSize: 19, lineHeight: 22, marginBottom: 6 },
  cardFoot: { fontFamily: F.sansMed, color: '#7d7768', fontSize: 11, marginTop: 8 },
  hand: { fontFamily: F.hand, color: INK, fontSize: 18, lineHeight: 23 },
  struck: { textDecorationLine: 'line-through', color: '#8f8975' },
  sticky: { width: '46%', minHeight: 100, padding: 14, borderRadius: 4, shadowColor: '#000', shadowOpacity: 0.35, shadowRadius: 10,
    shadowOffset: { width: 0, height: 6 }, elevation: 4 },
  bar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 20, paddingBottom: 10 },
  barText: { fontFamily: F.sansMed, color: '#7d7768', fontSize: 13, flex: 1 },
  doneBtn: { backgroundColor: '#04182F', borderRadius: 16, paddingHorizontal: 18, height: 34, justifyContent: 'center' },
  doneText: { fontFamily: F.sansBold, color: '#E8F9FF', fontSize: 14 },
  lock: { fontFamily: F.sans, color: '#6b6250', fontSize: 13, lineHeight: 18, marginBottom: 10 },
  title: { fontFamily: F.serifBold, color: INK, fontSize: 32, paddingVertical: 8, marginBottom: 6, ...web },
  line: { flexDirection: 'row', alignItems: 'flex-start', borderBottomWidth: 1, borderBottomColor: 'rgba(60,90,140,0.16)', paddingVertical: 5 },
  box: { width: 20, height: 20, borderRadius: 6, borderWidth: 1.5, borderColor: '#a39d8a', marginRight: 12, marginTop: 7,
    alignItems: 'center', justifyContent: 'center' },
  boxOn: { backgroundColor: '#0A7F9A', borderColor: '#0A7F9A' },
  lineText: { flex: 1, fontFamily: F.hand, color: INK, fontSize: 22, lineHeight: 28, paddingTop: 2, paddingBottom: 2, minHeight: 32, ...web },
});
