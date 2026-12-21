// Shown once on Today: the two things that make ToDo It come to you instead of the other way round.
import { Feather } from '@expo/vector-icons';
import AsyncStorage from '@react-native-async-storage/async-storage';
import React, { useEffect, useState } from 'react';
import { Platform, Pressable, Text, View } from 'react-native';

import { K } from './engine';
import { allowed, askPermission } from './notify';
import { useStore } from './store';
import { C, F } from './theme';
import { Button, Eyebrow, Glass, tap } from './ui';

export const WIDGET_HOW = Platform.OS === 'ios'
  ? 'Hold an empty spot on your home screen, tap Edit, Add Widget, then search for ToDo It. It fits on the Lock Screen too.'
  : 'Hold an empty spot on your home screen, tap Widgets, then find ToDo It.';

export function Nudge() {
  const { republish } = useStore();
  const [show, setShow] = useState(false);
  const [on, setOn] = useState(false);
  useEffect(() => {
    if (Platform.OS === 'web') return;
    Promise.all([AsyncStorage.getItem(K.nudge), allowed()]).then(([seen, ok]) => { setShow(!seen); setOn(ok); });
  }, []);
  if (!show) return null;
  const close = () => { tap(); setShow(false); AsyncStorage.setItem(K.nudge, '1'); };
  const turnOn = async () => { if (await askPermission()) { setOn(true); republish(); } };
  return (
    <Glass gold style={{ marginBottom: 16 }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
        <Eyebrow>So you don’t have to remember</Eyebrow>
        <Pressable onPress={close} hitSlop={12} accessibilityLabel="Hide this"><Feather name="x" size={17} color={C.mut} /></Pressable>
      </View>
      {on ? null : (
        <>
          <Text style={{ fontFamily: F.sans, color: C.ink, fontSize: 14, lineHeight: 20, marginTop: 10 }}>
            Get your day each morning, your reminders on time, and a nudge at 8 pm if something’s still open.
          </Text>
          <Button label="Turn on notifications" icon="bell" onPress={turnOn} style={{ marginTop: 12 }} />
        </>
      )}
      <Text style={{ fontFamily: F.sansBold, color: C.ink, fontSize: 14, marginTop: 14 }}>See today on your home screen</Text>
      <Text style={{ fontFamily: F.sans, color: C.mut, fontSize: 13, lineHeight: 19, marginTop: 4 }}>{WIDGET_HOW}</Text>
    </Glass>
  );
}
