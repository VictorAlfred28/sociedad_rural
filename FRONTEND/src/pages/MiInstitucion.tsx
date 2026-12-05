import React, { useEffect, useState } from 'react';
import { toast } from 'react-hot-toast';
import { useAuth } from '../context/AuthContext';
import BottomNav from '../components/BottomNav';
import NotificationBell from '../components/NotificationBell';
import { CupoInstitucion, EmpleadoInstitucion, TIPOS_INSTITUCION } from '../types/institucion';
import {
    InstitucionPerfilCompleto,
    PublicacionInstitucion,
    PublicacionPayload,
    TAB_LABELS_INSTITUCION,
    TabInstitucion,
    TipoPublicacion,
} from '../types/institucionContenido';
import {
    createMiPublicacion,
    deleteMiPublicacion,
    fetchMiInstitucionPerfil,
    fetchMisPublicaciones,
    updateMiInstitucionContacto,
    updateMiInstitucionInformacion,
    updateMiPublicacion,
} from '../services/institucionContenidoApi';
import { ImageGalleryUploader } from '../components/instituciones/ImageGalleryUploader';
import { InstitucionPublicacionCard } from '../components/instituciones/InstitucionPublicacionCard';
import { InstitucionPublicacionModal } from '../components/instituciones/InstitucionPublicacionModal';
import { InstitucionEmpleadosModal } from '../components/instituciones/InstitucionEmpleadosModal';
import { sanitizePhone } from '../utils/validations';

const API = import.meta.env.VITE_API_URL || 'https://backend.agentech.ar';

