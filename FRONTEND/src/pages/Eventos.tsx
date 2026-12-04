import React, { useState, useEffect, useRef } from 'react';
import BottomNav from '../components/BottomNav';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { Evento } from '../components/admin/GestionEventos';
import { useAuth } from '../context/AuthContext';
import paisaje from '../assets/paisaje.webp';
import logoSrnc from '../assets/logo.webp';
import { AnimatePresence, motion } from 'framer-motion';
import { usePlatform } from '../hooks/usePlatform';
import { PublicacionInstitucion } from '../types/institucionContenido';
import { fetchPublicacionesPublicasInstituciones } from '../services/institucionContenidoApi';
import { CoeEstadoResponse, fetchCoeEstado } from '../services/coeApi';
import AlertasCoeSection from '../components/coe/AlertasCoeSection';

type AgendaEvento = Evento & {
  origen?: 'sociedad_rural' | 'institucion';
  fuente?: string;
  publicacion_id?: string;
  fecha_evento?: string | null;
  horario?: string | null;
  municipio?: string | null;
  imagenes?: string[];
  info_adicional?: string | null;
  institucion?: {
    id: string;
    denominacion: string;
    tipo_institucion?: string | null;
    municipio?: string | null;
    logo_url?: string | null;
  };
};

type AgendaTab = 'upcoming' | 'novedades' | 'past' | 'coe';
type OrigenFiltro = 'todos' | 'sociedad_rural' | 'institucion';

const STORAGE_KEY = 'eventos_filtro_municipio';
const cachedEventosByMun: Record<string, AgendaEvento[]> = {};
const cachedNovedadesByMun: Record<string, PublicacionInstitucion[]> = {};
let cachedTab: AgendaTab = 'upcoming';

function getMunCacheKey(mun: string | null): string {
  return mun ? mun.trim().toLowerCase() : '__ALL__';
}

function formatHoraDisplay(rawHora: string, esInstitucion: boolean): string | null {
  const clean = rawHora.trim();
  if (!clean) return null;
  if (esInstitucion) {
    // Respetar rangos o texto libre de instituciones (ej: "09:00 a 13:00 hs")
    if (/^\d{1,2}:\d{2}(:\d{2})?$/.test(clean)) {
      return `${clean.slice(0, 5)} HS`;
    }
    return clean;
  }
  return `${clean.slice(0, 5)} HS`;
}

