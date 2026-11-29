import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { toast } from 'react-hot-toast';
import { useAuth } from '../context/AuthContext';
import BottomNav from '../components/BottomNav';
import NotificationBell from '../components/NotificationBell';
import {
    CARGOS_EMPLEADO_INSTITUCION,
    CupoInstitucion,
    EmpleadoInstitucion,
    TIPOS_INSTITUCION,
} from '../types/institucion';
import { sanitizePhone } from '../utils/validations';

const API = import.meta.env.VITE_API_URL || 'https://backend.agentech.ar';

interface InstitucionData {
    id: string;
    denominacion: string;
    cuit: string;
    tipo_institucion?: string;
    personeria_juridica?: string;
    domicilio_fisico: string;
    municipio?: string;
    barrio?: string;
    provincia?: string;
    telefono: string;
    email: string;
    presidente_nombre: string;
    presidente_dni?: string;
    presidente_telefono?: string;
    cupo_empleados: number;
}

export default function MiInstitucion() {
    const { user, token, updateUser } = useAuth();
    const [activeTab, setActiveTab] = useState<'empleados' | 'datos'>('empleados');
    const [loading, setLoading] = useState(true);

    const [institucion, setInstitucion] = useState<InstitucionData | null>(null);
    const [empleados, setEmpleados] = useState<EmpleadoInstitucion[]>([]);
    const [cupo, setCupo] = useState<CupoInstitucion>({ usados: 0, maximo: 6, disponibles: 6 });
    const [municipios, setMunicipios] = useState<{ id: string; nombre: string }[]>([]);

    // Modal Alta nuevo socio-empleado
    const [showAltaModal, setShowAltaModal] = useState(false);
    const [submittingAlta, setSubmittingAlta] = useState(false);
    const [altaForm, setAltaForm] = useState({
        nombre_apellido: '',
        dni_cuit: '',
        email: '',
        telefono: '',
        cargo: 'Empleado Institución',
    });

    // Modal Vincular socio existente
    const [showVincularModal, setShowVincularModal] = useState(false);
    const [submittingVincular, setSubmittingVincular] = useState(false);
    const [vincularValor, setVincularValor] = useState('');

    // Edición de datos institucionales
    const [editForm, setEditForm] = useState({
        denominacion: '',
        tipo_institucion: 'Asociación Civil',
        personeria_juridica: '',
        domicilio_fisico: '',
        municipio: '',
        barrio: '',
        telefono: '',
        presidente_nombre: '',
        presidente_dni: '',
        presidente_telefono: '',
    });
    const [savingDatos, setSavingDatos] = useState(false);

    const loadAll = async () => {
        if (!token) return;
        setLoading(true);
        try {
            const [instResp, empResp] = await Promise.all([
                fetch(`${API}/api/mi-institucion`, { headers: { Authorization: `Bearer ${token}` } }),
                fetch(`${API}/api/mi-institucion/empleados`, { headers: { Authorization: `Bearer ${token}` } }),
            ]);

            if (instResp.ok) {
                const instData = await instResp.json();
                const inst = instData.institucion;
                if (inst) {
                    setInstitucion(inst);
                    setEditForm({
                        denominacion: inst.denominacion || '',
                        tipo_institucion: inst.tipo_institucion || 'Asociación Civil',
                        personeria_juridica: inst.personeria_juridica || '',
                        domicilio_fisico: inst.domicilio_fisico || '',
                        municipio: inst.municipio || '',
                        barrio: inst.barrio || '',
                        telefono: inst.telefono || '',
                        presidente_nombre: inst.presidente_nombre || '',
                        presidente_dni: inst.presidente_dni || '',
                        presidente_telefono: inst.presidente_telefono || '',
                    });
                }
                if (instData.cupo) setCupo(instData.cupo);
            }

            if (empResp.ok) {
                const empData = await empResp.json();
                setEmpleados(empData.empleados || []);
                if (empData.cupo) setCupo(empData.cupo);
            }
        } catch (err) {
            console.error(err);
            toast.error('Error al cargar los datos de la institución');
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

    const handleAltaEmpleado = async (e: React.FormEvent) => {
        e.preventDefault();
        if (cupo.disponibles <= 0) {
            toast.error(`Alcanzaste el límite de ${cupo.maximo} socios-empleados activos.`);
            return;
        }
        setSubmittingAlta(true);
        try {
            const resp = await fetch(`${API}/api/mi-institucion/empleados/alta`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    Authorization: `Bearer ${token}`,
                },
                body: JSON.stringify({
                    nombre_apellido: altaForm.nombre_apellido.trim(),
                    dni_cuit: altaForm.dni_cuit.replace(/\D/g, ''),
                    email: altaForm.email.trim() || null,
                    telefono: altaForm.telefono.trim() || null,
                    cargo: altaForm.cargo,
                }),
            });
            const data = await resp.json();
            if (!resp.ok) {
                toast.error(data.detail || 'No se pudo dar de alta al socio-empleado');
                return;
            }
            toast.success(data.message || 'Socio-empleado dado de alta (pendiente de aprobación)');
            setShowAltaModal(false);
            setAltaForm({
                nombre_apellido: '',
                dni_cuit: '',
                email: '',
                telefono: '',
                cargo: 'Empleado Institución',
            });
            await loadAll();
        } catch {
            toast.error('Error de conexión al dar de alta al empleado');
        } finally {
            setSubmittingAlta(false);
        }
    };

    const handleVincularExistente = async (e: React.FormEvent) => {
        e.preventDefault();
        const trimmed = vincularValor.trim();
        if (!trimmed) return;
        setSubmittingVincular(true);
        try {
            const payload = trimmed.includes('@') ? { email: trimmed } : { dni: trimmed.replace(/\D/g, '') };
            const resp = await fetch(`${API}/api/mi-institucion/empleados/vincular`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    Authorization: `Bearer ${token}`,
                },
                body: JSON.stringify(payload),
            });
            const data = await resp.json();
            if (!resp.ok) {
                toast.error(data.detail || 'No se pudo vincular el socio');
                return;
            }
            toast.success(data.mensaje || 'Socio vinculado correctamente');
            setShowVincularModal(false);
            setVincularValor('');
            await loadAll();
        } catch {
            toast.error('Error de conexión al vincular');
        } finally {
            setSubmittingVincular(false);
        }
    };

    const handleToggleEstado = async (emp: EmpleadoInstitucion) => {
        try {
            const resp = await fetch(`${API}/api/mi-institucion/empleados/${emp.id}/estado`, {
                method: 'PATCH',
                headers: { Authorization: `Bearer ${token}` },
            });
            const data = await resp.json();
            if (!resp.ok) {
                toast.error(data.detail || 'Error al actualizar estado');
                return;
            }
            toast.success(data.mensaje || 'Estado actualizado');
            await loadAll();
        } catch {
            toast.error('Error de conexión');
        }
    };

    const handleDesvincular = async (emp: EmpleadoInstitucion) => {
        if (!confirm(`¿Desvincular a ${emp.nombre_apellido} de la institución? Esto liberará 1 cupo.`)) return;
        try {
            const resp = await fetch(`${API}/api/mi-institucion/empleados/${emp.id}`, {
                method: 'DELETE',
                headers: { Authorization: `Bearer ${token}` },
            });
            const data = await resp.json();
            if (!resp.ok) {
                toast.error(data.detail || 'Error al desvincular');
                return;
            }
            toast.success(data.mensaje || 'Empleado desvinculado y cupo liberado');
            await loadAll();
        } catch {
            toast.error('Error de conexión');
        }
    };

    const handleSaveDatos = async (e: React.FormEvent) => {
        e.preventDefault();
        setSavingDatos(true);
        try {
            const resp = await fetch(`${API}/api/mi-institucion`, {
                method: 'PUT',
                headers: {
                    'Content-Type': 'application/json',
                    Authorization: `Bearer ${token}`,
                },
                body: JSON.stringify(editForm),
            });
            const data = await resp.json();
            if (!resp.ok) {
                toast.error(data.detail || 'No se pudieron actualizar los datos');
                return;
            }
            toast.success('Datos institucionales actualizados');
            if (editForm.denominacion) {
                updateUser({ nombre_apellido: editForm.denominacion, municipio: editForm.municipio });
            }
            await loadAll();
        } catch {
            toast.error('Error de conexión al guardar');
        } finally {
            setSavingDatos(false);
        }
    };

    const cupoPct = cupo.maximo > 0 ? Math.min(100, Math.round((cupo.usados / cupo.maximo) * 100)) : 100;
    const cupoLleno = cupo.disponibles <= 0;

    return (
        <div className="min-h-screen flex flex-col font-display bg-stone-50 dark:bg-stone-900 text-stone-900 dark:text-stone-100 pb-28">
            {/* Header */}
            <header className="px-5 pt-12 pb-5 bg-gradient-to-br from-[#1f3b2c] to-[#2e523d] text-white rounded-b-[28px] shadow-lg">
                <div className="flex items-start justify-between gap-3">
                    <div>
                        <p className="text-emerald-200/80 text-[11px] font-bold uppercase tracking-widest">
                            Panel de Institución
                        </p>
                        <h1 className="text-2xl font-extrabold mt-1 leading-tight">
                            {institucion?.denominacion || user?.nombre_apellido || 'Mi Institución'}
                        </h1>
                        {institucion && (
                            <p className="text-xs text-emerald-100/80 mt-1">
                                CUIT {institucion.cuit} · Pte. {institucion.presidente_nombre}
                            </p>
                        )}
                    </div>
                    <NotificationBell />
                </div>

                {/* Tarjeta de cupo 6 socios-empleados */}
                <div className="mt-5 p-4 rounded-2xl bg-white/10 backdrop-blur-md border border-white/15">
                    <div className="flex items-center justify-between mb-2">
                        <span className="text-xs font-bold uppercase tracking-wider text-emerald-100">
                            Cupo de Socios-Empleados
                        </span>
                        <span className={`text-sm font-black px-2.5 py-0.5 rounded-full ${cupoLleno ? 'bg-amber-400 text-stone-900' : 'bg-emerald-400/20 text-emerald-100'}`}>
                            {cupo.usados} / {cupo.maximo}
                        </span>
                    </div>
                    <div className="w-full h-2.5 bg-black/25 rounded-full overflow-hidden">
                        <div
                            className={`h-full rounded-full transition-all duration-300 ${cupoLleno ? 'bg-amber-400' : 'bg-emerald-400'}`}
                            style={{ width: `${cupoPct}%` }}
                        />
                    </div>
                    <p className="text-[11px] text-emerald-100/85 mt-2">
                        {cupoLleno
                            ? `Cupo completo (${cupo.maximo}/${cupo.maximo}). Desactivá o desvinculá un empleado para liberar lugar.`
                            : `Tenés ${cupo.disponibles} ${cupo.disponibles === 1 ? 'cupo disponible' : 'cupos disponibles'} para dar de alta socios-empleados.`}
                    </p>
                </div>

                {/* Acceso rápido a Promociones y Escáner */}
                <Link
                    to="/mi-negocio"
                    className="mt-3 w-full flex items-center justify-between px-4 py-3 rounded-xl bg-white/15 hover:bg-white/20 transition-all text-sm font-bold"
                >
                    <span className="flex items-center gap-2">
                        <span className="material-symbols-outlined text-lg">sell</span>
                        Gestionar Promociones, Beneficios y Escáner QR
                    </span>
                    <span className="material-symbols-outlined text-lg">chevron_right</span>
                </Link>
            </header>

            <main className="flex-1 px-4 pt-5 max-w-2xl w-full mx-auto">
                {/* Tabs */}
                <div className="flex gap-2 mb-5 p-1 bg-stone-200/70 dark:bg-stone-800 rounded-2xl">
                    <button
                        onClick={() => setActiveTab('empleados')}
                        className={`flex-1 flex items-center justify-center gap-1.5 py-2.5 rounded-xl text-xs font-black uppercase tracking-wider transition-all ${
                            activeTab === 'empleados'
                                ? 'bg-white dark:bg-stone-700 text-stone-900 dark:text-white shadow-sm'
                                : 'text-stone-500'
                        }`}
                    >
                        <span className="material-symbols-outlined text-base">groups</span>
                        Empleados ({cupo.usados}/{cupo.maximo})
                    </button>
                    <button
                        onClick={() => setActiveTab('datos')}
                        className={`flex-1 flex items-center justify-center gap-1.5 py-2.5 rounded-xl text-xs font-black uppercase tracking-wider transition-all ${
                            activeTab === 'datos'
                                ? 'bg-white dark:bg-stone-700 text-stone-900 dark:text-white shadow-sm'
                                : 'text-stone-500'
                        }`}
                    >
                        <span className="material-symbols-outlined text-base">account_balance</span>
                        Datos Institucionales
                    </button>
                </div>

                {loading ? (
                    <div className="py-16 flex flex-col items-center gap-3 text-stone-400">
                        <div className="w-8 h-8 border-2 border-emerald-600 border-t-transparent rounded-full animate-spin" />
                        <span className="text-sm font-medium">Cargando panel institucional...</span>
                    </div>
                ) : activeTab === 'empleados' ? (
                    <div className="space-y-4">
                        {/* Botones de acción */}
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                            <button
                                onClick={() => setShowAltaModal(true)}
                                disabled={cupoLleno}
                                className="flex items-center justify-center gap-2 py-3.5 px-4 rounded-xl bg-emerald-700 hover:bg-emerald-800 disabled:opacity-45 disabled:cursor-not-allowed text-white font-bold text-sm shadow-md transition-all active:scale-95"
                            >
                                <span className="material-symbols-outlined text-lg">person_add</span>
                                Dar de alta Socio-Empleado
                            </button>
                            <button
                                onClick={() => setShowVincularModal(true)}
                                disabled={cupoLleno}
                                className="flex items-center justify-center gap-2 py-3.5 px-4 rounded-xl bg-white dark:bg-stone-800 border border-stone-200 dark:border-stone-700 hover:border-emerald-600 disabled:opacity-45 disabled:cursor-not-allowed font-bold text-sm shadow-sm transition-all active:scale-95"
                            >
                                <span className="material-symbols-outlined text-lg text-emerald-700">link</span>
                                Vincular socio existente
                            </button>
                        </div>

                        {/* Lista de empleados */}
                        {empleados.length === 0 ? (
                            <div className="bg-white dark:bg-stone-800 rounded-2xl border border-stone-200 dark:border-stone-700 p-8 text-center">
                                <span className="material-symbols-outlined text-4xl text-stone-400 mb-2">group_add</span>
                                <h3 className="font-bold text-base">Todavía no cargaste socios-empleados</h3>
                                <p className="text-xs text-stone-500 dark:text-stone-400 mt-1">
                                    Podés dar de alta hasta {cupo.maximo} empleados como socios con arancel preferencial.
                                </p>
                            </div>
                        ) : (
                            <div className="space-y-3">
                                {empleados.map((emp) => (
                                    <div
                                        key={emp.id}
                                        className={`bg-white dark:bg-stone-800 rounded-2xl border p-4 shadow-sm transition-all ${
                                            emp.activo_empleado_institucion
                                                ? 'border-stone-200 dark:border-stone-700'
                                                : 'border-dashed border-stone-300 dark:border-stone-700 opacity-70'
                                        }`}
                                    >
                                        <div className="flex items-start justify-between gap-3">
                                            <div>
                                                <div className="flex items-center gap-2 flex-wrap">
                                                    <h3 className="font-bold text-sm">{emp.nombre_apellido}</h3>
                                                    <span
                                                        className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full ${
                                                            emp.estado === 'APROBADO'
                                                                ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300'
                                                                : 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300'
                                                        }`}
                                                    >
                                                        {emp.estado}
                                                    </span>
                                                    {!emp.activo_empleado_institucion && (
                                                        <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-stone-200 text-stone-600 dark:bg-stone-700 dark:text-stone-300">
                                                            Inactivo (no ocupa cupo)
                                                        </span>
                                                    )}
                                                </div>
                                                <p className="text-xs text-stone-500 dark:text-stone-400 mt-1">
                                                    DNI: {emp.dni}
                                                    {emp.numero_socio ? ` · Socio N° ${emp.numero_socio}` : ''}
                                                    {emp.tipo_vinculo ? ` · ${emp.tipo_vinculo}` : ''}
                                                </p>
                                                {emp.email && (
                                                    <p className="text-[11px] text-stone-400 mt-0.5">{emp.email}</p>
                                                )}
                                            </div>
                                        </div>

                                        <div className="flex items-center gap-2 mt-3 pt-3 border-t border-stone-100 dark:border-stone-700/60">
                                            <button
                                                onClick={() => handleToggleEstado(emp)}
                                                className="flex-1 py-2 px-3 rounded-xl text-xs font-bold bg-stone-100 dark:bg-stone-700 hover:bg-stone-200 dark:hover:bg-stone-600 transition-colors"
                                            >
                                                {emp.activo_empleado_institucion ? 'Desactivar (libera cupo)' : 'Reactivar'}
                                            </button>
                                            <button
                                                onClick={() => handleDesvincular(emp)}
                                                className="py-2 px-3 rounded-xl text-xs font-bold bg-red-50 dark:bg-red-900/20 text-red-600 dark:text-red-400 hover:bg-red-100 transition-colors"
                                            >
                                                Desvincular
                                            </button>
                                        </div>
                                    </div>
                                ))}
                            </div>
                        )}
                    </div>
                ) : (
                    /* Tab Datos Institucionales */
                    <form
                        onSubmit={handleSaveDatos}
                        className="bg-white dark:bg-stone-800 rounded-2xl border border-stone-200 dark:border-stone-700 p-5 space-y-4 shadow-sm"
                    >
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                            <div>
                                <label className="text-xs font-bold text-stone-500 block mb-1">Denominación</label>
                                <input
                                    value={editForm.denominacion}
                                    onChange={(e) => setEditForm({ ...editForm, denominacion: e.target.value })}
                                    className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                    required
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-500 block mb-1">Tipo de Institución</label>
                                <select
                                    value={editForm.tipo_institucion}
                                    onChange={(e) => setEditForm({ ...editForm, tipo_institucion: e.target.value })}
                                    className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                >
                                    {TIPOS_INSTITUCION.map((t) => (
                                        <option key={t} value={t}>
                                            {t}
                                        </option>
                                    ))}
                                </select>
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-500 block mb-1">Domicilio Físico</label>
                                <input
                                    value={editForm.domicilio_fisico}
                                    onChange={(e) => setEditForm({ ...editForm, domicilio_fisico: e.target.value })}
                                    className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                    required
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-500 block mb-1">Municipio</label>
                                <select
                                    value={editForm.municipio}
                                    onChange={(e) => setEditForm({ ...editForm, municipio: e.target.value })}
                                    className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                >
                                    <option value="">Seleccionar...</option>
                                    {municipios.map((m) => (
                                        <option key={m.id} value={m.nombre}>
                                            {m.nombre}
                                        </option>
                                    ))}
                                </select>
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-500 block mb-1">Teléfono Institucional</label>
                                <input
                                    value={editForm.telefono}
                                    onChange={(e) =>
                                        setEditForm({ ...editForm, telefono: sanitizePhone(e.target.value).slice(0, 15) })
                                    }
                                    className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                    required
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-500 block mb-1">Personería Jurídica</label>
                                <input
                                    value={editForm.personeria_juridica}
                                    onChange={(e) => setEditForm({ ...editForm, personeria_juridica: e.target.value })}
                                    className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-500 block mb-1">Presidente (Nombre y Apellido)</label>
                                <input
                                    value={editForm.presidente_nombre}
                                    onChange={(e) => setEditForm({ ...editForm, presidente_nombre: e.target.value })}
                                    className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                    required
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-500 block mb-1">DNI Presidente</label>
                                <input
                                    value={editForm.presidente_dni}
                                    onChange={(e) =>
                                        setEditForm({ ...editForm, presidente_dni: e.target.value.replace(/\D/g, '').slice(0, 11) })
                                    }
                                    className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold text-stone-500 block mb-1">Teléfono Presidente</label>
                                <input
                                    value={editForm.presidente_telefono}
                                    onChange={(e) =>
                                        setEditForm({
                                            ...editForm,
                                            presidente_telefono: sanitizePhone(e.target.value).slice(0, 15),
                                        })
                                    }
                                    className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                />
                            </div>
                        </div>

                        <button
                            type="submit"
                            disabled={savingDatos}
                            className="w-full py-3.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-sm transition-all disabled:opacity-50"
                        >
                            {savingDatos ? 'Guardando cambios...' : 'Guardar Datos Institucionales'}
                        </button>
                    </form>
                )}
            </main>

            {/* MODAL: Alta nuevo Socio-Empleado */}
            {showAltaModal && (
                <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm flex items-center justify-center p-4">
                    <div className="bg-white dark:bg-stone-800 w-full max-w-md rounded-2xl p-6 shadow-2xl border border-stone-200 dark:border-stone-700">
                        <div className="flex items-center justify-between mb-4">
                            <h2 className="text-lg font-extrabold">Alta de Socio-Empleado</h2>
                            <button onClick={() => setShowAltaModal(false)} className="text-stone-400 hover:text-stone-600">
                                <span className="material-symbols-outlined">close</span>
                            </button>
                        </div>
                        <p className="text-xs text-stone-500 dark:text-stone-400 mb-4">
                            Se creará una cuenta de socio con clave inicial <strong>SRNC2026!</strong> (pendiente de aprobación por Administración). Cupo restante: <strong>{cupo.disponibles}</strong>.
                        </p>
                        <form onSubmit={handleAltaEmpleado} className="space-y-3">
                            <div>
                                <label className="text-xs font-bold block mb-1">Nombre y Apellido *</label>
                                <input
                                    value={altaForm.nombre_apellido}
                                    onChange={(e) => setAltaForm({ ...altaForm, nombre_apellido: e.target.value })}
                                    className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                    placeholder="Ej: María Fernanda Gómez"
                                    required
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold block mb-1">DNI / CUIT *</label>
                                <input
                                    value={altaForm.dni_cuit}
                                    onChange={(e) =>
                                        setAltaForm({ ...altaForm, dni_cuit: e.target.value.replace(/\D/g, '').slice(0, 11) })
                                    }
                                    className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                    placeholder="Solo números (7 a 11 dígitos)"
                                    required
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold block mb-1">Cargo / Vínculo</label>
                                <select
                                    value={altaForm.cargo}
                                    onChange={(e) => setAltaForm({ ...altaForm, cargo: e.target.value })}
                                    className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                >
                                    {CARGOS_EMPLEADO_INSTITUCION.map((c) => (
                                        <option key={c} value={c}>
                                            {c}
                                        </option>
                                    ))}
                                </select>
                            </div>
                            <div>
                                <label className="text-xs font-bold block mb-1">Teléfono (Opcional)</label>
                                <input
                                    value={altaForm.telefono}
                                    onChange={(e) =>
                                        setAltaForm({ ...altaForm, telefono: sanitizePhone(e.target.value).slice(0, 15) })
                                    }
                                    className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                    placeholder="Ej: 3794123456"
                                />
                            </div>
                            <div>
                                <label className="text-xs font-bold block mb-1">Email (Opcional)</label>
                                <input
                                    type="email"
                                    value={altaForm.email}
                                    onChange={(e) => setAltaForm({ ...altaForm, email: e.target.value })}
                                    className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                    placeholder="empleado@correo.com"
                                />
                            </div>
                            <div className="flex gap-2 pt-2">
                                <button
                                    type="button"
                                    onClick={() => setShowAltaModal(false)}
                                    className="flex-1 py-3 rounded-xl bg-stone-100 dark:bg-stone-700 font-bold text-sm"
                                >
                                    Cancelar
                                </button>
                                <button
                                    type="submit"
                                    disabled={submittingAlta}
                                    className="flex-1 py-3 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-sm disabled:opacity-50"
                                >
                                    {submittingAlta ? 'Guardando...' : 'Dar de Alta'}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>
            )}

            {/* MODAL: Vincular Socio Existente */}
            {showVincularModal && (
                <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm flex items-center justify-center p-4">
                    <div className="bg-white dark:bg-stone-800 w-full max-w-md rounded-2xl p-6 shadow-2xl border border-stone-200 dark:border-stone-700">
                        <div className="flex items-center justify-between mb-4">
                            <h2 className="text-lg font-extrabold">Vincular Socio Existente</h2>
                            <button
                                onClick={() => setShowVincularModal(false)}
                                className="text-stone-400 hover:text-stone-600"
                            >
                                <span className="material-symbols-outlined">close</span>
                            </button>
                        </div>
                        <p className="text-xs text-stone-500 dark:text-stone-400 mb-4">
                            Ingresá el DNI o correo de un socio ya aprobado para vincularlo a tu institución (consume 1 de tus {cupo.maximo} cupos).
                        </p>
                        <form onSubmit={handleVincularExistente} className="space-y-4">
                            <input
                                value={vincularValor}
                                onChange={(e) => setVincularValor(e.target.value)}
                                className="w-full h-12 px-4 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                                placeholder="DNI (ej: 32456789) o email del socio"
                                required
                            />
                            <div className="flex gap-2">
                                <button
                                    type="button"
                                    onClick={() => setShowVincularModal(false)}
                                    className="flex-1 py-3 rounded-xl bg-stone-100 dark:bg-stone-700 font-bold text-sm"
                                >
                                    Cancelar
                                </button>
                                <button
                                    type="submit"
                                    disabled={submittingVincular}
                                    className="flex-1 py-3 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-sm disabled:opacity-50"
                                >
                                    {submittingVincular ? 'Vinculando...' : 'Vincular'}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>
            )}

            <BottomNav />
        </div>
    );
}