export default function MiInstitucion() {
    const { user, token, updateUser } = useAuth();
    const [activeTab, setActiveTab] = useState<TabInstitucion>('informacion');
    const [loading, setLoading] = useState(true);

    const [institucion, setInstitucion] = useState<InstitucionPerfilCompleto | null>(null);
    const [cupo, setCupo] = useState<CupoInstitucion>({ usados: 0, maximo: 6, disponibles: 6 });
    const [empleados, setEmpleados] = useState<EmpleadoInstitucion[]>([]);
    const [publicaciones, setPublicaciones] = useState<PublicacionInstitucion[]>([]);
    const [municipios, setMunicipios] = useState<{ id: string; nombre: string }[]>([]);
    const [estadoFiltro, setEstadoFiltro] = useState<'todos' | 'publicado' | 'borrador' | 'oculto'>('todos');

    // Modales
    const [showEmpleadosModal, setShowEmpleadosModal] = useState(false);
    const [pubModalOpen, setPubModalOpen] = useState(false);
    const [pubModalTipo, setPubModalTipo] = useState<TipoPublicacion>('actividad');
    const [editingPub, setEditingPub] = useState<PublicacionInstitucion | null>(null);
    const [savingPub, setSavingPub] = useState(false);

    // Formularios Pestaña 1 (Información) y Pestaña 5 (Contacto)
    const [savingInfo, setSavingInfo] = useState(false);
    const [infoForm, setInfoForm] = useState({
        denominacion: '',
        tipo_institucion: 'Asociación Civil',
        descripcion: '',
        municipio: '',
        barrio: '',
        domicilio_fisico: '',
        personeria_juridica: '',
        presidente_nombre: '',
        presidente_dni: '',
        presidente_telefono: '',
        info_adicional: '',
        logo_url: '',
        imagen_portada_url: '',
    });

    const [savingContacto, setSavingContacto] = useState(false);
    const [contactoForm, setContactoForm] = useState({
        telefono: '',
        whatsapp: '',
        email: '',
        domicilio_fisico: '',
        municipio: '',
        barrio: '',
        sitio_web: '',
        instagram_url: '',
        facebook_url: '',
        ubicacion_maps: '',
    });

    const hydrateForms = (inst: InstitucionPerfilCompleto) => {
        setInfoForm({
            denominacion: inst.denominacion || '',
            tipo_institucion: inst.tipo_institucion || 'Asociación Civil',
            descripcion: inst.descripcion || '',
            municipio: inst.municipio || '',
            barrio: inst.barrio || '',
            domicilio_fisico: inst.domicilio_fisico || '',
            personeria_juridica: inst.personeria_juridica || '',
            presidente_nombre: inst.presidente_nombre || '',
            presidente_dni: inst.presidente_dni || '',
            presidente_telefono: inst.presidente_telefono || '',
            info_adicional: inst.info_adicional || '',
            logo_url: inst.logo_url || '',
            imagen_portada_url: inst.imagen_portada_url || '',
        });
        setContactoForm({
            telefono: inst.telefono || '',
            whatsapp: inst.whatsapp || '',
            email: inst.email || '',
            domicilio_fisico: inst.domicilio_fisico || '',
            municipio: inst.municipio || '',
            barrio: inst.barrio || '',
            sitio_web: inst.sitio_web || '',
            instagram_url: inst.instagram_url || '',
            facebook_url: inst.facebook_url || '',
            ubicacion_maps: inst.ubicacion_maps || '',
        });
    };

    const loadAll = async () => {
        if (!token) return;
        setLoading(true);
        try {
            const [perfilData, pubsData, empResp] = await Promise.all([
                fetchMiInstitucionPerfil(token),
                fetchMisPublicaciones(token),
                fetch(`${API}/api/mi-institucion/empleados`, { headers: { Authorization: `Bearer ${token}` } }),
            ]);

            if (perfilData.institucion) {
                setInstitucion(perfilData.institucion);
                hydrateForms(perfilData.institucion);
            }
            if (perfilData.cupo) setCupo(perfilData.cupo);
            setPublicaciones(pubsData.publicaciones || []);

            if (empResp.ok) {
                const empJson = await empResp.json();
                setEmpleados(empJson.empleados || []);
                if (empJson.cupo) setCupo(empJson.cupo);
            }
        } catch (err: any) {
            console.error(err);
            toast.error(err?.message || 'Error al cargar el perfil institucional');
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        loadAll();
        fetch(`${API}/api/municipios`)
            .then((r) => r.json())
            .then((d) => setMunicipios((d.municipios || []).sort((a: any, b: any) => a.nombre.localeCompare(b.nombre))))
            .catch(() => {});
    }, [token]);

    const handleSaveInfo = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!token) return;
        setSavingInfo(true);
        try {
            const res = await updateMiInstitucionInformacion(token, {
                ...infoForm,
                logo_url: infoForm.logo_url || null,
                imagen_portada_url: infoForm.imagen_portada_url || null,
            });
            setInstitucion(res.institucion);
            hydrateForms(res.institucion);
            updateUser({
                nombre_apellido: res.institucion.denominacion,
                municipio: res.institucion.municipio || undefined,
                foto_url: res.institucion.logo_url || undefined,
            });
            toast.success(res.message || 'Información institucional guardada');
        } catch (err: any) {
            toast.error(err?.message || 'No se pudo actualizar la información');
        } finally {
            setSavingInfo(false);
        }
    };

    const handleSaveContacto = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!token) return;
        setSavingContacto(true);
        try {
            const res = await updateMiInstitucionContacto(token, contactoForm);
            setInstitucion(res.institucion);
            hydrateForms(res.institucion);
            toast.success(res.message || 'Datos de contacto actualizados');
        } catch (err: any) {
            toast.error(err?.message || 'No se pudieron guardar los datos de contacto');
        } finally {
            setSavingContacto(false);
        }
    };

    const openCreateModal = (tipo: TipoPublicacion) => {
        setPubModalTipo(tipo);
        setEditingPub(null);
        setPubModalOpen(true);
    };

    const openEditModal = (pub: PublicacionInstitucion) => {
        setPubModalTipo(pub.tipo);
        setEditingPub(pub);
        setPubModalOpen(true);
    };

    const handleSavePublicacion = async (payload: PublicacionPayload) => {
        if (!token) return;
        setSavingPub(true);
        try {
            if (editingPub) {
                const res = await updateMiPublicacion(token, editingPub.id, payload);
                toast.success(res.message || 'Publicación actualizada');
            } else {
                const res = await createMiPublicacion(token, payload);
                toast.success(res.message || 'Publicación creada');
            }
            setPubModalOpen(false);
            setEditingPub(null);
            await loadAll();
        } catch (err: any) {
            toast.error(err?.message || 'Error al guardar la publicación');
        } finally {
            setSavingPub(false);
        }
    };

    const handleDeletePublicacion = async (pub: PublicacionInstitucion) => {
        if (!token) return;
        if (!confirm(`¿Seguro que deseás eliminar "${pub.titulo}"? Esta acción también eliminará sus fotografías asociadas.`)) {
            return;
        }
        try {
            const res = await deleteMiPublicacion(token, pub.id);
            toast.success(res.message || 'Publicación eliminada');
            await loadAll();
        } catch (err: any) {
            toast.error(err?.message || 'No se pudo eliminar la publicación');
        }
    };

    const isContentTab = activeTab === 'actividades' || activeTab === 'servicios' || activeTab === 'novedades';
    const tipoActual: TipoPublicacion =
        activeTab === 'actividades' ? 'actividad' : activeTab === 'servicios' ? 'servicio' : 'novedad';

    const publicacionesFiltradas = publicaciones.filter((p) => {
        if (isContentTab && p.tipo !== tipoActual) return false;
        if (estadoFiltro !== 'todos' && p.estado !== estadoFiltro) return false;
        return true;
    });

    const inputClass =
        'w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm text-stone-900 dark:text-stone-100 outline-none focus:border-emerald-600 focus:ring-1 focus:ring-emerald-600 transition-colors';

    return (
        <div className="min-h-screen flex flex-col font-display bg-stone-50 dark:bg-stone-900 text-stone-900 dark:text-stone-100 pb-28">
            {/* Encabezado Institucional con Portada + Logo */}
            <header className="relative bg-gradient-to-br from-[#1f3b2c] to-[#2e523d] text-white rounded-b-[28px] shadow-lg overflow-hidden">
                {institucion?.imagen_portada_url && (
                    <div className="absolute inset-0">
                        <img
                            src={institucion.imagen_portada_url}
                            alt="Portada institucional"
                            loading="lazy"
                            className="w-full h-full object-cover opacity-30"
                        />
                        <div className="absolute inset-0 bg-gradient-to-t from-[#1a3325] via-[#1f3b2c]/80 to-[#1f3b2c]/60" />
                    </div>
                )}

                <div className="relative z-10 px-5 pt-safe-12 pb-5">
                    <div className="flex items-start justify-between gap-3">
                        <div className="flex items-center gap-3.5 min-w-0">
                            <div className="w-16 h-16 rounded-2xl bg-white/15 border border-white/25 overflow-hidden flex items-center justify-center shrink-0 shadow-md">
                                {institucion?.logo_url ? (
                                    <img
                                        src={institucion.logo_url}
                                        alt="Logo institucional"
                                        loading="lazy"
                                        className="w-full h-full object-cover"
                                    />
                                ) : (
                                    <span className="material-symbols-outlined text-3xl text-emerald-100">account_balance</span>
                                )}
                            </div>
                            <div className="min-w-0">
                                <p className="text-emerald-200/85 text-[10px] font-black uppercase tracking-widest">
                                    Perfil Institucional
                                </p>
                                <h1 className="text-xl font-extrabold leading-tight truncate">
                                    {institucion?.denominacion || user?.nombre_apellido || 'Mi Institución'}
                                </h1>
                                {institucion && (
                                    <p className="text-xs text-emerald-100/85 mt-0.5 truncate">
                                        {institucion.tipo_institucion || 'Institución'} · {institucion.municipio || 'Corrientes'}
                                    </p>
                                )}
                            </div>
                        </div>
                        <NotificationBell />
                    </div>

                    {/* Acceso rápido a Socios-Empleados (X / 6) — conserva 100% la Etapa 1 */}
                    <button
                        type="button"
                        onClick={() => setShowEmpleadosModal(true)}
                        className="mt-4 w-full flex items-center justify-between px-4 py-3 rounded-2xl bg-white/12 hover:bg-white/20 backdrop-blur-md border border-white/15 transition-all"
                    >
                        <span className="flex items-center gap-2.5 text-left">
                            <span className="material-symbols-outlined text-emerald-200">groups</span>
                            <span>
                                <span className="block text-xs font-extrabold tracking-wide">Socios-Empleados de tu Institución</span>
                                <span className="block text-[11px] text-emerald-100/80">
                                    {cupo.disponibles > 0
                                        ? `${cupo.disponibles} cupo(s) disponible(s) para dar de alta`
                                        : 'Cupo completo — gestioná altas y bajas'}
                                </span>
                            </span>
                        </span>
                        <span className="shrink-0 px-2.5 py-1 rounded-full bg-emerald-400/25 text-emerald-100 text-xs font-black">
                            {cupo.usados} / {cupo.maximo}
                        </span>
                    </button>
                </div>
            </header>

            {/* Navegación de las 5 Pestañas Institucionales */}
            <nav className="sticky top-0 z-20 bg-stone-50/95 dark:bg-stone-900/95 backdrop-blur-md border-b border-stone-200 dark:border-stone-800 px-3 py-2.5 pt-safe-2-5">
                <div className="max-w-3xl mx-auto flex gap-1.5 overflow-x-auto no-scrollbar">
                    {TAB_LABELS_INSTITUCION.map((tab) => {
                        const isActive = activeTab === tab.id;
                        const countBadge =
                            tab.id === 'actividades'
                                ? publicaciones.filter((p) => p.tipo === 'actividad').length
                                : tab.id === 'servicios'
                                ? publicaciones.filter((p) => p.tipo === 'servicio').length
                                : tab.id === 'novedades'
                                ? publicaciones.filter((p) => p.tipo === 'novedad').length
                                : null;

                        return (
                            <button
                                key={tab.id}
                                type="button"
                                onClick={() => {
                                    setActiveTab(tab.id);
                                    setEstadoFiltro('todos');
                                }}
                                className={`shrink-0 flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold transition-all ${
                                    isActive
                                        ? 'bg-emerald-700 text-white shadow-sm'
                                        : 'bg-white dark:bg-stone-800 text-stone-600 dark:text-stone-300 border border-stone-200 dark:border-stone-700 hover:border-emerald-500'
                                }`}
                            >
                                <span className="material-symbols-outlined text-base">{tab.icon}</span>
                                <span>{tab.label}</span>
                                {countBadge !== null && (
                                    <span
                                        className={`px-1.5 py-0.2 rounded-full text-[10px] font-black ${
                                            isActive ? 'bg-white/25 text-white' : 'bg-stone-100 dark:bg-stone-700 text-stone-500 dark:text-stone-300'
                                        }`}
                                    >
                                        {countBadge}
                                    </span>
                                )}
                            </button>
                        );
                    })}
                </div>
            </nav>

            <main className="flex-1 px-4 pt-5 max-w-3xl w-full mx-auto">
                {loading ? (
                    <div className="py-16 flex flex-col items-center gap-3 text-stone-400">
                        <div className="w-8 h-8 border-2 border-emerald-600 border-t-transparent rounded-full animate-spin" />
                        <span className="text-sm font-medium">Cargando perfil institucional...</span>
                    </div>
                ) : activeTab === 'informacion' ? (
                    /* ── PESTAÑA 1: INFORMACIÓN ── */
                    <form
                        onSubmit={handleSaveInfo}
                        className="bg-white dark:bg-stone-800 rounded-2xl border border-stone-200 dark:border-stone-700 p-5 space-y-5 shadow-sm"
                    >
                        <div>
                            <h2 className="text-base font-extrabold">Información Institucional</h2>
                            <p className="text-xs text-stone-500 dark:text-stone-400 mt-0.5">
                                Actualizá la presentación, el logo, la portada y los datos generales visibles para los socios.
                            </p>
                        </div>

                        {token && (
                            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                                <ImageGalleryUploader
                                    token={token}
                                    carpeta="logo"
                                    maxImages={1}
                                    images={infoForm.logo_url ? [infoForm.logo_url] : []}
                                    onChange={(urls) => setInfoForm((prev) => ({ ...prev, logo_url: urls[0] || '' }))}
                                    label="Logo Institucional"
                                    helperText="Ideal en formato cuadrado (PNG o WebP)."
                                />
                                <ImageGalleryUploader
                                    token={token}
                                    carpeta="portada"
                                    maxImages={1}
                                    images={infoForm.imagen_portada_url ? [infoForm.imagen_portada_url] : []}
                                    onChange={(urls) => setInfoForm((prev) => ({ ...prev, imagen_portada_url: urls[0] || '' }))}
                                    label="Imagen de Presentación / Portada"
                                    helperText="Banner horizontal para el encabezado de tu perfil."
                                />
                            </div>
                        )}

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    Nombre de la Institución *
                                </label>
                                <input
                                    value={infoForm.denominacion}
                                    onChange={(e) => setInfoForm({ ...infoForm, denominacion: e.target.value })}
                                    className={inputClass}
                                    required
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    Tipo de Institución
                                </label>
                                <select
                                    value={infoForm.tipo_institucion}
                                    onChange={(e) => setInfoForm({ ...infoForm, tipo_institucion: e.target.value })}
                                    className={inputClass}
                                >
                                    {TIPOS_INSTITUCION.map((t) => (
                                        <option key={t} value={t}>{t}</option>
                                    ))}
                                </select>
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    Localidad / Municipio
                                </label>
                                <select
                                    value={infoForm.municipio}
                                    onChange={(e) => setInfoForm({ ...infoForm, municipio: e.target.value })}
                                    className={inputClass}
                                >
                                    <option value="">Seleccionar...</option>
                                    {municipios.map((m) => (
                                        <option key={m.id} value={m.nombre}>{m.nombre}</option>
                                    ))}
                                </select>
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    Dirección Física
                                </label>
                                <input
                                    value={infoForm.domicilio_fisico}
                                    onChange={(e) => setInfoForm({ ...infoForm, domicilio_fisico: e.target.value })}
                                    className={inputClass}
                                    required
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    Barrio / Paraje
                                </label>
                                <input
                                    value={infoForm.barrio}
                                    onChange={(e) => setInfoForm({ ...infoForm, barrio: e.target.value })}
                                    className={inputClass}
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    Personería Jurídica / Matrícula
                                </label>
                                <input
                                    value={infoForm.personeria_juridica}
                                    onChange={(e) => setInfoForm({ ...infoForm, personeria_juridica: e.target.value })}
                                    className={inputClass}
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    Presidente / Autoridad
                                </label>
                                <input
                                    value={infoForm.presidente_nombre}
                                    onChange={(e) => setInfoForm({ ...infoForm, presidente_nombre: e.target.value })}
                                    className={inputClass}
                                    required
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    Teléfono Presidente (Opcional)
                                </label>
                                <input
                                    value={infoForm.presidente_telefono}
                                    onChange={(e) =>
                                        setInfoForm({
                                            ...infoForm,
                                            presidente_telefono: sanitizePhone(e.target.value).slice(0, 15),
                                        })
                                    }
                                    className={inputClass}
                                />
                            </div>
                        </div>

                        <div>
                            <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                Descripción Institucional
                            </label>
                            <textarea
                                value={infoForm.descripcion}
                                onChange={(e) => setInfoForm({ ...infoForm, descripcion: e.target.value })}
                                rows={3}
                                placeholder="Contá brevemente la misión, historia y objetivos de la institución..."
                                className="w-full p-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm resize-y"
                            />
                        </div>

                        <div>
                            <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                Información General Relevante (Horarios, requisitos, atención)
                            </label>
                            <textarea
                                value={infoForm.info_adicional}
                                onChange={(e) => setInfoForm({ ...infoForm, info_adicional: e.target.value })}
                                rows={2}
                                placeholder="Ej: Atención de lunes a viernes de 08:00 a 13:00 hs..."
                                className="w-full p-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm resize-y"
                            />
                        </div>

                        <button
                            type="submit"
                            disabled={savingInfo}
                            className="w-full py-3.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-sm shadow-md transition-all disabled:opacity-50"
                        >
                            {savingInfo ? 'Guardando cambios...' : 'Guardar Información Institucional'}
                        </button>
                    </form>
                ) : activeTab === 'contacto' ? (
                    /* ── PESTAÑA 5: CONTACTO ── */
                    <form
                        onSubmit={handleSaveContacto}
                        className="bg-white dark:bg-stone-800 rounded-2xl border border-stone-200 dark:border-stone-700 p-5 space-y-4 shadow-sm"
                    >
                        <div>
                            <h2 className="text-base font-extrabold">Datos de Contacto y Redes</h2>
                            <p className="text-xs text-stone-500 dark:text-stone-400 mt-0.5">
                                Mantené actualizados los canales de atención para que socios y productores puedan comunicarse fácilmente.
                            </p>
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    Teléfono Institucional *
                                </label>
                                <input
                                    value={contactoForm.telefono}
                                    onChange={(e) =>
                                        setContactoForm({
                                            ...contactoForm,
                                            telefono: sanitizePhone(e.target.value).slice(0, 15),
                                        })
                                    }
                                    className={inputClass}
                                    placeholder="Ej: 3794123456"
                                    required
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    WhatsApp de Contacto
                                </label>
                                <input
                                    value={contactoForm.whatsapp}
                                    onChange={(e) =>
                                        setContactoForm({
                                            ...contactoForm,
                                            whatsapp: sanitizePhone(e.target.value).slice(0, 15),
                                        })
                                    }
                                    className={inputClass}
                                    placeholder="Ej: 3794987654"
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    Correo Electrónico de Contacto
                                </label>
                                <input
                                    type="email"
                                    value={contactoForm.email}
                                    onChange={(e) => setContactoForm({ ...contactoForm, email: e.target.value })}
                                    className={inputClass}
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    Dirección Física
                                </label>
                                <input
                                    value={contactoForm.domicilio_fisico}
                                    onChange={(e) => setContactoForm({ ...contactoForm, domicilio_fisico: e.target.value })}
                                    className={inputClass}
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    Instagram
                                </label>
                                <input
                                    value={contactoForm.instagram_url}
                                    onChange={(e) => setContactoForm({ ...contactoForm, instagram_url: e.target.value })}
                                    className={inputClass}
                                    placeholder="https://instagram.com/tuinstitucion o @tuinstitucion"
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    Facebook
                                </label>
                                <input
                                    value={contactoForm.facebook_url}
                                    onChange={(e) => setContactoForm({ ...contactoForm, facebook_url: e.target.value })}
                                    className={inputClass}
                                    placeholder="https://facebook.com/..."
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    Sitio Web
                                </label>
                                <input
                                    value={contactoForm.sitio_web}
                                    onChange={(e) => setContactoForm({ ...contactoForm, sitio_web: e.target.value })}
                                    className={inputClass}
                                    placeholder="https://tuinstitucion.org.ar"
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-600 dark:text-stone-300 block mb-1">
                                    Ubicación (Enlace Google Maps)
                                </label>
                                <input
                                    value={contactoForm.ubicacion_maps}
                                    onChange={(e) => setContactoForm({ ...contactoForm, ubicacion_maps: e.target.value })}
                                    className={inputClass}
                                    placeholder="https://maps.google.com/..."
                                />
                            </div>
                        </div>

                        <button
                            type="submit"
                            disabled={savingContacto}
                            className="w-full py-3.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-sm shadow-md transition-all disabled:opacity-50"
                        >
                            {savingContacto ? 'Guardando contacto...' : 'Guardar Datos de Contacto'}
                        </button>
                    </form>
                ) : (
                    /* ── PESTAÑAS 2, 3 y 4: ACTIVIDADES / SERVICIOS / NOVEDADES ── */
                    <div className="space-y-4">
                        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                            <div>
                                <h2 className="text-lg font-extrabold capitalize">{activeTab}</h2>
                                <p className="text-xs text-stone-500 dark:text-stone-400">
                                    {activeTab === 'actividades'
                                        ? 'Publicá jornadas, capacitaciones, reuniones, charlas y eventos institucionales.'
                                        : activeTab === 'servicios'
                                        ? 'Informá asesoramiento, asistencia técnica, programas y prestaciones.'
                                        : 'Difundí comunicados, noticias institucionales, anuncios y convocatorias.'}
                                </p>
                            </div>
                            <button
                                type="button"
                                onClick={() => openCreateModal(tipoActual)}
                                className="shrink-0 py-3 px-4 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-extrabold flex items-center justify-center gap-1.5 shadow-md active:scale-95 transition-all"
                            >
                                <span className="material-symbols-outlined text-lg">add_circle</span>
                                {activeTab === 'actividades'
                                    ? 'Nueva Actividad'
                                    : activeTab === 'servicios'
                                    ? 'Nuevo Servicio'
                                    : 'Nueva Novedad'}
                            </button>
                        </div>

                        {/* Filtro de estado */}
                        <div className="flex gap-1.5 overflow-x-auto">
                            {(['todos', 'publicado', 'borrador', 'oculto'] as const).map((est) => (
                                <button
                                    key={est}
                                    type="button"
                                    onClick={() => setEstadoFiltro(est)}
                                    className={`px-3 py-1.5 rounded-full text-[11px] font-bold capitalize transition-colors ${
                                        estadoFiltro === est
                                            ? 'bg-stone-900 dark:bg-stone-100 text-white dark:text-stone-900'
                                            : 'bg-white dark:bg-stone-800 text-stone-500 border border-stone-200 dark:border-stone-700'
                                    }`}
                                >
                                    {est === 'todos' ? 'Todos' : est === 'oculto' ? 'Ocultos' : `${est}s`}
                                </button>
                            ))}
                        </div>

                        {publicacionesFiltradas.length === 0 ? (
                            <div className="bg-white dark:bg-stone-800 rounded-2xl border border-stone-200 dark:border-stone-700 p-8 text-center">
                                <span className="material-symbols-outlined text-4xl text-stone-400 mb-2">
                                    {activeTab === 'actividades' ? 'event_note' : activeTab === 'servicios' ? 'handyman' : 'campaign'}
                                </span>
                                <h3 className="font-bold text-sm">Todavía no hay publicaciones en {activeTab}</h3>
                                <p className="text-xs text-stone-500 dark:text-stone-400 mt-1">
                                    Tocá el botón superior para crear tu primera publicación con hasta 5 fotografías.
                                </p>
                            </div>
                        ) : (
                            <div className="space-y-4">
                                {publicacionesFiltradas.map((pub) => (
                                    <InstitucionPublicacionCard
                                        key={pub.id}
                                        publicacion={pub}
                                        editable={true}
                                        onEdit={openEditModal}
                                        onDelete={handleDeletePublicacion}
                                    />
                                ))}
                            </div>
                        )}
                    </div>
                )}
            </main>

            {/* Modal Crear/Editar Publicación */}
            {token && (
                <InstitucionPublicacionModal
                    isOpen={pubModalOpen}
                    token={token}
                    tipo={pubModalTipo}
                    editing={editingPub}
                    submitting={savingPub}
                    onClose={() => {
                        setPubModalOpen(false);
                        setEditingPub(null);
                    }}
                    onSave={handleSavePublicacion}
                />
            )}

            {/* Modal Socios-Empleados (0/6) */}
            {token && (
                <InstitucionEmpleadosModal
                    isOpen={showEmpleadosModal}
                    token={token}
                    empleados={empleados}
                    cupo={cupo}
                    onClose={() => setShowEmpleadosModal(false)}
                    onRefresh={loadAll}
                />
            )}

            <BottomNav />
        </div>
    );
}
