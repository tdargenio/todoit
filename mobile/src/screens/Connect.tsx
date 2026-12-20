// First screen: sign in with Microsoft (free account is fine), or look around with sample data.
import { Feather } from '@expo/vector-icons';
import * as AuthSession from 'expo-auth-session';
import * as WebBrowser from 'expo-web-browser';
import React, { useEffect, useState } from 'react';
import { ActivityIndicator, Platform, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { CLIENT_ID, SCOPES, discovery, finishSignIn, redirectUri } from '../auth';
import { askPermission } from '../notify';
import { useStore } from '../store';
import { C, F } from '../theme';
import { Button, Glass, Serif } from '../ui';

WebBrowser.maybeCompleteAuthSession();

export function ConnectScreen() {
  const { connect } = useStore();
  const insets = useSafeAreaInsets();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [devBase, setDevBase] = useState('http://127.0.0.1:8766');
  const [request, response, prompt] = AuthSession.useAuthRequest(
    { clientId: CLIENT_ID, scopes: SCOPES, redirectUri, usePKCE: true, extraParams: { prompt: 'select_account' } },
    discovery,
  );

  useEffect(() => {
    if (!response) return;
    if (response.type !== 'success') {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- reacting to the sign-in page's answer
      setBusy(false);
      if (response.type === 'error') setErr(response.error?.message || 'Microsoft sign-in didn’t finish.');
      return;
    }
    (async () => {
      try {
        const account = await finishSignIn(response.params.code, request!.codeVerifier!);
        await askPermission();
        await connect('onedrive', { account });
      } catch (e) {
        setErr(e instanceof Error ? e.message : String(e));
        setBusy(false);
      }
    })();
  }, [response]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <ScrollView contentContainerStyle={{ paddingTop: insets.top + 50, paddingHorizontal: 24, paddingBottom: 60 }}>
      <View style={s.mark}><Feather name="check" size={30} color="#00151F" /></View>
      <Text style={s.brand}>ToDo It</Text>
      <Text style={s.tag}>SECOND BRAIN</Text>
      <Serif style={{ fontSize: 44, lineHeight: 48, marginTop: 34 }}>Your day,</Serif>
      <Serif italic style={{ fontSize: 44, lineHeight: 50, color: C.ac }}>in your pocket.</Serif>
      <View style={{ marginTop: 22, gap: 12 }}>
        {[
          ['sun', 'Today at a glance, wherever you are'],
          ['bell', 'Reminders and a morning summary on your phone'],
          ['plus-circle', 'Jot things down: “pay rent every 1st at 9am”'],
          ['activity', 'Check off habits and keep your streaks'],
        ].map(([icon, text]) => (
          <View key={text} style={{ flexDirection: 'row', alignItems: 'center' }}>
            <Feather name={icon as keyof typeof Feather.glyphMap} size={17} color={C.gold} style={{ width: 30 }} />
            <Text style={s.point}>{text}</Text>
          </View>
        ))}
      </View>

      <Button label={busy ? 'Waiting for Microsoft…' : 'Sign in with Microsoft'} icon="log-in" style={{ marginTop: 34 }}
        disabled={!request || busy} onPress={() => { setErr(null); setBusy(true); prompt().catch(() => setBusy(false)); }} />
      <Text style={s.small}>Use the same Microsoft account as ToDo It on your computer. A free account works, no Microsoft 365 needed. ToDo It only gets its own folder in your OneDrive.</Text>
      {err ? <Text style={[s.small, { color: C.gold }]}>{err}</Text> : null}

      <Button label="Look around first" kind="ghost" style={{ marginTop: 18 }} onPress={() => connect('demo')} />

      <Glass style={{ marginTop: 28, padding: 16 }}>
        <Text style={[s.small, { marginTop: 0, color: C.ink }]}>On your computer: ToDo It → Settings → <Text style={{ color: C.ac }}>Your phone</Text> → Turn on phone sync.</Text>
      </Glass>

      {__DEV__ ? (
        <View style={{ marginTop: 26 }}>
          <Text style={[s.small, { color: C.dim }]}>Developer preview: use the desktop dev server as the cloud</Text>
          <TextInput value={devBase} onChangeText={setDevBase} style={s.input} autoCapitalize="none" autoCorrect={false} />
          <Button label="Use computer preview" kind="ghost" onPress={() => connect('dev', { devBase })} />
        </View>
      ) : null}
      {busy && Platform.OS !== 'web' ? <ActivityIndicator color={C.ac} style={{ marginTop: 16 }} /> : null}
    </ScrollView>
  );
}

const s = StyleSheet.create({
  mark: { width: 64, height: 64, borderRadius: 20, backgroundColor: '#14D8F0', alignItems: 'center', justifyContent: 'center',
    shadowColor: C.ac, shadowOpacity: 0.45, shadowRadius: 22 },
  brand: { fontFamily: F.serif, color: C.ink, fontSize: 34, marginTop: 18 },
  tag: { fontFamily: F.sansMed, color: C.gold, fontSize: 11.5, letterSpacing: 3.5, marginTop: 2 },
  point: { fontFamily: F.sans, color: C.ink, fontSize: 15, flex: 1 },
  small: { fontFamily: F.sans, color: C.mut, fontSize: 12.5, lineHeight: 18, marginTop: 12, textAlign: 'left' },
  input: { height: 44, borderRadius: 12, borderWidth: 1, borderColor: C.line2, color: C.ink, paddingHorizontal: 12,
    marginVertical: 10, fontFamily: F.sans },
});
