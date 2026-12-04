import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Capacitor } from '@capacitor/core';
import paisaje from '../assets/paisaje.webp';
import { PublicacionInstitucion } from '../types/institucionContenido';
import { fetchPublicacionPublicaDetalle } from '../services/institucionContenidoApi';

const TIPO_META: Record<string, { label: string; icon: string; badgeClass: string }> = {
    actividad: {
        label: 'Actividad Institucional',
        icon: 'event',
        badgeClass: 'bg-[#1f3b2c]',
    },
    novedad: {
        label: 'Novedad Institucional',
        icon: 'campaign',
        badgeClass: 'bg-amber-700',
    },
    servicio: {
        label: 'Servicio Institucional',
        icon: 'handyman',
        badgeClass: 'bg-teal-700',
    },
};

function formatWhatsAppHref(raw?: string | null): string | null {
    if (!raw) return null;
    const trimmed = raw.trim();
    if (/^https?:\/\//i.test(trimmed)) return trimmed;
    const digits = trimmed.replace(/\D/g, '');
    if (!digits) return null;
    const full = digits.length === 10 ? `549${digits}` : digits;
    return `https://wa.me/${full}`;
}

export default function InstitucionPublicacionDetalle() {
    const { pubId } = useParams<{ pubId: string }>();
    const navigate = useNavigate();

    const [pub, setPub] = useState<PublicacionInstitucion | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');
    const [currentSlide, setCurrentSlide] = useState(0);
    const [lightboxUrl, setLightboxUrl] = useState<string | null>(null);
    const [shareFeedback, setShareFeedback] = useState('');

    useEffect(() => {
        if (!pubId) return;
        let active = true;
        setLoading(true);
        setError('');
        fetchPublicacionPublicaDetalle(pubId)
            .then((res) => {
                if (!active) return;
                setPub(res.publicacion);
            })
            .catch((err: any) => {
                if (!active) return;
                setError(err?.message || 'No se pudo cargar la publicación.');
            })
            .finally(() => {
                if (active) setLoading(false);
            });
        return () => {
            active = false;
        };
    }, [pubId]);

    const handleBack = () => {
        if (window.history.length > 1) {
            navigate(-1);
        } else {
            navigate('/eventos', { replace: true });
        }
    };

    const handleShare = async () => {
        if (!pub) return;
        const shareTitle = pub.titulo;
        const shareText = `${pub.titulo}${pub.institucion?.denominacion ? ` — ${pub.institucion.denominacion}` : ''}`;
        const shareUrl = window.location.href;
        try {
            if (Capacitor.isNativePlatform()) {
                const { Share } = await import('@capacitor/share');
                await Share.share({
                    title: shareTitle,
                    text: shareText,
                    url: shareUrl,
                    dialogTitle: 'Compartir publicación',
                });
                return;
            }
            if (navigator.share) {
                await navigator.share({ title: shareTitle, text: shareText, url: shareUrl });
                return;
            }
            if (navigator.clipboard) {
                await navigator.clipboard.writeText(shareUrl);
                setShareFeedback('Enlace copiado');
                setTimeout(() => setShareFeedback(''), 2000);
            }
        } catch {
            // Cancelado por el usuario
        }
    };

    if (loading) {
        return (
            <div className="min-h-screen flex items-center justify-center bg-stone-50 dark:bg-stone-900">
                <div className="flex flex-col items-center gap-3 text-emerald-700">
                    <span className="material-symbols-outlined text-4xl animate-spin">autorenew</span>
                    <p className="text-xs font-bold uppercase tracking-widest">Cargando publicación...</p>
                </div>
            </div>
        );
    }

    if (error || !pub) {
        return (
            <div className="min-h-screen flex flex-col bg-stone-50 dark:bg-stone-900 text-stone-900 dark:text-stone-100 max-w-2xl mx-auto">
                <header className="p-4 pt-safe-4 flex items-center">
                    <button
                        type="button"
                        onClick={handleBack}
                        className="size-10 rounded-full hover:bg-stone-200 dark:hover:bg-stone-800 flex items-center justify-center"
                    >
                        <span className="material-symbols-outlined">arrow_back</span>
                    </button>
                </header>
                <div className="flex-1 flex flex-col items-center justify-center p-8 text-center gap-3">
                    <span className="material-symbols-outlined text-5xl text-stone-400">article</span>
                    <h1 className="text-lg font-extrabold">Publicación no disponible</h1>
                    <p className="text-sm text-stone-500 dark:text-stone-400 max-w-sm">
                        {error || 'Esta publicación fue retirada o ya no se encuentra disponible.'}
                    </p>
                    <button
                        type="button"
                        onClick={() => navigate('/eventos')}
                        className="mt-2 px-5 py-2.5 rounded-xl bg-[#1f3b2c] text-white text-xs font-bold uppercase tracking-wider"
                    >
                        Volver a Agenda y Novedades
                    </button>
                </div>
            </div>
        );
    }

    const meta = TIPO_META[pub.tipo] || TIPO_META.actividad;
    const imagenes = Array.isArray(pub.imagenes) ? pub.imagenes : [];
    const inst = pub.institucion as any;
    const fechaRef = pub.fecha_evento || (pub.created_at ? pub.created_at.slice(0, 10) : null);
    const fechaObj = fechaRef ? new Date(`${fechaRef.slice(0, 10)}T12:00:00`) : null;
    const lugarDisplay = pub.lugar && pub.lugar !== 'A definir' ? pub.lugar : null;
    const whatsappHref = formatWhatsAppHref(inst?.whatsapp || inst?.telefono);

    return (
        <div className="relative min-h-screen flex flex-col font-display bg-stone-50 dark:bg-stone-900 text-stone-900 dark:text-stone-100 md:max-w-3xl md:border-x md:border-stone-200 dark:md:border-stone-800 mx-auto shadow-2xl overflow-x-hidden">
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

            {/* Header */}
            <header className="sticky top-0 z-40 flex items-center justify-between px-4 py-3 pt-safe-3 bg-white/90 dark:bg-stone-900/90 backdrop-blur-md border-b border-stone-200/70 dark:border-stone-800">
                <button
                    type="button"
                    onClick={handleBack}
                    aria-label="Volver"
                    className="size-10 rounded-full bg-stone-100 dark:bg-stone-800 hover:bg-stone-200 dark:hover:bg-stone-700 flex items-center justify-center transition-colors"
                >
                    <span className="material-symbols-outlined">arrow_back</span>
                </button>
                <span className={`px-3 py-1 rounded-full text-white text-[10px] font-black uppercase tracking-widest flex items-center gap-1.5 ${meta.badgeClass}`}>
                    <span className="material-symbols-outlined text-[13px]">{meta.icon}</span>
                    {meta.label}
                </span>
                <button
                    type="button"
                    onClick={handleShare}
                    aria-label="Compartir"
                    className="size-10 rounded-full bg-stone-100 dark:bg-stone-800 hover:bg-stone-200 dark:hover:bg-stone-700 flex items-center justify-center transition-colors relative"
                >
                    <span className="material-symbols-outlined text-[20px]">share</span>
                    {shareFeedback && (
                        <span className="absolute -bottom-7 right-0 whitespace-nowrap px-2 py-0.5 rounded bg-stone-900 text-white text-[10px] font-bold">
                            {shareFeedback}
                        </span>
                    )}
                </button>
            </header>

            <main className="relative z-10 flex-1 pb-16">
                {/* Galería / Carrusel de imágenes */}
                {imagenes.length > 0 && (
                    <div className="relative w-full aspect-[16/10] bg-stone-900 overflow-hidden">
                        <div
                            className="w-full h-full flex overflow-x-auto snap-x snap-mandatory no-scrollbar"
                            onScroll={(e) => {
                                const el = e.currentTarget;
                                if (el.clientWidth > 0) {
                                    setCurrentSlide(Math.round(el.scrollLeft / el.clientWidth));
                                }
                            }}
                        >
                            {imagenes.map((url, idx) => (
                                <button
                                    key={url}
                                    type="button"
                                    onClick={() => setLightboxUrl(url)}
                                    className="w-full h-full shrink-0 snap-center relative flex items-center justify-center bg-black"
                                >
                                    <img
                                        src={url}
                                        alt={`${pub.titulo} - foto ${idx + 1}`}
                                        loading={idx === 0 ? 'eager' : 'lazy'}
                                        className="w-full h-full object-cover"
                                    />
                                </button>
                            ))}
                        </div>

                        {imagenes.length > 1 && (
                            <>
                                <div className="absolute top-3 right-3 px-2.5 py-1 rounded-full bg-black/60 text-white text-[11px] font-bold backdrop-blur-sm">
                                    {currentSlide + 1} / {imagenes.length}
                                </div>
                                <div className="absolute bottom-3 left-0 right-0 flex justify-center gap-1.5">
                                    {imagenes.map((_, idx) => (
                                        <div
                                            key={idx}
                                            className={`h-1.5 rounded-full transition-all ${
                                                currentSlide === idx ? 'w-5 bg-white' : 'w-1.5 bg-white/50'
                                            }`}
                                        />
                                    ))}
                                </div>
                            </>
                        )}
                    </div>
                )}

                <div className="px-5 pt-6 space-y-6">
                    {/* Título */}
                    <div>
                        <h1 className="text-2xl font-extrabold leading-tight text-stone-900 dark:text-stone-100">
                            {pub.titulo}
                        </h1>
                    </div>

                    {/* Metadatos: Fecha / Horario / Lugar */}
                    {(fechaObj || pub.horario || lugarDisplay) && (
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                            {(fechaObj || pub.horario) && (
                                <div className="bg-white dark:bg-stone-800 p-3.5 rounded-2xl border border-stone-200/70 dark:border-stone-700/70 shadow-sm flex items-start gap-3">
                                    <div className="size-9 rounded-xl bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-400 flex items-center justify-center shrink-0">
                                        <span className="material-symbols-outlined text-lg">calendar_month</span>
                                    </div>
                                    <div className="min-w-0">
                                        <p className="text-[10px] font-black uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
                                            {pub.tipo === 'actividad' ? 'Fecha y horario' : 'Fecha'}
                                        </p>
                                        {fechaObj && (
                                            <p className="text-sm font-bold text-stone-800 dark:text-stone-100 capitalize">
                                                {fechaObj.toLocaleDateString('es-AR', {
                                                    weekday: 'long',
                                                    day: '2-digit',
                                                    month: 'long',
                                                    year: 'numeric',
                                                })}
                                            </p>
                                        )}
                                        {pub.horario && (
                                            <p className="text-xs font-semibold text-stone-500 dark:text-stone-400 mt-0.5">
                                                {pub.horario}
                                            </p>
                                        )}
                                    </div>
                                </div>
                            )}

                            {lugarDisplay && (
                                <a
                                    href={`https://maps.google.com/?q=${encodeURIComponent(
                                        `${lugarDisplay}${inst?.municipio ? `, ${inst.municipio}, Corrientes` : ''}`
                                    )}`}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="bg-white dark:bg-stone-800 p-3.5 rounded-2xl border border-stone-200/70 dark:border-stone-700/70 shadow-sm flex items-start gap-3 hover:border-emerald-500 transition-colors"
                                >
                                    <div className="size-9 rounded-xl bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-400 flex items-center justify-center shrink-0">
                                        <span className="material-symbols-outlined text-lg">location_on</span>
                                    </div>
                                    <div className="min-w-0">
                                        <p className="text-[10px] font-black uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
                                            Lugar
                                        </p>
                                        <p className="text-sm font-bold text-stone-800 dark:text-stone-100 underline decoration-stone-300 underline-offset-2">
                                            {lugarDisplay}
                                        </p>
                                        {inst?.municipio && (
                                            <p className="text-xs text-stone-500 dark:text-stone-400 mt-0.5">
                                                {inst.municipio}
                                            </p>
                                        )}
                                    </div>
                                </a>
                            )}
                        </div>
                    )}

                    {/* Descripción */}
                    <section className="bg-white dark:bg-stone-800 rounded-2xl border border-stone-200/70 dark:border-stone-700/70 p-4 shadow-sm space-y-2">
                        <h2 className="text-xs font-black uppercase tracking-widest text-stone-400">
                            Detalle
                        </h2>
                        <p className="text-sm text-stone-700 dark:text-stone-200 leading-relaxed whitespace-pre-line">
                            {pub.descripcion}
                        </p>
                    </section>

                    {/* Información adicional */}
                    {pub.info_adicional && (
                        <section className="bg-emerald-50/70 dark:bg-emerald-950/30 rounded-2xl border border-emerald-200/70 dark:border-emerald-800/50 p-4 space-y-1.5">
                            <h2 className="text-xs font-black uppercase tracking-widest text-emerald-800 dark:text-emerald-300 flex items-center gap-1.5">
                                <span className="material-symbols-outlined text-sm">info</span>
                                Información adicional
                            </h2>
                            <p className="text-sm text-stone-700 dark:text-stone-200 leading-relaxed whitespace-pre-line">
                                {pub.info_adicional}
                            </p>
                        </section>
                    )}

                    {/* Miniaturas si hay múltiples fotos */}
                    {imagenes.length > 1 && (
                        <section className="space-y-2">
                            <h2 className="text-xs font-black uppercase tracking-widest text-stone-400">
                                Galería ({imagenes.length} fotos)
                            </h2>
                            <div className="grid grid-cols-3 sm:grid-cols-5 gap-2">
                                {imagenes.map((url, idx) => (
                                    <button
                                        key={url}
                                        type="button"
                                        onClick={() => setLightboxUrl(url)}
                                        className="aspect-square rounded-xl overflow-hidden border border-stone-200 dark:border-stone-700 bg-stone-100"
                                    >
                                        <img
                                            src={url}
                                            alt={`Miniatura ${idx + 1}`}
                                            loading="lazy"
                                            className="w-full h-full object-cover hover:scale-105 transition-transform"
                                        />
                                    </button>
                                ))}
                            </div>
                        </section>
                    )}

                    {/* Tarjeta de Institución Organizadora */}
                    {inst && (
                        <section className="bg-white dark:bg-stone-800 rounded-2xl border-2 border-emerald-700/20 dark:border-emerald-700/40 p-4 shadow-sm space-y-4">
                            <p className="text-[10px] font-black uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
                                Publicado por
                            </p>
                            <div className="flex items-center gap-3.5">
                                <div className="size-14 rounded-2xl bg-emerald-50 dark:bg-emerald-950/50 border border-emerald-200/70 dark:border-emerald-800/50 overflow-hidden flex items-center justify-center shrink-0">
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
                                        <p className="text-[10px] font-bold uppercase tracking-wider text-stone-400">
                                            {inst.tipo_institucion}
                                        </p>
                                    )}
                                    <h3 className="text-base font-extrabold text-stone-900 dark:text-stone-100 leading-snug">
                                        {inst.denominacion}
                                    </h3>
                                    {inst.municipio && (
                                        <p className="text-xs text-stone-500 dark:text-stone-400 mt-0.5">
                                            {inst.municipio} · {inst.provincia || 'Corrientes'}
                                        </p>
                                    )}
                                </div>
                            </div>

                            <div className="flex flex-col sm:flex-row gap-2.5">
                                <Link
                                    to={`/instituciones/${inst.id}`}
                                    className="flex-1 h-11 px-4 rounded-xl bg-[#1f3b2c] hover:bg-[#172e22] text-white text-xs font-bold uppercase tracking-wider flex items-center justify-center gap-2 transition-colors shadow-sm"
                                >
                                    <span className="material-symbols-outlined text-base">account_balance</span>
                                    Ver perfil de la institución
                                </Link>

                                {whatsappHref && (
                                    <a
                                        href={whatsappHref}
                                        target="_blank"
                                        rel="noopener noreferrer"
                                        className="h-11 px-4 rounded-xl bg-[#25D366] hover:bg-[#1fb857] text-white text-xs font-bold uppercase tracking-wider flex items-center justify-center gap-1.5 transition-colors shadow-sm"
                                    >
                                        <span className="material-symbols-outlined text-base">chat</span>
                                        WhatsApp
                                    </a>
                                )}
                            </div>
                        </section>
                    )}
                </div>
            </main>

            {/* Lightbox de foto */}
            {lightboxUrl && (
                <div
                    className="fixed inset-0 z-[110] bg-black/90 flex items-center justify-center p-4"
                    onClick={() => setLightboxUrl(null)}
                >
                    <button
                        type="button"
                        onClick={() => setLightboxUrl(null)}
                        aria-label="Cerrar imagen"
                        className="absolute top-4 right-4 size-10 rounded-full bg-white/15 text-white flex items-center justify-center"
                    >
                        <span className="material-symbols-outlined">close</span>
                    </button>
                    <img
                        src={lightboxUrl}
                        alt={pub.titulo}
                        className="max-w-full max-h-[85vh] object-contain rounded-xl"
                        onClick={(e) => e.stopPropagation()}
                    />
                </div>
            )}
        </div>
    );
}