function parseEventoFecha(ev: AgendaEvento): Date | null {
  const fechaStr = ev.fecha_evento || ev.fecha;
  if (!fechaStr) return null;
  const isoDay = String(fechaStr).slice(0, 10);
  const rawHora = (ev.hora || ev.horario || '').trim();
  const timeMatch = rawHora.match(/^(\d{1,2}):(\d{2})/);
  const hhmm = timeMatch ? `${timeMatch[1].padStart(2, '0')}:${timeMatch[2]}:00` : '23:59:59';
  const parsed = new Date(`${isoDay}T${hhmm}`);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

export default function Eventos() {
  const navigate = useNavigate();
  const location = useLocation();
  const { user } = useAuth();
  const [filtroMunicipio, setFiltroMunicipio] = useState<string | null>(
    () => localStorage.getItem(STORAGE_KEY) || null
  );
  const initialCacheKey = getMunCacheKey(localStorage.getItem(STORAGE_KEY) || null);
  const [eventos, setEventos] = useState<AgendaEvento[]>(cachedEventosByMun[initialCacheKey] || []);
  const [novedades, setNovedades] = useState<PublicacionInstitucion[]>(cachedNovedadesByMun[initialCacheKey] || []);
  const [loading, setLoading] = useState(!cachedEventosByMun[initialCacheKey]);
  const [loadingNovedades, setLoadingNovedades] = useState(false);
  const [error, setError] = useState('');
  const [errorNovedades, setErrorNovedades] = useState('');
  const [isAutoRetrying, setIsAutoRetrying] = useState(false);
  const [tab, setTab] = useState<AgendaTab>(cachedTab);
  const [filtroOrigen, setFiltroOrigen] = useState<OrigenFiltro>('todos');
  const [filtroMes, setFiltroMes] = useState<number | null>(null);
  const [municipiosList, setMunicipiosList] = useState<{ id: string, nombre: string }[]>([]);
  const [fetchTrigger, setFetchTrigger] = useState(0);
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [failedImageIds, setFailedImageIds] = useState<Record<string, boolean>>({});
  const [coeEstado, setCoeEstado] = useState<CoeEstadoResponse | null>(null);
  const dropdownRef = useRef<HTMLDivElement>(null);
  const autoRetried = useRef(false);
  const firstLoadRef = useRef(true);
  const navigatingRef = useRef(false);

  const { isNative } = usePlatform();

  const initializedRef = useRef(false);

  // Cerrar dropdown al hacer click fuera
  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setDropdownOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, []);

  useEffect(() => {
    if (initializedRef.current) return;

    if (user?.municipio && !localStorage.getItem(STORAGE_KEY)) {
      setFiltroMunicipioSynced(user.municipio);
    }

    initializedRef.current = true;
  }, [user]);

  useEffect(() => {
    const params = new URLSearchParams(location.search);
    if (params.get('municipio') || params.get('ubicacion')) {
      setFiltroMunicipioSynced(params.get('municipio') || params.get('ubicacion'));
    }
    if (params.get('mes')) {
      setFiltroMes(parseInt(params.get('mes')!, 10));
    } else {
      setFiltroMes(null);
    }
    const tabParam = params.get('tab');
    if (tabParam === 'novedades' || tabParam === 'upcoming' || tabParam === 'past' || tabParam === 'coe') {
      setTab(tabParam);
      cachedTab = tabParam;
    }
  }, [location.search]);

  useEffect(() => {
    let active = true;
    fetchCoeEstado()
      .then((res) => {
        if (!active) return;
        setCoeEstado(res);
        if (!res.enabled) {
          setTab((prev) => {
            if (prev === 'coe') {
              cachedTab = 'upcoming';
              return 'upcoming';
            }
            return prev;
          });
        }
      })
      .catch(() => {
        // Fail-safe: si COE está desactivado o falla, no altera Agenda y Novedades
        if (!active) return;
        setTab((prev) => {
          if (prev === 'coe') {
            cachedTab = 'upcoming';
            return 'upcoming';
          }
          return prev;
        });
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const fetchMunicipios = async () => {
      try {
        const res = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/municipios`);
        const data = await res.json();
        setMunicipiosList(data.municipios || []);
      } catch (err) {
        console.error('Error fetching municipios', err);
      }
    };
    fetchMunicipios();
  }, []);

  const setFiltroMunicipioSynced = (val: string | null) => {
    setFiltroMunicipio(val);
    if (val) localStorage.setItem(STORAGE_KEY, val);
    else localStorage.removeItem(STORAGE_KEY);
  };

  const handleClearFilter = () => {
    setFiltroMunicipioSynced(null);
    if (window.scrollY > 200) {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  };

  useEffect(() => {
    let active = true;
    const cacheKey = getMunCacheKey(filtroMunicipio);
    const cachedForMun = cachedEventosByMun[cacheKey];

    const fetchEventos = async () => {
      try {
        if (cachedForMun) {
          setEventos(cachedForMun);
          setLoading(false);
        } else {
          setLoading(true);
        }
        const url = filtroMunicipio
          ? `${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/eventos?municipio=${encodeURIComponent(filtroMunicipio)}`
          : `${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/eventos`;
        const res = await fetch(url);
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Error al obtener eventos');
        if (!active) return;

        const list = data.eventos || [];
        cachedEventosByMun[cacheKey] = list;
        setEventos(list);
        autoRetried.current = false;
        setIsAutoRetrying(false);
      } catch (err: any) {
        if (!active) return;
        if (!autoRetried.current) {
          autoRetried.current = true;
          setIsAutoRetrying(true);
          setError('');
          setTimeout(() => {
            setIsAutoRetrying(false);
            setFetchTrigger(t => t + 1);
          }, 1500);
        } else {
          setIsAutoRetrying(false);
          setError(err.message);
        }
      } finally {
        if (active) setLoading(false);
      }
    };

    if (firstLoadRef.current) {
      firstLoadRef.current = false;
    }

    fetchEventos();
    return () => {
      active = false;
    };
  }, [filtroMunicipio, fetchTrigger]);

  useEffect(() => {
    let active = true;
    const cacheKey = getMunCacheKey(filtroMunicipio);
    const cachedNov = cachedNovedadesByMun[cacheKey];

    const loadNovedades = async () => {
      if (cachedNov) {
        setNovedades(cachedNov);
      } else {
        setLoadingNovedades(true);
      }
      setErrorNovedades('');
      try {
        const res = await fetchPublicacionesPublicasInstituciones({
          tipo: 'novedad',
          municipio: filtroMunicipio || undefined,
          limit: 100,
        });
        if (!active) return;
        const list = res.publicaciones || [];
        cachedNovedadesByMun[cacheKey] = list;
        setNovedades(list);
      } catch (err: any) {
        if (!active) return;
        setErrorNovedades(err?.message || 'No se pudieron cargar las novedades institucionales.');
      } finally {
        if (active) setLoadingNovedades(false);
      }
    };
    loadNovedades();
    return () => {
      active = false;
    };
  }, [filtroMunicipio, fetchTrigger]);

  const handleRetry = () => {
    autoRetried.current = true;
    setError('');
    setIsAutoRetrying(false);
    setFetchTrigger(t => t + 1);
  };

  // Scroll restoration
  React.useLayoutEffect(() => {
    if (eventos.length > 0) {
      const pos = sessionStorage.getItem('eventos_scroll_pos');
      if (pos) {
        window.scrollTo(0, parseInt(pos, 10));
      }
    }
  }, [eventos.length]);

  useEffect(() => {
    const handleScroll = () => {
      sessionStorage.setItem('eventos_scroll_pos', window.scrollY.toString());
    };
    window.addEventListener('scroll', handleScroll, { passive: true });
    return () => window.removeEventListener('scroll', handleScroll);
  }, []);

  const now = new Date();

  // 1. Eventos de la pestaña temporal actual (Próximos / Anteriores) antes del filtro por origen
  const eventsInCurrentTab = eventos.filter(ev => {
    const dateObj = parseEventoFecha(ev);
    if (!dateObj) return tab === 'upcoming';

    if (filtroMes !== null) {
      if (dateObj.getMonth() + 1 !== filtroMes) return false;
    }

    return tab === 'upcoming' ? dateObj >= now : dateObj < now;
  });

  const countTodos = eventsInCurrentTab.length;
  const countInstituciones = eventsInCurrentTab.filter(
    ev => ev.origen === 'institucion' || ev.fuente === 'institucion'
  ).length;
  const countSociedadRural = countTodos - countInstituciones;

  // 2. Aplicar filtro por origen y orden cronológico correcto
  //    - Próximos: más cercanos primero (ASC)
  //    - Anteriores: más recientes primero (DESC)
  const displayedEvents = eventsInCurrentTab
    .filter(ev => {
      if (filtroOrigen === 'todos') return true;
      const evOrigen =
        ev.origen === 'institucion' || ev.fuente === 'institucion'
          ? 'institucion'
          : 'sociedad_rural';
      return evOrigen === filtroOrigen;
    })
    .sort((a, b) => {
      const timeA = parseEventoFecha(a)?.getTime() ?? 0;
      const timeB = parseEventoFecha(b)?.getTime() ?? 0;
      return tab === 'past' ? timeB - timeA : timeA - timeB;
    });

  const getImage = (ev: AgendaEvento): string | null => {
    const key = `${ev.origen || 'sr'}-${ev.id}`;
    if (ev.imagen_url && !failedImageIds[key]) return ev.imagen_url;
    return null;
  };

  const getBadgeClass = (tipo: string, esInstitucion = false) => {
    if (esInstitucion) return 'bg-[#1f3b2c]';
    if (tipo === 'Social') return 'bg-gradient-to-r from-purple-600 to-pink-600';
    if (tipo === 'Remate') return 'bg-amber-700';
    return 'bg-emerald-700';
  };

  return (
    <div className={`relative min-h-screen flex flex-col font-display bg-stone-50 dark:bg-stone-900 text-stone-900 dark:text-stone-100 overflow-x-hidden ${isNative ? 'max-w-md mx-auto shadow-2xl' : 'w-full'}`}>
      {/* Fondo sutil */}
      <div
        className="fixed inset-0 z-0 pointer-events-none opacity-[0.03] dark:opacity-[0.05]"
        style={{
          backgroundImage: `url(${paisaje})`,
          backgroundSize: "cover",
          backgroundPosition: "center",
          backgroundRepeat: "no-repeat"
        }}
      ></div>

      <div className="relative z-10 flex-1 flex flex-col">
        <header className={`sticky top-0 z-50 flex items-center bg-white/80 dark:bg-stone-900/80 backdrop-blur-md justify-between border-b border-stone-200/50 dark:border-stone-700/50 ${isNative ? 'p-4' : 'px-8 py-4'} pt-safe-4`}>
          <Link to="/home" className="text-stone-800 dark:text-stone-100 flex size-10 items-center justify-center rounded-full hover:bg-stone-100 dark:hover:bg-stone-800 transition-colors">
            <span className="material-symbols-outlined">arrow_back</span>
          </Link>
          <div className="flex-1 text-center">
            <h1 className="text-stone-800 dark:text-stone-100 text-lg font-bold leading-tight tracking-tight font-display uppercase italic">
              Agenda y Novedades
            </h1>
            <p className="text-[10px] font-bold uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
              Sociedad Rural e Instituciones
            </p>
          </div>
          <Link
            to="/instituciones"
            title="Directorio de Instituciones"
            aria-label="Directorio de Instituciones"
            className="text-emerald-800 dark:text-emerald-400 flex size-10 items-center justify-center rounded-full bg-emerald-50 dark:bg-emerald-950/40 hover:bg-emerald-100 dark:hover:bg-emerald-900/40 transition-colors"
          >
            <span className="material-symbols-outlined text-[20px]">account_balance</span>
          </Link>
        </header>

        <div className="px-4 py-4 space-y-3">
          <div className="flex flex-col space-y-1">
            <label className="text-[10px] font-black uppercase tracking-widest text-emerald-700 dark:text-emerald-400 px-1">
              Filtrar por localidad
            </label>
            {/* Dropdown custom — compatible dark/light mode, Android WebView, Chrome */}
            <div className="relative" ref={dropdownRef}>
              <button
                type="button"
                onClick={() => setDropdownOpen(o => !o)}
                className="w-full flex items-center justify-between gap-3 bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800/60 rounded-2xl px-4 py-3 text-sm text-emerald-900 dark:text-emerald-300 font-bold focus:outline-none focus:ring-2 focus:ring-emerald-500/50 shadow-sm transition-colors"
                aria-haspopup="listbox"
                aria-expanded={dropdownOpen}
              >
                <span className="truncate">
                  {filtroMunicipio || 'Todas las localidades'}
                </span>
                <span
                  className={`material-symbols-outlined text-emerald-600 dark:text-emerald-400 shrink-0 transition-transform duration-200 ${dropdownOpen ? 'rotate-180' : ''}`}
                >
                  expand_more
                </span>
              </button>

              <AnimatePresence>
                {dropdownOpen && (
                  <motion.ul
                    initial={{ opacity: 0, y: -6, scale: 0.98 }}
                    animate={{ opacity: 1, y: 0, scale: 1 }}
                    exit={{ opacity: 0, y: -6, scale: 0.98 }}
                    transition={{ duration: 0.15, ease: 'easeOut' }}
                    role="listbox"
                    className="absolute z-50 top-[calc(100%+6px)] left-0 right-0 max-h-60 overflow-y-auto rounded-2xl bg-white dark:bg-stone-900 border border-emerald-200 dark:border-emerald-800/60 shadow-xl shadow-stone-900/10 dark:shadow-stone-900/50 py-1"
                  >
                    {/* Opción 'Todas' */}
                    <li
                      role="option"
                      aria-selected={!filtroMunicipio}
                      onClick={() => { setFiltroMunicipioSynced(null); setDropdownOpen(false); }}
                      className={`flex items-center gap-2 px-4 py-3 text-sm font-bold cursor-pointer transition-colors ${
                        !filtroMunicipio
                          ? 'bg-emerald-50 dark:bg-emerald-900/30 text-emerald-700 dark:text-emerald-400'
                          : 'text-stone-800 dark:text-stone-200 hover:bg-stone-50 dark:hover:bg-stone-800'
                      }`}
                    >
                      <span className="material-symbols-outlined text-[16px] shrink-0 text-emerald-600 dark:text-emerald-400">public</span>
                      Todas las localidades
                      {!filtroMunicipio && <span className="material-symbols-outlined text-[14px] ml-auto text-emerald-600 dark:text-emerald-400">check</span>}
                    </li>

                    {/* Separador */}
                    <li className="h-px bg-stone-100 dark:bg-stone-800 mx-3 my-1" aria-hidden />

                    {/* Municipios */}
                    {municipiosList.map(m => (
                      <li
                        key={m.id}
                        role="option"
                        aria-selected={filtroMunicipio === m.nombre}
                        onClick={() => { setFiltroMunicipioSynced(m.nombre); setDropdownOpen(false); }}
                        className={`flex items-center gap-2 px-4 py-3 text-sm font-semibold cursor-pointer transition-colors ${
                          filtroMunicipio === m.nombre
                            ? 'bg-emerald-50 dark:bg-emerald-900/30 text-emerald-700 dark:text-emerald-400 font-bold'
                            : 'text-stone-700 dark:text-stone-300 hover:bg-stone-50 dark:hover:bg-stone-800'
                        }`}
                      >
                        <span className="material-symbols-outlined text-[16px] shrink-0 text-stone-400 dark:text-stone-500">location_on</span>
                        {m.nombre}
                        {filtroMunicipio === m.nombre && <span className="material-symbols-outlined text-[14px] ml-auto text-emerald-600 dark:text-emerald-400">check</span>}
                      </li>
                    ))}
                  </motion.ul>
                )}
              </AnimatePresence>
            </div>
          </div>

          <div className="flex h-11 items-center justify-center rounded-2xl bg-stone-200/50 dark:bg-stone-800/50 p-1 border border-stone-200/50">
            <button
              onClick={() => { setTab('upcoming'); cachedTab = 'upcoming'; }}
              className={`flex-1 flex items-center justify-center h-full rounded-xl text-[10px] font-black uppercase tracking-widest transition-all ${tab === 'upcoming' ? 'bg-white dark:bg-stone-700 text-emerald-700 dark:text-emerald-400 shadow-sm' : 'text-stone-400'}`}
            >
              Próximos
            </button>
            <button
              onClick={() => { setTab('novedades'); cachedTab = 'novedades'; }}
              className={`flex-1 flex items-center justify-center gap-1 h-full rounded-xl text-[10px] font-black uppercase tracking-widest transition-all ${tab === 'novedades' ? 'bg-white dark:bg-stone-700 text-emerald-700 dark:text-emerald-400 shadow-sm' : 'text-stone-400'}`}
            >
              Novedades
              {novedades.length > 0 && (
                <span className="px-1.5 py-0.5 rounded-full text-[9px] bg-emerald-100 dark:bg-emerald-900/50 text-emerald-800 dark:text-emerald-300">
                  {novedades.length}
                </span>
              )}
            </button>
            <button
              onClick={() => { setTab('past'); cachedTab = 'past'; }}
              className={`flex-1 flex items-center justify-center h-full rounded-xl text-[10px] font-black uppercase tracking-widest transition-all ${tab === 'past' ? 'bg-white dark:bg-stone-700 text-emerald-700 dark:text-emerald-400 shadow-sm' : 'text-stone-400'}`}
            >
              Anteriores
            </button>
          </div>

          {coeEstado?.enabled && (
            <button
              type="button"
              onClick={() => { setTab('coe'); cachedTab = 'coe'; }}
              className={`w-full flex items-center justify-between gap-2 px-3.5 py-2.5 rounded-2xl border text-left transition-all ${
                tab === 'coe'
                  ? 'bg-amber-500 text-stone-950 border-amber-400 shadow-sm'
                  : 'bg-white/90 dark:bg-stone-900/90 border-amber-500/35 text-stone-800 dark:text-stone-100 hover:border-amber-500/60'
              }`}
            >
              <span className="inline-flex items-center gap-2 text-[11px] font-black uppercase tracking-wider">
                <span className="material-symbols-outlined text-[18px]">warning</span>
                COE / Alertas Oficiales
              </span>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-black ${
                  tab === 'coe'
                    ? 'bg-stone-950/15 text-stone-950'
                    : coeEstado.vigentes_srnc_count > 0
                    ? 'bg-red-600 text-white'
                    : coeEstado.vigentes_count > 0
                    ? 'bg-amber-400 text-stone-950'
                    : 'bg-stone-100 dark:bg-stone-800 text-stone-500 dark:text-stone-300'
                }`}
              >
                {coeEstado.vigentes_count > 0
                  ? `${coeEstado.vigentes_count} vigentes${coeEstado.vigentes_srnc_count > 0 ? ` (${coeEstado.vigentes_srnc_count} SRNC)` : ''}`
                  : 'Sin vigentes'}
              </span>
            </button>
          )}

          {tab !== 'novedades' && !(tab === 'coe' && coeEstado?.enabled) && (
            <div className="flex items-center gap-2 overflow-x-auto pb-0.5 no-scrollbar">
              {([
                { id: 'todos' as OrigenFiltro, label: 'Todos', count: countTodos },
                { id: 'sociedad_rural' as OrigenFiltro, label: 'Sociedad Rural', count: countSociedadRural },
                { id: 'institucion' as OrigenFiltro, label: 'Instituciones', count: countInstituciones },
              ]).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setFiltroOrigen(opt.id)}
                  className={`shrink-0 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11px] font-bold transition-colors ${
                    filtroOrigen === opt.id
                      ? 'bg-[#1f3b2c] text-white shadow-sm'
                      : 'bg-white dark:bg-stone-800 text-stone-600 dark:text-stone-300 border border-stone-200 dark:border-stone-700'
                  }`}
                >
                  <span>{opt.label}</span>
                  <span
                    className={`px-1.5 py-0.5 rounded-full text-[9px] font-black leading-none ${
                      filtroOrigen === opt.id
                        ? 'bg-white/20 text-white'
                        : 'bg-stone-100 dark:bg-stone-700 text-stone-500 dark:text-stone-300'
                    }`}
                  >
                    {opt.count}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        <main
          className="flex-1 px-4 space-y-5"
          style={{ paddingBottom: 'calc(7.5rem + env(safe-area-inset-bottom, 0px))' }}
        >
          {tab === 'coe' && coeEstado?.enabled ? (
            <AlertasCoeSection
              filtroMunicipio={filtroMunicipio}
              onClearMunicipio={handleClearFilter}
            />
          ) : tab === 'novedades' ? (
            loadingNovedades ? (
              <div className="flex flex-col items-center justify-center py-20 gap-4 text-stone-400">
                <span className="material-symbols-outlined text-4xl animate-spin text-emerald-600">autorenew</span>
                <p className="font-bold text-xs uppercase tracking-widest">Cargando novedades...</p>
              </div>
            ) : errorNovedades ? (
              <div className="flex flex-col items-center justify-center py-20 gap-4 text-center px-6">
                <span className="material-symbols-outlined text-4xl text-amber-500">wifi_off</span>
                <p className="text-sm font-bold text-stone-700 dark:text-stone-300">{errorNovedades}</p>
                <button
                  type="button"
                  onClick={handleRetry}
                  className="px-5 py-2.5 rounded-xl bg-emerald-700 text-white text-xs font-bold uppercase tracking-widest"
                >
                  Reintentar
                </button>
              </div>
            ) : novedades.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-16 gap-4 text-center px-6">
                <div className="size-16 rounded-2xl bg-stone-100 dark:bg-stone-800 border border-stone-200/50 dark:border-stone-700/50 flex items-center justify-center">
                  <span className="material-symbols-outlined text-3xl text-stone-400">campaign</span>
                </div>
                <div className="space-y-1.5">
                  <p className="font-bold text-sm text-stone-700 dark:text-stone-300">
                    {filtroMunicipio
                      ? `No hay novedades institucionales para ${filtroMunicipio}`
                      : 'Todavía no hay novedades institucionales publicadas'}
                  </p>
                  <p className="text-xs text-stone-400 dark:text-stone-500">
                    Los comunicados, convocatorias y anuncios de las instituciones adheridas aparecerán aquí.
                  </p>
                </div>
                <div className="flex flex-wrap justify-center gap-2 mt-2">
                  {filtroMunicipio && (
                    <button
                      type="button"
                      onClick={handleClearFilter}
                      className="px-4 py-2 rounded-xl border border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-400 text-xs font-bold"
                    >
                      Ver todas las localidades
                    </button>
                  )}
                  <Link
                    to="/instituciones"
                    className="px-4 py-2 rounded-xl bg-[#1f3b2c] text-white text-xs font-bold"
                  >
                    Explorar Instituciones
                  </Link>
                </div>
              </div>
            ) : (
              <div className={isNative ? 'flex flex-col space-y-5' : 'grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6 max-w-7xl mx-auto w-full'}>
                {novedades.map((pub) => {
                  const cover = pub.imagenes?.[0] || null;
                  const fechaRef = pub.fecha_evento || (pub.created_at ? pub.created_at.slice(0, 10) : null);
                  const fechaFormateada = fechaRef
                    ? new Date(`${fechaRef}T12:00:00`).toLocaleDateString('es-AR', {
                        day: '2-digit',
                        month: 'short',
                        year: 'numeric',
                      })
                    : null;

                  return (
                    <article
                      key={pub.id}
                      onClick={() => navigate(`/instituciones/publicacion/${pub.id}`)}
                      className="group relative flex flex-col overflow-hidden rounded-[1.75rem] bg-white dark:bg-stone-800 shadow-sm border border-stone-200/80 dark:border-stone-700/70 hover:shadow-md cursor-pointer active:scale-[0.99] transition-all"
                    >
                      {cover && (
                        <div className="relative w-full aspect-[16/9] bg-stone-200 dark:bg-stone-900 overflow-hidden">
                          <img
                            src={cover}
                            alt={pub.titulo}
                            loading="lazy"
                            className="w-full h-full object-cover transition-transform duration-700 group-hover:scale-105"
                          />
                          <div className="absolute inset-0 bg-gradient-to-t from-stone-900/50 to-transparent" />
                          <span className="absolute top-3 left-3 px-3 py-1 rounded-full bg-[#1f3b2c] text-white text-[9px] font-black uppercase tracking-widest flex items-center gap-1 shadow">
                            <span className="material-symbols-outlined text-[12px]">campaign</span>
                            Novedad Institucional
                          </span>
                          {pub.imagenes.length > 1 && (
                            <span className="absolute bottom-3 right-3 px-2.5 py-1 rounded-full bg-black/60 text-white text-[10px] font-bold backdrop-blur-sm">
                              +{pub.imagenes.length - 1} fotos
                            </span>
                          )}
                        </div>
                      )}

                      <div className="p-4 flex flex-col gap-3 flex-1">
                        <div className="flex items-center justify-between gap-2">
                          {!cover && (
                            <span className="px-2.5 py-1 rounded-full bg-emerald-100 dark:bg-emerald-900/40 text-emerald-800 dark:text-emerald-300 text-[10px] font-black uppercase tracking-wider inline-flex items-center gap-1">
                              <span className="material-symbols-outlined text-[13px]">campaign</span>
                              Novedad
                            </span>
                          )}
                          {fechaFormateada && (
                            <span className="text-[11px] font-bold text-stone-400 dark:text-stone-400 ml-auto">
                              {fechaFormateada}
                            </span>
                          )}
                        </div>

                        <div>
                          <h3 className="text-base font-extrabold text-stone-800 dark:text-stone-100 leading-snug">
                            {pub.titulo}
                          </h3>
                          <p className="text-xs text-stone-600 dark:text-stone-300 mt-1.5 line-clamp-3 leading-relaxed">
                            {pub.descripcion}
                          </p>
                        </div>

                        {pub.institucion && (
                          <div className="mt-auto pt-3 border-t border-stone-100 dark:border-stone-700/70 flex items-center justify-between gap-2">
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                navigate(`/instituciones/${pub.institucion!.id}`);
                              }}
                              className="flex items-center gap-2.5 min-w-0 text-left hover:opacity-80 transition-opacity"
                            >
                              <div className="size-8 rounded-xl bg-emerald-50 dark:bg-emerald-950/50 border border-emerald-200/70 dark:border-emerald-800/50 overflow-hidden flex items-center justify-center shrink-0">
                                {pub.institucion.logo_url ? (
                                  <img
                                    src={pub.institucion.logo_url}
                                    alt={pub.institucion.denominacion}
                                    loading="lazy"
                                    className="w-full h-full object-cover"
                                  />
                                ) : (
                                  <span className="material-symbols-outlined text-base text-[#1f3b2c] dark:text-emerald-400">
                                    account_balance
                                  </span>
                                )}
                              </div>
                              <div className="min-w-0">
                                <p className="text-xs font-extrabold text-stone-800 dark:text-stone-100 truncate">
                                  {pub.institucion.denominacion}
                                </p>
                                {pub.institucion.municipio && (
                                  <p className="text-[10px] font-semibold text-stone-400 truncate">
                                    {pub.institucion.municipio}
                                  </p>
                                )}
                              </div>
                            </button>
                            <span className="text-[11px] font-bold text-emerald-700 dark:text-emerald-400 shrink-0">
                              Leer más →
                            </span>
                          </div>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            )
          ) : loading || isAutoRetrying ? (
            <div className="flex flex-col items-center justify-center py-20 gap-4 text-stone-400">
              <span className="material-symbols-outlined text-4xl animate-spin text-emerald-600">autorenew</span>
              <p className="font-bold text-xs uppercase tracking-widest">
                {isAutoRetrying ? 'Reintentando...' : 'Cargando eventos...'}
              </p>
              {isAutoRetrying && (
                <p className="text-[10px] text-stone-300 dark:text-stone-600">
                  Verificando conexión
                </p>
              )}
            </div>
          ) : error ? (
            /* CASO 4 — Error de red o backend (falló el auto-retry) */
            <div className="flex flex-col items-center justify-center py-20 gap-5">
              <div className="size-16 rounded-2xl bg-amber-50 dark:bg-amber-900/20 border border-amber-200/50 dark:border-amber-700/30 flex items-center justify-center">
                <span className="material-symbols-outlined text-3xl text-amber-500">wifi_off</span>
              </div>
              <div className="text-center px-8 space-y-2">
                <p className="font-bold text-sm text-stone-700 dark:text-stone-300">
                  No pudimos cargar los eventos en este momento
                </p>
                <p className="text-xs text-stone-400 dark:text-stone-500 leading-relaxed">
                  Intentá nuevamente en unos segundos
                </p>
              </div>
              <button
                onClick={handleRetry}
                className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-emerald-700 text-white text-xs font-bold uppercase tracking-widest hover:bg-emerald-800 active:scale-95 transition-all shadow-sm"
              >
                <span className="material-symbols-outlined text-[16px]">refresh</span>
                Reintentar
              </button>
            </div>
          ) : displayedEvents.length === 0 ? (
            /* Estados vacíos conscientes de pestaña, localidad y origen */
            <div className="flex flex-col items-center justify-center py-16 gap-5 col-span-full">
              <div className="size-16 rounded-2xl bg-stone-100 dark:bg-stone-800 border border-stone-200/50 dark:border-stone-700/50 flex items-center justify-center">
                <span className="material-symbols-outlined text-3xl text-stone-300 dark:text-stone-600">
                  {filtroOrigen === 'institucion'
                    ? 'account_balance'
                    : tab === 'upcoming'
                    ? 'event_upcoming'
                    : 'event_busy'}
                </span>
              </div>
              <div className="text-center px-6 space-y-2 max-w-sm">
                <p className="font-bold text-sm text-stone-700 dark:text-stone-200">
                  {filtroOrigen === 'institucion'
                    ? tab === 'upcoming'
                      ? filtroMunicipio
                        ? `No hay actividades próximas de instituciones para ${filtroMunicipio}`
                        : 'No hay actividades próximas de instituciones'
                      : filtroMunicipio
                      ? `No hay actividades finalizadas de instituciones para ${filtroMunicipio}`
                      : 'No hay actividades finalizadas de instituciones'
                    : filtroOrigen === 'sociedad_rural'
                    ? tab === 'upcoming'
                      ? filtroMunicipio
                        ? `No hay próximos eventos de Sociedad Rural para ${filtroMunicipio}`
                        : 'No hay próximos eventos de Sociedad Rural'
                      : filtroMunicipio
                      ? `No hay eventos pasados de Sociedad Rural para ${filtroMunicipio}`
                      : 'No hay eventos finalizados de Sociedad Rural'
                    : filtroMunicipio
                    ? `No hay ${tab === 'upcoming' ? 'próximos eventos' : 'eventos pasados'} para ${filtroMunicipio}`
                    : tab === 'upcoming'
                    ? 'No hay eventos disponibles en este momento'
                    : 'No hay historial de eventos finalizados'}
                </p>

                <p className="text-xs text-stone-400 dark:text-stone-400 leading-relaxed">
                  {filtroOrigen === 'institucion'
                    ? novedades.length > 0
                      ? 'Aquí se muestran actividades con fecha. Hay novedades publicadas por instituciones disponibles en la pestaña Novedades.'
                      : 'Las actividades con fecha publicadas por las instituciones adheridas aparecerán aquí.'
                    : filtroMunicipio
                    ? 'Podés explorar otras localidades o ver todos los eventos.'
                    : tab === 'upcoming'
                    ? 'Pronto se publicarán nuevas actividades y novedades.'
                    : 'Los eventos pasados aparecerán aquí una vez que hayan finalizado.'}
                </p>

                <div className="pt-2 flex flex-wrap items-center justify-center gap-2">
                  {filtroOrigen === 'institucion' && novedades.length > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        setTab('novedades');
                        cachedTab = 'novedades';
                      }}
                      className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#1f3b2c] text-white text-[11px] font-bold uppercase tracking-wider shadow-sm active:scale-95 transition-all"
                    >
                      <span className="material-symbols-outlined text-[15px]">campaign</span>
                      Ver Novedades ({novedades.length})
                    </button>
                  )}

                  {filtroOrigen !== 'todos' && countTodos > 0 && (
                    <button
                      type="button"
                      onClick={() => setFiltroOrigen('todos')}
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-400 text-[11px] font-bold uppercase tracking-wider hover:bg-emerald-50 dark:hover:bg-emerald-900/20 active:scale-95 transition-all"
                    >
                      Ver todos ({countTodos})
                    </button>
                  )}

                  {filtroMunicipio && (
                    <button
                      type="button"
                      onClick={handleClearFilter}
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border border-stone-200 dark:border-stone-700 text-stone-600 dark:text-stone-300 text-[11px] font-bold uppercase tracking-wider hover:bg-stone-100 dark:hover:bg-stone-800 active:scale-95 transition-all"
                    >
                      <span className="material-symbols-outlined text-[14px]">public</span>
                      Ver todas las localidades
                    </button>
                  )}
                </div>
              </div>
            </div>
          ) : (
            <div className={isNative ? 'flex flex-col space-y-5' : 'grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6 max-w-7xl mx-auto w-full'}>
              {displayedEvents.map(ev => {
                const esInstitucion = ev.origen === 'institucion' || ev.fuente === 'institucion';
                // Null-safe: soporte para eventos_sociales (fecha) y actividades institucionales (fecha_evento)
                const fechaStr = ev.fecha_evento || ev.fecha || ((ev as any).metadata?.timestamp ? (ev as any).metadata.timestamp.split('T')[0] : null);
                const dateObj = fechaStr ? new Date(fechaStr.slice(0, 10) + 'T12:00:00') : null;
                const month = dateObj ? dateObj.toLocaleDateString('es-AR', { month: 'short' }) : null;
                const day = dateObj ? dateObj.toLocaleDateString('es-AR', { day: '2-digit' }) : null;
                const esSocial = ev.tipo === 'Social';
                const rawHora = ev.hora || ev.horario || '';
                const horaDisplay = formatHoraDisplay(rawHora, esInstitucion);
                const lugarDisplay = ev.lugar && ev.lugar !== 'A definir' ? ev.lugar : null;
                const fotosCount = Array.isArray(ev.imagenes) ? ev.imagenes.length : 0;

                return (
                  <div
                    key={`${ev.origen || 'sr'}-${ev.id}`}
                    onClick={(e) => {
                      e.preventDefault();
                      e.stopPropagation();

                      if (navigatingRef.current) return;

                      navigatingRef.current = true;

                      if (esInstitucion) {
                        navigate(`/instituciones/publicacion/${ev.publicacion_id || ev.id}`, { replace: false });
                      } else if (ev.slug) {
                        navigate(`/eventos/${ev.slug}`, { replace: false });
                      } else {
                        const link = ev.link_instagram || ev.link_facebook || ev.link_externo;
                        if (link) {
                          window.open(link, '_blank', 'noopener,noreferrer');
                        }
                      }

                      setTimeout(() => {
                        navigatingRef.current = false;
                      }, 700);
                    }}
                    className={`group relative flex flex-col overflow-hidden rounded-[2rem] shadow-sm hover:shadow-md cursor-pointer active:scale-[0.98] transition-all ${
                      esInstitucion
                        ? 'bg-white dark:bg-stone-800 border-2 border-emerald-700/25 dark:border-emerald-700/40'
                        : 'bg-[#f4eedd] dark:bg-stone-800 border border-[#e5dfce] dark:border-stone-700/50'
                    }`}
                  >

                    {/* Imagen del evento (o banner oficial SRNC si falta/falla la imagen) */}
                    <div className="relative w-full aspect-[16/9] bg-gradient-to-br from-[#edf3ea] via-[#f8f5ec] to-[#e4ede0] dark:from-stone-800 dark:via-stone-900 dark:to-stone-800 overflow-hidden">
                      {getImage(ev) ? (
                        <>
                          <img
                            src={getImage(ev)!}
                            alt={ev.titulo}
                            loading="lazy"
                            referrerPolicy="no-referrer"
                            onError={() => {
                              const key = `${ev.origen || 'sr'}-${ev.id}`;
                              setFailedImageIds((prev) => (prev[key] ? prev : { ...prev, [key]: true }));
                            }}
                            className="absolute inset-0 w-full h-full object-cover transition-transform duration-700 group-hover:scale-110"
                          />
                          <div className="absolute inset-0 bg-gradient-to-t from-stone-900/60 to-transparent"></div>
                        </>
                      ) : (
                        <div className="absolute inset-0 flex flex-col items-center justify-center p-4">
                          <div className="size-28 rounded-full bg-white shadow-md border-2 border-[#245b31]/15 overflow-hidden flex items-center justify-center">
                            <img
                              src={logoSrnc}
                              alt="Sociedad Rural del Norte de Corrientes"
                              loading="lazy"
                              className="w-full h-full object-cover scale-[1.16]"
                            />
                          </div>
                        </div>
                      )}

                      {/* Badge tipo — diferenciado para Institución vs Sociedad Rural / Social */}
                      <div className={`absolute top-4 left-4 text-white text-[9px] font-black px-3 py-1.5 rounded-full uppercase tracking-[0.16em] shadow-lg flex items-center gap-1.5 ${getBadgeClass(ev.tipo, esInstitucion)}`}>
                        {esInstitucion && <span className="material-symbols-outlined text-[12px]">account_balance</span>}
                        {esSocial && <span style={{ fontSize: '10px' }}>📱</span>}
                        {esInstitucion ? 'Institución' : (ev.tipo?.trim() || 'Sociedad Rural')}
                      </div>

                      {esInstitucion && fotosCount > 1 && (
                        <div className="absolute bottom-3 left-4 bg-black/60 text-white text-[10px] font-bold px-2.5 py-1 rounded-full backdrop-blur-sm">
                          {fotosCount} fotos
                        </div>
                      )}

                      {/* Badge fecha — null-safe */}
                      {dateObj ? (
                        <div className="absolute top-4 right-4 bg-white/90 dark:bg-stone-900/90 backdrop-blur-md px-3 py-2 rounded-2xl flex flex-col items-center shadow-lg border border-stone-200/50">
                          <span className="text-[10px] font-black text-emerald-700 leading-none uppercase tracking-tighter">{month}</span>
                          <span className="text-2xl font-black text-stone-900 dark:text-stone-100 leading-none mt-1">{day}</span>
                        </div>
                      ) : (
                        <div className="absolute top-4 right-4 bg-white/90 dark:bg-stone-900/90 backdrop-blur-md px-3 py-1.5 rounded-2xl flex flex-col items-center shadow-lg border border-stone-200/50">
                          <span className="text-[9px] font-black text-stone-400 leading-none uppercase tracking-tighter">Fecha</span>
                          <span className="text-[10px] font-black text-stone-500 dark:text-stone-400 leading-none mt-0.5">A confirmar</span>
                        </div>
                      )}
                    </div>

                    {/* Decoración vegetal */}
                    <div className="absolute -bottom-4 -right-4 w-24 h-24 text-[#8b9172] dark:text-stone-600 opacity-20 group-hover:opacity-30 transition-opacity pointer-events-none z-0">
                      <svg viewBox="0 0 100 100" fill="currentColor" xmlns="http://www.w3.org/2000/svg">
                        <path d="M50 100 C 50 70, 70 50, 90 40 C 70 45, 55 60, 50 80 C 45 60, 30 45, 10 40 C 30 50, 50 70, 50 100 Z" />
                        <path d="M50 70 C 50 50, 70 30, 80 20 C 65 30, 55 45, 50 60 C 45 45, 35 30, 20 20 C 30 30, 50 50, 50 70 Z" />
                      </svg>
                    </div>

                    {/* Contenido */}
                    <div className="flex flex-col p-5 gap-3 relative z-10">
                      <div>
                        {/* Identificación de la institución organizadora */}
                        {esInstitucion && ev.institucion && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              navigate(`/instituciones/${ev.institucion!.id}`);
                            }}
                            className="mb-3 w-full flex items-center justify-between gap-2 px-3 py-2 rounded-xl bg-emerald-50/90 dark:bg-emerald-950/40 border border-emerald-200/70 dark:border-emerald-800/50 hover:bg-emerald-100/80 dark:hover:bg-emerald-900/40 transition-colors text-left"
                          >
                            <div className="flex items-center gap-2 min-w-0">
                              <div className="size-7 rounded-lg bg-white dark:bg-stone-800 border border-emerald-200/70 overflow-hidden flex items-center justify-center shrink-0">
                                {ev.institucion.logo_url ? (
                                  <img
                                    src={ev.institucion.logo_url}
                                    alt={ev.institucion.denominacion}
                                    loading="lazy"
                                    className="w-full h-full object-cover"
                                  />
                                ) : (
                                  <span className="material-symbols-outlined text-sm text-[#1f3b2c] dark:text-emerald-400">
                                    account_balance
                                  </span>
                                )}
                              </div>
                              <div className="min-w-0">
                                <p className="text-[11px] font-extrabold text-[#1f3b2c] dark:text-emerald-300 truncate">
                                  {ev.institucion.denominacion}
                                </p>
                                {ev.institucion.municipio && (
                                  <p className="text-[10px] font-semibold text-emerald-700/80 dark:text-emerald-400/80 truncate">
                                    {ev.institucion.municipio}
                                  </p>
                                )}
                              </div>
                            </div>
                            <span className="text-[10px] font-black uppercase tracking-wider text-emerald-800 dark:text-emerald-300 shrink-0">
                              Ver perfil →
                            </span>
                          </button>
                        )}

                        <h3 className="text-stone-800 dark:text-stone-100 text-lg font-bold leading-tight font-display italic pr-4 uppercase tracking-tighter">
                          {ev.titulo}
                        </h3>
                        <p className="text-xs text-stone-600 dark:text-stone-400 mt-2 line-clamp-2 leading-relaxed">
                          {ev.descripcion}
                        </p>

                        <div className="mt-4 flex flex-col gap-2">
                          {/* Ubicación — null-safe */}
                          {lugarDisplay ? (
                            <a
                              href={`https://maps.google.com/?q=${encodeURIComponent(lugarDisplay)}`}
                              target="_blank"
                              rel="noopener noreferrer"
                              onClick={(e) => e.stopPropagation()}
                              className="flex items-center gap-2 text-stone-700 dark:text-stone-300 text-[11px] font-bold hover:text-emerald-700 transition-colors"
                            >
                              <div className="size-7 rounded-full bg-emerald-700/10 text-emerald-700 flex items-center justify-center">
                                <span className="material-symbols-outlined text-[16px]">location_on</span>
                              </div>
                              <span className="underline decoration-stone-300 underline-offset-2">{lugarDisplay}</span>
                            </a>
                          ) : (
                            <div className="flex items-center gap-2 text-stone-400 text-[11px] font-bold">
                              <div className="size-7 rounded-full bg-stone-100 dark:bg-stone-700 text-stone-400 flex items-center justify-center">
                                <span className="material-symbols-outlined text-[16px]">location_off</span>
                              </div>
                              <span>Lugar a confirmar</span>
                            </div>
                          )}

                          {/* Horario — null-safe */}
                          {horaDisplay ? (
                            <div className="flex items-center gap-2 text-stone-700 dark:text-stone-300 text-[11px] font-bold">
                              <div className="size-7 rounded-full bg-emerald-700/10 text-emerald-700 flex items-center justify-center">
                                <span className="material-symbols-outlined text-[16px]">schedule</span>
                              </div>
                              <span>{horaDisplay}</span>
                            </div>
                          ) : esSocial ? (
                            <div className="flex items-center gap-2 text-stone-400 text-[11px]">
                              <div className="size-7 rounded-full bg-purple-100 dark:bg-purple-900/30 text-purple-500 flex items-center justify-center">
                                <span className="material-symbols-outlined text-[16px]">photo_camera</span>
                              </div>
                              <span className="font-semibold text-stone-500 dark:text-stone-400">Publicación de redes sociales</span>
                            </div>
                          ) : null}
                        </div>

                        {/* Botones Condicionales de Redes Sociales y Links */}
                        {( (ev.link_instagram && ev.link_instagram.trim() !== "") || 
                           (ev.link_facebook && ev.link_facebook.trim() !== "") || 
                           (ev.link_whatsapp && ev.link_whatsapp.trim() !== "") || 
                           (ev.link_externo && ev.link_externo.trim() !== "") ) && (
                          <div className="mt-4 pt-4 border-t border-stone-200/50 dark:border-stone-700/50 flex flex-wrap gap-2">
                            {ev.link_instagram && ev.link_instagram.trim() !== "" && (
                              <a href={ev.link_instagram} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-gradient-to-tr from-yellow-400 via-pink-500 to-purple-500 text-white text-[10px] font-bold uppercase tracking-widest hover:scale-105 transition-transform shadow-sm">
                                <span className="material-symbols-outlined text-[14px]">photo_camera</span> IG
                              </a>
                            )}
                            {ev.link_facebook && ev.link_facebook.trim() !== "" && (
                              <a href={ev.link_facebook} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-[#1877F2] text-white text-[10px] font-bold uppercase tracking-widest hover:scale-105 transition-transform shadow-sm">
                                <span className="material-symbols-outlined text-[14px]">thumb_up</span> FB
                              </a>
                            )}
                            {ev.link_whatsapp && ev.link_whatsapp.trim() !== "" && (
                              <a href={ev.link_whatsapp.startsWith('http') ? ev.link_whatsapp : `https://wa.me/${ev.link_whatsapp.replace(/[^0-9]/g, '')}`} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-[#25D366] text-white text-[10px] font-bold uppercase tracking-widest hover:scale-105 transition-transform shadow-sm">
                                <span className="material-symbols-outlined text-[14px]">chat</span> WhatsApp
                              </a>
                            )}
                            {ev.link_externo && ev.link_externo.trim() !== "" && (
                              <a href={ev.link_externo} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-stone-800 dark:bg-stone-200 text-white dark:text-stone-900 text-[10px] font-bold uppercase tracking-widest hover:scale-105 transition-transform shadow-sm">
                                <span className="material-symbols-outlined text-[14px]">link</span> Entradas
                              </a>
                            )}
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </main>
        <BottomNav />
      </div >
    </div >
  );
}
