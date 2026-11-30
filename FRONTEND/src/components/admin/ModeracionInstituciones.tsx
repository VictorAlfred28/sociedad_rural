import React, { useEffect, useState } from 'react';
import { toast } from 'react-hot-toast';
import { useAuth } from '../../context/AuthContext';
import { PublicacionInstitucion } from '../../types/institucionContenido';
import {
    adminEliminarPublicacion,
    adminModerarPublicacion,
    fetchAdminInstitucionPublicaciones,
} from '../../services/institucionContenidoApi';

export default function ModeracionInstituciones() {
    const { token } = useAuth();
    const [publicaciones, setPublicaciones] = useState<PublicacionInstitucion[]>([]);
    const [loading, setLoading] = useState(true);
    const [tipoFilter, setTipoFilter] = useState('todas');
    const [estadoFilter, setEstadoFilter] = useState('todos');
    const [search, setSearch] = useState('');

    const loadPublicaciones = async () => {
        if (!token) return;
        setLoading(true);
        try {
            const res = await fetchAdminInstitucionPublicaciones(token, {
                tipo: tipoFilter,
                estado: estadoFilter,
            });
            setPublicaciones(res.publicaciones || []);
        } catch (err: any) {
            toast.error(err?.message || 'Error al cargar publicaciones de instituciones');
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        loadPublicaciones();
    }, [token, tipoFilter, estadoFilter]);

    const handleOcultar = async (pub: PublicacionInstitucion) => {
        if (!token) return;
        const motivo = window.prompt(
            `Ingresá el motivo para ocultar "${pub.titulo}" (opcional):`,
            'Contenido fuera de las pautas institucionales'
        );
        if (motivo === null) return;
        try {
            const res = await adminModerarPublicacion(token, pub.id, 'oculto', motivo.trim() || undefined);
            toast.success(res.message || 'Publicación ocultada');
            await loadPublicaciones();
        } catch (err: any) {
            toast.error(err?.message || 'No se pudo ocultar la publicación');
        }
    };

    const handlePublicar = async (pub: PublicacionInstitucion) => {
        if (!token) return;
        try {
            const res = await adminModerarPublicacion(token, pub.id, 'publicado');
            toast.success(res.message || 'Publicación rehabilitada');
            await loadPublicaciones();
        } catch (err: any) {
            toast.error(err?.message || 'No se pudo rehabilitar la publicación');
        }
    };

    const handleEliminar = async (pub: PublicacionInstitucion) => {
        if (!token) return;
        if (!window.confirm(`¿Eliminar definitivamente "${pub.titulo}" y sus imágenes asociadas?`)) return;
        try {
            const res = await adminEliminarPublicacion(token, pub.id);
            toast.success(res.message || 'Publicación eliminada');
            await loadPublicaciones();
        } catch (err: any) {
            toast.error(err?.message || 'No se pudo eliminar la publicación');
        }
    };

    const filtradas = publicaciones.filter((p) => {
        const q = search.trim().toLowerCase();
        if (!q) return true;
        return (
            p.titulo.toLowerCase().includes(q) ||
            p.descripcion.toLowerCase().includes(q) ||
            (p.institucion?.denominacion || '').toLowerCase().includes(q)
        );
    });

    return (
        <div className="flex flex-col gap-5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                    <h2 className="text-2xl font-bold text-admin-text tracking-tight">
                        Moderación de Contenidos Institucionales
                    </h2>
                    <p className="text-sm text-slate-400">
                        Supervisá actividades, servicios y novedades publicadas por las instituciones adheridas.
                    </p>
                </div>
                <button
                    type="button"
                    onClick={loadPublicaciones}
                    className="self-start sm:self-auto px-4 py-2 rounded-xl bg-admin-card border border-admin-border text-xs font-bold text-admin-text hover:border-admin-accent flex items-center gap-1.5"
                >
                    <span className="material-symbols-outlined text-base">refresh</span>
                    Actualizar
                </button>
            </div>

            {/* Filtros */}
            <div className="flex flex-col md:flex-row gap-3">
                <input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Buscar por título, contenido o institución..."
                    className="flex-1 h-11 px-4 rounded-xl bg-admin-card border border-admin-border text-sm text-admin-text outline-none focus:border-admin-accent"
                />
                <select
                    value={tipoFilter}
                    onChange={(e) => setTipoFilter(e.target.value)}
                    className="h-11 px-3 rounded-xl bg-admin-card border border-admin-border text-xs font-bold uppercase text-slate-300"
                >
                    <option value="todas">Tipo: Todos</option>
                    <option value="actividad">Actividades</option>
                    <option value="servicio">Servicios</option>
                    <option value="novedad">Novedades</option>
                </select>
                <select
                    value={estadoFilter}
                    onChange={(e) => setEstadoFilter(e.target.value)}
                    className="h-11 px-3 rounded-xl bg-admin-card border border-admin-border text-xs font-bold uppercase text-slate-300"
                >
                    <option value="todos">Estado: Todos</option>
                    <option value="publicado">Publicados</option>
                    <option value="borrador">Borradores</option>
                    <option value="oculto">Ocultos</option>
                </select>
            </div>

            {loading ? (
                <div className="py-12 text-center text-slate-400 text-sm">Cargando contenidos institucionales...</div>
            ) : filtradas.length === 0 ? (
                <div className="bg-admin-card border border-admin-border rounded-2xl p-10 text-center">
                    <span className="material-symbols-outlined text-4xl text-slate-500 mb-2">fact_check</span>
                    <p className="text-slate-400 text-sm font-medium">
                        No hay publicaciones institucionales que coincidan con los filtros seleccionados.
                    </p>
                </div>
            ) : (
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                    {filtradas.map((pub) => (
                        <div
                            key={pub.id}
                            className="bg-admin-card border border-admin-border rounded-2xl p-4 flex flex-col gap-3 shadow-sm"
                        >
                            <div className="flex items-start justify-between gap-2">
                                <div>
                                    <div className="flex items-center gap-2 flex-wrap">
                                        <span className="px-2 py-0.5 rounded text-[10px] font-black uppercase bg-admin-accent/15 text-admin-accent">
                                            {pub.tipo}
                                        </span>
                                        <span
                                            className={`px-2 py-0.5 rounded text-[10px] font-black uppercase ${
                                                pub.estado === 'publicado'
                                                    ? 'bg-emerald-500/15 text-emerald-400'
                                                    : pub.estado === 'borrador'
                                                    ? 'bg-amber-500/15 text-amber-400'
                                                    : 'bg-red-500/15 text-red-400'
                                            }`}
                                        >
                                            {pub.estado}
                                        </span>
                                    </div>
                                    <h3 className="font-bold text-base text-admin-text mt-1.5">{pub.titulo}</h3>
                                    <p className="text-xs text-slate-400">
                                        {pub.institucion?.denominacion || 'Institución'}
                                        {pub.institucion?.municipio ? ` · ${pub.institucion.municipio}` : ''}
                                    </p>
                                </div>
                            </div>

                            <p className="text-xs text-slate-300 line-clamp-3 whitespace-pre-line">{pub.descripcion}</p>

                            {Array.isArray(pub.imagenes) && pub.imagenes.length > 0 && (
                                <div className="flex gap-2 overflow-x-auto">
                                    {pub.imagenes.map((url) => (
                                        <a key={url} href={url} target="_blank" rel="noopener noreferrer" className="shrink-0">
                                            <img
                                                src={url}
                                                alt={pub.titulo}
                                                loading="lazy"
                                                className="w-16 h-16 rounded-lg object-cover border border-admin-border"
                                            />
                                        </a>
                                    ))}
                                </div>
                            )}

                            {pub.motivo_moderacion && (
                                <p className="text-[11px] text-red-400">
                                    <strong>Motivo ocultamiento:</strong> {pub.motivo_moderacion}
                                </p>
                            )}

                            <div className="flex items-center gap-2 pt-2 border-t border-admin-border/70 mt-auto">
                                {pub.estado !== 'oculto' ? (
                                    <button
                                        type="button"
                                        onClick={() => handleOcultar(pub)}
                                        className="flex-1 py-2 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 text-amber-400 text-xs font-bold"
                                    >
                                        Ocultar
                                    </button>
                                ) : (
                                    <button
                                        type="button"
                                        onClick={() => handlePublicar(pub)}
                                        className="flex-1 py-2 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-400 text-xs font-bold"
                                    >
                                        Rehabilitar
                                    </button>
                                )}
                                <button
                                    type="button"
                                    onClick={() => handleEliminar(pub)}
                                    className="px-3 py-2 rounded-lg bg-red-500/15 hover:bg-red-500/25 text-red-400 text-xs font-bold"
                                >
                                    Retirar
                                </button>
                            </div>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}
