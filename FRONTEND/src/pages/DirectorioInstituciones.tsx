import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import BottomNav from '../components/BottomNav';
import paisaje from '../assets/paisaje.webp';
import { usePlatform } from '../hooks/usePlatform';
import { InstitucionPerfilCompleto } from '../types/institucionContenido';
import { fetchDirectorioInstituciones } from '../services/institucionContenidoApi';

const API = import.meta.env.VITE_API_URL || 'https://backend.agentech.ar';

function normalizeText(value?: string | null): string {
    if (!value) return '';
    return value
        .toLowerCase()
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .trim();
}

export default function DirectorioInstituciones() {
    const navigate = useNavigate();
    const { isNative } = usePlatform();
    const scrollRef = useRef<HTMLDivElement>(null);

    const [instituciones, setInstituciones] = useState<InstitucionPerfilCompleto[]>([]);
    const [municipios, setMunicipios] = useState<{ id: string; nombre: string }[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');

    const [busqueda, setBusqueda] = useState('');
    const [filtroMunicipio, setFiltroMunicipio] = useState('');
    const [filtroTipo, setFiltroTipo] = useState('');

    const loadData = async () => {
        setLoading(true);
        setError('');
        try {
            const [instRes, munRes] = await Promise.all([
                fetchDirectorioInstituciones(),
                fetch(`${API}/api/municipios`)
                    .then((r) => r.json())
                    .catch(() => ({ municipios: [] })),
            ]);
            setInstituciones(instRes.instituciones || []);
            const munList = (munRes.municipios || []).sort((a: any, b: any) =>
                String(a.nombre || '').localeCompare(String(b.nombre || ''))
            );
            setMunicipios(munList);
        } catch (err: any) {
            setError(err?.message || 'No se pudo cargar el directorio de instituciones.');
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        loadData();
    }, []);

    const tiposDisponibles = useMemo(() => {
        const set = new Set<string>();
        instituciones.forEach((inst) => {
            if (inst.tipo_institucion && inst.tipo_institucion.trim()) {
                set.add(inst.tipo_institucion.trim());
            }
        });
        return Array.from(set).sort((a, b) => a.localeCompare(b));
    }, [instituciones]);

    const municipiosOpciones = useMemo(() => {
        const set = new Set<string>(municipios.map((m) => m.nombre));
        instituciones.forEach((inst) => {
            if (inst.municipio && inst.municipio.trim()) set.add(inst.municipio.trim());
        });
        return Array.from(set).sort((a, b) => a.localeCompare(b));
    }, [municipios, instituciones]);

    const filtradas = useMemo(() => {
        const q = normalizeText(busqueda);
        const munQ = normalizeText(filtroMunicipio);
        const tipoQ = normalizeText(filtroTipo);

        return instituciones.filter((inst) => {
            if (munQ && normalizeText(inst.municipio) !== munQ) return false;
            if (tipoQ && normalizeText(inst.tipo_institucion) !== tipoQ) return false;
            if (q) {
                const haystack = normalizeText(
                    `${inst.denominacion || ''} ${inst.tipo_institucion || ''} ${inst.municipio || ''} ${inst.descripcion || ''}`
                );
                if (!haystack.includes(q)) return false;
            }
            return true;
        });
    }, [instituciones, busqueda, filtroMunicipio, filtroTipo]);

    const hayFiltros = Boolean(busqueda.trim() || filtroMunicipio || filtroTipo);

    const limpiarFiltros = () => {
        setBusqueda('');
        setFiltroMunicipio('');
        setFiltroTipo('');
    };

    return (
        <div
            ref={scrollRef}
            className={`relative min-h-screen flex flex-col font-display bg-stone-50 dark:bg-stone-900 text-stone-900 dark:text-stone-100 overflow-x-hidden ${
                isNative ? 'max-w-md mx-auto shadow-2xl' : 'w-full'
            }`}
        >
            {/* Fondo sutil */}
            <div
                className="fixed inset-0 z-0 pointer-events-none opacity-[0.03] dark:opacity-[0.05]"
                style={{
                    backgroundImage: `url(${paisaje})`,
                    backgroundSize: 'cover',
                    backgroundPosition: 'center',
                    backgroundRepeat: 'no-repeat',
                }}
            />

            <div className="relative z-10 flex-1 flex flex-col">
                {/* Header */}
                <header className="sticky top-0 z-30 bg-gradient-to-br from-[#1f3b2c] to-[#2e523d] text-white shadow-md">
                    <div className="max-w-5xl mx-auto px-4 pt-safe-10 pb-4 flex items-center gap-3">
                        <Link
                            to="/home"
                            className="size-10 rounded-full bg-white/15 hover:bg-white/25 flex items-center justify-center shrink-0 transition-colors"
                            aria-label="Volver al inicio"
                        >
                            <span className="material-symbols-outlined text-xl">arrow_back</span>
                        </Link>
                        <div className="min-w-0 flex-1">
                            <p className="text-[10px] font-black uppercase tracking-[0.25em] text-emerald-200/85">
                                Sociedad Rural
                            </p>
                            <h1 className="text-xl font-extrabold leading-tight truncate">
                                Instituciones Adheridas
                            </h1>
                        </div>
                        <span className="px-2.5 py-1 rounded-full bg-white/15 text-[11px] font-bold shrink-0">
                            {filtradas.length}
                        </span>
                    </div>
                </header>

                {/* Filtros */}
                <section className="max-w-5xl w-full mx-auto px-4 pt-4 pb-2 space-y-3">
                    {/* Búsqueda */}
                    <div className="flex items-center gap-2 px-3.5 h-12 rounded-2xl bg-white dark:bg-stone-800 border border-stone-200 dark:border-stone-700 shadow-sm focus-within:border-emerald-600 focus-within:ring-2 focus-within:ring-emerald-600/20">
                        <span className="material-symbols-outlined text-stone-400 text-xl">search</span>
                        <input
                            type="text"
                            value={busqueda}
                            onChange={(e) => setBusqueda(e.target.value)}
                            placeholder="Buscar por nombre, actividad o localidad..."
                            className="flex-1 bg-transparent text-sm outline-none text-stone-800 dark:text-stone-100 placeholder:text-stone-400"
                        />
                        {busqueda && (
                            <button
                                type="button"
                                onClick={() => setBusqueda('')}
                                className="size-6 rounded-full bg-stone-100 dark:bg-stone-700 flex items-center justify-center text-stone-500"
                                aria-label="Limpiar búsqueda"
                            >
                                <span className="material-symbols-outlined text-sm">close</span>
                            </button>
                        )}
                    </div>

                    {/* Filtro por localidad */}
                    <div className="flex items-center gap-2">
                        <div className="relative flex-1">
                            <span className="material-symbols-outlined absolute left-3 top-1/2 -translate-y-1/2 text-emerald-700 dark:text-emerald-400 text-lg pointer-events-none">
                                location_on
                            </span>
                            <select
                                value={filtroMunicipio}
                                onChange={(e) => setFiltroMunicipio(e.target.value)}
                                aria-label="Filtrar por localidad"
                                className="w-full h-11 pl-10 pr-8 rounded-xl bg-white dark:bg-stone-800 border border-stone-200 dark:border-stone-700 text-xs font-bold text-stone-700 dark:text-stone-200 outline-none focus:border-emerald-600"
                            >
                                <option value="">Todas las localidades</option>
                                {municipiosOpciones.map((m) => (
                                    <option key={m} value={m}>
                                        {m}
                                    </option>
                                ))}
                            </select>
                        </div>

                        {hayFiltros && (
                            <button
                                type="button"
                                onClick={limpiarFiltros}
                                className="h-11 px-3.5 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 text-xs font-bold shrink-0"
                            >
                                Limpiar
                            </button>
                        )}
                    </div>

                    {/* Filtro por tipo de institución */}
                    {tiposDisponibles.length > 0 && (
                        <div className="flex gap-2 overflow-x-auto pb-1 no-scrollbar">
                            <button
                                type="button"
                                onClick={() => setFiltroTipo('')}
                                className={`shrink-0 px-3.5 py-1.5 rounded-full text-xs font-bold transition-colors ${
                                    !filtroTipo
                                        ? 'bg-[#1f3b2c] text-white shadow-sm'
                                        : 'bg-white dark:bg-stone-800 text-stone-600 dark:text-stone-300 border border-stone-200 dark:border-stone-700'
                                }`}
                            >
                                Todos los tipos
                            </button>
                            {tiposDisponibles.map((tipo) => (
                                <button
                                    key={tipo}
                                    type="button"
                                    onClick={() => setFiltroTipo(filtroTipo === tipo ? '' : tipo)}
                                    className={`shrink-0 px-3.5 py-1.5 rounded-full text-xs font-bold transition-colors ${
                                        filtroTipo === tipo
                                            ? 'bg-[#1f3b2c] text-white shadow-sm'
                                            : 'bg-white dark:bg-stone-800 text-stone-600 dark:text-stone-300 border border-stone-200 dark:border-stone-700'
                                    }`}
                                >
                                    {tipo}
                                </button>
                            ))}
                        </div>
                    )}
                </section>

                {/* Listado */}
                <main className="max-w-5xl w-full mx-auto flex-1 px-4 pt-2 pb-28">
                    {loading ? (
                        <div className="flex flex-col items-center justify-center py-20 gap-3 text-stone-400">
                            <span className="material-symbols-outlined text-4xl animate-spin text-emerald-700">
                                autorenew
                            </span>
                            <p className="text-xs font-bold uppercase tracking-widest">
                                Cargando instituciones...
                            </p>
                        </div>
                    ) : error ? (
                        <div className="bg-red-50 dark:bg-red-950/30 border border-red-200 dark:border-red-800 rounded-2xl p-6 text-center space-y-3 my-6">
                            <span className="material-symbols-outlined text-3xl text-red-500">error</span>
                            <p className="text-sm font-bold text-red-700 dark:text-red-300">{error}</p>
                            <button
                                type="button"
                                onClick={loadData}
                                className="px-4 py-2 rounded-xl bg-red-600 text-white text-xs font-bold"
                            >
                                Reintentar
                            </button>
                        </div>
                    ) : filtradas.length === 0 ? (
                        <div className="flex flex-col items-center justify-center py-16 text-center gap-3">
                            <div className="size-16 rounded-2xl bg-stone-100 dark:bg-stone-800 flex items-center justify-center">
                                <span className="material-symbols-outlined text-3xl text-stone-400">
                                    account_balance
                                </span>
                            </div>
                            <p className="text-sm font-bold text-stone-700 dark:text-stone-200">
                                {hayFiltros
                                    ? 'No encontramos instituciones con esos filtros'
                                    : 'Aún no hay instituciones adheridas disponibles'}
                            </p>
                            <p className="text-xs text-stone-500 dark:text-stone-400 max-w-xs">
                                {hayFiltros
                                    ? 'Probá limpiando la búsqueda o seleccionando otra localidad.'
                                    : 'Cuando la Sociedad Rural habilite nuevas instituciones aparecerán aquí.'}
                            </p>
                            {hayFiltros && (
                                <button
                                    type="button"
                                    onClick={limpiarFiltros}
                                    className="mt-2 px-4 py-2 rounded-xl bg-emerald-700 text-white text-xs font-bold"
                                >
                                    Ver todas las instituciones
                                </button>
                            )}
                        </div>
                    ) : (
                        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 mt-2">
                            {filtradas.map((inst) => (
                                <article
                                    key={inst.id}
                                    onClick={() => navigate(`/instituciones/${inst.id}`)}
                                    className="group cursor-pointer bg-white dark:bg-stone-800 rounded-2xl border border-stone-200/80 dark:border-stone-700/70 p-4 shadow-sm hover:shadow-md hover:border-emerald-500/50 active:scale-[0.99] transition-all flex flex-col gap-3"
                                >
                                    <div className="flex items-start gap-3.5">
                                        <div className="size-14 rounded-2xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200/70 dark:border-emerald-800/50 overflow-hidden flex items-center justify-center shrink-0">
                                            {inst.logo_url ? (
                                                <img
                                                    src={inst.logo_url}
                                                    alt={inst.denominacion}
                                                    loading="lazy"
                                                    className="w-full h-full object-cover"
                                                />
                                            ) : (
                                                <span className="material-symbols-outlined text-2xl text-[#1f3b2c] dark:text-emerald-400">
                                                    account_balance
                                                </span>
                                            )}
                                        </div>

                                        <div className="min-w-0 flex-1">
                                            {inst.tipo_institucion && (
                                                <span className="inline-block px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-emerald-100/80 dark:bg-emerald-900/40 text-emerald-800 dark:text-emerald-300 mb-1">
                                                    {inst.tipo_institucion}
                                                </span>
                                            )}
                                            <h2 className="text-base font-extrabold text-stone-800 dark:text-stone-100 leading-snug line-clamp-2 group-hover:text-emerald-700 dark:group-hover:text-emerald-400 transition-colors">
                                                {inst.denominacion}
                                            </h2>
                                            {inst.municipio && (
                                                <p className="text-xs text-stone-500 dark:text-stone-400 flex items-center gap-1 mt-1">
                                                    <span className="material-symbols-outlined text-[14px] text-emerald-700 dark:text-emerald-400">
                                                        location_on
                                                    </span>
                                                    <span className="truncate">{inst.municipio}</span>
                                                </p>
                                            )}
                                        </div>
                                    </div>

                                    {inst.descripcion && (
                                        <p className="text-xs text-stone-600 dark:text-stone-300 line-clamp-2 leading-relaxed">
                                            {inst.descripcion}
                                        </p>
                                    )}

                                    <div className="mt-auto pt-2.5 border-t border-stone-100 dark:border-stone-700/60 flex items-center justify-between text-xs font-bold text-[#1f3b2c] dark:text-emerald-400">
                                        <span>Ver perfil, actividades y servicios</span>
                                        <span className="material-symbols-outlined text-base group-hover:translate-x-0.5 transition-transform">
                                            arrow_forward
                                        </span>
                                    </div>
                                </article>
                            ))}
                        </div>
                    )}
                </main>
            </div>

            <BottomNav scrollContainerRef={scrollRef} />
        </div>
    );
}
