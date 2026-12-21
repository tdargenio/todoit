import { Caveat_500Medium } from '@expo-google-fonts/caveat';
import { CormorantGaramond_500Medium, CormorantGaramond_500Medium_Italic, CormorantGaramond_600SemiBold } from '@expo-google-fonts/cormorant-garamond';
import { Inter_400Regular, Inter_500Medium, Inter_600SemiBold } from '@expo-google-fonts/inter';
import { Feather } from '@expo/vector-icons';
import { BlurView } from 'expo-blur';
import { useFonts } from 'expo-font';
import { LinearGradient } from 'expo-linear-gradient';
import { StatusBar } from 'expo-status-bar';
import React, { useEffect, useState } from 'react';
import { ActivityIndicator, Linking, Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { SafeAreaProvider, useSafeAreaInsets } from 'react-native-safe-area-context';

import { startBackground } from './src/background';
import { Capture, CaptureCtx, Mode as CaptureMode } from './src/Capture';
import { CalendarScreen } from './src/screens/Calendar';
import { ConnectScreen } from './src/screens/Connect';
import { HabitsScreen } from './src/screens/Habits';
import { NotesScreen } from './src/screens/Notes';
import { SettingsScreen } from './src/screens/Settings';
import { TodayScreen } from './src/screens/Today';
import { WeekScreen } from './src/screens/Week';
import { StoreProvider, useStore } from './src/store';
import { C, F } from './src/theme';
import { Backdrop, Glass, Serif, tap } from './src/ui';

type Tab = 'today' | 'week' | 'calendar' | 'habits' | 'notes' | 'settings';
const TABS: { key: Tab; label: string; icon: keyof typeof Feather.glyphMap }[] = [
  { key: 'today', label: 'Today', icon: 'sun' },
  { key: 'week', label: 'Week', icon: 'columns' },
  { key: 'calendar', label: 'Calendar', icon: 'calendar' },
  { key: 'habits', label: 'Habits', icon: 'activity' },
];

function Shell() {
  const { ready, mode, snap, syncing, error } = useStore();
  const [tab, setTab] = useState<Tab>('today');
  const [capture, setCapture] = useState(false);
  const [capMode, setCapMode] = useState<CaptureMode>('one');
  const openCapture = (m: CaptureMode) => { tap(); setCapMode(m); setCapture(true); };
  const insets = useSafeAreaInsets();

  // opened from the widget: today, or straight to quick add
  useEffect(() => {
    const go = (url?: string | null) => {
      if (/:\/\/add\b/.test(url || '')) { setTab('today'); setCapMode('one'); setCapture(true); }
      else if (/:\/\/today\b/.test(url || '')) setTab('today');
    };
    Linking.getInitialURL().then(go).catch(() => {});
    const sub = Linking.addEventListener('url', (e) => go(e.url));
    return () => sub.remove();
  }, []);
  const connected = ready && mode !== 'none';
  useEffect(() => { if (connected) startBackground(); }, [connected]);

  if (!ready) return <ActivityIndicator color={C.ac} style={{ flex: 1 }} />;
  if (mode === 'none') return <ConnectScreen />;
  if (!snap) {
    return (
      <View style={{ flex: 1, justifyContent: 'center', padding: 24 }}>
        {tab === 'settings' ? <SettingsScreen /> : (
          <Glass>
            <Serif style={{ fontSize: 30 }}>Looking for your computer…</Serif>
            <Text style={s.wait}>
              {error || 'On your computer, open ToDo It → Settings → Your phone → Turn on phone sync, with the same Microsoft account. Your day shows up here a moment later.'}
            </Text>
            {syncing ? <ActivityIndicator color={C.ac} style={{ marginTop: 16, alignSelf: 'flex-start' }} /> : null}
            <Pressable onPress={() => setTab('settings')}><Text style={[s.wait, { color: C.ac }]}>Settings</Text></Pressable>
          </Glass>
        )}
      </View>
    );
  }

  const tabs1 = TABS.slice(0, 2);
  const tabs2 = TABS.slice(2);
  const TabBtn = ({ t }: { t: (typeof TABS)[number] }) => (
    <Pressable onPress={() => { tap(); setTab(t.key); }} style={s.tab} hitSlop={6}>
      <Feather name={t.icon} size={21} color={tab === t.key ? C.ac : C.dim} />
      <Text style={[s.tabText, tab === t.key && { color: C.ac }]}>{t.label}</Text>
    </Pressable>
  );
  return (
    <CaptureCtx.Provider value={openCapture}>
    <View style={{ flex: 1 }}>
      {tab === 'today' ? <TodayScreen /> : tab === 'week' ? <WeekScreen /> : tab === 'calendar' ? <CalendarScreen />
        : tab === 'habits' ? <HabitsScreen /> : tab === 'notes' ? <NotesScreen /> : <SettingsScreen />}
      <Pressable onPress={() => { tap(); setTab(tab === 'notes' ? 'today' : 'notes'); }} hitSlop={6}
        accessibilityLabel={tab === 'notes' ? 'Close notes' : 'Notes'} style={[s.gear, { top: insets.top + 12, right: 64 }]}>
        <Feather name={tab === 'notes' ? 'x' : 'book-open'} size={18} color={tab === 'notes' ? C.ac : C.gold} />
      </Pressable>
      <Pressable onPress={() => { tap(); setTab(tab === 'settings' ? 'today' : 'settings'); }} hitSlop={8}
        accessibilityLabel={tab === 'settings' ? 'Close settings' : 'Settings'} style={[s.gear, { top: insets.top + 12 }]}>
        <Feather name={tab === 'settings' ? 'x' : 'settings'} size={19} color={tab === 'settings' ? C.ac : C.mut} />
      </Pressable>
      <View style={[s.bar, { paddingBottom: Math.max(insets.bottom, 12) }]}>
        {Platform.OS === 'ios' ? <BlurView intensity={40} tint="dark" style={StyleSheet.absoluteFill} /> : null}
        <LinearGradient colors={['rgba(3,16,34,0.82)', 'rgba(0,5,15,0.96)']} style={StyleSheet.absoluteFill} />
        {tabs1.map((t) => <TabBtn key={t.key} t={t} />)}
        <Pressable onPress={() => openCapture('one')} onLongPress={() => openCapture('dump')} style={s.plus} accessibilityLabel="Add a task">
          <LinearGradient colors={['#26F0FF', '#00A9C9']} style={[StyleSheet.absoluteFill, { borderRadius: 28 }]} />
          <Feather name="plus" size={28} color="#00151F" />
        </Pressable>
        {tabs2.map((t) => <TabBtn key={t.key} t={t} />)}
      </View>
      <Capture open={capture} start={capMode} onClose={() => setCapture(false)} />
    </View>
    </CaptureCtx.Provider>
  );
}

export default function App() {
  const [loaded] = useFonts({
    CormorantGaramond_500Medium, CormorantGaramond_500Medium_Italic, CormorantGaramond_600SemiBold,
    Inter_400Regular, Inter_500Medium, Inter_600SemiBold, Caveat_500Medium,
  });
  return (
    <SafeAreaProvider>
      <View style={{ flex: 1, backgroundColor: C.bg }}>
        <StatusBar style="light" />
        <Backdrop />
        {loaded ? (
          <StoreProvider><Shell /></StoreProvider>
        ) : (
          <ActivityIndicator color={C.ac} style={{ flex: 1 }} />
        )}
      </View>
    </SafeAreaProvider>
  );
}

const s = StyleSheet.create({
  bar: { position: 'absolute', left: 0, right: 0, bottom: 0, flexDirection: 'row', alignItems: 'center',
    justifyContent: 'space-around', paddingTop: 10, borderTopWidth: 1, borderTopColor: C.line, overflow: 'visible' },
  tab: { alignItems: 'center', flex: 1 },
  tabText: { fontFamily: F.sansMed, fontSize: 11, color: C.dim, marginTop: 4 },
  plus: { width: 56, height: 56, borderRadius: 28, alignItems: 'center', justifyContent: 'center', marginTop: -26,
    shadowColor: C.ac, shadowOpacity: 0.55, shadowRadius: 18, shadowOffset: { width: 0, height: 6 }, elevation: 8 },
  gear: { position: 'absolute', right: 18, width: 38, height: 38, borderRadius: 19, alignItems: 'center', justifyContent: 'center',
    borderWidth: 1, borderColor: C.line, backgroundColor: 'rgba(3,16,34,0.7)' },
  wait: { fontFamily: F.sans, color: C.mut, fontSize: 14.5, lineHeight: 21, marginTop: 12 },
});
