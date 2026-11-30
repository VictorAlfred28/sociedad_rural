import React, { useState } from 'react';
import { PublicacionInstitucion } from '../../types/institucionContenido';

interface InstitucionPublicacionCardProps {
    publicacion: PublicacionInstitucion;
    editable?: boolean;
    onEdit?: (pub: PublicacionInstitucion) => void;
    onDelete?: (pub: PublicacionInstitucion) => void;
}

export function InstitucionPublicacionCard({
    publicacion,
    editable = false,
    onEdit,
    onDelete,
}: InstitucionPublicacionCardProps) {
    const [activeImageIdx, setActiveImageIdx] = useState(0);
    const [lightboxUrl, setLightboxUrl] = useState<string | null>(null);

    const imagenes = Array.isArray(publicacion.imagenes) ? publicacion.imagenes : [];
    const currentImage = imagenes[activeImageIdx] || imagenes[0] || null;

    const formatDate = (iso?: string | null) => {
        if (!iso) return null;
        try {
            const d = iso.length === 10 ? new Date(`${iso}T12:00:00`) : new Date(iso);
            return d.toLocaleDateString('es-AR', { day: '2-digit', month: 'short', year: 'numeric' });
        } catch {
            return iso;
        }
    };

    return (
        <>
            <article className="bg-white dark:bg-stone-800 rounded-2xl border border-stone-200 dark:border-stone-700 overflow-hidden shadow-sm">
                {/* Galería lazy-loaded */}
                {currentImage && (
                    <div className="relative bg-stone-100 dark:bg-stone-900">
                        <img
                            src={currentImage}
                            alt={publicacion.titulo}
                            loading="lazy"
                            onClick={() => setLightboxUrl(currentImage)}
                            className="w-full h-52 object-cover cursor-zoom-in"
                        />
                        {imagenes.length > 1 && (
                            <div className="flex gap-1.5 p-2 bg-stone-50 dark:bg-stone-900/90 overflow-x-auto">
                                {imagenes.map((imgUrl, idx) => (
                                    <button
                                        key={imgUrl}
                                        type="button"
                                        onClick={() => setActiveImageIdx(idx)}
                                        className={`w-12 h-12 rounded-lg overflow-hidden shrink-0 border-2 transition-all ${
                                            idx === activeImageIdx
                                                ? 'border-emerald-600 scale-105'
                                                : 'border-transparent opacity-70 hover:opacity-100'
                                        }`}
                                    >
                                        <img
                                            src={imgUrl}
                                            alt={`${publicacion.titulo} ${idx + 1}`}
                                            loading="lazy"
                                            className="w-full h-full object-cover"
                                        />
                                    </button>
                                ))}
                            </div>
                        )}
                    </div>
                )}

                <div className="p-4 space-y-2.5">
                    {/* Cabecera y estado */}
                    <div className="flex items-start justify-between gap-2">
                        <h3 className="font-extrabold text-base text-stone-900 dark:text-stone-100 leading-snug">
                            {publicacion.titulo}
                        </h3>
                        {editable && (
                            <span
                                className={`shrink-0 px-2 py-0.5 rounded-full text-[10px] font-black uppercase tracking-wider ${
                                    publicacion.estado === 'publicado'
                                        ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300'
                                        : publicacion.estado === 'borrador'
                                        ? 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300'
                                        : 'bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300'
                                }`}
                            >
                                {publicacion.estado === 'oculto' ? 'Oculto (Admin)' : publicacion.estado}
                            </span>
                        )}
                    </div>

                    {publicacion.estado === 'oculto' && publicacion.motivo_moderacion && (
                        <div className="p-2.5 rounded-xl bg-red-50 dark:bg-red-950/30 border border-red-200 dark:border-red-800/40 text-xs text-red-700 dark:text-red-300">
                            <strong>Moderación:</strong> {publicacion.motivo_moderacion}
                        </div>
                    )}

                    {/* Chips de fecha / horario / lugar */}
                    {(publicacion.fecha_evento || publicacion.horario || publicacion.lugar) && (
                        <div className="flex flex-wrap gap-2 text-xs text-stone-600 dark:text-stone-300">
                            {publicacion.fecha_evento && (
                                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-stone-100 dark:bg-stone-700/70 font-semibold">
                                    <span className="material-symbols-outlined text-sm text-emerald-700 dark:text-emerald-400">calendar_today</span>
                                    {formatDate(publicacion.fecha_evento)}
                                </span>
                            )}
                            {publicacion.horario && (
                                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-stone-100 dark:bg-stone-700/70 font-semibold">
                                    <span className="material-symbols-outlined text-sm text-emerald-700 dark:text-emerald-400">schedule</span>
                                    {publicacion.horario}
                                </span>
                            )}
                            {publicacion.lugar && (
                                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-stone-100 dark:bg-stone-700/70 font-semibold">
                                    <span className="material-symbols-outlined text-sm text-emerald-700 dark:text-emerald-400">location_on</span>
                                    {publicacion.lugar}
                                </span>
                            )}
                        </div>
                    )}

                    {/* Descripción principal */}
                    <p className="text-sm text-stone-700 dark:text-stone-300 whitespace-pre-line leading-relaxed">
                        {publicacion.descripcion}
                    </p>

                    {publicacion.info_adicional && (
                        <p className="text-xs text-stone-500 dark:text-stone-400 bg-stone-50 dark:bg-stone-900/50 p-2.5 rounded-xl border border-stone-100 dark:border-stone-700/60 whitespace-pre-line">
                            {publicacion.info_adicional}
                        </p>
                    )}

                    <div className="flex items-center justify-between pt-2 border-t border-stone-100 dark:border-stone-700/60">
                        <span className="text-[11px] text-stone-400">
                            Publicado el {formatDate(publicacion.created_at)}
                        </span>

                        {editable && (
                            <div className="flex items-center gap-2">
                                {onEdit && (
                                    <button
                                        type="button"
                                        onClick={() => onEdit(publicacion)}
                                        className="px-3 py-1.5 rounded-lg bg-stone-100 dark:bg-stone-700 hover:bg-emerald-100 dark:hover:bg-emerald-900/40 text-stone-700 dark:text-stone-200 text-xs font-bold flex items-center gap-1 transition-colors"
                                    >
                                        <span className="material-symbols-outlined text-sm">edit</span>
                                        Editar
                                    </button>
                                )}
                                {onDelete && (
                                    <button
                                        type="button"
                                        onClick={() => onDelete(publicacion)}
                                        className="px-3 py-1.5 rounded-lg bg-red-50 dark:bg-red-900/20 hover:bg-red-100 text-red-600 dark:text-red-400 text-xs font-bold flex items-center gap-1 transition-colors"
                                    >
                                        <span className="material-symbols-outlined text-sm">delete</span>
                                        Eliminar
                                    </button>
                                )}
                            </div>
                        )}
                    </div>
                </div>
            </article>

            {/* Lightbox simple */}
            {lightboxUrl && (
                <div
                    onClick={() => setLightboxUrl(null)}
                    className="fixed inset-0 z-[70] bg-black/85 backdrop-blur-sm flex items-center justify-center p-4"
                >
                    <button
                        type="button"
                        onClick={() => setLightboxUrl(null)}
                        className="absolute top-5 right-5 w-10 h-10 rounded-full bg-white/15 text-white flex items-center justify-center"
                    >
                        <span className="material-symbols-outlined">close</span>
                    </button>
                    <img
                        src={lightboxUrl}
                        alt={publicacion.titulo}
                        className="max-w-full max-h-[85vh] rounded-xl object-contain shadow-2xl"
                    />
                </div>
            )}
        </>
    );
}
