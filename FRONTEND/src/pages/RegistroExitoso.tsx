import React, { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { toast } from 'react-hot-toast';
import { compressImage } from '../utils/compressImage';

const API = import.meta.env.VITE_API_URL || 'https://backend.agentech.ar';

interface RegistroState {
  user_id?: string;
  email?: string;
  nombre?: string;
  rol?: string;
}

interface InscripcionInfo {
  monto: number;
  titular: string;
  cbu: string;
  alias: string;
  banco?: string;
}

export default function RegistroExitoso() {
  const location = useLocation();
  const [regData, setRegData] = useState<RegistroState>(() => {
    const fromState = (location.state as RegistroState) || {};
    if (fromState.user_id && fromState.email) {
      try {
        sessionStorage.setItem('registro_exitoso_pending', JSON.stringify(fromState));
      } catch {}
      return fromState;
    }
    try {
      const saved = sessionStorage.getItem('registro_exitoso_pending');
      if (saved) return JSON.parse(saved);
    } catch {}
    return fromState;
  });

  const [inscripcionInfo, setInscripcionInfo] = useState<InscripcionInfo>({
    monto: 5000,
    titular: 'Sociedad Rural del Norte de Corrientes',
    cbu: '0940024530011053490013',
    alias: 'LAPIZ.FLAUTA.INCA',
    banco: 'Banco de Corrientes',
  });

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadedUrl, setUploadedUrl] = useState<string | null>(null);

  useEffect(() => {
    if (location.state && (location.state as RegistroState).user_id) {
      const s = location.state as RegistroState;
      setRegData(s);
      try {
        sessionStorage.setItem('registro_exitoso_pending', JSON.stringify(s));
      } catch {}
    }
  }, [location.state]);

  useEffect(() => {
    fetch(`${API}/api/inscripcion/info`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data && typeof data.monto === 'number') {
          setInscripcionInfo(data);
        }
      })
      .catch(() => {});
  }, []);

  const copyText = (text: string, label: string) => {
    navigator.clipboard?.writeText(text);
    toast.success(`${label} copiado al portapapeles`);
  };

  const handleUploadComprobante = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) {
      toast.error('Seleccioná la imagen o PDF del comprobante primero.');
      return;
    }
    if (!regData.user_id || !regData.email) {
      toast.error('Faltan datos de la solicitud. Enviá tu comprobante a administración indicando tu DNI/CUIT.');
      return;
    }

    setUploading(true);
    try {
      const fileToSend = selectedFile.type.startsWith('image/')
        ? await compressImage(selectedFile, 1600, 1600, 0.84, 250)
        : selectedFile;
      const formData = new FormData();
      formData.append('user_id', regData.user_id);
      formData.append('email', regData.email);
      formData.append('file', fileToSend);

      const resp = await fetch(`${API}/api/inscripcion/comprobante`, {
        method: 'POST',
        body: formData,
      });
      const data = await resp.json();
      if (!resp.ok) {
        toast.error(data.detail || 'No se pudo subir el comprobante.');
        return;
      }

      setUploadedUrl(data.comprobante_url || 'ok');
      toast.success('¡Comprobante de inscripción enviado correctamente!');
      try {
        sessionStorage.removeItem('registro_exitoso_pending');
      } catch {}
    } catch {
      toast.error('Error de conexión al subir el comprobante.');
    } finally {
      setUploading(false);
    }
  };

  const montoFormateado = Math.round(inscripcionInfo.monto).toLocaleString('es-AR');

  return (
    <div className="bg-background-light dark:bg-background-dark font-display text-slate-900 dark:text-slate-100 min-h-screen flex items-center justify-center">
      <div className="relative flex min-h-screen w-full max-w-xl flex-col bg-background-light dark:bg-background-dark overflow-hidden shadow-2xl">
        <div className="flex items-center bg-background-light dark:bg-background-dark p-4 pt-10 pb-2 justify-between">
          <Link to="/" className="w-10 h-10 flex items-center justify-center text-slate-900 dark:text-slate-100">
            <span className="material-symbols-outlined">arrow_back_ios</span>
          </Link>
          <h2 className="text-slate-900 dark:text-slate-100 text-lg font-bold leading-tight tracking-[-0.015em] flex-1 text-center">
            Registro
          </h2>
          <div className="w-10"></div>
        </div>

        <div className="flex flex-col px-5 py-6 flex-grow gap-5">
          {/* Encabezado de confirmación */}
          <div className="flex flex-col items-center gap-3 text-center">
            <div className="relative w-20 h-20 rounded-full bg-primary/15 flex items-center justify-center">
              <div className="w-14 h-14 bg-primary rounded-full flex items-center justify-center shadow-lg shadow-primary/30">
                <span className="material-symbols-outlined text-slate-900 text-3xl font-bold">check</span>
              </div>
            </div>
            <h1 className="text-slate-900 dark:text-slate-100 text-2xl font-extrabold tracking-tight">
              ¡Solicitud Enviada!
            </h1>
            <p className="text-slate-600 dark:text-slate-400 text-sm leading-relaxed">
              {regData.nombre ? (
                <>
                  Gracias <strong>{regData.nombre}</strong>. Confirmá tu correo electrónico y completá el pago de inscripción para que el administrador apruebe tu alta.
                </>
              ) : (
                <>
                  Confirmá tu correo electrónico y completá el pago de inscripción para que el administrador apruebe tu alta como socio.
                </>
              )}
            </p>
          </div>

          {/* Bloque obligatorio de pago de inscripción única ($5.000) */}
          <div className="w-full p-5 bg-emerald-50 dark:bg-emerald-950/30 rounded-2xl border-2 border-emerald-500/40 shadow-sm flex flex-col gap-3">
            <div className="flex items-center gap-3">
              <div className="w-11 h-11 rounded-xl bg-emerald-600 text-white flex items-center justify-center shrink-0 shadow-sm">
                <span className="material-symbols-outlined text-2xl">payments</span>
              </div>
              <div>
                <p className="text-[11px] font-black uppercase tracking-wider text-emerald-700 dark:text-emerald-400">
                  Paso previo a la aprobación
                </p>
                <p className="text-slate-900 dark:text-white text-base font-extrabold">
                  Inscripción por única vez: ${montoFormateado}
                </p>
              </div>
            </div>

            <p className="text-slate-700 dark:text-slate-300 text-sm leading-relaxed">
              Para que el administrador te acepte y formes parte de los socios de la{' '}
              <strong>Sociedad Rural del Norte de Corrientes</strong>, debés abonar la inscripción única de{' '}
              <strong>${montoFormateado}</strong> mediante transferencia bancaria:
            </p>

            {/* Datos bancarios con botón copiar */}
            <div className="bg-white dark:bg-slate-900/80 rounded-xl p-3.5 border border-emerald-200 dark:border-emerald-800/50 space-y-2.5 text-sm">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <span className="text-[11px] uppercase font-bold text-slate-400 block">Alias</span>
                  <span className="font-mono font-bold text-emerald-700 dark:text-emerald-400 select-all">
                    {inscripcionInfo.alias}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => copyText(inscripcionInfo.alias, 'Alias')}
                  className="px-3 py-1.5 rounded-lg bg-emerald-100 dark:bg-emerald-900/50 text-emerald-800 dark:text-emerald-300 text-xs font-bold flex items-center gap-1 hover:bg-emerald-200 transition-colors"
                >
                  <span className="material-symbols-outlined text-sm">content_copy</span>
                  Copiar
                </button>
              </div>

              <div className="h-px bg-slate-100 dark:bg-slate-800" />

              <div className="flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <span className="text-[11px] uppercase font-bold text-slate-400 block">CBU</span>
                  <span className="font-mono font-bold text-xs sm:text-sm text-emerald-700 dark:text-emerald-400 select-all break-all">
                    {inscripcionInfo.cbu}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => copyText(inscripcionInfo.cbu, 'CBU')}
                  className="shrink-0 px-3 py-1.5 rounded-lg bg-emerald-100 dark:bg-emerald-900/50 text-emerald-800 dark:text-emerald-300 text-xs font-bold flex items-center gap-1 hover:bg-emerald-200 transition-colors"
                >
                  <span className="material-symbols-outlined text-sm">content_copy</span>
                  Copiar
                </button>
              </div>

              <div className="h-px bg-slate-100 dark:bg-slate-800" />

              <p className="text-xs text-slate-500 dark:text-slate-400">
                <strong>Titular:</strong> {inscripcionInfo.titular}
              </p>
            </div>

            {/* Subida directa del comprobante */}
            {uploadedUrl ? (
              <div className="mt-1 p-4 rounded-xl bg-emerald-600 text-white flex items-center gap-3">
                <span className="material-symbols-outlined text-2xl">verified</span>
                <div className="text-sm">
                  <p className="font-bold">¡Comprobante recibido!</p>
                  <p className="text-xs text-emerald-100 mt-0.5">
                    El administrador verificará tu pago de inscripción y aprobará tu cuenta en 24 a 48 hs hábiles.
                  </p>
                </div>
              </div>
            ) : regData.user_id && regData.email ? (
              <form onSubmit={handleUploadComprobante} className="mt-1 flex flex-col gap-2.5">
                <label className="text-xs font-bold text-slate-700 dark:text-slate-300">
                  Adjuntá tu comprobante de pago (imagen o PDF):
                </label>
                <label className="flex items-center justify-center gap-2 p-3.5 rounded-xl border-2 border-dashed border-emerald-400/70 bg-white dark:bg-slate-900/60 cursor-pointer hover:border-emerald-600 transition-colors">
                  <span className="material-symbols-outlined text-emerald-600">upload_file</span>
                  <span className="text-xs font-semibold text-slate-700 dark:text-slate-200 truncate">
                    {selectedFile ? selectedFile.name : 'Tocar para elegir comprobante (JPG, PNG o PDF)'}
                  </span>
                  <input
                    type="file"
                    accept="image/*,.pdf"
                    className="hidden"
                    onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
                  />
                </label>
                <button
                  type="submit"
                  disabled={!selectedFile || uploading}
                  className="w-full h-12 rounded-xl bg-emerald-700 hover:bg-emerald-800 disabled:opacity-50 text-white font-bold text-sm flex items-center justify-center gap-2 shadow-md transition-all"
                >
                  <span className="material-symbols-outlined text-lg">cloud_upload</span>
                  {uploading ? 'Enviando comprobante...' : 'Enviar Comprobante de Inscripción'}
                </button>
              </form>
            ) : (
              <p className="text-xs text-slate-600 dark:text-slate-400">
                También te enviamos estos datos por correo electrónico y WhatsApp para que puedas enviar el comprobante con tu DNI/CUIT.
              </p>
            )}
          </div>

          {/* Próximos pasos */}
          <div className="w-full p-4 bg-white dark:bg-slate-900 rounded-xl border border-slate-100 dark:border-slate-800 shadow-sm flex items-start gap-3">
            <div className="w-9 h-9 rounded-lg bg-primary/10 flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-primary text-xl">schedule</span>
            </div>
            <div>
              <p className="text-slate-900 dark:text-slate-100 text-sm font-bold">¿Qué sigue?</p>
              <p className="text-slate-600 dark:text-slate-400 text-xs leading-relaxed mt-0.5">
                Revisá tu bandeja de entrada para confirmar tu email. Una vez acreditada tu inscripción de{' '}
                <strong>${montoFormateado}</strong>, nuestro equipo aprobará tu cuenta en{' '}
                <span className="text-primary font-semibold">24 a 48 hs hábiles</span> y te avisará por email.
              </p>
            </div>
          </div>
        </div>

        <div className="p-5 pb-10 flex flex-col gap-3">
          <Link
            to="/login"
            className="flex w-full cursor-pointer items-center justify-center overflow-hidden rounded-xl h-13 bg-primary text-slate-900 text-base font-bold leading-normal tracking-[0.015em] shadow-lg shadow-primary/20 active:scale-95 transition-transform"
          >
            <span className="truncate">Ir a Iniciar Sesión</span>
          </Link>
        </div>
      </div>
    </div>
  );
}
