// Sign in with Microsoft (free personal, work or school accounts) and keep the sign-in on the
// phone (Keychain / Android Keystore through expo-secure-store). Same Entra app as the desktop,
// so both land in the same OneDrive app folder. Asks only for ToDo It's own folder.
import * as AuthSession from 'expo-auth-session';
import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';

export const CLIENT_ID = '9daecf3d-628a-43e2-8263-28cc6b887e49'; // Entra app "ToDo It" (public client id)
export const SCOPES = ['Files.ReadWrite.AppFolder', 'User.Read', 'offline_access', 'openid', 'profile'];
export const discovery: AuthSession.DiscoveryDocument = {
  authorizationEndpoint: 'https://login.microsoftonline.com/common/oauth2/v2.0/authorize',
  tokenEndpoint: 'https://login.microsoftonline.com/common/oauth2/v2.0/token',
};
// Registered in Entra under "Mobile and desktop applications".
export const redirectUri = AuthSession.makeRedirectUri({ scheme: 'com.tdargenio.todoit', path: 'auth' });

const KEY = 'todoit.ms';

interface Saved {
  refresh: string;
  access?: string;
  expires?: number; // ms since epoch
  account?: string;
}

const store = {
  get: (k: string) => (Platform.OS === 'web' ? AsyncStorage.getItem(k) : SecureStore.getItemAsync(k)),
  set: (k: string, v: string) => (Platform.OS === 'web' ? AsyncStorage.setItem(k, v) : SecureStore.setItemAsync(k, v)),
  del: (k: string) => (Platform.OS === 'web' ? AsyncStorage.removeItem(k) : SecureStore.deleteItemAsync(k)),
};

async function load(): Promise<Saved | null> {
  const raw = await store.get(KEY);
  try {
    return raw ? (JSON.parse(raw) as Saved) : null;
  } catch {
    return null;
  }
}

function accountOf(idToken?: string): string | undefined {
  if (!idToken) return undefined;
  try {
    const part = idToken.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
    const json = JSON.parse(globalThis.atob ? globalThis.atob(part) : '');
    return json.preferred_username || json.email;
  } catch {
    return undefined;
  }
}

/** After the sign-in page returns a code: swap it for tokens and keep them. */
export async function finishSignIn(code: string, verifier: string): Promise<string | undefined> {
  const t = await AuthSession.exchangeCodeAsync(
    { clientId: CLIENT_ID, code, redirectUri, scopes: SCOPES, extraParams: { code_verifier: verifier } },
    discovery,
  );
  const account = accountOf(t.idToken);
  await store.set(KEY, JSON.stringify({
    refresh: t.refreshToken ?? '', access: t.accessToken,
    expires: Date.now() + (t.expiresIn ?? 3600) * 1000, account,
  } satisfies Saved));
  return account;
}

export async function signedInAccount(): Promise<string | null> {
  const s = await load();
  return s?.refresh ? s.account || 'your Microsoft account' : null;
}

/** A fresh access token, refreshing quietly when needed. Throws when signed out. */
export async function accessToken(): Promise<string> {
  const s = await load();
  if (!s?.refresh) throw new Error('signed out');
  if (s.access && s.expires && s.expires - Date.now() > 120_000) return s.access;
  const t = await AuthSession.refreshAsync({ clientId: CLIENT_ID, refreshToken: s.refresh, scopes: SCOPES }, discovery);
  await store.set(KEY, JSON.stringify({
    refresh: t.refreshToken || s.refresh, access: t.accessToken,
    expires: Date.now() + (t.expiresIn ?? 3600) * 1000, account: s.account,
  } satisfies Saved));
  return t.accessToken;
}

export async function signOut() {
  await store.del(KEY);
}
