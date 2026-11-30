import React, { useEffect, useState, useCallback } from 'react';
import { InstitucionDTO, TIPOS_INSTITUCION } from '../../types/institucion';
import { CheckCircle, XCircle, Loader } from 'lucide-react';
import {
    validateEmailFormat,
    validateRequired,
    checkEmailExists,
    validatePhone,
    type FieldState,
} from '../../utils/validations';

interface FieldMeta {
    state: FieldState;
    message: string;
}
const idle: FieldMeta = { state: 'idle', message: '' };

interface InstitucionFormProps {
    formData: InstitucionDTO;
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => void;
    onSubmit: (e: React.FormEvent) => void;
    isLoading?: boolean;
    buttonText?: string;
    mode?: 'ADMIN' | 'PUBLIC';
    showPasswordHint?: boolean;
}

export function InstitucionForm({
    formData,
    onChange,
    onSubmit,
    isLoading = false,
    buttonText = 'Registrar Institución',
    mode = 'PUBLIC',
    showPasswordHint = false,
}: InstitucionFormProps) {
    const [municipios, setMunicipios] = useState<{ id: string; nombre: string }[]>([]);
    const [emailMeta, setEmailMeta] = useState<FieldMeta>(idle);
    const [denominacionMeta, setDenominacionMeta] = useState<FieldMeta>(idle);
    const [telefonoMeta, setTelefonoMeta] = useState<FieldMeta>(idle);
    const [showPassword, setShowPassword] = useState(false);

    useEffect(() => {
        fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/municipios`)
            .then((res) => res.json())
            .then((data) => {
                const list = data.municipios || [];
                const sorted = [...list].sort((a, b) => a.nombre.localeCompare(b.nombre));
                setMunicipios(sorted);
            })
            .catch((err) => console.error('Error cargando municipios:', err));
    }, []);

    const onEmailChange = useCallback(
        (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
            onChange(e);
            const val = (e.target as HTMLInputElement).value;
            if (val.length === 0) {
                setEmailMeta(idle);
                return;
            }
            const r = validateEmailFormat(val);
            setEmailMeta(r.valid ? idle : { state: 'error', message: r.message! });
        },
        [onChange]
    );

    const onEmailBlur = useCallback(async (e: React.FocusEvent<HTMLInputElement>) => {
        const val = e.target.value;
        const fmt = validateEmailFormat(val);
        if (!fmt.valid) {
            setEmailMeta({ state: 'error', message: fmt.message! });
            return;
        }
        setEmailMeta({ state: 'checking', message: '' });
        const result = await checkEmailExists(val, 'comercio');
        setEmailMeta(result.valid ? { state: 'valid', message: '' } : { state: 'error', message: result.message! });
    }, []);

    const onDenominacionChange = useCallback(
        (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
            onChange(e);
            const val = (e.target as HTMLInputElement).value;
            if (val.length === 0) {
                setDenominacionMeta(idle);
                return;
            }
            const r = validateRequired(val, 'la denominación de la institución');
            setDenominacionMeta(r.valid ? { state: 'valid', message: '' } : { state: 'error', message: r.message! });
        },
        [onChange]
    );

    const onTelefonoChange = useCallback(
        (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
            onChange(e);
            const val = (e.target as HTMLInputElement).value;
            if (val.length === 0) {
                setTelefonoMeta(idle);
                return;
            }
            const r = validatePhone(val);
            setTelefonoMeta(r.valid ? { state: 'valid', message: '' } : { state: 'error', message: r.message! });
        },
        [onChange]
    );

    const isAdmin = mode === 'ADMIN';

    const inputClass = isAdmin
        ? 'h-12 w-full rounded-xl bg-admin-card px-4 pl-12 text-sm font-medium shadow-sm outline-none border border-admin-border focus:border-admin-accent focus:ring-1 focus:ring-admin-accent transition-colors placeholder:text-slate-600 text-admin-text'
        : 'w-full rounded-xl text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-primary/50 border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 h-14 pl-12 pr-4 text-base font-normal leading-normal placeholder:text-slate-400';

    const labelClass = isAdmin
        ? 'text-[10px] font-bold uppercase tracking-widest pl-1 text-slate-400 pb-1.5'
        : 'text-slate-900 dark:text-slate-100 text-sm font-semibold pb-2';

    const containerProps = isAdmin
        ? { className: 'flex flex-col gap-5 max-w-2xl' }
        : { className: 'flex flex-col gap-0 p-4' };
    const fieldContainerProps = isAdmin ? { className: 'flex flex-col' } : { className: 'flex flex-col gap-1 py-2' };

    const Icon = ({ name }: { name: string }) => (
        <span
            className={`material-symbols-outlined absolute left-4 top-1/2 -translate-y-1/2 ${
                isAdmin ? 'text-admin-accent/70' : 'text-primary'
            }`}
        >
            {name}
        </span>
    );

    const emailBorderClass =
        emailMeta.state === 'error'
            ? '!border-red-500'
            : emailMeta.state === 'valid'
            ? '!border-emerald-500'
            : '';

    return (
        <form onSubmit={onSubmit} {...containerProps}>
            {/* Denominación */}
            <div {...fieldContainerProps}>
                <label className={labelClass}>Denominación de la Institución *</label>
                <div className="relative">
                    <Icon name="account_balance" />
                    <input
                        name="denominacion"
                        value={formData.denominacion}
                        onChange={onDenominacionChange}
                        className={`${inputClass} ${denominacionMeta.state === 'error' ? '!border-red-500' : ''}`}
                        placeholder="Ej: Cooperativa Agropecuaria del Norte"
                        required
                    />
                </div>
                {denominacionMeta.state === 'error' && (
                    <span className="text-xs text-red-500 mt-1">{denominacionMeta.message}</span>
                )}
            </div>

            {/* CUIT y Tipo de Institución */}
            <div className={isAdmin ? 'grid grid-cols-1 md:grid-cols-2 gap-4' : 'flex flex-col'}>
                <div {...fieldContainerProps}>
                    <label className={labelClass}>CUIT (11 dígitos sin guiones) *</label>
                    <div className="relative">
                        <Icon name="badge" />
                        <input
                            name="cuit"
                            value={formData.cuit}
                            onChange={onChange}
                            className={inputClass}
                            placeholder="Ej: 30712345678"
                            inputMode="numeric"
                            maxLength={11}
                            required
                        />
                    </div>
                </div>

                <div {...fieldContainerProps}>
                    <label className={labelClass}>Tipo de Institución *</label>
                    <div className="relative">
                        <Icon name="category" />
                        <select
                            name="tipo_institucion"
                            value={formData.tipo_institucion}
                            onChange={onChange}
                            className={inputClass}
                            required
                        >
                            {TIPOS_INSTITUCION.map((tipo) => (
                                <option key={tipo} value={tipo}>
                                    {tipo}
                                </option>
                            ))}
                        </select>
                    </div>
                </div>
            </div>

            {/* Domicilio Físico y Personería Jurídica */}
            <div className={isAdmin ? 'grid grid-cols-1 md:grid-cols-2 gap-4' : 'flex flex-col'}>
                <div {...fieldContainerProps}>
                    <label className={labelClass}>Domicilio Físico *</label>
                    <div className="relative">
                        <Icon name="location_on" />
                        <input
                            name="domicilio_fisico"
                            value={formData.domicilio_fisico}
                            onChange={onChange}
                            className={inputClass}
                            placeholder="Ej: Av. San Martín 450"
                            required
                        />
                    </div>
                </div>

                <div {...fieldContainerProps}>
                    <label className={labelClass}>Personería Jurídica / Matrícula (Opcional)</label>
                    <div className="relative">
                        <Icon name="gavel" />
                        <input
                            name="personeria_juridica"
                            value={formData.personeria_juridica || ''}
                            onChange={onChange}
                            className={inputClass}
                            placeholder="Ej: Res. N° 1234/2020"
                        />
                    </div>
                </div>
            </div>

            {/* Municipio y Barrio */}
            <div className={isAdmin ? 'grid grid-cols-1 md:grid-cols-2 gap-4' : 'flex flex-col'}>
                <div {...fieldContainerProps}>
                    <label className={labelClass}>Municipio / Localidad *</label>
                    <div className="relative">
                        <Icon name="location_city" />
                        <select
                            name="municipio"
                            value={formData.municipio}
                            onChange={onChange}
                            className={inputClass}
                            required
                        >
                            <option value="">Seleccioná un municipio...</option>
                            {municipios.map((m) => (
                                <option key={m.id} value={m.nombre}>
                                    {m.nombre}
                                </option>
                            ))}
                        </select>
                    </div>
                </div>

                <div {...fieldContainerProps}>
                    <label className={labelClass}>Barrio / Paraje (Opcional)</label>
                    <div className="relative">
                        <Icon name="home_pin" />
                        <input
                            name="barrio"
                            value={formData.barrio || ''}
                            onChange={onChange}
                            className={inputClass}
                            placeholder="Ej: Centro"
                        />
                    </div>
                </div>
            </div>

            {/* Teléfono y Email */}
            <div className={isAdmin ? 'grid grid-cols-1 md:grid-cols-2 gap-4' : 'flex flex-col'}>
                <div {...fieldContainerProps}>
                    <label className={labelClass}>Teléfono Institucional *</label>
                    <div className="relative">
                        <Icon name="call" />
                        <input
                            name="telefono"
                            type="tel"
                            value={formData.telefono}
                            onChange={onTelefonoChange}
                            className={`${inputClass} ${telefonoMeta.state === 'error' ? '!border-red-500' : ''}`}
                            placeholder="Ej: 3794123456"
                            required
                        />
                    </div>
                    {telefonoMeta.state === 'error' && (
                        <span className="text-xs text-red-500 mt-1">{telefonoMeta.message}</span>
                    )}
                </div>

                <div {...fieldContainerProps}>
                    <label className={labelClass}>Email Institucional (Acceso) *</label>
                    <div className="relative">
                        <Icon name="mail" />
                        <input
                            name="email"
                            type="email"
                            value={formData.email}
                            onChange={onEmailChange}
                            onBlur={onEmailBlur}
                            className={`${inputClass} pr-11 ${emailBorderClass}`}
                            placeholder="institucion@ejemplo.org"
                            required
                        />
                        <div className="absolute right-3.5 top-1/2 -translate-y-1/2">
                            {emailMeta.state === 'checking' && <Loader className="w-4 h-4 animate-spin text-slate-400" />}
                            {emailMeta.state === 'valid' && <CheckCircle className="w-4 h-4 text-emerald-500" />}
                            {emailMeta.state === 'error' && <XCircle className="w-4 h-4 text-red-500" />}
                        </div>
                    </div>
                    {emailMeta.state === 'error' && (
                        <span className="text-xs text-red-500 mt-1">{emailMeta.message}</span>
                    )}
                </div>
            </div>

            {/* Sección Autoridad / Presidente */}
            <div className={`pt-2 ${isAdmin ? 'border-t border-admin-border/60 mt-1' : 'border-t border-slate-200 dark:border-slate-700 mt-3'}`}>
                <p className={`text-xs font-bold uppercase tracking-wider mb-2 ${isAdmin ? 'text-admin-accent' : 'text-primary'}`}>
                    Datos del Presidente / Autoridad
                </p>
                <div className={isAdmin ? 'grid grid-cols-1 md:grid-cols-2 gap-4' : 'flex flex-col'}>
                    <div {...fieldContainerProps}>
                        <label className={labelClass}>Nombre y Apellido del Presidente *</label>
                        <div className="relative">
                            <Icon name="person" />
                            <input
                                name="presidente_nombre"
                                value={formData.presidente_nombre}
                                onChange={onChange}
                                className={inputClass}
                                placeholder="Ej: Juan Carlos Pérez"
                                required
                            />
                        </div>
                    </div>

                    <div {...fieldContainerProps}>
                        <label className={labelClass}>DNI del Presidente (Opcional)</label>
                        <div className="relative">
                            <Icon name="id_card" />
                            <input
                                name="presidente_dni"
                                value={formData.presidente_dni || ''}
                                onChange={onChange}
                                className={inputClass}
                                placeholder="Ej: 25123456"
                                inputMode="numeric"
                                maxLength={11}
                            />
                        </div>
                    </div>
                </div>

                <div className={isAdmin ? 'grid grid-cols-1 md:grid-cols-2 gap-4 mt-2' : 'flex flex-col'}>
                    <div {...fieldContainerProps}>
                        <label className={labelClass}>Teléfono del Presidente (Opcional)</label>
                        <div className="relative">
                            <Icon name="phone_iphone" />
                            <input
                                name="presidente_telefono"
                                type="tel"
                                value={formData.presidente_telefono || ''}
                                onChange={onChange}
                                className={inputClass}
                                placeholder="Ej: 3794987654"
                            />
                        </div>
                    </div>

                    {isAdmin && (
                        <div {...fieldContainerProps}>
                            <label className={labelClass}>Cupo Máx. de Socios-Empleados</label>
                            <div className="relative">
                                <Icon name="groups" />
                                <input
                                    name="cupo_empleados"
                                    type="number"
                                    min={0}
                                    max={100}
                                    value={formData.cupo_empleados ?? 6}
                                    onChange={onChange}
                                    className={inputClass}
                                />
                            </div>
                        </div>
                    )}
                </div>
            </div>

            {/* Contraseña inicial de acceso (opcional en Admin: si queda vacía usa SRNC2026!) */}
            <div {...fieldContainerProps}>
                <label className={labelClass}>
                    {isAdmin ? 'Contraseña Inicial de Acceso (Opcional)' : 'Contraseña de Acceso *'}
                </label>
                <div className="relative">
                    <Icon name="lock" />
                    <input
                        name="password"
                        type={showPassword ? 'text' : 'password'}
                        value={formData.password || ''}
                        onChange={onChange}
                        className={`${inputClass} pr-12`}
                        placeholder={isAdmin ? 'Dejar vacío para usar SRNC2026!' : 'Mínimo 6 caracteres'}
                        minLength={isAdmin ? undefined : 6}
                        required={!isAdmin}
                    />
                    <button
                        type="button"
                        onClick={() => setShowPassword((prev) => !prev)}
                        className="absolute right-4 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                    >
                        <span className="material-symbols-outlined text-xl">
                            {showPassword ? 'visibility_off' : 'visibility'}
                        </span>
                    </button>
                </div>
            </div>

            {showPasswordHint && isAdmin && (
                <div className="p-3 rounded-xl bg-admin-accent/10 border border-admin-accent/20 text-xs text-slate-300 flex items-center gap-2">
                    <span className="material-symbols-outlined text-admin-accent text-base">info</span>
                    <span>
                        Si dejás la contraseña vacía se asignará <strong>SRNC2026!</strong> (deberá cambiarla al primer ingreso). Cupo inicial:{' '}
                        <strong>{formData.cupo_empleados ?? 6} socios-empleados</strong>.
                    </span>
                </div>
            )}

            <button
                type="submit"
                disabled={isLoading || emailMeta.state === 'error'}
                className={
                    isAdmin
                        ? 'mt-2 h-12 w-full rounded-xl bg-admin-accent hover:bg-admin-accent/90 text-black font-bold text-sm tracking-wide transition-all disabled:opacity-50 flex items-center justify-center gap-2 shadow-lg shadow-admin-accent/20'
                        : 'mt-4 h-14 w-full rounded-xl bg-primary hover:bg-primary/90 text-white font-bold text-base shadow-lg shadow-primary/25 transition-all disabled:opacity-50 flex items-center justify-center gap-2'
                }
            >
                {isLoading ? (
                    <>
                        <Loader className="w-5 h-5 animate-spin" />
                        Guardando...
                    </>
                ) : (
                    <>
                        <span className="material-symbols-outlined text-xl">account_balance</span>
                        {buttonText}
                    </>
                )}
            </button>
        </form>
    );
}
