import React, { useEffect, useState } from 'react';
import { toast } from 'react-hot-toast';
import {
    CARGOS_EMPLEADO_INSTITUCION,
    CupoInstitucion,
    EmpleadoInstitucion,
} from '../../types/institucion';
import { sanitizePhone } from '../../utils/validations';

const API = import.meta.env.VITE_API_URL || 'https://backend.agentech.ar';

interface InstitucionEmpleadosModalProps {
    isOpen: boolean;
    token: string;
    empleados: EmpleadoInstitucion[];
    cupo: CupoInstitucion;
    onClose: () => void;
    onRefresh: () => Promise<void>;
}

export function InstitucionEmpleadosModal({
    isOpen,
    token,
    empleados,
    cupo,
    onClose,
    onRefresh,
}: InstitucionEmpleadosModalProps) {
    const [mode, setMode] = useState<'list' | 'alta' | 'vincular'>('list');
    const [submitting, setSubmitting] = useState(false);
    const [vincularValor, setVincularValor] = useState('');
    const [altaForm, setAltaForm] = useState({
        nombre_apellido: '',
        dni_cuit: '',
        email: '',
        telefono: '',
        cargo: 'Empleado Institución',
    });

    useEffect(() => {
        if (!isOpen) return;
        const prevOverflow = document.body.style.overflow;
        document.body.style.overflow = 'hidden';
        return () => {
            document.body.style.overflow = prevOverflow;
        };
    }, [isOpen]);

    if (!isOpen) return null;

    const cupoPct = cupo.maximo > 0 ? Math.min(100, Math.round((cupo.usados / cupo.maximo) * 100)) : 100;
    const cupoLleno = cupo.disponibles <= 0;

    const handleAlta = async (e: React.FormEvent) => {
        e.preventDefault();
        if (cupoLleno) {
            toast.error(`Alcanzaste el límite de ${cupo.maximo} socios-empleados activos.`);
            return;
        }
        setSubmitting(true);
        try {
            const resp = await fetch(`${API}/api/mi-institucion/empleados/alta`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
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
            toast.success(data.message || 'Socio-empleado dado de alta');
            setAltaForm({ nombre_apellido: '', dni_cuit: '', email: '', telefono: '', cargo: 'Empleado Institución' });
            setMode('list');
            await onRefresh();
        } catch {
            toast.error('Error de conexión al dar de alta al empleado');
        } finally {
            setSubmitting(false);
        }
    };

    const handleVincular = async (e: React.FormEvent) => {
        e.preventDefault();
        const trimmed = vincularValor.trim();
        if (!trimmed) return;
        setSubmitting(true);
        try {
            const payload = trimmed.includes('@') ? { email: trimmed } : { dni: trimmed.replace(/\D/g, '') };
            const resp = await fetch(`${API}/api/mi-institucion/empleados/vincular`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
                body: JSON.stringify(payload),
            });
            const data = await resp.json();
            if (!resp.ok) {
                toast.error(data.detail || 'No se pudo vincular el socio');
                return;
            }
            toast.success(data.mensaje || 'Socio vinculado correctamente');
            setVincularValor('');
            setMode('list');
            await onRefresh();
        } catch {
            toast.error('Error de conexión al vincular');
        } finally {
            setSubmitting(false);
        }
    };

    const handleToggle = async (emp: EmpleadoInstitucion) => {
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
            await onRefresh();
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
            await onRefresh();
        } catch {
            toast.error('Error de conexión');
        }
    };

    return (
        <div
            className="fixed inset-0 z-[110] bg-black/65 backdrop-blur-sm flex items-end sm:items-center justify-center p-0 sm:p-4 pt-safe-4"
            onClick={onClose}
        >
            <div
                onClick={(e) => e.stopPropagation()}
                className="bg-white dark:bg-stone-800 w-full sm:max-w-lg max-h-[88dvh] sm:max-h-[90dvh] flex flex-col overflow-hidden rounded-t-3xl sm:rounded-2xl shadow-2xl border border-stone-200 dark:border-stone-700"
            >
                <div className="shrink-0 flex items-center justify-between px-5 pt-5 pb-3.5 sm:px-6 border-b border-stone-100 dark:border-stone-700/70">
                    <div>
                        <p className="text-[10px] font-black uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
                            Cupo Institucional
                        </p>
                        <h2 className="text-lg font-extrabold text-stone-900 dark:text-white">
                            Socios-Empleados ({cupo.usados} / {cupo.maximo})
                        </h2>
                    </div>
                    <button
                        type="button"
                        onClick={onClose}
                        aria-label="Cerrar"
                        className="w-9 h-9 rounded-full bg-stone-100 dark:bg-stone-700 flex items-center justify-center text-stone-500 hover:bg-stone-200 dark:hover:bg-stone-600 transition-colors"
                    >
                        <span className="material-symbols-outlined">close</span>
                    </button>
                </div>

                <div
                    className="flex-1 overflow-y-auto overscroll-contain px-5 pt-4 sm:px-6"
                    style={{ paddingBottom: 'max(2.5rem, calc(1.5rem + env(safe-area-inset-bottom, 0px)))' }}
                >

                {/* Barra de cupo */}
                <div className="mb-4 p-3.5 rounded-xl bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800/50">
                    <div className="w-full h-2 bg-emerald-200 dark:bg-stone-700 rounded-full overflow-hidden">
                        <div
                            className={`h-full rounded-full transition-all ${cupoLleno ? 'bg-amber-500' : 'bg-emerald-600'}`}
                            style={{ width: `${cupoPct}%` }}
                        />
                    </div>
                    <p className="text-xs text-emerald-800 dark:text-emerald-300 mt-2">
                        {cupoLleno
                            ? `Cupo completo (${cupo.maximo}/${cupo.maximo}). Desactivá o desvinculá un empleado para liberar lugar.`
                            : `Tenés ${cupo.disponibles} cupo(s) disponible(s) para dar de alta socios-empleados.`}
                    </p>
                </div>

                {mode === 'list' && (
                    <div className="space-y-4">
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                            <button
                                type="button"
                                disabled={cupoLleno}
                                onClick={() => setMode('alta')}
                                className="py-3 px-4 rounded-xl bg-emerald-700 hover:bg-emerald-800 disabled:opacity-45 text-white text-xs font-bold flex items-center justify-center gap-1.5"
                            >
                                <span className="material-symbols-outlined text-base">person_add</span>
                                Dar de alta Socio-Empleado
                            </button>
                            <button
                                type="button"
                                disabled={cupoLleno}
                                onClick={() => setMode('vincular')}
                                className="py-3 px-4 rounded-xl bg-stone-100 dark:bg-stone-700 hover:bg-stone-200 disabled:opacity-45 text-xs font-bold flex items-center justify-center gap-1.5"
                            >
                                <span className="material-symbols-outlined text-base text-emerald-700 dark:text-emerald-400">link</span>
                                Vincular socio existente
                            </button>
                        </div>

                        {empleados.length === 0 ? (
                            <p className="text-center text-xs text-stone-500 py-8">
                                Todavía no cargaste socios-empleados en tu institución.
                            </p>
                        ) : (
                            <div className="space-y-2.5">
                                {empleados.map((emp) => (
                                    <div
                                        key={emp.id}
                                        className="p-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900/40"
                                    >
                                        <div className="flex items-center justify-between gap-2">
                                            <p className="font-bold text-sm">{emp.nombre_apellido}</p>
                                            <span
                                                className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full ${
                                                    emp.estado === 'APROBADO'
                                                        ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300'
                                                        : 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300'
                                                }`}
                                            >
                                                {emp.estado}
                                            </span>
                                        </div>
                                        <p className="text-xs text-stone-500 mt-0.5">
                                            DNI: {emp.dni} {emp.numero_socio ? `· Socio N° ${emp.numero_socio}` : ''}
                                            {emp.tipo_vinculo ? ` · ${emp.tipo_vinculo}` : ''}
                                        </p>
                                        <div className="flex gap-2 mt-2.5">
                                            <button
                                                type="button"
                                                onClick={() => handleToggle(emp)}
                                                className="flex-1 py-1.5 rounded-lg text-xs font-bold bg-white dark:bg-stone-700 border border-stone-200 dark:border-stone-600"
                                            >
                                                {emp.activo_empleado_institucion ? 'Desactivar (libera cupo)' : 'Reactivar'}
                                            </button>
                                            <button
                                                type="button"
                                                onClick={() => handleDesvincular(emp)}
                                                className="px-3 py-1.5 rounded-lg text-xs font-bold bg-red-50 dark:bg-red-900/20 text-red-600 dark:text-red-400"
                                            >
                                                Desvincular
                                            </button>
                                        </div>
                                    </div>
                                ))}
                            </div>
                        )}
                    </div>
                )}

                {mode === 'alta' && (
                    <form onSubmit={handleAlta} className="space-y-3">
                        <p className="text-xs text-stone-500">
                            Se creará una cuenta de socio con clave inicial <strong>SRNC2026!</strong> (pendiente de aprobación por Administración).
                        </p>
                        <input
                            value={altaForm.nombre_apellido}
                            onChange={(e) => setAltaForm({ ...altaForm, nombre_apellido: e.target.value })}
                            placeholder="Nombre y Apellido *"
                            className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                            required
                        />
                        <input
                            value={altaForm.dni_cuit}
                            onChange={(e) =>
                                setAltaForm({ ...altaForm, dni_cuit: e.target.value.replace(/\D/g, '').slice(0, 11) })
                            }
                            placeholder="DNI / CUIT (solo números) *"
                            className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                            required
                        />
                        <select
                            value={altaForm.cargo}
                            onChange={(e) => setAltaForm({ ...altaForm, cargo: e.target.value })}
                            className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                        >
                            {CARGOS_EMPLEADO_INSTITUCION.map((c) => (
                                <option key={c} value={c}>{c}</option>
                            ))}
                        </select>
                        <input
                            value={altaForm.telefono}
                            onChange={(e) =>
                                setAltaForm({ ...altaForm, telefono: sanitizePhone(e.target.value).slice(0, 15) })
                            }
                            placeholder="Teléfono (opcional)"
                            className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                        />
                        <input
                            type="email"
                            value={altaForm.email}
                            onChange={(e) => setAltaForm({ ...altaForm, email: e.target.value })}
                            placeholder="Email (opcional)"
                            className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                        />
                        <div className="flex gap-2 pt-1">
                            <button type="button" onClick={() => setMode('list')} className="flex-1 py-3 rounded-xl bg-stone-100 dark:bg-stone-700 text-sm font-bold">
                                Volver
                            </button>
                            <button type="submit" disabled={submitting} className="flex-1 py-3 rounded-xl bg-emerald-700 text-white text-sm font-bold disabled:opacity-50">
                                {submitting ? 'Guardando...' : 'Dar de Alta'}
                            </button>
                        </div>
                    </form>
                )}

                {mode === 'vincular' && (
                    <form onSubmit={handleVincular} className="space-y-3">
                        <p className="text-xs text-stone-500">
                            Ingresá el DNI o correo de un socio ya aprobado para vincularlo a tu institución.
                        </p>
                        <input
                            value={vincularValor}
                            onChange={(e) => setVincularValor(e.target.value)}
                            placeholder="DNI o correo electrónico del socio *"
                            className="w-full h-11 px-3.5 rounded-xl border border-stone-200 dark:border-stone-700 bg-stone-50 dark:bg-stone-900 text-sm"
                            required
                        />
                        <div className="flex gap-2 pt-1">
                            <button type="button" onClick={() => setMode('list')} className="flex-1 py-3 rounded-xl bg-stone-100 dark:bg-stone-700 text-sm font-bold">
                                Volver
                            </button>
                            <button type="submit" disabled={submitting} className="flex-1 py-3 rounded-xl bg-emerald-700 text-white text-sm font-bold disabled:opacity-50">
                                {submitting ? 'Vinculando...' : 'Vincular'}
                            </button>
                        </div>
                    </form>
                )}
                </div>
            </div>
        </div>
    );
}
