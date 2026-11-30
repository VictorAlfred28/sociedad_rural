import React, { useEffect, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import BottomNav from '../components/BottomNav';
import {
    InstitucionPerfilCompleto,
    PublicacionInstitucion,
    TAB_LABELS_INSTITUCION,
    TabInstitucion,
} from '../types/institucionContenido';
import { fetchInstitucionPerfilPublico } from '../services/institucionContenidoApi';
import { InstitucionPublicacionCard } from '../components/instituciones/InstitucionPublicacionCard';

const VALID_TABS: TabInstitucion[] = ['informacion', 'actividades', 'servicios', 'novedades', 'contacto'];

export default function InstitucionPublicPerfil() {
    const { id } = useParams<{ id: string }>();
    const [searchParams] = useSearchParams();
    const navigate = useNavigate();

    const initialTabParam = searchParams.get('tab') as TabInstitucion | null;
    const [activeTab, setActiveTab] = useState<TabInstitucion>(
        initialTabParam && VALID_TABS.includes(initialTabParam) ? initialTabParam : 'informacion'
    );
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');
    const [institucion, setInstitucion] = useState<InstitucionPerfilCompleto | null>(null);
    const [actividades, setActividades] = useState<PublicacionInstitucion[]>([]);
    const [servicios, setServicios] = useState<PublicacionInstitucion[]>([]);
    const [novedades, setNovedades] = useState<PublicacionInstitucion[]>([]);

    useEffect(() => {
        if (!id) return;
        setLoading(true);
        setError('');
        fetchInstitucionPerfilPublico(id)
            .then((data) => {
                setInstitucion(data.institucion);
                setActividades(data.actividades || []);
                setServicios(data.servicios || []);
                setNovedades(data.novedades || []);
            })
            .catch((err: any) => setError(err?.message || 'No se pudo cargar el perfil de la institución.'))
            .finally(() => setLoading(false));
    }, [id]);

    const formatWhatsAppHref = (raw?: string | null) => {
        if (!raw) return null;
        const digits = raw.replace(/\D/g, '');
        if (!digits) return null;
        const full = digits.length === 10 ? `549${digits}` : digits;
        return `https://wa.me/${full}`;
    };

    const currentList =
        activeTab === 'actividades' ? actividades : activeTab === 'servicios' ? servicios : novedades;

    return (
        <div className="min-h-screen flex flex-col font-display bg-stone-50 dark:bg-stone-900 text-stone-900 dark:text-stone-100 pb-28">
            <header className="relative bg-gradient-to-br from-[#1f3b2c] to-[#2e523d] text-white rounded-b-[28px] shadow-lg overflow-hidden">
                {institucion?.imagen_portada_url && (
                    <div className="absolute inset-0">
                        <img
                            src={institucion.imagen_portada_url}
                            alt={institucion.denominacion}
                            loading="lazy"
                            className="w-full h-full object-cover opacity-35"
                        />
                        <div className="absolute inset-0 bg-gradient-to-t from-[#1a3325] via-[#1f3b2c]/75 to-[#1f3b2c]/55" />
                    </div>
                )}

                <div className="relative z-10 px-5 pt-safe-10 pb-6">
                    <button
                        type="button"
                        onClick={() => navigate(-1)}
                        className="mb-3 w-9 h-9 rounded-full bg-white/15 hover:bg-white/25 flex items-center justify-center"
                    >
                        <span className="material-symbols-outlined text-lg">arrow_back</span>
                    </button>

                    <div className="flex items-center gap-3.5">
                        <div className="w-16 h-16 rounded-2xl bg-white/15 border border-white/25 overflow-hidden flex items-center justify-center shrink-0">
                            {institucion?.logo_url ? (
                                <img
                                    src={institucion.logo_url}
                                    alt={institucion.denominacion}
                                    loading="lazy"
                                    className="w-full h-full object-cover"
                                />
                            ) : (
                                <span className="material-symbols-outlined text-3xl text-emerald-100">account_balance</span>
                            )}
                        </div>
                        <div className="min-w-0">
                            <p className="text-emerald-200/85 text-[10px] font-black uppercase tracking-widest">
                                {institucion?.tipo_institucion || 'Institución Adherida'}
                            </p>
                            <h1 className="text-xl font-extrabold leading-tight">
                                {institucion?.denominacion || 'Institución'}
                            </h1>
                            {institucion?.municipio && (
                                <p className="text-xs text-emerald-100/85 mt-0.5">
                                    {institucion.municipio} · {institucion.provincia || 'Corrientes'}
                                </p>
                            )}
                        </div>
                    </div>
                </div>
            </header>

            <nav className="sticky top-0 z-20 bg-stone-50/95 dark:bg-stone-900/95 backdrop-blur-md border-b border-stone-200 dark:border-stone-800 px-3 py-2.5 pt-safe-2-5">
                <div className="max-w-3xl mx-auto flex gap-1.5 overflow-x-auto no-scrollbar">
                    {TAB_LABELS_INSTITUCION.map((tab) => {
                        const isActive = activeTab === tab.id;
                        return (
                            <button
                                key={tab.id}
                                type="button"
                                onClick={() => setActiveTab(tab.id)}
                                className={`shrink-0 flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold transition-all ${
                                    isActive
                                        ? 'bg-emerald-700 text-white shadow-sm'
                                        : 'bg-white dark:bg-stone-800 text-stone-600 dark:text-stone-300 border border-stone-200 dark:border-stone-700'
                                }`}
                            >
                                <span className="material-symbols-outlined text-base">{tab.icon}</span>
                                <span>{tab.label}</span>
                            </button>
                        );
                    })}
                </div>
            </nav>

            <main className="flex-1 px-4 pt-5 max-w-3xl w-full mx-auto">
                {loading ? (
                    <div className="py-16 flex flex-col items-center gap-3 text-stone-400">
                        <div className="w-8 h-8 border-2 border-emerald-600 border-t-transparent rounded-full animate-spin" />
                        <span className="text-sm">Cargando institución...</span>
                    </div>
                ) : error || !institucion ? (
                    <div className="bg-white dark:bg-stone-800 rounded-2xl border border-stone-200 dark:border-stone-700 p-8 text-center">
                        <span className="material-symbols-outlined text-4xl text-stone-400 mb-2">error_outline</span>
                        <p className="text-sm font-bold">{error || 'Institución no encontrada'}</p>
                    </div>
                ) : activeTab === 'informacion' ? (
                    <div className="bg-white dark:bg-stone-800 rounded-2xl border border-stone-200 dark:border-stone-700 p-5 space-y-4 shadow-sm">
                        {institucion.descripcion && (
                            <div>
                                <h2 className="text-xs font-black uppercase tracking-wider text-emerald-700 dark:text-emerald-400 mb-1">
                                    Sobre la Institución
                                </h2>
                                <p className="text-sm text-stone-700 dark:text-stone-300 whitespace-pre-line leading-relaxed">
                                    {institucion.descripcion}
                                </p>
                            </div>
                        )}
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm pt-2 border-t border-stone-100 dark:border-stone-700">
                            <div>
                                <span className="text-[11px] font-bold uppercase text-stone-400 block">Tipo</span>
                                <span className="font-semibold">{institucion.tipo_institucion || 'Institución'}</span>
                            </div>
                            <div>
                                <span className="text-[11px] font-bold uppercase text-stone-400 block">Localidad</span>
                                <span className="font-semibold">{institucion.municipio || '-'}</span>
                            </div>
                            <div>
                                <span className="text-[11px] font-bold uppercase text-stone-400 block">Dirección</span>
                                <span className="font-semibold">{institucion.domicilio_fisico}</span>
                            </div>
                            <div>
                                <span className="text-[11px] font-bold uppercase text-stone-400 block">Autoridad / Presidente</span>
                                <span className="font-semibold">{institucion.presidente_nombre}</span>
                            </div>
                            {institucion.personeria_juridica && (
                                <div>
                                    <span className="text-[11px] font-bold uppercase text-stone-400 block">Personería Jurídica</span>
                                    <span className="font-semibold">{institucion.personeria_juridica}</span>
                                </div>
                            )}
                        </div>
                        {institucion.info_adicional && (
                            <div className="pt-3 border-t border-stone-100 dark:border-stone-700">
                                <span className="text-[11px] font-bold uppercase text-stone-400 block mb-1">
                                    Información General Relevante
                                </span>
                                <p className="text-sm text-stone-600 dark:text-stone-300 whitespace-pre-line">
                                    {institucion.info_adicional}
                                </p>
                            </div>
                        )}
                    </div>
                ) : activeTab === 'contacto' ? (
                    <div className="bg-white dark:bg-stone-800 rounded-2xl border border-stone-200 dark:border-stone-700 p-5 space-y-3 shadow-sm">
                        <h2 className="text-base font-extrabold mb-1">Canales de Contacto</h2>

                        {institucion.telefono && (
                            <a
                                href={`tel:${institucion.telefono}`}
                                className="flex items-center gap-3 p-3 rounded-xl bg-stone-50 dark:bg-stone-900/60 hover:bg-emerald-50 dark:hover:bg-emerald-950/30 transition-colors"
                            >
                                <span className="material-symbols-outlined text-emerald-700">call</span>
                                <div>
                                    <span className="text-[10px] font-bold uppercase text-stone-400 block">Teléfono</span>
                                    <span className="text-sm font-bold">{institucion.telefono}</span>
                                </div>
                            </a>
                        )}

                        {formatWhatsAppHref(institucion.whatsapp) && (
                            <a
                                href={formatWhatsAppHref(institucion.whatsapp)!}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="flex items-center gap-3 p-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/30 text-emerald-800 dark:text-emerald-300 font-bold text-sm"
                            >
                                <span className="material-symbols-outlined">chat</span>
                                <span>Enviar mensaje por WhatsApp ({institucion.whatsapp})</span>
                            </a>
                        )}

                        {institucion.email && (
                            <a
                                href={`mailto:${institucion.email}`}
                                className="flex items-center gap-3 p-3 rounded-xl bg-stone-50 dark:bg-stone-900/60 text-sm"
                            >
                                <span className="material-symbols-outlined text-emerald-700">mail</span>
                                <span className="font-semibold break-all">{institucion.email}</span>
                            </a>
                        )}

                        <div className="flex items-center gap-3 p-3 rounded-xl bg-stone-50 dark:bg-stone-900/60 text-sm">
                            <span className="material-symbols-outlined text-emerald-700">location_on</span>
                            <span>
                                {institucion.domicilio_fisico}
                                {institucion.municipio ? `, ${institucion.municipio}` : ''}
                            </span>
                        </div>

                        <div className="flex flex-wrap gap-2 pt-2">
                            {institucion.instagram_url && (
                                <a
                                    href={institucion.instagram_url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="px-3.5 py-2 rounded-xl bg-stone-100 dark:bg-stone-700 text-xs font-bold"
                                >
                                    Instagram
                                </a>
                            )}
                            {institucion.facebook_url && (
                                <a
                                    href={institucion.facebook_url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="px-3.5 py-2 rounded-xl bg-stone-100 dark:bg-stone-700 text-xs font-bold"
                                >
                                    Facebook
                                </a>
                            )}
                            {institucion.sitio_web && (
                                <a
                                    href={institucion.sitio_web}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="px-3.5 py-2 rounded-xl bg-stone-100 dark:bg-stone-700 text-xs font-bold"
                                >
                                    Sitio Web
                                </a>
                            )}
                            {institucion.ubicacion_maps && (
                                <a
                                    href={institucion.ubicacion_maps}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="px-3.5 py-2 rounded-xl bg-emerald-700 text-white text-xs font-bold flex items-center gap-1"
                                >
                                    <span className="material-symbols-outlined text-sm">map</span>
                                    Ver Ubicación
                                </a>
                            )}
                        </div>
                    </div>
                ) : currentList.length === 0 ? (
                    <div className="bg-white dark:bg-stone-800 rounded-2xl border border-stone-200 dark:border-stone-700 p-8 text-center">
                        <p className="text-sm font-bold text-stone-500">
                            Esta institución aún no publicó {activeTab}.
                        </p>
                    </div>
                ) : (
                    <div className="space-y-4">
                        {currentList.map((pub) => (
                            <InstitucionPublicacionCard key={pub.id} publicacion={pub} editable={false} />
                        ))}
                    </div>
                )}
            </main>

            <BottomNav />
        </div>
    );
}
