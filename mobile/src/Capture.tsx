// Quick add and brain dump. The computer parses both with the same words the desktop understands.
import { Feather } from '@expo/vector-icons';
import React, { useEffect, useRef, useState } from 'react';
import { KeyboardAvoidingView, Modal, Platform, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { dumpLines, useStore } from './store';
import { C, F } from './theme';
import { Button, Chip, tap } from './ui';

const IDEAS = ['call Sam tomorrow 3pm', 'pay rent every 1st at 9am', 'gym every Mon Wed Fri 6pm', 'renew passport'];
export type Mode = 'one' | 'dump';

/** Lets any screen open quick add (or a brain dump). */
export const CaptureCtx = React.createContext<(m: Mode) => void>(() => {});

export function Capture({ open, onClose, start = 'one' }: { open: boolean; onClose: () => void; start?: Mode }) {
  const { act, snap } = useStore();
  const [mode, setMode] = useState<Mode>(start);
  const [was, setWas] = useState({ open, start });
  if (was.open !== open || was.start !== start) {   // opening again: start in the mode asked for
    setWas({ open, start });
    if (open) setMode(start);
  }
  const [text, setText] = useState('');
  const [dump, setDump] = useState('');
  // Android only opens the keyboard once the sheet is on screen
  const input = useRef<{ focus(): void } | null>(null);
  const [shown, setShown] = useState(false);
  useEffect(() => {
    if (Platform.OS !== 'android' || !open || !shown) return;
    const t = setTimeout(() => input.current?.focus(), 60);
    return () => clearTimeout(t);
  }, [open, shown, mode]);
  const pieces = dumpLines(dump);
  const add = () => {
    if (mode === 'one') {
      const t = text.trim();
      if (!t) return;
      act({ op: 'capture', text: t });
      setText('');
    } else {
      if (!pieces.length) return;
      act({ op: 'capture', text: pieces.join('\n'), split: true });
      setDump('');
    }
    onClose();
  };
  const where = snap?.computer || 'your computer';
  return (
    <Modal visible={open} transparent animationType="slide" onRequestClose={onClose} onShow={() => setShown(true)}>
      <Pressable style={s.scrim} onPress={onClose} />
      <KeyboardAvoidingView behavior="padding" style={s.wrap}>
        <View style={s.sheet}>
          <View style={{ flexDirection: 'row', alignItems: 'center', marginBottom: 14 }}>
            <Feather name={mode === 'one' ? 'zap' : 'cloud-drizzle'} size={16} color={C.gold} />
            <Text style={s.title}>{mode === 'one' ? 'Capture' : 'Brain dump'}</Text>
            <View style={{ flex: 1 }} />
            <View style={{ flexDirection: 'row', gap: 6 }}>
              <Chip label="One task" on={mode === 'one'} onPress={() => setMode('one')} />
              <Chip label="Brain dump" on={mode === 'dump'} onPress={() => setMode('dump')} />
            </View>
          </View>

          {mode === 'one' ? (
            <>
              <TextInput ref={(el) => { input.current = el; }} autoFocus={Platform.OS !== 'android'} value={text} onChangeText={setText} onSubmitEditing={add} returnKeyType="done"
                placeholder="Type the way you talk…" placeholderTextColor={C.dim} style={s.input} />
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 12 }}>
                {IDEAS.map((i) => (
                  <Pressable key={i} onPress={() => { tap(); setText(i); }} style={s.idea}>
                    <Text style={s.ideaText}>“{i}”</Text>
                  </Pressable>
                ))}
              </View>
              <Text style={s.hint}>Dates, times and repeats are understood. Things without a day go to Today. It reaches {where} on its next sync.</Text>
            </>
          ) : (
            <>
              <TextInput ref={(el) => { input.current = el; }} autoFocus={Platform.OS !== 'android'} value={dump} onChangeText={setDump} multiline textAlignVertical="top"
                placeholder={'Empty your head, one thing per line…\ncall the bank tomorrow\nbuy stamps\nsomeday learn piano'}
                placeholderTextColor={C.dim} style={[s.input, s.dump]} />
              <Text style={s.hint}>
                {pieces.length ? `${pieces.length} item${pieces.length === 1 ? '' : 's'}. ` : ''}
                Each line becomes its own task. Lines with a day or time are planned; “someday” ones wait under Not planned yet on {where}.
              </Text>
            </>
          )}
          <Button label={mode === 'one' ? 'Add' : pieces.length > 1 ? `Add ${pieces.length} items` : 'Add'} icon="plus" onPress={add}
            disabled={mode === 'one' ? !text.trim() : !pieces.length} style={{ marginTop: 16 }} />
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

const s = StyleSheet.create({
  scrim: { ...StyleSheet.absoluteFill, backgroundColor: 'rgba(0,3,10,0.7)' },
  wrap: { flex: 1, justifyContent: 'flex-end' },
  sheet: { backgroundColor: '#061a33', borderTopLeftRadius: 26, borderTopRightRadius: 26, padding: 20, paddingBottom: 34,
    borderWidth: 1, borderColor: C.line },
  title: { fontFamily: F.sansMed, color: C.gold, fontSize: 12, letterSpacing: 2.2, textTransform: 'uppercase', marginLeft: 8 },
  input: { height: 56, borderRadius: 16, borderWidth: 1, borderColor: 'rgba(0,229,255,0.35)', color: C.ink, fontSize: 18,
    paddingHorizontal: 16, fontFamily: F.sans, backgroundColor: 'rgba(0,229,255,0.04)' },
  dump: { height: 200, paddingTop: 14, fontSize: 16.5, lineHeight: 24 },
  idea: { paddingHorizontal: 12, height: 32, borderRadius: 16, borderWidth: 1, borderColor: C.line, justifyContent: 'center' },
  ideaText: { fontFamily: F.sans, color: C.mut, fontSize: 12.5 },
  hint: { fontFamily: F.sans, color: C.dim, fontSize: 12, marginTop: 14, lineHeight: 17 },
});
