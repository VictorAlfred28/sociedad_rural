import React, { useEffect, useState } from 'react';
import {
    MAX_IMAGES_PER_PUBLICACION,
    PublicacionInstitucion,
    PublicacionPayload,
    TipoPublicacion,
} from '../../types/institucionContenido';
import { ImageGalleryUploader } from './ImageGalleryUploader';

interface InstitucionPublicacionModalProps {
    isOpen: boolean;
    token: string;
    tipo: TipoPublicacion;
    editing?: PublicacionInstitucion | null;
    submitting?: boolean;
    onClose: () => void;
    onSave: (payload: PublicacionPayload) => Promise<void>;
}

const TITULOS_TIPO: Record<TipoPublicacion, { singular: string; descPlaceholder: string }> = {
    actividad: {
        singular: 'Actividad',
        descPlaceholder: 'Describí la jornada, capacitación, reunión, charla o evento...',
    },
    servicio: {
        singular: 'Servicio',
        descPlaceholder: 'Detallá el servicio, asesoramiento, programa o prestación para socios...',
    },
    novedad: {
        singular: 'Novedad',
        descPlaceholder: 'Redactá el comunicado, noticia, anuncio o convocatoria institucional...',
    },
};

export function InstitucionPublicacionModal({
    isOpen,
    token,
    tipo,
    editing,
    submitting = false,
    onClose,
    onSave,
}: InstitucionPublicacionModalProps) {
    const [titulo, setTitulo] = useState('');
    const [descripcion, setDescripcion] = useState('');
    const [fechaEvento, setFechaEvento] = useState('');
    const [horario, setHorario] = useState('');
    const [lugar, setLugar] = useState('');
    const [infoAdicional, setInfoAdicional] = useState('');
    const [imagenes, setImagenes] = useState<string[]>([]);

    useEffect(() => {
        if (!isOpen) return;
        if (editing) {
            setTitulo(editing.titulo || '');
            setDescripcion(editing.descripcion || '');
            setFechaEvento(editing.fecha_evento || '');
            setHorario(editing.horario || '');
            setLugar(editing.lugar || '');
            setInfoAdicional(editing.info_adicional || '');
            setImagenes(Array.isArray(editing.imagenes) ? editing.imagenes : []);
        } else {
            setTitulo('');
            setDescripcion('');
            setFechaEvento('');
            setHorario('');
            setLugar('');
            setInfoAdicional('');
            setImagenes([]);
        }
    }, [isOpen, editing, tipo]);

    if (!isOpen) return null;

    const meta = TITULOS_TIPO[tipo];
    const isOcultoPorAdmin = editing?.estado === 'oculto';

    const handleSubmit = async (estadoDestino: 'borrador' | 'publicado') => {
        if (!titulo.trim() || !descripcion.trim()) return;
        await onSave({
            tipo,
            titulo: titulo.trim(),
            descripcion: descripcion.trim(),
            fecha_evento: fechaEvento.trim() || null,
            horario: horario.trim() || null,
            lugar: lugar.trim() || null,
            info_adicional: infoAdicional.trim() || null,
            imagenes,
            estado: estadoDestino,
        });
    };

    return (
        <div className="fixed inset-0 z-50 bg-black/65 backdrop-blur-sm flex items-end sm:items-center justify-center p-0 sm:p-4">
            <div className="bg-white dark:bg-stone-800 w-full sm:max-w-lg max-h-[92vh] overflow-y-auto rounded-t-3xl sm:rounded-2xl p-5 sm:p-6 shadow-2xl border border-stone-200 dark:border-stone-700">
                <div className="flex items-center justify-between mb-4">
                    <div>
                        <p className="text-[10px] font-black uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
                            Gestión Institucional
                        </p>
                        <h2 className="text-lg font-extrabold text-stone-900 dark:text-white">
                            {editing ? `Editar ${meta.singular}` : `Nueva ${meta.singular}`}
                        </h2>
                    </div>
                    <button
                        type="button"
                        onClick={onClose}
                        className="w-9 h-9 rounded-full bg-stone-100 dark:bg-stone-700 flex items-center justify-center text-stone-500"
                    >
                        <span className="material-symbols-outlined">close</span>
                    </button>
                </div>

                {isOcultoPorAdmin && (
                    <div className="mb-4 p-3 rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-300 dark:border-amber-700 text-xs text-amber-800 dark:text-amber-300">
                        Esta publicación fue ocultada por moderación administrativa. Podés corregir su contenido y guardarla como borrador; solo un administrador podrá volver a publicarla.
                    </div>
                )}

                <form
                    onSubmit={(e) => {
                        e.preventDefault();
                        handleSubmit(isOcultoPorAdmin ? 'borrador' : 'publicado');
                    }}
                    className="space-y-4"
                >
                    <div>
                        <label className="text-xs font-bold text-stone-700 dark:text-stone-300 block mb-1">
                            Título *
                        </label>
                        <input
                            value={titulo}
                            onChange={(e) => setTitulo(e.target.value)}
                            maxLength={180}
                            className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                            placeholder={`Ej: ${tipo === 'actividad' ? 'Jornada de Capacitación Rural' : tipo === 'servicio' ? 'Asesoramiento Técnico a Productores' : 'Convocatoria a Asamblea General'}`}
                            required
                        />
                    </div>

                    <div>
                        <label className="text-xs font-bold text-stone-700 dark:text-stone-300 block mb-1">
                            {tipo === 'novedad' ? 'Contenido *' : 'Descripción *'}
                        </label>
                        <textarea
                            value={descripcion}
                            onChange={(e) => setDescripcion(e.target.value)}
                            rows={4}
                            className="w-full p-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm resize-y"
                            placeholder={meta.descPlaceholder}
                            required
                        />
                    </div>

                    {/* Campos específicos para Actividades y fecha para Novedades */}
                    {(tipo === 'actividad' || tipo === 'novedad') && (
                        <div className={tipo === 'actividad' ? 'grid grid-cols-1 sm:grid-cols-2 gap-3' : ''}>
                            <div>
                                <label className="text-xs font-bold text-stone-700 dark:text-stone-300 block mb-1">
                                    Fecha {tipo === 'actividad' ? 'de la actividad' : '(Opcional)'}
                                </label>
                                <input
                                    type="date"
                                    value={fechaEvento}
                                    onChange={(e) => setFechaEvento(e.target.value)}
                                    className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                />
                            </div>
                            {tipo === 'actividad' && (
                                <div>
                                    <label className="text-xs font-bold text-stone-700 dark:text-stone-300 block mb-1">
                                        Horario (Opcional)
                                    </label>
                                    <input
                                        value={horario}
                                        onChange={(e) => setHorario(e.target.value)}
                                        className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                        placeholder="Ej: 09:00 a 13:00 hs"
                                    />
                                </div>
                            )}
                        </div>
                    )}

                    {tipo === 'actividad' && (
                        <div>
                            <label className="text-xs font-bold text-stone-700 dark:text-stone-300 block mb-1">
                                Lugar (Opcional)
                            </label>
                            <input
                                value={lugar}
                                onChange={(e) => setLugar(e.target.value)}
                                className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                placeholder="Ej: Sede institucional / Salón Auditorio"
                            />
                        </div>
                    )}

                    <div>
                        <label className="text-xs font-bold text-stone-700 dark:text-stone-300 block mb-1">
                            Información adicional (Opcional)
                        </label>
                        <textarea
                            value={infoAdicional}
                            onChange={(e) => setInfoAdicional(e.target.value)}
                            rows={2}
                            className="w-full p-3 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                            placeholder="Requisitos, inscripción previa, modalidad, enlaces útiles..."
                        />
                    </div>

                    {/* Galería de hasta 5 imágenes */}
                    <ImageGalleryUploader
                        token={token}
                        carpeta={tipo}
                        images={imagenes}
                        onChange={setImagenes}
                        maxImages={MAX_IMAGES_PER_PUBLICACION}
                        label="Fotografías e imágenes"
                    />

                    {/* Botones de acción (Borrador vs Publicar) */}
                    <div className="flex flex-col sm:flex-row gap-2.5 pt-2">
                        <button
                            type="button"
                            disabled={submitting || !titulo.trim() || !descripcion.trim()}
                            onClick={() => handleSubmit('borrador')}
                            className="flex-1 py-3 px-4 rounded-xl bg-stone-100 dark:bg-stone-700 hover:bg-stone-200 dark:hover:bg-stone-600 text-stone-800 dark:text-stone-100 font-bold text-sm disabled:opacity-50 transition-colors"
                        >
                            Guardar Borrador
                        </button>
                        {!isOcultoPorAdmin && (
                            <button
                                type="submit"
                                disabled={submitting || !titulo.trim() || !descripcion.trim()}
                                className="flex-1 py-3 px-4 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-sm shadow-md disabled:opacity-50 transition-colors"
                            >
                                {submitting
                                    ? 'Guardando...'
                                    : editing
                                    ? 'Guardar y Publicar'
                                    : `Publicar ${meta.singular}`}
                            </button>
                        )}
                    </div>
                </form>
            </div>
        </div>
    );
}
