import { Feather } from '@expo/vector-icons';
import React from 'react';
import { Alert, Linking, Platform, Pressable, ScrollView, StyleSheet, Switch, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { ago } from '../dates';
import { askPermission } from '../notify';
import { WIDGET_HOW } from '../Nudge';
import { useStore } from '../store';
import { C, F } from '../theme';
import { Button, Chip, Eyebrow, Glass, Serif } from '../ui';

const PRIVACY = 'https://claude.ai/artifact/CyMsusiV5uMuJEngi8Cihf';

export function SettingsScreen() {
  const { mode, account, snap, lastSync, sync, syncing, disconnect, prefs, setPrefs, republish, error } = useStore();
  const insets = useSafeAreaInsets();
  const where = mode === 'onedrive' ? `OneDrive · ${account || ''}` : mode === 'demo' ? 'Demo (nothing is saved anywhere)' : 'Computer preview';
  const signOut = () => {
    const go = () => disconnect();
    if (Platform.OS === 'web') return go();
    Alert.alert(mode === 'demo' ? 'Leave the demo?' : 'Sign out?', 'Nothing on your computer changes.', [
      { text: 'Cancel', style: 'cancel' }, { text: mode === 'demo' ? 'Leave' : 'Sign out', style: 'destructive', onPress: go },
    ]);
  };
  const toggle = async (k: 'morning' | 'evening' | 'reminders', v: boolean) => {
    if (v && !(await askPermission()) && Platform.OS !== 'web') {
      Alert.alert('Notifications are off', 'Allow notifications for ToDo It in your phone’s Settings.');
      return;
    }
    setPrefs({ [k]: v });
    republish();
  };
  return (
    <ScrollView contentContainerStyle={{ paddingTop: insets.top + 18, paddingHorizontal: 20, paddingBottom: 140 }}>
      <Eyebrow>Settings</Eyebrow>
      <Serif style={{ fontSize: 40, lineHeight: 46, marginTop: 10, marginBottom: 18 }}>Your phone.</Serif>

      <Glass style={{ marginBottom: 16 }}>
        <Eyebrow style={{ color: C.ac, fontSize: 11 }}>Sync</Eyebrow>
        <Text style={s.big}>{snap ? `With ${snap.computer}` : 'Waiting for your computer'}</Text>
        <Text style={s.mut}>{where}</Text>
        <Text style={s.mut}>Checked {ago(lastSync)}{snap ? ` · computer updated ${ago(snap.generated_at)}` : ''}</Text>
        {error ? <Text style={[s.mut, { color: C.gold }]}>{error}</Text> : null}
        {!snap && mode === 'onedrive' ? (
          <Text style={[s.mut, { color: C.ink }]}>On your computer, open ToDo It → Settings → Your phone → Turn on phone sync, with this same Microsoft account.</Text>
        ) : null}
        <View style={{ flexDirection: 'row', gap: 10, marginTop: 14 }}>
          <Button label={syncing ? 'Syncing…' : 'Sync now'} icon="refresh-cw" onPress={sync} style={{ flex: 1 }} disabled={syncing} />
          <Button label={mode === 'demo' ? 'Leave demo' : 'Sign out'} kind="ghost" onPress={signOut} style={{ flex: 1 }} />
        </View>
      </Glass>

      <Glass style={{ marginBottom: 16 }}>
        <Eyebrow style={{ color: C.ac, fontSize: 11 }}>Notifications</Eyebrow>
        <Row label="Morning summary" sub="What’s on today, each morning" value={prefs.morning} onChange={(v) => toggle('morning', v)} />
        {prefs.morning ? (
          <View style={{ flexDirection: 'row', gap: 8, marginTop: 4, marginBottom: 6, flexWrap: 'wrap' }}>
            {['06:30', '07:00', '08:00', '09:00'].map((t) => (
              <Chip key={t} label={t.replace(/^0/, '').replace(':00', '') + (t < '12' ? ' am' : ' pm')} on={prefs.morningAt === t}
                onPress={() => setPrefs({ morningAt: t })} />
            ))}
          </View>
        ) : null}
        <Row label="Evening check-in" sub="Only if something is still open" value={prefs.evening} onChange={(v) => toggle('evening', v)} />
        {prefs.evening ? (
          <View style={{ flexDirection: 'row', gap: 8, marginTop: 4, marginBottom: 6, flexWrap: 'wrap' }}>
            {['18:00', '19:00', '20:00', '21:00'].map((t) => (
              <Chip key={t} label={`${Number(t.slice(0, 2)) - 12} pm`} on={prefs.eveningAt === t} onPress={() => setPrefs({ eveningAt: t })} />
            ))}
          </View>
        ) : null}
        <Row label="Task reminders" sub="The reminders you set, with Done and In 1 hour" value={prefs.reminders} onChange={(v) => toggle('reminders', v)} />
      </Glass>

      <Glass style={{ marginBottom: 16 }}>
        <Eyebrow style={{ color: C.ac, fontSize: 11 }}>Home screen widget</Eyebrow>
        <Text style={[s.mut, { color: C.ink }]}>{WIDGET_HOW}</Text>
        <Text style={s.mut}>The widget and the daily notifications show the same tasks as Today: Personal, All or Work.</Text>
      </Glass>

      <Glass style={{ marginBottom: 16 }}>
        <Eyebrow style={{ color: C.ac, fontSize: 11 }}>Privacy</Eyebrow>
        <Text style={[s.mut, { color: C.ink }]}>Your tasks and notes stay on your computer and in your own {mode === 'onedrive' ? 'OneDrive' : 'cloud'}. ToDo It has no servers and never sees them.</Text>
        <Pressable onPress={() => Linking.openURL(PRIVACY)} style={{ flexDirection: 'row', alignItems: 'center', marginTop: 10 }}>
          <Feather name="shield" size={14} color={C.ac} />
          <Text style={{ fontFamily: F.sansMed, color: C.ac, marginLeft: 8 }}>Privacy policy and support</Text>
        </Pressable>
      </Glass>
    </ScrollView>
  );
}

function Row({ label, sub, value, onChange }: { label: string; sub: string; value: boolean; onChange: (v: boolean) => void }) {
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', paddingVertical: 10 }}>
      <View style={{ flex: 1 }}>
        <Text style={{ fontFamily: F.sansMed, color: C.ink, fontSize: 15 }}>{label}</Text>
        <Text style={{ fontFamily: F.sans, color: C.mut, fontSize: 12.5, marginTop: 2 }}>{sub}</Text>
      </View>
      <Switch value={value} onValueChange={onChange} trackColor={{ true: C.ac2, false: 'rgba(255,255,255,0.15)' }} thumbColor="#fff" />
    </View>
  );
}

const s = StyleSheet.create({
  big: { fontFamily: F.serif, color: C.ink, fontSize: 26, marginTop: 6 },
  mut: { fontFamily: F.sans, color: C.mut, fontSize: 13, marginTop: 6, lineHeight: 18 },
});
