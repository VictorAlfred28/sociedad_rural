import { useState, useEffect } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { PasswordInput } from '../components/ui/PasswordInput';
import logo from '../assets/logo.webp';

export default function Login() {
  const navigate = useNavigate();
  const { login } = useAuth();

  const [identificador, setIdentificador] = useState('');
  const [password,       setPassword]       = useState('');
  const [loading,        setLoading]        = useState(false);
  const [resetLoading,   setResetLoading]   = useState(false);
  const [errorMsg,       setErrorMsg]       = useState('');
  const [successMsg,     setSuccessMsg]     = useState('');
  // Email verification state
  const [emailNoVerificado, setEmailNoVerificado] = useState(false);
  const [reenvioEmail,      setReenvioEmail]      = useState('');
  const [reenvioLoading,    setReenvioLoading]    = useState(false);
  const [reenvioMsg,        setReenvioMsg]        = useState('');
  const [isRecoveryMode,    setIsRecoveryMode]    = useState(false);

  useEffect(() => {
    const error = localStorage.getItem('auth_error');
    if (error) {
      setErrorMsg(error);
      localStorage.removeItem('auth_error');
    }
  }, []);

  const handleForgotPassword = async () => {
    if (!identificador) {
      setErrorMsg('Por favor, ingresa tu Correo o CUIT para solicitar el restablecimiento.');
      return;
    }

    setResetLoading(true);
    setErrorMsg('');
    try {
      const resp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/notificar-olvido-password`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ identificador })
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || 'Error al enviar solicitud');

      setSuccessMsg(data.message || 'Se enviará una solicitud de restablecimiento a los administradores del sistema.');
      setIsRecoveryMode(false);
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setResetLoading(false);
    }
  };

  const handleSubmit = (e: any) => {
    e.preventDefault();
    if (isRecoveryMode) {
      handleForgotPassword();
    } else {
      handleLogin(e);
    }
  };

  const handleLogin = async (e: any) => {
    e.preventDefault();
    setLoading(true);
    setErrorMsg('');
    setSuccessMsg('');
    setEmailNoVerificado(false);
    setReenvioMsg('');

    try {
      const resp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ identificador, password })
      });

      const data = await resp.json();

      if (!resp.ok) {
        const detail = data.detail || '';
        if (detail === 'EMAIL_NO_VERIFICADO') {
          setEmailNoVerificado(true);
          // Pre-rellenar el campo de reenvío si el identificador es un email
          if (identificador.includes('@')) setReenvioEmail(identificador);
          setErrorMsg('Debe verificar su correo electrónico antes de ingresar.');
        } else if (detail.startsWith('TITULAR_RESTRINGIDO')) {
          // El titular del grupo familiar está restringido — mensaje estandarizado
          setErrorMsg(
            'Tu cuenta está limitada porque el socio titular tiene restricciones en su cuenta. ' +
            'Comunicate con la administración para más información.'
          );
        } else if (detail === 'CUENTA_BLOQUEADA_TEMPORALMENTE') {
          setErrorMsg('Tu cuenta está bloqueada temporalmente por demasiados intentos fallidos. Por favor, intentá nuevamente más tarde.');
        } else if (detail.startsWith('CUENTA_')) {
          const estado = detail.replace('CUENTA_', '');
          const msgs: Record<string, string> = {
            PENDIENTE:   'Tu cuenta está en revisión por el administrador. Te avisaremos cuando esté aprobada.',
            RECHAZADO:   'Tu cuenta fue rechazada. Contactá a la administración para más información.',
            SUSPENDIDO:  'Tu cuenta fue suspendida. Contactá a la administración.',
            RESTRINGIDO: 'Tu cuenta tiene acceso restringido. Contactá a la administración.',
          };
          setErrorMsg(msgs[estado] || `Tu cuenta se encuentra ${estado}.`);
        } else {
          setErrorMsg(detail || 'Error al iniciar sesión');
        }
        return;

      }

      setSuccessMsg(`¡Bienvenido! Rol asignado: ${data.socio?.rol || 'USUARIO'}`);
      login(data.token, data.socio, data.refresh_token);
      setTimeout(() => {
        if (data.necesita_cambio_password) {
          navigate('/cambio-password');
        } else {
          if (data.socio.rol === 'ADMIN') navigate('/admin');
          else navigate('/home');
        }
      }, 1000);

    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      if (!successMsg) setLoading(false);
    }
  };

  return (
    <div 
      className="relative flex min-h-screen w-full flex-col items-center justify-center overflow-x-hidden p-6 font-display bg-slate-50"
      style={{
        paddingTop: 'max(1.5rem, env(safe-area-inset-top))',
        paddingBottom: 'max(1.5rem, env(safe-area-inset-bottom))'
      }}
    >

      {/* Background Image con overlay simulando la foto del campo con sol */}
      <div
        className="absolute inset-0 z-0 bg-cover bg-center"
        style={{ backgroundImage: 'url("https://images.unsplash.com/photo-1500382017468-9049fed747ef?q=80&w=2832&auto=format&fit=crop")' }}
      >
        <div className="absolute inset-0 bg-white/60 backdrop-blur-[2px]"></div>
        <div className="absolute inset-0 bg-gradient-to-b from-[#f8f9ea]/90 via-[#f8f9ea]/60 to-transparent"></div>
      </div>

      <div className="relative z-10 w-full max-w-md flex flex-col items-center mt-4 mb-12">

        {/* Logo superior circular con la imagen oficial - Escala exacta para eliminar el exceso de margen blanco */}
        <div className="w-32 h-32 bg-white rounded-full flex items-center justify-center mb-6 shadow-xl border-2 border-white overflow-hidden relative">
          <img
            src={logo}
            alt="Sociedad Rural Logo"
            className="w-full h-full object-cover scale-[1.22]"
          />
        </div>

        {/* Títulos */}
        <div className="flex flex-col items-center mb-8 text-center drop-shadow-sm">
          <h1 className="text-[2.2rem] font-extrabold text-[#245b31] tracking-tight mb-2">Portal Digital</h1>
          <p className="text-[#644236] font-medium text-base">Sociedad Rural Del Norte De Corrientes</p>
        </div>

        {/* Formulario / Tarjeta blanca */}
        <div className="w-full bg-white px-8 py-10 rounded-[1.5rem] shadow-xl border border-slate-100">

          {/* Mensajes de feedback */}
          {successMsg && (
            <div className="mb-6 p-4 bg-[#e6fcf0] border border-[#a1e8c1] rounded-lg text-[#1c6e3b] text-sm font-medium">
              {successMsg}
            </div>
          )}

          {errorMsg && (
            <div className="mb-6 p-4 bg-red-50/80 border border-red-200 text-red-700 rounded-lg text-sm font-medium flex items-start gap-3 shadow-sm">
              <span className="material-symbols-outlined text-red-500 shrink-0 mt-0.5">error</span>
              <span>{errorMsg}</span>
            </div>
          )}

          {/* Bloque reenvío de verificación */}
          {emailNoVerificado && (
            <div className="mb-4 p-4 bg-amber-50 border border-amber-200 rounded-lg space-y-3">
              <p className="text-xs font-bold text-amber-700 uppercase tracking-wider">Reenviar enlace de verificación</p>
              <ul className="text-xs text-amber-700 space-y-0.5 list-disc list-inside">
                <li>Revisá tu carpeta de <strong>spam o correo no deseado</strong></li>
                <li>El email puede tardar <strong>unos minutos</strong> en llegar</li>
                <li>Asegurate de que el correo ingresado sea correcto</li>
              </ul>
              <input
                type="email"
                value={reenvioEmail}
                onChange={e => setReenvioEmail(e.target.value)}
                placeholder="Tu correo electrónico"
                className="w-full px-3 h-9 rounded-lg border border-amber-300 bg-white text-gray-900 dark:bg-gray-800 dark:text-white placeholder-gray-500 dark:placeholder-gray-400 text-sm outline-none focus:ring-1 focus:ring-amber-500"
              />
              <button
                type="button"
                disabled={reenvioLoading || !reenvioEmail}
                onClick={async () => {
                  setReenvioLoading(true);
                  setReenvioMsg('');
                  try {
                    const r = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/reenviar-verificacion`, {
                      method: 'POST',
                      headers: { 'Content-Type': 'application/json' },
                      body: JSON.stringify({ email: reenvioEmail }),
                    });
                    const d = await r.json();
                    setReenvioMsg(d.message || 'Revisá tu bandeja de entrada.');
                  } catch {
                    setReenvioMsg('Error al enviar. Intentá nuevamente.');
                  } finally {
                    setReenvioLoading(false);
                  }
                }}
                className="w-full h-9 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-xs font-bold transition-all active:scale-95 disabled:opacity-50"
              >
                {reenvioLoading ? 'Enviando...' : 'Reenviar enlace'}
              </button>
              {reenvioMsg && <p className="text-xs text-amber-700 font-medium">{reenvioMsg}</p>}
            </div>
          )}


          <form className="space-y-6" onSubmit={handleSubmit}>

            <div className="flex flex-col gap-2">
              <label className="text-sm font-bold text-[#1e5028]">
                Correo Electrónico <span className="text-slate-500 font-normal text-xs ml-1">(o CUIT / DNI)</span>
              </label>
              <input
                className="w-full px-4 h-12 rounded-lg border border-[#a1e8c1] bg-white focus:bg-white focus:ring-1 focus:ring-[#245b31] focus:border-[#245b31] transition-all outline-none text-slate-800 placeholder:text-slate-400 text-base"
                placeholder="juan@email.com"
                type="text"
                value={identificador}
                onChange={(e) => setIdentificador(e.target.value)}
                required
              />
            </div>

            {!isRecoveryMode && (
              <div className="flex flex-col gap-2">
                <label className="text-sm font-bold text-[#1e5028]">
                  Contraseña
                </label>
                <PasswordInput
                  className="w-full px-4 h-12 rounded-lg border border-[#a1e8c1] bg-white focus:bg-white focus:ring-1 focus:ring-[#245b31] focus:border-[#245b31] transition-all outline-none text-slate-800 text-2xl tracking-[0.2em]"
                  placeholder="•••••••••••"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
                <div className="flex justify-end mt-1">
                  <button
                    type="button"
                    onClick={() => { setErrorMsg(''); setSuccessMsg(''); setIsRecoveryMode(true); }}
                    className="text-xs font-semibold text-[#357a38] hover:underline"
                  >
                    ¿Olvidaste tu contraseña?
                  </button>
                </div>
              </div>
            )}

            {isRecoveryMode && (
              <div className="flex flex-col gap-2 mt-4 text-sm text-slate-600 bg-slate-50 p-4 rounded-lg border border-slate-200">
                Se enviará una solicitud de restablecimiento a los administradores del sistema. Te contactarán para validar tu identidad y habilitar una nueva contraseña.
              </div>
            )}

            <button
              className="w-full bg-[#357a38] hover:bg-[#2e6831] text-white font-bold h-12 rounded-lg shadow-md transition-all active:scale-[0.98] disabled:opacity-50 mt-4 text-[15px] flex items-center justify-center gap-2"
              type="submit"
              disabled={loading || resetLoading}
            >
              {(loading || resetLoading) && (
                <span className="material-symbols-outlined animate-spin text-[18px]">autorenew</span>
              )}
              {isRecoveryMode 
                ? (resetLoading ? 'Enviando...' : 'Solicitar Restablecimiento') 
                : (loading ? 'Validando...' : 'Ingresar al Portal')
              }
            </button>
            
            {isRecoveryMode && (
              <div className="text-center mt-4">
                 <button
                  type="button"
                  onClick={() => { setErrorMsg(''); setSuccessMsg(''); setIsRecoveryMode(false); }}
                  className="text-sm font-semibold text-slate-500 hover:text-slate-700 hover:underline"
                 >
                   Volver al login
                 </button>
              </div>
            )}
          </form>

          {/* Link a Registro inferior */}
          <div className="mt-8 text-center pt-2">
            <Link to="/registro" className="inline-block group">
              <span className="text-[#357a38] font-semibold text-[15px] group-hover:underline decoration-[#357a38] underline-offset-4 transition-all">
                ¿No eres socio? Solicita tu adhesión
              </span>
            </Link>
          </div>
        </div>

      </div>
    </div>
  );
}
