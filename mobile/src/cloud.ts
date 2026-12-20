// Where the snapshot and the phone's actions live. Same files and folder names as the computer
// (todoit/phonehub.py): snapshot.json written by the computer, ops/*.json written by the phone.
import { demoSnapshot } from './demo';

export interface Cloud {
  kind: 'onedrive' | 'dev' | 'demo';
  read(name: string): Promise<string | null>;
  write(name: string, text: string): Promise<void>;
  listOps(): Promise<string[]>;
}

const APPROOT = 'https://graph.microsoft.com/v1.0/me/drive/special/approot';

export class SignedOut extends Error {}

/** The ToDo It folder in the person's own OneDrive (Apps/ToDo It). */
export function oneDrive(token: () => Promise<string>): Cloud {
  async function req(method: string, url: string, body?: string) {
    const r = await fetch(url, {
      method,
      headers: { Authorization: `Bearer ${await token()}`, ...(body ? { 'Content-Type': 'application/json' } : {}) },
      body,
    });
    if (r.status === 401) throw new SignedOut('Your Microsoft sign-in expired.');
    return r;
  }
  return {
    kind: 'onedrive',
    async read(name) {
      const r = await req('GET', `${APPROOT}:/${name}:/content`);
      if (r.status === 404) return null;
      if (!r.ok) throw new Error(`OneDrive said ${r.status}`);
      return r.text();
    },
    async write(name, text) {
      const r = await req('PUT', `${APPROOT}:/${name}:/content`, text);
      if (!r.ok) throw new Error(`OneDrive said ${r.status}`);
    },
    async listOps() {
      const r = await req('GET', `${APPROOT}:/ops:/children?$select=name&$top=200`);
      if (r.status === 404) return [];
      if (!r.ok) throw new Error(`OneDrive said ${r.status}`);
      const j = await r.json();
      return (j.value || []).map((i: { name: string }) => i.name).filter((n: string) => n.endsWith('.json'));
    },
  };
}

/** Preview only: the desktop dev server (python -m todoit.devserver) plays the cloud. */
export function devCloud(base: string): Cloud {
  const root = base.replace(/\/$/, '') + '/phone-cloud/';
  return {
    kind: 'dev',
    async read(name) {
      const r = await fetch(root + name, { cache: 'no-store' });
      return r.ok ? r.text() : null;
    },
    async write(name, text) {
      const r = await fetch(root + name, { method: 'PUT', body: text, headers: { 'Content-Type': 'application/json' } });
      if (!r.ok) throw new Error(`preview server said ${r.status}`);
    },
    async listOps() {
      const r = await fetch(root + 'ops', { cache: 'no-store' });
      return r.ok ? r.json() : [];
    },
  };
}

/** A look around without any account: sample data, taps only change this phone. */
export function demoCloud(): Cloud {
  return {
    kind: 'demo',
    async read(name) {
      return name === 'snapshot.json' ? JSON.stringify(demoSnapshot()) : null;
    },
    async write() {},
    async listOps() {
      return [];
    },
  };
}
