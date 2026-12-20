// Quick add. The computer parses it with the same words the desktop understands.
import { Feather } from '@expo/vector-icons';
import React, { useState } from 'react';
import { KeyboardAvoidingView, Modal, Platform, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { useStore } from './store';
import { C, F } from './theme';
import { Button, tap } from './ui';

const IDEAS = ['call Sam tomorrow 3pm', 'pay rent every 1st at 9am', 'gym every Mon Wed Fri 6pm', 'renew passport'];

export function Capture({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { act, snap } = useStore();
  const [text, setText] = useState('');
  const add = () => {
    const t = text.trim();
    if (!t) return;
    act({ op: 'capture', text: t });
    setText('');
    onClose();
  };
  return (
    <Modal visible={open} transparent animationType="slide" onRequestClose={onClose}>
      <Pressable style={s.scrim} onPress={onClose} />
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={s.wrap}>
        <View style={s.sheet}>
          <View style={{ flexDirection: 'row', alignItems: 'center', marginBottom: 12 }}>
            <Feather name="zap" size={16} color={C.gold} />
            <Text style={s.title}>Capture anything</Text>
          </View>
          <TextInput autoFocus value={text} onChangeText={setText} onSubmitEditing={add} returnKeyType="done"
            placeholder="Type the way you talk…" placeholderTextColor={C.dim} style={s.input} multiline={false} />
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 12 }}>
            {IDEAS.map((i) => (
              <Pressable key={i} onPress={() => { tap(); setText(i); }} style={s.idea}>
                <Text style={s.ideaText}>“{i}”</Text>
              </Pressable>
            ))}
          </View>
          <Text style={s.hint}>Dates, times and repeats are understood. Things without a day go to Today. It reaches {snap?.computer || 'your computer'} on its next sync.</Text>
          <Button label="Add" icon="plus" onPress={add} disabled={!text.trim()} style={{ marginTop: 16 }} />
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
  idea: { paddingHorizontal: 12, height: 32, borderRadius: 16, borderWidth: 1, borderColor: C.line, justifyContent: 'center' },
  ideaText: { fontFamily: F.sans, color: C.mut, fontSize: 12.5 },
  hint: { fontFamily: F.sans, color: C.dim, fontSize: 12, marginTop: 14, lineHeight: 17 },
});
