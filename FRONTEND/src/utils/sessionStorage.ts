import { Capacitor } from '@capacitor/core';
import { Preferences } from '@capacitor/preferences';

export interface StoredSession {
    token: string | null;
    refreshToken: string | null;
    socioRaw: string | null;
}

const KEYS = {
    token: 'token',
    refreshToken: 'refresh_token',
    socio: 'socio',
} as const;

const isNative = (): boolean => {
    try {
        return Capacitor.isNativePlatform();
    } catch {
        return false;
    }
};

/**
 * Guarda la sesión en localStorage (lectura síncrona inmediata) y la replica
 * en Capacitor Preferences (SharedPreferences nativo en Android / UserDefaults en iOS)
 * para sobrevivir limpieza de WebView, falta de RAM y reinicios del dispositivo.
 */
export async function persistSession(params: {
    token?: string | null;
    refreshToken?: string | null;
    socioRaw?: string | null;
}): Promise<void> {
    const writes: Promise<void>[] = [];

    if (params.token !== undefined && params.token !== null) {
        try {
            localStorage.setItem(KEYS.token, params.token);
        } catch {}
        if (isNative()) {
            writes.push(
                Preferences.set({ key: KEYS.token, value: params.token }).catch(() => {})
            );
        }
    }

    if (params.refreshToken !== undefined && params.refreshToken !== null) {
        try {
            localStorage.setItem(KEYS.refreshToken, params.refreshToken);
        } catch {}
        if (isNative()) {
            writes.push(
                Preferences.set({ key: KEYS.refreshToken, value: params.refreshToken }).catch(() => {})
            );
        }
    }

    if (params.socioRaw !== undefined && params.socioRaw !== null) {
        try {
            localStorage.setItem(KEYS.socio, params.socioRaw);
        } catch {}
        if (isNative()) {
            writes.push(
                Preferences.set({ key: KEYS.socio, value: params.socioRaw }).catch(() => {})
            );
        }
    }

    if (writes.length > 0) {
        await Promise.all(writes);
    }
}

/**
 * Carga la sesión desde localStorage y, en dispositivos nativos, recupera
 * cualquier clave faltante desde Capacitor Preferences sincronizando de vuelta
 * a localStorage.
 */
export async function loadPersistedSession(): Promise<StoredSession> {
    let token: string | null = null;
    let refreshToken: string | null = null;
    let socioRaw: string | null = null;

    try {
        token = localStorage.getItem(KEYS.token);
        refreshToken = localStorage.getItem(KEYS.refreshToken);
        socioRaw = localStorage.getItem(KEYS.socio);
    } catch {}

    if (isNative() && (!token || !refreshToken || !socioRaw)) {
        try {
            const [pToken, pRefresh, pSocio] = await Promise.all([
                token ? Promise.resolve({ value: token }) : Preferences.get({ key: KEYS.token }),
                refreshToken
                    ? Promise.resolve({ value: refreshToken })
                    : Preferences.get({ key: KEYS.refreshToken }),
                socioRaw ? Promise.resolve({ value: socioRaw }) : Preferences.get({ key: KEYS.socio }),
            ]);

            if (!token && pToken.value) {
                token = pToken.value;
                try { localStorage.setItem(KEYS.token, token); } catch {}
            }
            if (!refreshToken && pRefresh.value) {
                refreshToken = pRefresh.value;
                try { localStorage.setItem(KEYS.refreshToken, refreshToken); } catch {}
            }
            if (!socioRaw && pSocio.value) {
                socioRaw = pSocio.value;
                try { localStorage.setItem(KEYS.socio, socioRaw); } catch {}
            }
        } catch {}
    }

    return { token, refreshToken, socioRaw };
}

/**
 * Elimina completamente la sesión tanto de localStorage como de Preferences nativo.
 */
export async function clearPersistedSession(): Promise<void> {
    try {
        localStorage.removeItem(KEYS.token);
        localStorage.removeItem(KEYS.socio);
        localStorage.removeItem(KEYS.refreshToken);
        localStorage.removeItem('fcm_token_sent');
        localStorage.removeItem('fcm_token_pending');
    } catch {}

    if (isNative()) {
        await Promise.all([
            Preferences.remove({ key: KEYS.token }).catch(() => {}),
            Preferences.remove({ key: KEYS.refreshToken }).catch(() => {}),
            Preferences.remove({ key: KEYS.socio }).catch(() => {}),
        ]);
    }
}
