import React, { createContext, useContext, useState, useEffect, useRef, ReactNode } from 'react';
import { Capacitor } from '@capacitor/core';
import { App as CapacitorApp } from '@capacitor/app';
import {
    clearPersistedSession,
    loadPersistedSession,
    persistSession,
} from '../utils/sessionStorage';

// Tipos basados en nuestro backend Pydantic
export interface Socio {
    id: string;
    nombre_apellido: string;
    dni: string;
    email: string;
    telefono: string;
    whatsapp?: string | null;
    whatsapp_habilitado?: boolean;
    rol: 'SOCIO' | 'ADMIN' | 'COMERCIO' | 'INSTITUCION';
    estado: 'PENDIENTE' | 'APROBADO' | 'RECHAZADO' | 'SUSPENDIDO' | 'RESTRINGIDO';
    estado_financiero?: 'ACTIVO' | 'PROXIMO_A_VENCER' | 'VENCIDO' | 'EN_MORA' | null;
    motivo?: string;
    password_changed?: boolean;
    municipio?: string;
    direccion?: string;
    foto_url?: string;
    titular_id?: string | null;
    tipo_vinculo?: string | null;
    user_roles?: string[];
    numero_socio?: string;                          // Número único de 4 dígitos
    barrio?: string;                                // Localidad/barrio de residencia
    created_at?: string;                            // Fecha de creación del usuario
    sonido_notificaciones_habilitado?: boolean;     // Preferencia de sonido en notificaciones
    es_estudiante?: boolean;
    es_profesional?: boolean;
    es_empleado_comercial?: boolean;
    es_empleado_institucion?: boolean;
    empleado_institucion_id?: string | null;
    rubro?: string;
    constancia_estudiante_url?: string | null;
    inscripcion_pagada?: boolean;
    comprobante_inscripcion_url?: string | null;
    fecha_pago_inscripcion?: string | null;
    must_change_password?: boolean;
    user_type?: string;
}

interface AuthContextType {
    user: Socio | null;
    token: string | null;
    login: (token: string, userData: Socio, refreshToken?: string) => void;
    logout: () => void;
    updateUser: (userData: Partial<Socio>) => void;
    isAuthenticated: boolean;
    isLoading: boolean;
}

type RefreshOutcome = 'ok' | 'revoked' | 'transient_error';

const AuthContext = createContext<AuthContextType | undefined>(undefined);
const API_URL = import.meta.env.VITE_API_URL || 'https://backend.agentech.ar';
const REFRESH_MARGIN_MS = 5 * 60 * 1000;      // Renovar 5 min antes del vencimiento
const RESUME_MARGIN_MS = 10 * 60 * 1000;      // Al volver a primer plano, renovar si quedan < 10 min
const RETRY_ON_TRANSIENT_MS = 60 * 1000;      // Reintentar en 60 s si hubo corte de señal

/** Decodifica un JWT y retorna el payload sin validar la firma */
function decodeJwtPayload(token: string): { exp?: number } | null {
    try {
        const base64Payload = token.split('.')[1];
        const payload = atob(base64Payload.replace(/-/g, '+').replace(/_/g, '/'));
        return JSON.parse(payload);
    } catch {
        return null;
    }
}

function tokenNeedsRefresh(accessToken: string | null, marginMs: number): boolean {
    if (!accessToken) return true;
    const payload = decodeJwtPayload(accessToken);
    if (!payload?.exp) return false;
    return payload.exp * 1000 - Date.now() <= marginMs;
}

