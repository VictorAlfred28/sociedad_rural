import { useState, useEffect } from 'react';
import { useAuth, Socio } from '../../context/AuthContext';
import { normalizeWhatsAppAr } from '../../utils/whatsapp';
import { motion, AnimatePresence } from 'framer-motion';

interface Props {
    initialRoleFilter?: string;
}

const PAGE_SIZE = 30;

export default function GestionUsuarios({ initialRoleFilter = 'TODOS' }: Props = {}) {
    const { token } = useAuth();
    const [users, setUsers] = useState<Socio[]>([]);
    const [totalUsers, setTotalUsers] = useState(0);
    const [page, setPage] = useState(0);
    const [loading, setLoading] = useState(true);
    const [errorMsg, setErrorMsg] = useState('');

    // Filtros (en servidor)
    const [search, setSearch] = useState('');
    const [debouncedSearch, setDebouncedSearch] = useState('');
    const [filterRole, setFilterRole] = useState(initialRoleFilter);
    const [filterStatus, setFilterStatus] = useState('TODOS');

    // Modal States
    const [actionUser, setActionUser] = useState<{ id: string, name: string } | null>(null);
    const [actionType, setActionType] = useState<'NONE' | 'DELETE' | 'RESET_PASS' | 'SUCCESS_MSG'>('NONE');
    const [successMessage, setSuccessMessage] = useState('');
    const [actionLoading, setActionLoading] = useState(false);

    // Activity Log States
    const [selectedUserActivity, setSelectedUserActivity] = useState<any[]>([]);
    const [viewingUser, setViewingUser] = useState<Socio | null>(null);
    const [loadingActivity, setLoadingActivity] = useState(false);

    // Document Viewing States
    const [viewingDocument, setViewingDocument] = useState<string | null>(null);

    // Edit States
    const [editingUser, setEditingUser] = useState<Socio | null>(null);
    const [editFormData, setEditFormData] = useState({
        nombre_apellido: '',
        email: '',
        telefono: '',
        municipio: '',
        barrio: '',      // Barrio (nuevo)
        whatsapp: '',
        whatsapp_habilitado: false,
    });
    const [municipiosDisponibles, setMunicipiosDisponibles] = useState<{ id: string, nombre: string }[]>([]);


    useEffect(() => {
        setFilterRole(initialRoleFilter);
        setPage(0);
    }, [initialRoleFilter]);

    useEffect(() => {
        const timer = window.setTimeout(() => {
            setDebouncedSearch(search.trim());
            setPage(0);
        }, 300);
        return () => window.clearTimeout(timer);
    }, [search]);

    const fetchUsers = async (signal?: AbortSignal) => {
        if (!token) return;
        setLoading(true);
        setErrorMsg('');
        try {
            const params = new URLSearchParams({
                limit: String(PAGE_SIZE),
                offset: String(page * PAGE_SIZE),
            });
            if (debouncedSearch) params.set('search', debouncedSearch);
            if (filterRole && filterRole !== 'TODOS') params.set('rol', filterRole);
            if (filterStatus && filterStatus !== 'TODOS') params.set('estado', filterStatus);

            const resp = await fetch(
                `${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/admin/users?${params.toString()}`,
                {
                    headers: { 'Authorization': `Bearer ${token}` },
                    signal,
                }
            );
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.detail || 'Error al cargar usuarios');
            const list: Socio[] = data.users || [];
            setUsers(list);
            setTotalUsers(typeof data.total === 'number' ? data.total : list.length);
        } catch (err: any) {
            if (err?.name === 'AbortError') return;
            setErrorMsg(err.message || 'Error al cargar usuarios');
        } finally {
            if (!signal?.aborted) setLoading(false);
        }
    };

    useEffect(() => {
        const controller = new AbortController();
        void fetchUsers(controller.signal);
        return () => controller.abort();
    }, [token, page, debouncedSearch, filterRole, filterStatus]);



    // Cargar municipios para el modal de edición
    useEffect(() => {
        const fetchMunicipios = async () => {
            try {
                const res = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/municipios`);
                const data = await res.json();
                if (data.municipios) setMunicipiosDisponibles(data.municipios);
            } catch (err) {
                console.error('Error cargando municipios:', err);
            }
        };
        fetchMunicipios();
    }, []);

    const handleStatusChange = async (userId: string, newStatus: Socio['estado']) => {
        try {
            const resp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/admin/users/${userId}/status`, {
                method: 'PUT',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`
                },
                body: JSON.stringify({ estado: newStatus })
            });
            if (!resp.ok) {
                const data = await resp.json();
                throw new Error(data.detail || 'Error al actualizar estado');
            }
            setUsers(prev => prev.map(u => u.id === userId ? { ...u, estado: newStatus } : u));
        } catch (err: any) {
            alert(err.message);
        }
    };

    const handleDeleteUser = async () => {
        if (!actionUser) return;
        setActionLoading(true);
        try {
            const resp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/admin/users/${actionUser.id}`, {
                method: 'DELETE',
                headers: { 'Authorization': `Bearer ${token}` }
            });
            if (!resp.ok) {
                const data = await resp.json();
                throw new Error(data.detail || 'Error al eliminar usuario');
            }
            const remaining = users.filter(u => u.id !== actionUser.id);
            setUsers(remaining);
            setTotalUsers(prev => Math.max(0, prev - 1));
            if (remaining.length === 0 && page > 0) {
                setPage(p => Math.max(0, p - 1));
            }
            setSuccessMessage(`El usuario ${actionUser.name} ha sido eliminado permanentemente del sistema.`);
            setActionType('SUCCESS_MSG');
        } catch (err: any) {
            alert(err.message);
            setActionType('NONE');
        } finally {
            setActionLoading(false);
        }
    };

    const handleResetPassword = async () => {
        if (!actionUser) return;
        setActionLoading(true);
        try {
            const resp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/admin/users/${actionUser.id}/reset-password`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`
                },
                body: JSON.stringify({ new_password: 'SRNC2026!' })
            });
            const data = await resp.json();
            if (resp.ok) {
                const canales: string[] = [];
                if (data.notificacion_email_programada) canales.push('correo electrónico');
                if (data.notificacion_whatsapp_programada) canales.push('WhatsApp');
                const avisoTxt = canales.length > 0
                    ? `\n\nAviso automático enviado por ${canales.join(' y ')}.`
                    : '\n\n(El usuario no tiene correo ni teléfono registrado para aviso automático.)';
                setSuccessMessage(`Se ha restablecido la contraseña de ${actionUser.name}.\n\nContraseña temporal: ${data.temporary_password || 'SRNC2026!'}${avisoTxt}\n\nEl usuario deberá cambiarla en su próximo ingreso.`);
                setActionType('SUCCESS_MSG');

            } else {
                throw new Error(data.detail || 'Error al restablecer contraseña');
            }
        } catch (err: any) {
            alert(err.message);
            setActionType('NONE');
        } finally {
            setActionLoading(false);
        }
    };

    const handleEditClick = (user: Socio) => {
        setEditingUser(user);
        setEditFormData({
            nombre_apellido: user.nombre_apellido || '',
            email: user.email || '',
            telefono: user.telefono || '',
            municipio: user.municipio || '',
            barrio: user.barrio || '',      // Barrio (nuevo)
            whatsapp: user.whatsapp || '',
            whatsapp_habilitado: !!user.whatsapp_habilitado,
        });
    };

    const handleSaveEdit = async () => {
        if (!editingUser) return;
        setActionLoading(true);
        try {
            const payload: Record<string, any> = {
                nombre_apellido: editFormData.nombre_apellido,
                email: editFormData.email,
                telefono: editFormData.telefono,
                municipio: editFormData.municipio,
                barrio: editFormData.barrio,
            };
            if (editingUser.rol === 'COMERCIO') {
                payload.whatsapp_habilitado = editFormData.whatsapp_habilitado;
                payload.whatsapp = editFormData.whatsapp || null;
            }
            const resp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/admin/users/${editingUser.id}`, {
                method: 'PUT',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`
                },
                body: JSON.stringify(payload)
            });

            const data = await resp.json();
            if (!resp.ok) {
                throw new Error(data.detail || 'Error al actualizar usuario');
            }

            const updatedUser = data.user ? { ...editingUser, ...data.user } : { ...editingUser, ...editFormData };
            setUsers(prev => prev.map(u => u.id === editingUser.id ? updatedUser : u));
            setEditingUser(null);
        } catch (err: any) {
            alert(err.message);
        } finally {
            setActionLoading(false);
        }
    };

    const fetchActivity = async (targetUser: Socio) => {
        setViewingUser(targetUser);
        setLoadingActivity(true);
        setSelectedUserActivity([]);
        try {
            const resp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/admin/users/${targetUser.id}/activity`, {
                headers: { 'Authorization': `Bearer ${token}` }
            });
            const data = await resp.json();
            if (resp.ok) setSelectedUserActivity(data.activity);
        } catch (err) {
            console.error(err);
        } finally {
            setLoadingActivity(false);
        }
    };

    const confirmDelete = (userId: string, userName: string) => {
        setActionUser({ id: userId, name: userName });
        setActionType('DELETE');
    };

    const confirmReset = (userId: string, userName: string) => {
        setActionUser({ id: userId, name: userName });
        setActionType('RESET_PASS');
    };

    const totalPages = Math.max(1, Math.ceil(totalUsers / PAGE_SIZE));
    const rangeStart = totalUsers === 0 ? 0 : page * PAGE_SIZE + 1;
    const rangeEnd = Math.min(totalUsers, page * PAGE_SIZE + users.length);

    return (
        <div className="flex flex-col gap-4 relative">
            <div className="px-4 flex items-baseline justify-between gap-2">
                <h2 className="text-xl font-bold tracking-tight text-admin-text mt-2">Directorio Global</h2>
                {!loading && !errorMsg && (
                    <span className="text-xs font-semibold text-slate-400">
                        {totalUsers === 0
                            ? '0 usuarios'
                            : `Mostrando ${rangeStart}–${rangeEnd} de ${totalUsers}`}
                    </span>
                )}
            </div>

            <div className="px-4 flex flex-col gap-3">
                <div className="relative group">
                    <span className="material-symbols-outlined absolute left-3 top-1/2 -translate-y-1/2 text-slate-500 group-focus-within:text-admin-accent admin-transition">search</span>
                    <input
                        type="text"
                        placeholder="Buscar por nombre, DNI, CUIT, N° socio o email..."
                        value={search}
                        onChange={e => setSearch(e.target.value)}
                        className="w-full h-12 bg-admin-card border border-admin-border rounded-xl pl-10 pr-4 text-sm font-medium outline-none focus:border-admin-accent focus:ring-1 focus:ring-admin-accent transition-all text-admin-text placeholder:text-slate-500 shadow-sm"
                    />
                </div>

                <div className="flex gap-2 overflow-x-auto pb-2 admin-scroll">
                    <select
                        value={filterRole}
                        onChange={e => { setFilterRole(e.target.value); setPage(0); }}
                        className="h-10 px-3 bg-admin-card border border-admin-border rounded-lg text-xs font-bold uppercase tracking-wider text-slate-300 outline-none focus:border-admin-accent cursor-pointer shadow-sm">
                        <option value="TODOS">Rol: Todos</option>
                        <option value="SOCIO">Socios</option>
                        <option value="PROFESIONAL">Profesionales</option>
                        <option value="COMERCIO">Comercios</option>
                        <option value="INSTITUCION">Instituciones</option>
                    </select>

                    <select
                        value={filterStatus}
                        onChange={e => { setFilterStatus(e.target.value); setPage(0); }}
                        className="h-10 px-3 bg-admin-card border border-admin-border rounded-lg text-xs font-bold uppercase tracking-wider text-slate-300 outline-none focus:border-admin-accent cursor-pointer shadow-sm">
                        <option value="TODOS">Est: Todos</option>
                        <option value="APROBADO">Aprobados</option>
                        <option value="PENDIENTE">Pendientes</option>
                        <option value="RESTRINGIDO">Restringidos (Mora)</option>
                        <option value="SUSPENDIDO">Suspendidos</option>
                    </select>
                </div>
            </div>


            <div className="flex flex-col gap-3 px-4 pb-8">
                {loading ? (
                    <p className="text-center text-slate-500 py-8">Cargando directorio...</p>
                ) : errorMsg ? (
                    <p className="text-center text-red-500 py-8">{errorMsg}</p>
                ) : users.length === 0 ? (
                    <div className="bg-admin-card border border-admin-border p-8 rounded-2xl flex flex-col items-center text-center shadow-inner">
                        <span className="material-symbols-outlined text-4xl text-slate-600 mb-2">person_off</span>
                        <p className="text-slate-400 font-medium text-sm">No se encontraron usuarios con esos filtros.</p>
                    </div>
                ) : (
                    users.map(user => (
                        <div key={user.id} className={`bg-admin-card p-4 rounded-2xl border ${user.es_profesional ? 'border-indigo-500/50 shadow-[0_0_15px_rgba(99,102,241,0.1)]' : 'border-admin-border'} flex flex-col gap-3 shadow-sm hover:border-admin-accent/30 admin-transition`}>
                            <div className="flex items-start gap-3 justify-between">
                                <div className="flex items-center gap-3 truncate">
                                    <div className={`flex shrink-0 items-center justify-center rounded-xl size-10 border ${user?.rol === 'COMERCIO'
                                        ? 'bg-amber-500/10 border-amber-500/20 text-amber-500'
                                        : user?.rol === 'INSTITUCION'
                                        ? 'bg-emerald-500/10 border-emerald-500/20 text-emerald-400'
                                        : 'bg-admin-accent/10 border-admin-accent/20 text-admin-accent'
                                        }`}>
                                        <span className="material-symbols-outlined text-xl">
                                            {user?.rol === 'COMERCIO'
                                                ? 'storefront'
                                                : user?.rol === 'INSTITUCION'
                                                ? 'account_balance'
                                                : user?.es_profesional
                                                ? 'assignment_ind'
                                                : 'person'}
                                        </span>
                                    </div>
                                    <div className="flex flex-col overflow-hidden">
                                        <p className="font-bold text-sm truncate text-admin-text">{user.nombre_apellido || user.email}</p>
                                        <div className="flex items-center gap-2 flex-wrap">
                                            <p className="text-xs text-slate-400 truncate">
                                                {user.es_profesional ? 'SOCIO (PROF.)' : user.rol}
                                                {user.dni ? ` • ${user.dni}` : ''}
                                            </p>
                                            {user.es_estudiante && (
                                                <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-blue-500/10 text-blue-400 border border-blue-500/20 uppercase tracking-widest">Estudiante</span>
                                            )}
                                            {user.es_profesional && (
                                                <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 uppercase tracking-widest">Profesional</span>
                                            )}
                                            {user.es_empleado_institucion && (
                                                <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 uppercase tracking-widest">Emp. Institución</span>
                                            )}
                                        </div>
                                        {user.es_profesional && user.rubro && (
                                            <p className="text-xs text-indigo-400 font-semibold truncate mt-0.5">{user.rubro}</p>
                                        )}
                                        {user.numero_socio && (
                                            <p className="text-xs text-admin-accent font-semibold truncate mt-0.5">Socio N° {user.numero_socio}</p>
                                        )}
                                        {user.telefono && (
                                            <div className="flex items-center gap-1 text-[10px] text-admin-accent font-bold mt-0.5">
                                                <span className="material-symbols-outlined text-[12px]">call</span>
                                                {user.telefono}
                                            </div>
                                        )}
                                        {user.motivo && (
                                            <p className="text-[10px] font-bold text-[#E57373] mt-0.5 truncate uppercase">Motivo: {user.motivo}</p>
                                        )}
                                        {user.estado === 'PENDIENTE' && (
                                            <div className="flex items-center gap-2 flex-wrap mt-1.5">
                                                {user.comprobante_inscripcion_url ? (
                                                    <>
                                                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
                                                            <span className="material-symbols-outlined text-[12px]">verified</span>
                                                            Inscripción: Comprobante adjunto
                                                        </span>
                                                        <a
                                                            href={user.comprobante_inscripcion_url}
                                                            target="_blank"
                                                            rel="noopener noreferrer"
                                                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold bg-admin-accent/15 text-admin-accent border border-admin-accent/30 hover:bg-admin-accent/25 transition-colors"
                                                        >
                                                            <span className="material-symbols-outlined text-[12px]">receipt_long</span>
                                                            Ver comprobante
                                                        </a>
                                                    </>
                                                ) : (
                                                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold bg-amber-500/10 text-amber-400 border border-amber-500/25">
                                                        <span className="material-symbols-outlined text-[12px]">pending_actions</span>
                                                        Inscripción pendiente (sin comprobante)
                                                    </span>
                                                )}
                                            </div>
                                        )}
                                    </div>
                                </div>

                                <span className={`px-2 py-1 rounded-md text-[10px] font-black uppercase tracking-widest shrink-0 ${user.estado === 'APROBADO' ? 'bg-[#10b981]/10 text-[#10b981]' :
                                    user.estado === 'PENDIENTE' ? 'bg-[#f59e0b]/10 text-[#f59e0b]' :
                                        user.estado === 'RESTRINGIDO' ? 'bg-[#E57373]/10 text-[#E57373]' :
                                            'bg-[#ef4444]/10 text-[#ef4444]'
                                    }`}>
                                    {user.estado}
                                </span>
                            </div>

                            <div className="flex gap-2 pt-3 mt-1 border-t border-admin-border relative">
                                {user.estado === 'PENDIENTE' && (
                                    <button
                                        onClick={() => {
                                            if (!user.comprobante_inscripcion_url && !user.inscripcion_pagada) {
                                                const ok = window.confirm(
                                                    `${user.nombre_apellido || user.email} todavía no adjuntó el comprobante de inscripción ($5.000).\n\n¿Confirmás aprobar su cuenta de todos modos (por ejemplo, si ya abonó por WhatsApp o en efectivo)?`
                                                );
                                                if (!ok) return;
                                            }
                                            handleStatusChange(user.id, 'APROBADO');
                                        }}
                                        className="flex-1 bg-[#052e16] text-[#10b981] hover:bg-[#10b981] hover:text-white rounded-lg h-9 text-xs font-bold active:scale-95 admin-transition"
                                    >
                                        Aprobar
                                    </button>
                                )}
                                {user.estado === 'APROBADO' && user.id !== token && (
                                    <button onClick={() => handleStatusChange(user.id, 'SUSPENDIDO')} className="flex-1 bg-[#451a03] text-[#f59e0b] hover:bg-[#f59e0b] hover:text-white rounded-lg h-9 text-xs font-bold active:scale-95 admin-transition">
                                        Suspender
                                    </button>
                                )}
                                {user.estado === 'SUSPENDIDO' && (
                                    <button onClick={() => handleStatusChange(user.id, 'APROBADO')} className="flex-1 bg-slate-700 text-slate-300 hover:bg-slate-600 hover:text-white rounded-lg h-9 text-xs font-bold active:scale-95 admin-transition">
                                        Reactivar
                                    </button>
                                )}
                                {user.estado === 'RESTRINGIDO' && (
                                    <button onClick={() => handleStatusChange(user.id, 'APROBADO')} className="flex-1 bg-[#10b981]/20 text-[#10b981] hover:bg-[#10b981] hover:text-white rounded-lg h-9 text-xs font-bold active:scale-95 admin-transition">
                                        Reactivar
                                    </button>
                                )}
                                <button
                                    onClick={() => confirmReset(user.id, user.nombre_apellido || user.email)}
                                    title="Restablecer Contraseña"
                                    className="flex items-center justify-center w-9 h-9 bg-[#1e293b] text-slate-400 border border-slate-700 hover:text-admin-accent hover:border-admin-accent rounded-lg active:scale-95 admin-transition">
                                    <span className="material-symbols-outlined text-[18px]">key</span>
                                </button>
                                {user.id !== token && (
                                    <button
                                        onClick={() => confirmDelete(user.id, user.nombre_apellido || user.email)}
                                        title="Eliminar Usuario"
                                        className="flex items-center justify-center w-9 h-9 bg-[#450a0a] text-[#ef4444] border border-[#7f1d1d] hover:bg-[#ef4444] hover:text-white rounded-lg active:scale-95 admin-transition">
                                        <span className="material-symbols-outlined text-[18px]">delete</span>
                                    </button>
                                )}
                                <button
                                    onClick={() => handleEditClick(user)}
                                    title="Editar Usuario"
                                    className="flex items-center justify-center w-9 h-9 bg-slate-800 text-slate-300 border border-slate-700 hover:text-admin-accent hover:border-admin-accent rounded-lg active:scale-95 admin-transition">
                                    <span className="material-symbols-outlined text-[18px]">edit</span>
                                </button>
                                {user.constancia_estudiante_url && (
                                    <button
                                        onClick={() => setViewingDocument(user.constancia_estudiante_url!)}
                                        title="Ver Constancia"
                                        className="flex items-center justify-center w-9 h-9 bg-blue-900/30 text-blue-400 border border-blue-800/50 hover:bg-blue-600 hover:text-white rounded-lg active:scale-95 admin-transition">
                                        <span className="material-symbols-outlined text-[18px]">visibility</span>
                                    </button>
                                )}
                                <button
                                    onClick={() => fetchActivity(user)}
                                    title="Ver Actividad"
                                    className="flex items-center justify-center w-9 h-9 bg-slate-800 text-slate-300 border border-slate-700 hover:text-admin-accent hover:border-admin-accent rounded-lg active:scale-95 admin-transition">
                                    <span className="material-symbols-outlined text-[18px]">history</span>
                                </button>
                            </div>
                        </div>
                    ))
                )}

                {!loading && !errorMsg && totalPages > 1 && (
                    <div className="flex items-center justify-between gap-2 pt-3 border-t border-admin-border mt-2">
                        <button
                            type="button"
                            disabled={page === 0}
                            onClick={() => { setPage(p => Math.max(0, p - 1)); window.scrollTo({ top: 0, behavior: 'smooth' }); }}
                            className="inline-flex items-center gap-1 px-3.5 h-10 rounded-xl bg-admin-card border border-admin-border text-xs font-bold text-slate-200 hover:border-admin-accent disabled:opacity-40 disabled:pointer-events-none admin-transition"
                        >
                            <span className="material-symbols-outlined text-[16px]">chevron_left</span>
                            Anterior
                        </button>
                        <span className="text-xs font-bold text-slate-400">
                            Página {page + 1} de {totalPages}
                        </span>
                        <button
                            type="button"
                            disabled={page + 1 >= totalPages}
                            onClick={() => { setPage(p => Math.min(totalPages - 1, p + 1)); window.scrollTo({ top: 0, behavior: 'smooth' }); }}
                            className="inline-flex items-center gap-1 px-3.5 h-10 rounded-xl bg-admin-card border border-admin-border text-xs font-bold text-slate-200 hover:border-admin-accent disabled:opacity-40 disabled:pointer-events-none admin-transition"
                        >
                            Siguiente
                            <span className="material-symbols-outlined text-[16px]">chevron_right</span>
                        </button>
                    </div>
                )}
            </div>

            {/* MODAL EDICIÓN */}
            <AnimatePresence>
                {editingUser && (
                    <motion.div
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1 }}
                        exit={{ opacity: 0 }}
                        className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 backdrop-blur-sm px-4"
                    >
                        <motion.div
                            initial={{ scale: 0.9, opacity: 0 }}
                            animate={{ scale: 1, opacity: 1 }}
                            exit={{ scale: 0.9, opacity: 0 }}
                            className="bg-admin-card border border-admin-border w-full max-w-md rounded-[24px] overflow-hidden shadow-2xl flex flex-col"
                        >
                            <div className="p-6 border-b border-admin-border flex items-center justify-between">
                                <h3 className="text-lg font-bold text-admin-text">Editar Usuario</h3>
                                <button onClick={() => setEditingUser(null)} className="text-slate-400 hover:text-white transition-colors">
                                    <span className="material-symbols-outlined">close</span>
                                </button>
                            </div>
                            <div className="p-6 flex flex-col gap-4 overflow-y-auto max-h-[70vh] admin-scroll">
                                {/* Nombre y Apellido */}
                                <div className="flex flex-col gap-1.5">
                                    <label className="text-[10px] font-bold text-slate-400 uppercase tracking-widest ml-1">Nombre y Apellido</label>
                                    <input
                                        type="text"
                                        value={editFormData.nombre_apellido}
                                        onChange={e => setEditFormData({ ...editFormData, nombre_apellido: e.target.value })}
                                        className="w-full h-11 bg-white text-slate-900 border border-slate-300 rounded-xl px-4 text-sm outline-none focus:border-admin-accent focus:ring-1 focus:ring-admin-accent transition-all placeholder:text-slate-400"
                                        placeholder="Nombre completo"
                                    />
                                </div>
                                {/* Email */}
                                <div className="flex flex-col gap-1.5">
                                    <label className="text-[10px] font-bold text-slate-400 uppercase tracking-widest ml-1">Email</label>
                                    <input
                                        type="email"
                                        value={editFormData.email}
                                        onChange={e => setEditFormData({ ...editFormData, email: e.target.value })}
                                        className="w-full h-11 bg-white text-slate-900 border border-slate-300 rounded-xl px-4 text-sm outline-none focus:border-admin-accent focus:ring-1 focus:ring-admin-accent transition-all placeholder:text-slate-400"
                                        placeholder="correo@ejemplo.com"
                                    />
                                </div>
                                {/* Teléfono */}
                                <div className="flex flex-col gap-1.5">
                                    <label className="text-[10px] font-bold text-slate-400 uppercase tracking-widest ml-1">Teléfono</label>
                                    <input
                                        type="text"
                                        value={editFormData.telefono}
                                        onChange={e => setEditFormData({ ...editFormData, telefono: e.target.value })}
                                        className="w-full h-11 bg-white text-slate-900 border border-slate-300 rounded-xl px-4 text-sm outline-none focus:border-admin-accent focus:ring-1 focus:ring-admin-accent transition-all placeholder:text-slate-400"
                                        placeholder="Ej: 3794123456"
                                    />
                                </div>
                                {/* WhatsApp comercial (solo para COMERCIO — opt-in con sugerencia) */}
                                {editingUser.rol === 'COMERCIO' && (
                                    <div className="p-3 rounded-xl border border-emerald-500/30 bg-emerald-500/5 flex flex-col gap-2.5">
                                        <label className="flex items-center justify-between gap-2 cursor-pointer">
                                            <span className="text-xs font-bold text-emerald-700 dark:text-emerald-300 flex items-center gap-1.5">
                                                <span className="material-symbols-outlined text-base text-[#25D366]">chat</span>
                                                Habilitar botón de WhatsApp
                                            </span>
                                            <input
                                                type="checkbox"
                                                checked={editFormData.whatsapp_habilitado}
                                                onChange={e => {
                                                    const checked = e.target.checked;
                                                    setEditFormData(prev => ({
                                                        ...prev,
                                                        whatsapp_habilitado: checked,
                                                        whatsapp: checked && !prev.whatsapp
                                                            ? (normalizeWhatsAppAr(prev.telefono) || prev.telefono || '')
                                                            : prev.whatsapp,
                                                    }));
                                                }}
                                                className="size-4 accent-[#25D366] cursor-pointer"
                                            />
                                        </label>
                                        {editFormData.whatsapp_habilitado && (
                                            <div className="flex flex-col gap-1">
                                                <label className="text-[10px] font-bold text-slate-400 uppercase tracking-widest ml-1">WhatsApp (formato 549...)</label>
                                                <input
                                                    type="text"
                                                    value={editFormData.whatsapp}
                                                    onChange={e => setEditFormData({ ...editFormData, whatsapp: e.target.value.replace(/\D/g, '').slice(0, 15) })}
                                                    className="w-full h-10 bg-white text-slate-900 border border-slate-300 rounded-xl px-3.5 text-sm outline-none focus:border-[#25D366] focus:ring-1 focus:ring-[#25D366]"
                                                    placeholder="Ej: 5493794123456"
                                                />
                                            </div>
                                        )}
                                    </div>
                                )}
                                {/* Municipio */}
                                <div className="flex flex-col gap-1.5">
                                    <label className="text-[10px] font-bold text-slate-400 uppercase tracking-widest ml-1">Municipio / Localidad</label>
                                    <div className="relative">
                                        <select
                                            value={editFormData.municipio}
                                            onChange={e => setEditFormData({ ...editFormData, municipio: e.target.value })}
                                            className="w-full h-11 bg-white text-slate-900 border border-slate-300 rounded-xl px-4 pr-10 text-sm outline-none focus:border-admin-accent focus:ring-1 focus:ring-admin-accent transition-all appearance-none cursor-pointer"
                                        >
                                            <option value="">Seleccioná un municipio</option>
                                            {municipiosDisponibles.map(m => (
                                                <option key={m.id} value={m.nombre}>{m.nombre}</option>
                                            ))}
                                            <option value="No especificado">No especificado</option>
                                        </select>
                                        <span className="material-symbols-outlined absolute right-3 top-1/2 -translate-y-1/2 text-slate-500 pointer-events-none text-[18px]">expand_more</span>
                                    </div>
                                </div>
                                {/* Barrio */}
                                <div className="flex flex-col gap-1.5">
                                    <label className="text-[10px] font-bold text-slate-400 uppercase tracking-widest ml-1">Barrio</label>
                                    <input
                                        type="text"
                                        value={editFormData.barrio}
                                        onChange={e => setEditFormData({ ...editFormData, barrio: e.target.value })}
                                        className="w-full h-11 bg-white text-slate-900 border border-slate-300 rounded-xl px-4 text-sm outline-none focus:border-admin-accent focus:ring-1 focus:ring-admin-accent transition-all placeholder:text-slate-400"
                                        placeholder="Ej: Centro, Sudoeste"
                                    />
                                </div>
                            </div>
                            <div className="p-6 border-t border-admin-border flex gap-3">
                                <button
                                    onClick={() => setEditingUser(null)}
                                    className="flex-1 h-12 bg-slate-200 dark:bg-slate-800 text-slate-700 dark:text-slate-300 font-bold rounded-xl active:scale-95 transition-transform"
                                >
                                    Cancelar
                                </button>
                                <button
                                    onClick={handleSaveEdit}
                                    disabled={actionLoading}
                                    className="flex-1 h-12 bg-admin-accent text-white font-bold rounded-xl shadow-lg shadow-admin-accent/20 active:scale-95 transition-transform disabled:opacity-50"
                                >
                                    {actionLoading ? 'Guardando...' : 'Guardar Cambios'}
                                </button>
                            </div>
                        </motion.div>
                    </motion.div>
                )}
            </AnimatePresence>

            {/* Custom Modals */}
            {actionType !== 'NONE' && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm px-4">
                    <div className="bg-admin-card border border-admin-border w-full max-w-sm rounded-[24px] overflow-hidden shadow-2xl animate-in zoom-in-95 duration-200">
                        <div className={`h-24 flex items-center justify-center ${actionType === 'DELETE' ? 'bg-[#ef4444]/10' : actionType === 'RESET_PASS' ? 'bg-admin-accent/10' : 'bg-[#10b981]/10'}`}>
                            <span className={`material-symbols-outlined text-4xl ${actionType === 'DELETE' ? 'text-[#ef4444]' : actionType === 'RESET_PASS' ? 'text-admin-accent' : 'text-[#10b981]'}`}>
                                {actionType === 'DELETE' ? 'warning' : actionType === 'RESET_PASS' ? 'key' : 'check_circle'}
                            </span>
                        </div>
                        <div className="px-6 py-6 text-center">
                            <h3 className="text-lg font-bold text-admin-text mb-2">
                                {actionType === 'DELETE' && '¿Eliminar Usuario?'}
                                {actionType === 'RESET_PASS' && '¿Restablecer Contraseña?'}
                                {actionType === 'SUCCESS_MSG' && 'Operación Exitosa'}
                            </h3>
                            <p className="text-sm text-slate-400 mb-6 whitespace-pre-line">
                                {actionType === 'DELETE' && `Estás por eliminar permanentemente al usuario\n${actionUser?.name}.\n\nEsta acción no se puede deshacer.`}
                                {actionType === 'RESET_PASS' && `Se le asignará la contraseña temporal SRNC2026! al usuario\n${actionUser?.name}.\n\nPara su seguridad, se le pedirá cambiarla al ingresar.`}
                                {actionType === 'SUCCESS_MSG' && successMessage}
                            </p>
                            <div className="flex gap-3 w-full">
                                {actionType !== 'SUCCESS_MSG' ? (
                                    <>
                                        <button onClick={() => setActionType('NONE')} disabled={actionLoading} className="flex-1 py-3 bg-slate-800 text-slate-300 font-bold rounded-xl active:scale-95 transition-transform disabled:opacity-50 text-sm">Cancelar</button>
                                        <button onClick={actionType === 'DELETE' ? handleDeleteUser : handleResetPassword} disabled={actionLoading} className={`flex-1 py-3 font-bold rounded-xl active:scale-95 transition-transform disabled:opacity-50 text-sm ${actionType === 'DELETE' ? 'bg-[#ef4444] text-white hover:bg-[#dc2626]' : 'bg-admin-accent text-white hover:bg-[#6366f1]'}`}>
                                            {actionLoading ? 'Procesando...' : 'Confirmar'}
                                        </button>
                                    </>
                                ) : (
                                    <button onClick={() => setActionType('NONE')} className="w-full py-3 bg-[#10b981] hover:bg-[#059669] text-white font-bold rounded-xl active:scale-95 transition-transform text-sm">Entendido</button>
                                )}
                            </div>
                        </div>
                    </div>
                </div>
            )}

            {/* MODAL ACTIVIDAD */}
            <AnimatePresence>
                {viewingUser && (
                    <motion.div
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1 }}
                        exit={{ opacity: 0 }}
                        onClick={() => setViewingUser(null)}
                        className="fixed inset-0 z-50 flex items-center justify-end bg-black/60 backdrop-blur-sm cursor-pointer"
                    >
                        <motion.div
                            initial={{ x: "100%" }}
                            animate={{ x: 0 }}
                            exit={{ x: "100%" }}
                            transition={{ type: "spring", damping: 25, stiffness: 200 }}
                            onClick={(e) => e.stopPropagation()}
                            className="bg-admin-card border-l border-admin-border w-full max-w-lg h-full shadow-2xl flex flex-col cursor-auto relative"
                        >
                            <div className="p-6 border-b border-admin-border flex items-center justify-between bg-admin-bg/50">
                                <div>
                                    <h3 className="text-xl font-bold text-admin-text tracking-tight">Hoja de Ruta Institucional</h3>
                                    <p className="text-xs text-slate-500 font-medium">Socio: {viewingUser.nombre_apellido}</p>
                                </div>
                                <button
                                    onClick={() => setViewingUser(null)}
                                    className="size-10 rounded-full bg-slate-800 hover:bg-[#ef4444] text-slate-400 hover:text-white flex items-center justify-center transition-all shadow-md active:scale-90 border border-slate-700 hover:border-[#ef4444]"
                                    title="Cerrar modal"
                                >
                                    <span className="material-symbols-outlined font-bold">close</span>
                                </button>
                            </div>
                            <div className="flex-1 overflow-y-auto p-6 admin-scroll">
                                {loadingActivity ? (
                                    <div className="flex flex-col items-center justify-center h-full gap-3">
                                        <div className="size-8 border-2 border-admin-accent border-t-transparent rounded-full animate-spin"></div>
                                        <p className="text-xs font-bold text-slate-500 uppercase tracking-widest">Cronología...</p>
                                    </div>
                                ) : selectedUserActivity.length === 0 ? (
                                    <div className="flex flex-col items-center justify-center h-full text-slate-600 opacity-50">
                                        <span className="material-symbols-outlined text-4xl mb-2">history_toggle_off</span>
                                        <p className="text-sm">Sin actividad registrada aún.</p>
                                    </div>
                                ) : (
                                    <div className="relative border-l-2 border-slate-800 ml-3 pl-8 space-y-8">
                                        {selectedUserActivity.map((log) => (
                                            <div key={log.id} className="relative">
                                                <div className="absolute -left-[39px] top-1 size-4 rounded-full border-2 border-slate-800 bg-admin-bg flex items-center justify-center">
                                                    <div className={`size-1.5 rounded-full ${log.tipo_evento.includes('RECHAZADO') ? 'bg-red-500' : log.tipo_evento.includes('APROBADO') ? 'bg-green-500' : 'bg-admin-accent'}`}></div>
                                                </div>
                                                <div className="flex flex-col gap-1">
                                                    <span className="text-[10px] font-black uppercase text-slate-500 tracking-tighter">{new Date(log.fecha).toLocaleString()}</span>
                                                    <h5 className={`font-bold text-sm ${log.tipo_evento.includes('RECHAZADO') ? 'text-red-400' : log.tipo_evento.includes('APROBADO') ? 'text-green-400' : 'text-admin-text'}`}>{log.tipo_evento.replace(/_/g, ' ')}</h5>
                                                    <p className="text-xs text-slate-500 leading-relaxed bg-white/5 p-2 rounded-lg border border-white/5">{log.descripcion}</p>
                                                </div>
                                            </div>
                                        ))}
                                    </div>
                                )}
                            </div>
                        </motion.div>
                    </motion.div>
                )}
            </AnimatePresence>

            {/* Modal Visor de Constancia (Glassmorphism) */}
            <AnimatePresence>
                {viewingDocument && (
                    <motion.div
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1 }}
                        exit={{ opacity: 0 }}
                        className="fixed inset-0 z-[70] flex items-center justify-center bg-black/60 backdrop-blur-md px-4"
                        onClick={() => setViewingDocument(null)}
                    >
                        <motion.div
                            initial={{ scale: 0.95, y: 20 }}
                            animate={{ scale: 1, y: 0 }}
                            exit={{ scale: 0.95, y: 20 }}
                            onClick={e => e.stopPropagation()}
                            className="w-full max-w-2xl bg-white/10 border border-white/20 backdrop-blur-xl rounded-2xl overflow-hidden shadow-2xl flex flex-col"
                        >
                            <div className="p-4 flex justify-between items-center border-b border-white/10 bg-black/20">
                                <h3 className="text-white font-bold tracking-widest uppercase text-sm flex items-center gap-2">
                                    <span className="material-symbols-outlined">badge</span>
                                    Constancia Alumno Regular
                                </h3>
                                <button onClick={() => setViewingDocument(null)} className="text-white/50 hover:text-white transition-colors">
                                    <span className="material-symbols-outlined">close</span>
                                </button>
                            </div>
                            <div className="p-2 h-[60vh] bg-black/40">
                                {viewingDocument.toLowerCase().endsWith('.pdf') ? (
                                    <iframe src={viewingDocument} className="w-full h-full rounded-xl bg-white" title="Constancia" />
                                ) : (
                                    <div className="w-full h-full flex items-center justify-center overflow-auto rounded-xl">
                                        <img src={viewingDocument} alt="Constancia de alumno" className="max-w-full max-h-full object-contain" />
                                    </div>
                                )}
                            </div>
                            <div className="p-4 bg-black/20 border-t border-white/10 flex justify-end">
                                <a href={viewingDocument} target="_blank" rel="noreferrer" className="flex items-center gap-2 px-4 py-2 bg-blue-500 hover:bg-blue-600 text-white font-bold rounded-xl transition-all shadow-lg shadow-blue-500/20 text-sm">
                                    <span className="material-symbols-outlined text-[18px]">download</span>
                                    Abrir Original
                                </a>
                            </div>
                        </motion.div>
                    </motion.div>
                )}
            </AnimatePresence>
        </div>
    );
}