export const AuthProvider = ({ children }: { children: ReactNode }) => {
    const [user, setUser] = useState<Socio | null>(null);
    const [token, setToken] = useState<string | null>(null);
    const [isLoading, setIsLoading] = useState(true);

    const refreshTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
    const refreshPromiseRef = useRef<Promise<RefreshOutcome> | null>(null);
    const tokenRef = useRef<string | null>(null);
    const refreshTokenRef = useRef<string | null>(null);

    const scheduleTokenRefresh = (accessToken: string, refreshToken: string) => {
        if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current);

        const payload = decodeJwtPayload(accessToken);
        if (!payload?.exp) return;

        const expiresAtMs = payload.exp * 1000;
        const refreshInMs = Math.max(expiresAtMs - Date.now() - REFRESH_MARGIN_MS, 0);

        if (refreshInMs === 0) {
            void performRefresh(refreshToken);
            return;
        }

        refreshTimerRef.current = setTimeout(() => {
            const latestRefresh = refreshTokenRef.current || localStorage.getItem('refresh_token') || refreshToken;
            if (latestRefresh) {
                void performRefresh(latestRefresh);
            }
        }, refreshInMs);
    };

    const doLogout = () => {
        if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current);
        tokenRef.current = null;
        refreshTokenRef.current = null;
        setToken(null);
        setUser(null);
        void clearPersistedSession();
    };

    /**
     * Renueva la sesión usando el endpoint del Backend (`POST /api/refresh`),
     * con promesa única compartida (single-flight) para evitar carreras de rotación
     * de refresh_token. Solo cierra sesión ante rechazo definitivo (401/403).
     */
    const performRefresh = (refreshTokenInput?: string): Promise<RefreshOutcome> => {
        if (refreshPromiseRef.current) {
            return refreshPromiseRef.current;
        }

        const effectiveRefreshToken =
            refreshTokenInput || refreshTokenRef.current || localStorage.getItem('refresh_token');

        if (!effectiveRefreshToken) {
            return Promise.resolve('revoked');
        }

        const run = async (): Promise<RefreshOutcome> => {
            try {
                const resp = await fetch(`${API_URL}/api/refresh`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ refresh_token: effectiveRefreshToken }),
                });

                if (resp.status === 401 || resp.status === 403) {
                    // Refresh token definitivamente inválido/revocado o cuenta suspendida
                    doLogout();
                    return 'revoked';
                }

                if (!resp.ok) {
                    // 5xx / 429 temporal: NO cerrar sesión, reintentar luego
                    if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current);
                    refreshTimerRef.current = setTimeout(() => {
                        const latest = refreshTokenRef.current || localStorage.getItem('refresh_token');
                        if (latest) void performRefresh(latest);
                    }, RETRY_ON_TRANSIENT_MS);
                    return 'transient_error';
                }

                const data = await resp.json();
                if (data?.token) {
                    const nextRefresh = data.refresh_token || effectiveRefreshToken;
                    tokenRef.current = data.token;
                    refreshTokenRef.current = nextRefresh;
                    setToken(data.token);

                    let socioRaw: string | undefined;
                    if (data.socio && typeof data.socio === 'object') {
                        setUser(data.socio);
                        socioRaw = JSON.stringify(data.socio);
                    }

                    await persistSession({
                        token: data.token,
                        refreshToken: nextRefresh,
                        socioRaw,
                    });

                    scheduleTokenRefresh(data.token, nextRefresh);
                    return 'ok';
                }

                return 'transient_error';
            } catch (err) {
                // Error de red / sin señal en el campo: NO cerrar sesión
                console.warn('No se pudo renovar el token por red; se reintentará al recuperar señal:', err);
                if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current);
                refreshTimerRef.current = setTimeout(() => {
                    const latest = refreshTokenRef.current || localStorage.getItem('refresh_token');
                    if (latest) void performRefresh(latest);
                }, RETRY_ON_TRANSIENT_MS);
                return 'transient_error';
            } finally {
                refreshPromiseRef.current = null;
            }
        };

        refreshPromiseRef.current = run();
        return refreshPromiseRef.current;
    };

    const refreshIfNeededOnResume = () => {
        const latestRefresh = refreshTokenRef.current || localStorage.getItem('refresh_token');
        const latestToken = tokenRef.current || localStorage.getItem('token');
        if (!latestRefresh) return;
        if (tokenNeedsRefresh(latestToken, RESUME_MARGIN_MS)) {
            void performRefresh(latestRefresh);
        }
    };

    useEffect(() => {
        let mounted = true;
        let capAppListener: { remove: () => Promise<void> } | null = null;

        const initAuth = async () => {
            const { token: storedToken, refreshToken: storedRefreshToken, socioRaw: storedSocio } =
                await loadPersistedSession();

            if (!mounted) return;

            if (storedToken && storedSocio) {
                let parsedSocio: Socio | null = null;
                try {
                    parsedSocio = JSON.parse(storedSocio);
                } catch {
                    console.error('Error parsing stored user data');
                }

                if (!parsedSocio) {
                    doLogout();
                    setIsLoading(false);
                    return;
                }

                tokenRef.current = storedToken;
                refreshTokenRef.current = storedRefreshToken;
                setToken(storedToken);
                setUser(parsedSocio);

                // Asegurar respaldo en Capacitor Preferences para sesiones migradas desde localStorage
                void persistSession({
                    token: storedToken,
                    refreshToken: storedRefreshToken,
                    socioRaw: storedSocio,
                });

                if (tokenNeedsRefresh(storedToken, RESUME_MARGIN_MS)) {
                    if (storedRefreshToken) {
                        const outcome = await performRefresh(storedRefreshToken);
                        if (!mounted) return;
                        if (outcome === 'revoked') {
                            setIsLoading(false);
                            return;
                        }
                    } else if (tokenNeedsRefresh(storedToken, 0)) {
                        doLogout();
                        setIsLoading(false);
                        return;
                    }
                } else if (storedRefreshToken) {
                    scheduleTokenRefresh(storedToken, storedRefreshToken);
                }
            } else if (storedRefreshToken && storedSocio) {
                // Caso borde: se perdió el access_token pero quedó el refresh_token persistido
                refreshTokenRef.current = storedRefreshToken;
                try {
                    setUser(JSON.parse(storedSocio));
                } catch {}
                await performRefresh(storedRefreshToken);
            }

            if (mounted) {
                setIsLoading(false);
            }
        };

        void initAuth();

        // Listener para errores 401 globales (Token expirado o inválido)
        const handleUnauthorized = async () => {
            const currentRefreshToken =
                refreshTokenRef.current || localStorage.getItem('refresh_token');

            if (currentRefreshToken) {
                console.warn('Recibido 401. Intentando renovar sesión...');
                const outcome = await performRefresh(currentRefreshToken);
                if (outcome === 'ok') {
                    console.debug('Sesión recuperada exitosamente tras 401.');
                    return;
                }
                if (outcome === 'transient_error') {
                    // Corte de señal temporal: no expulsar al usuario
                    return;
                }
            }

            console.warn('Sesión expirada o revocada. Redirigiendo...');
            doLogout();

            if (window.location.pathname !== '/login') {
                localStorage.setItem(
                    'auth_error',
                    'Tu sesión expiró o fue cerrada por seguridad. Por favor, volvé a ingresar.'
                );
                window.location.href = '/login';
            }
        };

        // Renovación proactiva en Web al volver a la pestaña o recuperar conexión
        const handleVisibilityChange = () => {
            if (document.visibilityState === 'visible') {
                refreshIfNeededOnResume();
            }
        };

        const handleOnline = () => {
            refreshIfNeededOnResume();
        };

        // Sincronización entre pestañas Web para no pisar la rotación de refresh_token
        const handleStorageSync = (e: StorageEvent) => {
            if (e.key === 'token') {
                tokenRef.current = e.newValue;
                setToken(e.newValue);
            } else if (e.key === 'refresh_token') {
                refreshTokenRef.current = e.newValue;
                if (e.newValue && tokenRef.current) {
                    scheduleTokenRefresh(tokenRef.current, e.newValue);
                }
            } else if (e.key === 'socio') {
                if (!e.newValue) {
                    setUser(null);
                } else {
                    try {
                        setUser(JSON.parse(e.newValue));
                    } catch {}
                }
            }
        };

        window.addEventListener('auth-unauthorized', handleUnauthorized);
        document.addEventListener('visibilitychange', handleVisibilityChange);
        window.addEventListener('online', handleOnline);
        window.addEventListener('storage', handleStorageSync);

        // Renovación proactiva nativa en Android/iOS al reabrir la app desde segundo plano
        if (Capacitor.isNativePlatform()) {
            CapacitorApp.addListener('appStateChange', ({ isActive }) => {
                if (isActive) {
                    refreshIfNeededOnResume();
                }
            })
                .then((handle) => {
                    if (mounted) {
                        capAppListener = handle;
                    } else {
                        void handle.remove();
                    }
                })
                .catch(() => {});
        }

        return () => {
            mounted = false;
            if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current);
            window.removeEventListener('auth-unauthorized', handleUnauthorized);
            document.removeEventListener('visibilitychange', handleVisibilityChange);
            window.removeEventListener('online', handleOnline);
            window.removeEventListener('storage', handleStorageSync);
            if (capAppListener) {
                void capAppListener.remove();
            }
        };
    }, []);

    const login = (newToken: string, userData: Socio, refreshToken?: string) => {
        tokenRef.current = newToken;
        refreshTokenRef.current = refreshToken || null;
        setToken(newToken);
        setUser(userData);
        const socioRaw = JSON.stringify(userData);

        void persistSession({
            token: newToken,
            refreshToken: refreshToken || undefined,
            socioRaw,
        });

        if (refreshToken) {
            scheduleTokenRefresh(newToken, refreshToken);
        }
    };

    const logout = () => doLogout();

    const updateUser = (userData: Partial<Socio>) => {
        setUser((prev) => {
            if (!prev) return null;
            const updated = { ...prev, ...userData };
            const socioRaw = JSON.stringify(updated);
            void persistSession({ socioRaw });
            return updated;
        });
    };

    return (
        <AuthContext.Provider
            value={{
                user,
                token,
                login,
                logout,
                updateUser,
                isAuthenticated: !!token && !!user,
                isLoading,
            }}
        >
            {children}
        </AuthContext.Provider>
    );
};

export const useAuth = () => {
    const context = useContext(AuthContext);
    if (context === undefined) {
        throw new Error('useAuth must be used within an AuthProvider');
    }
    return context;
};
