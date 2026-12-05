
import React, { useState, useEffect, useRef } from 'react';
import { Link, Navigate } from 'react-router-dom';
import BottomNav from '../components/BottomNav';
import { useAuth } from '../context/AuthContext';
import type { Html5Qrcode } from 'html5-qrcode';
import { Capacitor } from '@capacitor/core';
import GestionDependientes from '../components/GestionDependientes';
import NotificationBell from '../components/NotificationBell';
import ComercioAnalytics from '../components/ComercioAnalytics';
import { compressImage, validateImageFile } from '../utils/compressImage';
import { normalizeWhatsAppAr } from '../utils/whatsapp';
import paisaje from '../assets/paisaje.webp';

// Normalización visual de URLs en el frontend.
// Agrega https:// si el usuario omite el protocolo, para mejorar la UX.
// El backend es la fuente de verdad para validación estructural.
function normalizeSocialUrl(url: string): string {
    const trimmed = url.trim();
    if (!trimmed) return '';
    if (/^https?:\/\//i.test(trimmed)) return trimmed;
    return 'https://' + trimmed;
}

type TipoOferta = 'promocion' | 'descuento' | 'beneficio';

interface Oferta {
    id: string;
    titulo: string;
    descripcion: string;
    tipo: TipoOferta;
    valor_descuento: number | null;  // campo canónico
    tipo_descuento: string | null;   // 'porcentaje' | 'fijo'
    imagen_url: string | null;
    instagram_url: string | null;
    facebook_url: string | null;
    fecha_fin: string | null;
    activo: boolean;
    created_at: string;
}

interface OfertaForm {
    titulo: string;
    subtitulo: string;
    descripcion_corta: string;
    descripcion: string;
    tipo: TipoOferta;
    precio_lista: string;
    precio_final: string;
    porcentaje_descuento: string;
    monto_descuento: string;
    valor_descuento: string;  // input del usuario — campo canónico
    tipo_descuento: string;   // 'porcentaje' | 'fijo'
    whatsapp: string;
    direccion: string;
    localidad: string;
    ubicacion: string;
    categoria: string;
    destacada: boolean;
    imagenes_secundarias: string[];
    fecha_fin: string;
    imagen_url: string;
    instagram_url: string;
    facebook_url: string;
}

interface SocioValidado {
    valido: boolean;
    mensaje: string;
    socio?: {
        id: string;
        nombre_apellido: string;
        dni: string;
        estado: string;
        municipio: string;
        rol?: string;
        tipo_vinculo?: string;
        titular_id?: string | null;
    };
}

const TIPO_CONFIG = {
    promocion: {
        label: 'Promoción',
        labelPlural: 'Promociones',
        icon: 'local_offer',
        color: 'bg-orange-500',
        light: 'bg-orange-50 dark:bg-orange-900/20 border-orange-200 dark:border-orange-700',
        text: 'text-orange-600 dark:text-orange-400',
        badge: 'bg-orange-100 text-orange-700 dark:bg-orange-900/40 dark:text-orange-300',
    },
    descuento: {
        label: 'Descuento',
        labelPlural: 'Descuentos',
        icon: 'percent',
        color: 'bg-emerald-500',
        light: 'bg-emerald-50 dark:bg-emerald-900/20 border-emerald-200 dark:border-emerald-700',
        text: 'text-emerald-600 dark:text-emerald-400',
        badge: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300',
    },
    beneficio: {
        label: 'Beneficio',
        labelPlural: 'Beneficios',
        icon: 'star',
        color: 'bg-violet-500',
        light: 'bg-violet-50 dark:bg-violet-900/20 border-violet-200 dark:border-violet-700',
        text: 'text-violet-600 dark:text-violet-400',
        badge: 'bg-violet-100 text-violet-700 dark:bg-violet-900/40 dark:text-violet-300',
    },
};

export default function MiNegocio() {
    const { user, token, updateUser } = useAuth();
    const [ofertas, setOfertas] = useState<Oferta[]>([]);
    const [loading, setLoading] = useState(true);
    const [waHabilitado, setWaHabilitado] = useState<boolean>(!!user?.whatsapp_habilitado);
    const [waNumero, setWaNumero] = useState<string>(user?.whatsapp || '');
    const [savingWa, setSavingWa] = useState(false);
    const [showForm, setShowForm] = useState(false);
    const [submitting, setSubmitting] = useState(false);
    const [error, setError] = useState('');
    const [filtro, setFiltro] = useState<TipoOferta | 'todas'>('todas');
    const [form, setForm] = useState<OfertaForm>({
        titulo: '',
        subtitulo: '',
        descripcion_corta: '',
        descripcion: '',
        tipo: 'promocion',
        precio_lista: '',
        precio_final: '',
        porcentaje_descuento: '',
        monto_descuento: '',
        valor_descuento: '',
        tipo_descuento: 'porcentaje',
        whatsapp: '',
        direccion: '',
        localidad: '',
        ubicacion: '',
        categoria: '',
        destacada: false,
        imagenes_secundarias: [],
        fecha_fin: '',
        imagen_url: '',
        instagram_url: '',
        facebook_url: '',
    });
    const [editingOfertaId, setEditingOfertaId] = useState<string | null>(null);


    const [selectedFile, setSelectedFile] = useState<File | null>(null);
    const [logoFile, setLogoFile] = useState<File | null>(null);
    const [updatingLogo, setUpdatingLogo] = useState(false);
    const [logoPreview, setLogoPreview] = useState<string | null>(null);
    const [offerPreview, setOfferPreview] = useState<string | null>(null);
    const [statusMsg, setStatusMsg] = useState({ type: '', text: '' });

    const fileInputRef = useRef<HTMLInputElement>(null);
    const logoInputRef = useRef<HTMLInputElement>(null);

    // Scanner states
    const [showScanner, setShowScanner] = useState(false);
    const [scanResult, setScanResult] = useState<SocioValidado | null>(null);
    const [isScanning, setIsScanning] = useState(false);
    const scannerRef = useRef<Html5Qrcode | null>(null);
    const isProcessingScannerRef = useRef(false);
    const isValidatingRef = useRef(false);

    // ── Panel tab: 'publicaciones' | 'estadisticas' | 'empleados' ─
    const [activeTab, setActiveTab] = useState<'publicaciones' | 'estadisticas' | 'empleados'>('publicaciones');

    // ── Estado para gestión de empleados ───────────────────────────
    interface Empleado {
        id: string;
        nombre_apellido: string;
        dni?: string;
        email?: string;
        telefono?: string;
        estado?: string;
        activo_empleado: boolean;
        fecha_vinculacion_comercio?: string;
    }
    const [empleados, setEmpleados] = useState<Empleado[]>([]);
    const [loadingEmpleados, setLoadingEmpleados] = useState(false);
    const [showVincularModal, setShowVincularModal] = useState(false);
    const [vincularQuery, setVincularQuery] = useState({ dni: '', email: '' });
    const [vincularLoading, setVincularLoading] = useState(false);
    const [vincularMsg, setVincularMsg] = useState({ type: '', text: '' });

    const fetchEmpleados = async () => {
        setLoadingEmpleados(true);
        try {
            const resp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/mi-negocio/empleados`, {
                headers: { Authorization: `Bearer ${token}` },
            });
            if (resp.ok) {
                const data = await resp.json();
                setEmpleados(data.empleados || []);
            }
        } catch { /* silencioso */ }
        finally { setLoadingEmpleados(false); }
    };

    const handleVincularEmpleado = async () => {
        if (!vincularQuery.dni && !vincularQuery.email) {
            setVincularMsg({ type: 'error', text: 'Ingresá DNI o email del empleado.' });
            return;
        }
        setVincularLoading(true);
        setVincularMsg({ type: '', text: '' });
        try {
            const resp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/mi-negocio/empleados`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
                body: JSON.stringify({
                    dni: vincularQuery.dni || undefined,
                    email: vincularQuery.email || undefined,
                }),
            });
            const data = await resp.json();
            if (resp.ok) {
                setVincularMsg({ type: 'success', text: data.mensaje || 'Empleado vinculado.' });
                setTimeout(() => {
                    setShowVincularModal(false);
                    setVincularQuery({ dni: '', email: '' });
                    setVincularMsg({ type: '', text: '' });
                    fetchEmpleados();
                }, 1800);
            } else {
                setVincularMsg({ type: 'error', text: data.detail || 'Error al vincular.' });
            }
        } catch {
            setVincularMsg({ type: 'error', text: 'Error de conexión.' });
        } finally {
            setVincularLoading(false);
        }
    };

    const handleToggleEmpleado = async (empId: string) => {
        try {
            const resp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/mi-negocio/empleados/${empId}/estado`, {
                method: 'PATCH',
                headers: { Authorization: `Bearer ${token}` },
            });
            if (resp.ok) fetchEmpleados();
        } catch { /* silencioso */ }
    };

    const handleDesvincularEmpleado = async (empId: string, nombre: string) => {
        if (!confirm(`¿Desvincular a ${nombre} de tu comercio?`)) return;
        try {
            const resp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/mi-negocio/empleados/${empId}`, {
                method: 'DELETE',
                headers: { Authorization: `Bearer ${token}` },
            });
            if (resp.ok) fetchEmpleados();
        } catch { /* silencioso */ }
    };


    const fetchOfertas = async () => {
        setLoading(true);
        try {
            const resp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/ofertas`, {
                headers: { Authorization: `Bearer ${token}` },
            });
            if (resp.status === 401) {
                window.dispatchEvent(new Event('auth-unauthorized'));
                return;
            }
            const data = await resp.json();
            setOfertas(data.ofertas || []);
        } catch {
            setError('Error al cargar ofertas');
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        fetchOfertas();
        return () => {
            if (scannerRef.current && isScanning) {
                scannerRef.current.stop().catch(console.error);
            }
        };
    }, []);

    useEffect(() => {
        if (activeTab === 'empleados') fetchEmpleados();
    }, [activeTab]);

    const handleSubmitOferta = async (e: React.FormEvent) => {
        e.preventDefault();



        setSubmitting(true);
        setError('');
        try {
            let imagen_url = form.imagen_url;

            // 1. Si hay un archivo seleccionado para la oferta, subirlo (con compresión)
            if (selectedFile) {
                // Validar antes de comprimir
                const validationError = validateImageFile(selectedFile, 20);
                if (validationError) throw new Error(validationError);

                // Comprimir si es grande (>800KB)
                const fileToUpload = await compressImage(selectedFile, 1200, 1200, 0.82, 800);

                const formData = new FormData();
                formData.append('file', fileToUpload);

                const uploadResp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/ofertas/foto`, {
                    method: 'POST',
                    headers: { Authorization: `Bearer ${token}` },
                    body: formData,
                });

                if (uploadResp.ok) {
                    const uploadData = await uploadResp.json();
                    imagen_url = uploadData.imagen_url;
                } else {
                    if (uploadResp.status === 401) window.dispatchEvent(new Event('auth-unauthorized'));
                    const data = await uploadResp.json();
                    throw new Error(data.detail || 'Error al subir imagen de oferta');
                }
            }

            const isEditing = !!editingOfertaId;
            const url = isEditing
                ? `${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/ofertas/${editingOfertaId}`
                : `${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/ofertas`;

            const resp = await fetch(url, {
                method: isEditing ? 'PUT' : 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    Authorization: `Bearer ${token}`,
                },
                body: JSON.stringify({
                    titulo: form.titulo,
                    subtitulo: form.subtitulo || null,
                    descripcion_corta: form.descripcion_corta || null,
                    descripcion: form.descripcion,
                    tipo: form.tipo,
                    precio_lista: form.precio_lista ? parseFloat(form.precio_lista) : null,
                    precio_final: form.precio_final ? parseFloat(form.precio_final) : null,
                    porcentaje_descuento: form.porcentaje_descuento ? parseFloat(form.porcentaje_descuento) : null,
                    monto_descuento: form.monto_descuento ? parseFloat(form.monto_descuento) : null,
                    valor_descuento: form.valor_descuento ? parseFloat(form.valor_descuento) : null,
                    tipo_descuento: form.tipo_descuento || 'porcentaje',
                    whatsapp: form.whatsapp || null,
                    direccion: form.direccion || null,
                    localidad: form.localidad || null,
                    ubicacion: form.ubicacion || null,
                    categoria: form.categoria || null,
                    destacada: form.destacada,
                    imagenes_secundarias: (form.imagenes_secundarias && form.imagenes_secundarias.length > 0) ? form.imagenes_secundarias : null,
                    fecha_fin: form.fecha_fin || null,
                    imagen_url: imagen_url || null,
                    instagram_url: normalizeSocialUrl(form.instagram_url) || null,
                    facebook_url: normalizeSocialUrl(form.facebook_url) || null,
                }),
            });

            if (!resp.ok) {
                if (resp.status === 401) window.dispatchEvent(new Event('auth-unauthorized'));
                const data = await resp.json();
                let errorMsg = data.detail || `Error al ${isEditing ? 'editar' : 'crear'} oferta`;
                if (Array.isArray(data.detail) && data.detail.length > 0) {
                    errorMsg = data.detail[0].msg || errorMsg;
                }
                throw new Error(errorMsg);
            }
            closeForm();
            await fetchOfertas();
        } catch (err: any) {
            setError(err.message);
        } finally {
            setSubmitting(false);
        }
    };

    const handleEditOferta = (oferta: any) => {
        setForm({
            titulo: oferta.titulo,
            subtitulo: oferta.subtitulo || '',
            descripcion_corta: oferta.descripcion_corta || '',
            descripcion: oferta.descripcion || '',
            tipo: oferta.tipo,
            precio_lista: oferta.precio_lista ? oferta.precio_lista.toString() : '',
            precio_final: oferta.precio_final ? oferta.precio_final.toString() : '',
            porcentaje_descuento: oferta.porcentaje_descuento ? oferta.porcentaje_descuento.toString() : '',
            monto_descuento: oferta.monto_descuento ? oferta.monto_descuento.toString() : '',
            valor_descuento: oferta.valor_descuento ? oferta.valor_descuento.toString() : '',
            tipo_descuento: oferta.tipo_descuento || 'porcentaje',
            whatsapp: oferta.whatsapp || '',
            direccion: oferta.direccion || '',
            localidad: oferta.localidad || '',
            ubicacion: oferta.ubicacion || '',
            categoria: oferta.categoria || '',
            destacada: oferta.destacada || false,
            imagenes_secundarias: oferta.imagenes_secundarias || [],
            fecha_fin: oferta.fecha_fin || '',
            imagen_url: oferta.imagen_url || '',
            instagram_url: oferta.instagram_url || '',
            facebook_url: oferta.facebook_url || '',
        });
        setEditingOfertaId(oferta.id);
        setSelectedFile(null);
        setShowForm(true);
    };

    const closeForm = () => {
        setShowForm(false);
        setEditingOfertaId(null);
        setForm({
            titulo: '', subtitulo: '', descripcion_corta: '', descripcion: '', tipo: 'promocion',
            precio_lista: '', precio_final: '', porcentaje_descuento: '', monto_descuento: '',
            valor_descuento: '', tipo_descuento: 'porcentaje', whatsapp: '', direccion: '', localidad: '',
            ubicacion: '', categoria: '', destacada: false, imagenes_secundarias: [],
            fecha_fin: '', imagen_url: '', instagram_url: '', facebook_url: ''
        });
        setSelectedFile(null);
    };

    const toggleOferta = async (id: string, activo: boolean) => {
        try {
            await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/ofertas/${id}`, {
                method: 'PATCH',
                headers: {
                    'Content-Type': 'application/json',
                    Authorization: `Bearer ${token}`,
                },
                body: JSON.stringify({ activo: !activo }),
            });
            setOfertas(prev => prev.map(o => o.id === id ? { ...o, activo: !activo } : o));
        } catch {
            setError('Error al actualizar oferta');
        }
    };

    const deleteOferta = async (id: string) => {
        if (!confirm('¿Eliminás esta oferta?')) return;
        try {
            await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/ofertas/${id}`, {
                method: 'DELETE',
                headers: { Authorization: `Bearer ${token}` },
            });
            setOfertas(prev => prev.filter(o => o.id !== id));
        } catch {
            setError('Error al eliminar oferta');
        }
    };

    const handleLogoUpload = async (file: File) => {
        // Validar formato
        const allowed = ['image/png', 'image/jpeg', 'image/jpg', 'image/webp'];
        if (!allowed.includes(file.type)) {
            setStatusMsg({ type: 'error', text: 'Formato no permitido. Use PNG, JPG o WEBP.' });
            return;
        }
        // Validar tamaño (5MB)
        if (file.size > 5 * 1024 * 1024) {
            setStatusMsg({ type: 'error', text: 'La imagen es demasiado grande (máx 5MB).' });
            return;
        }

        setLogoFile(file);
        setLogoPreview(URL.createObjectURL(file));
        setStatusMsg({ type: 'info', text: 'Vista previa cargada. Haga clic en el avatar para confirmar.' });
    };

    const confirmLogoUpload = async () => {
        if (!logoFile) return;
        setUpdatingLogo(true);
        setStatusMsg({ type: 'info', text: 'Subiendo logo...' });
        try {
            const compressedLogo = await compressImage(logoFile, 640, 640, 0.82, 150);
            const formData = new FormData();
            formData.append('file', compressedLogo);

            const resp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/perfil/foto`, {
                method: 'POST',
                headers: { Authorization: `Bearer ${token}` },
                body: formData,
            });

            const data = await resp.json();

            if (!resp.ok) {
                if (resp.status === 401) window.dispatchEvent(new Event('auth-unauthorized'));
                throw new Error(data.detail || 'Error al subir logo');
            }

            const finalUrl = `${data.foto_url}${data.foto_url.includes('?') ? '&' : '?'}t=${Date.now()}`;
            updateUser({ foto_url: finalUrl });

            setStatusMsg({ type: 'success', text: '✔ Logo actualizado correctamente' });
            setLogoPreview(null);
            setLogoFile(null);
        } catch (err: any) {
            setStatusMsg({ type: 'error', text: err.message });
        } finally {
            setUpdatingLogo(false);
        }
    };

    const handleSaveWhatsAppConfig = async () => {
        if (!token) return;
        setSavingWa(true);
        setStatusMsg({ type: '', text: '' });
        try {
            const resp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/perfil`, {
                method: 'PUT',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`,
                },
                body: JSON.stringify({
                    whatsapp_habilitado: waHabilitado,
                    whatsapp: waNumero || null,
                }),
            });
            if (resp.status === 401) window.dispatchEvent(new Event('auth-unauthorized'));
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.detail || 'Error al guardar configuración de WhatsApp');
            const updated = data.user || { whatsapp_habilitado: waHabilitado, whatsapp: waNumero || null };
            setWaHabilitado(!!updated.whatsapp_habilitado);
            setWaNumero(updated.whatsapp || '');
            updateUser({
                whatsapp_habilitado: !!updated.whatsapp_habilitado,
                whatsapp: updated.whatsapp || null,
            });
            setStatusMsg({
                type: 'success',
                text: updated.whatsapp_habilitado
                    ? '✔ WhatsApp comercial activado para tu negocio y ofertas'
                    : '✔ Botón de WhatsApp desactivado',
            });
        } catch (err: any) {
            setStatusMsg({ type: 'error', text: err.message });
        } finally {
            setSavingWa(false);
        }
    };

const startScanner = async () => {
        setScanResult(null);
        setError('');
        isProcessingScannerRef.current = false;
        isValidatingRef.current = false;

        const launchWebScanner = () => {
            console.log("[AUDIT] setShowScanner(true) - launchWebScanner");
            setShowScanner(true);
            setTimeout(async () => {
                try {
                    const { Html5Qrcode } = await import('html5-qrcode');
                    const scanner = new Html5Qrcode('qr-reader');
                    scannerRef.current = scanner;
                    setIsScanning(true);

                    await scanner.start(
                        { facingMode: 'environment' },
                        { fps: 10 },
                        async (decodedText) => {
                            if (isProcessingScannerRef.current) return;
                            isProcessingScannerRef.current = true;
                            
                            try {
                                await scanner.stop();
                            } catch (e) {
                                console.error("Error stopping scanner", e);
                            }
                            setIsScanning(false);
                            
                            let text = decodedText || '';
                            text = text.trim();
                            const urlMatch = text.match(/\/(?:qr-valida|valida-socio)\/([a-fA-F0-9-]+)/i);
                            const tokenToValidate = urlMatch ? urlMatch[1] : text;
                            
                            if (!tokenToValidate) {
                                setError('No se detectó un token válido. Intentá de nuevo.');
                                isProcessingScannerRef.current = false;
                                return;
                            }
                            
                            validarSocio(tokenToValidate);
                        },
                        () => { }
                    );
                } catch (err) {
                    console.error('Camera access error:', err);
                    setError('No se pudo acceder a la cámara. Revisa los permisos.');
                    setIsScanning(false);
                }
            }, 100);
        };

        // --- ANDROID NATIVO: usar MLKit Barcode Scanner ---
        if (Capacitor.isNativePlatform()) {
            try {
                const { BarcodeScanner, BarcodeFormat } = await import('@capacitor-mlkit/barcode-scanning');

                // Asegurar que el módulo de Google Play Services para escanear códigos esté instalado (Android)
                try {
                    // Timeout de 3 segundos para evitar bloqueos infinitos
                    await Promise.race([
                        BarcodeScanner.installGoogleBarcodeScannerModule(),
                        new Promise((_, reject) => setTimeout(() => reject(new Error('Timeout instalando módulo')), 3000))
                    ]);
                } catch (installErr) {
                    console.log('Error o módulo ya instalado:', installErr);
                }

                // Solicitar permiso de cámara
                const { camera } = await BarcodeScanner.requestPermissions();
                if (camera !== 'granted' && camera !== 'limited') {
                    setError('Permiso de cámara denegado. Habilitalo desde Configuración.');
                    return;
                }

                // Iniciar escaneo nativo (fullscreen) limitando a QR para mejor precisión
                const { barcodes } = await BarcodeScanner.scan({
                    formats: [BarcodeFormat.QrCode],
                });

                if (barcodes.length > 0) {
                    if (isProcessingScannerRef.current) return;
                    isProcessingScannerRef.current = true;
                    
                    let decodedText = barcodes[0].rawValue || '';
                    decodedText = decodedText.trim();
                    const urlMatch = decodedText.match(/\/(?:qr-valida|valida-socio)\/([a-fA-F0-9-]+)/i);
                    const tokenToValidate = urlMatch ? urlMatch[1] : decodedText;
                    
                    if (!tokenToValidate) {
                        setError('No se detectó un token válido. Intentá de nuevo.');
                        isProcessingScannerRef.current = false;
                        return;
                    }
                    
                    console.log("[AUDIT] Native Scanner OK - setShowScanner(false)");
                    setShowScanner(false);
                    validarSocio(tokenToValidate);
                } else {
                    setError('No se detectó ningún QR. Intentá de nuevo.');
                }
                return; // Éxito, salir de la función
            } catch (err: any) {
                console.error('MLKit scan error:', err);
                if (err?.message?.includes('canceled') || err?.message?.includes('cancel')) {
                    // El usuario canceló la cámara nativa, no es un error
                    return;
                }
                // Si ocurre CUALQUIER otro fallo (ej. crash de librería), no abortamos.
                // Continuamos hacia abajo para activar la cámara web.
                console.warn('Fallo el escáner nativo, forzando modo web...');
            }
        }

        // --- FALLBACK A MODO WEB SI NATIVO FALLA O NO ES NATIVO ---
        launchWebScanner();
    };

    const stopScanner = async () => {
        if (scannerRef.current && isScanning) {
            try {
                await scannerRef.current.stop();
            } catch (err) {
                console.error("Error stopping scanner", err);
            }
        }
        setIsScanning(false);
        console.log("[AUDIT] stopScanner - setShowScanner(false)");
        setShowScanner(false);
    };

    const validarSocio = async (token: string) => {
        if (isValidatingRef.current) {
            console.log("[QR APK FETCH] BLOQUEADO: Ya existe una validación en curso para este escaneo.");
            return;
        }
        isValidatingRef.current = true;
        
        try {
            const payload = { token };
            const resp = await fetch(`${import.meta.env.VITE_API_URL || 'https://backend.agentech.ar'}/api/qr/validar`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
            if (!resp.ok && resp.status !== 400 && resp.status !== 404) {
                throw new Error('Error de conexión al validar.');
            }
            const data = await resp.json();
            if (!resp.ok) {
                console.log("[AUDIT] setScanResult (Error/400/404):", data.detail);
                setScanResult({ valido: false, mensaje: data.detail || 'Código QR inválido.' });
                return;
            }
            console.log("[AUDIT] setScanResult (Success/200):", data);
            setScanResult(data as SocioValidado);
        } catch (err: any) {
            console.log("[AUDIT] setScanResult (Catch Exception):", err.message);
            setScanResult({ valido: false, mensaje: err.message || 'Ocurrió un error inesperado al leer el QR.' });
        }
    };

    const ofertasFiltradas = filtro === 'todas' ? ofertas : ofertas.filter(o => o.tipo === filtro);

    const inputClass =
        'w-full rounded-xl text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-primary/50 border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 h-12 px-4 text-sm';

    // Las cuentas de tipo INSTITUCION tienen su propio Perfil Institucional (/mi-institucion),
    // diferenciado de Comercios (sin Promociones, Descuentos ni Beneficios).
    if (user?.rol === 'INSTITUCION') {
        return <Navigate to="/mi-institucion" replace />;
    }

    return (
        <div className="relative min-h-screen flex flex-col font-display bg-stone-50 dark:bg-stone-900 text-stone-900 dark:text-stone-100">
            {/* Fondo con imagen sutil de ganadería/campo */}
            <div
                className="fixed inset-0 z-0 pointer-events-none opacity-[0.03] dark:opacity-[0.05]"
                style={{
                    backgroundImage: `url(${paisaje})`,
                    backgroundSize: "cover",
                    backgroundPosition: "center",
                    backgroundRepeat: "no-repeat"
                }}
            ></div>

            <div className="relative z-10 flex-1 flex flex-col">
                {/* Header */}
                <header className="px-6 pt-safe-12 pb-6">
                    <div className="flex items-center justify-between mb-4">
                        <div>
                            <p className="text-stone-500 dark:text-stone-400 text-xs font-semibold uppercase tracking-widest">
                                Panel de Comercio
                            </p>
                            <h1 className="text-2xl font-extrabold mt-1 text-stone-800 dark:text-stone-100">
                                Mi Negocio
                            </h1>
                            <p className="text-emerald-700 dark:text-emerald-500 font-medium text-sm mt-0.5">{user?.nombre_apellido}</p>
                        </div>
                        <div className="flex items-center gap-4">
                            <NotificationBell />
                            <div
                                onClick={() => logoPreview ? confirmLogoUpload() : logoInputRef.current?.click()}
                                className={`w-14 h-14 rounded-2xl flex items-center justify-center cursor-pointer transition-all active:opacity-80 relative group overflow-hidden ${logoPreview ? 'ring-4 ring-primary ring-offset-2 ring-offset-slate-900 shadow-[0_0_20px_rgba(255,200,0,0.5)]' : 'bg-white/10 hover:bg-white/20'}`}
                                title={logoPreview ? "Click para confirmar subida" : "Cambiar logo"}
                            >
                                {updatingLogo ? (
                                    <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-white"></div>
                                ) : logoPreview ? (
                                    <img src={logoPreview} alt="Preview" className="w-full h-full object-cover animate-pulse" />
                                ) : user?.foto_url ? (
                                    <img src={user.foto_url} alt="Logo" className="w-full h-full object-cover" />
                                ) : (
                                    <span className="material-symbols-outlined text-3xl text-white">storefront</span>
                                )}
                                <div className="absolute inset-0 bg-black/40 opacity-0 group-hover:opacity-100 flex items-center justify-center transition-opacity">
                                    <span className="material-symbols-outlined text-sm text-white">{logoPreview ? 'check_circle' : 'edit'}</span>
                                </div>
                            </div>
                            <input
                                type="file"
                                ref={logoInputRef}
                                className="hidden"
                                accept="image/*"
                                onChange={(e) => {
                                    const file = e.target.files?.[0];
                                    if (file) handleLogoUpload(file);
                                }}
                            />
                        </div>
                    </div>

                    {statusMsg.text && (
                        <div className={`mt-2 p-3 rounded-xl text-xs font-bold animate-in fade-in slide-in-from-top-2 flex items-center gap-2 ${statusMsg.type === 'success' ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30' :
                            statusMsg.type === 'error' ? 'bg-red-500/20 text-red-300 border border-red-500/30' :
                                'bg-primary/20 text-primary-light border border-primary/30'
                            }`}>
                            <span className="material-symbols-outlined text-sm">
                                {statusMsg.type === 'success' ? 'check_circle' : statusMsg.type === 'error' ? 'info' : 'sync'}
                            </span>
                            {statusMsg.text}
                        </div>
                    )}

                    {/* Stats row */}
                    <div className="grid grid-cols-3 gap-3 mt-4">
                        {(['promocion', 'descuento', 'beneficio'] as TipoOferta[]).map(tipo => {
                            const count = ofertas.filter(o => o.tipo === tipo && o.activo).length;
                            const cfg = TIPO_CONFIG[tipo];
                            return (
                                <div key={tipo} className="bg-white/80 dark:bg-stone-800/80 backdrop-blur-sm border border-emerald-600/20 rounded-2xl p-3 text-center shadow-sm">
                                    <span className={`material-symbols-outlined text-xl block mb-1 ${cfg.text}`}>{cfg.icon}</span>
                                    <span className="text-xl font-bold block text-stone-800 dark:text-stone-100">{count}</span>
                                    <span className="text-[10px] text-stone-500 dark:text-stone-400 uppercase tracking-wide">{cfg.labelPlural}</span>
                                </div>
                            );
                        })}
                    </div>
                </header>

                <main className="flex-1 px-4 pb-28 pt-4">
                    {/* BOTÓN SCANNER */}
                    <button
                        onClick={startScanner}
                        className="w-full mb-4 flex items-center justify-center gap-3 bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 font-bold py-4 rounded-2xl transition-all shadow-xl active:scale-95"
                    >
                        <span className="material-symbols-outlined text-2xl">qr_code_scanner</span>
                        VALIDAR PASAPORTE SOCIO
                    </button>

                    {/* ── CONTACTO WHATSAPP DEL COMERCIO (Opt-in) ───────────── */}
                    <div className="mb-4 bg-white/90 dark:bg-stone-800/90 backdrop-blur-sm border border-emerald-600/20 rounded-2xl p-4 shadow-sm">
                        <div className="flex items-center justify-between gap-3">
                            <div className="flex items-center gap-2.5 min-w-0">
                                <div className="size-9 rounded-xl bg-[#25D366]/15 text-[#25D366] flex items-center justify-center shrink-0">
                                    <span className="material-symbols-outlined text-xl">chat</span>
                                </div>
                                <div className="min-w-0">
                                    <p className="text-xs font-black uppercase tracking-wider text-stone-800 dark:text-stone-100">
                                        WhatsApp del Comercio
                                    </p>
                                    <p className="text-[11px] text-stone-500 dark:text-stone-400">
                                        Permití que los socios consulten por WhatsApp en tu ficha y ofertas.
                                    </p>
                                </div>
                            </div>
                            <label className="relative inline-flex items-center cursor-pointer shrink-0">
                                <input
                                    type="checkbox"
                                    className="sr-only peer"
                                    checked={waHabilitado}
                                    onChange={(e) => {
                                        const enabled = e.target.checked;
                                        setWaHabilitado(enabled);
                                        if (enabled && !waNumero && user?.telefono) {
                                            setWaNumero(normalizeWhatsAppAr(user.telefono) || user.telefono);
                                        }
                                    }}
                                />
                                <div className="w-11 h-6 bg-stone-300 dark:bg-stone-600 rounded-full peer peer-checked:bg-[#25D366] after:content-[''] after:absolute after:top-0.5 after:left-[2px] after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:after:translate-x-5" />
                            </label>
                        </div>

                        {waHabilitado && (
                            <div className="mt-3 flex gap-2">
                                <input
                                    type="tel"
                                    inputMode="numeric"
                                    value={waNumero}
                                    onChange={(e) => setWaNumero(e.target.value.replace(/\D/g, '').slice(0, 15))}
                                    placeholder="Ej: 5493794123456"
                                    className="flex-1 px-3.5 py-2.5 rounded-xl bg-stone-50 dark:bg-stone-900 border border-stone-200 dark:border-stone-700 text-xs font-semibold text-stone-800 dark:text-stone-100 outline-none focus:border-[#25D366]"
                                />
                                <button
                                    type="button"
                                    disabled={savingWa}
                                    onClick={handleSaveWhatsAppConfig}
                                    className="px-4 py-2.5 rounded-xl bg-[#25D366] hover:bg-[#20b958] text-white text-xs font-black uppercase tracking-wider shadow-sm active:scale-95 transition-all disabled:opacity-60"
                                >
                                    {savingWa ? '...' : 'Guardar'}
                                </button>
                            </div>
                        )}

                        {!waHabilitado && !!user?.whatsapp_habilitado && (
                            <div className="mt-3 flex justify-end">
                                <button
                                    type="button"
                                    disabled={savingWa}
                                    onClick={handleSaveWhatsAppConfig}
                                    className="px-4 py-2 rounded-xl bg-stone-800 dark:bg-stone-700 text-white text-[11px] font-bold uppercase tracking-wider active:scale-95 transition-all disabled:opacity-60"
                                >
                                    {savingWa ? 'Guardando...' : 'Confirmar desactivación'}
                                </button>
                            </div>
                        )}
                    </div>

                    {/* ── TABS: Publicaciones | Estadísticas (empleados oculto; ver Mis Empleados) ─ */}
                    <div className="flex gap-2 mb-5 p-1 bg-stone-100 dark:bg-stone-800 rounded-2xl">
                        {(['publicaciones', 'estadisticas'] as const).map((tab) => (
                            <button
                                key={tab}
                                onClick={() => setActiveTab(tab)}
                                className={`flex-1 flex items-center justify-center gap-1.5 py-2.5 rounded-xl text-[10px] font-black uppercase tracking-widest transition-all ${
                                    activeTab === tab
                                        ? 'bg-white dark:bg-stone-700 text-stone-800 dark:text-stone-100 shadow-sm'
                                        : 'text-stone-400 hover:text-stone-600 dark:hover:text-stone-300'
                                }`}
                            >
                                <span className="material-symbols-outlined text-[16px]">
                                    {tab === 'publicaciones' ? 'storefront' : tab === 'estadisticas' ? 'bar_chart' : 'badge'}
                                </span>
                                {tab === 'publicaciones' ? 'Publicaciones' : tab === 'estadisticas' ? 'Estadísticas' : 'Empleados'}
                            </button>
                        ))}
                    </div>

                    {/* ── PANEL ESTADÍSTICAS ────────────────────────────────── */}
                    {activeTab === 'estadisticas' && token && (
                        <ComercioAnalytics token={token} />
                    )}

                    {/* ── PANEL EMPLEADOS ───────────────────────────────────── */}
                    {activeTab === 'empleados' && (
                        <div className="space-y-4">
                            {/* Header con botón de vincular */}
                            <div className="flex items-center justify-between">
                                <div>
                                    <h2 className="font-bold text-stone-800 dark:text-stone-100 text-base">Empleados Vinculados</h2>
                                    <p className="text-[11px] text-stone-500 dark:text-stone-400 mt-0.5">Gestioná los empleados de tu comercio. Obtienen cuota especial automáticamente.</p>
                                </div>
                                <button
                                    onClick={() => setShowVincularModal(true)}
                                    className="flex items-center gap-1.5 bg-primary text-slate-900 font-bold py-2.5 px-4 rounded-xl text-xs shadow-sm active:scale-95 transition-all shrink-0"
                                >
                                    <span className="material-symbols-outlined text-[18px]">add_circle</span>
                                    Vincular
                                </button>
                            </div>

                            {/* Banner informativo de beneficio */}
                            <div className="bg-emerald-50 dark:bg-emerald-900/20 border border-emerald-200 dark:border-emerald-800/40 rounded-2xl p-4">
                                <div className="flex items-start gap-3">
                                    <span className="material-symbols-outlined text-emerald-600 dark:text-emerald-400 text-xl shrink-0">info</span>
                                    <div>
                                        <p className="text-[11px] font-bold text-emerald-800 dark:text-emerald-300 uppercase tracking-wider mb-1">Beneficio Automático</p>
                                        <p className="text-[11px] text-emerald-700 dark:text-emerald-400 leading-relaxed">
                                            Los empleados vinculados acceden al <strong>arancel especial para empleados comerciales</strong> mientras tu comercio esté activo.
                                        </p>
                                    </div>
                                </div>
                            </div>

                            {/* Lista de empleados */}
                            {loadingEmpleados ? (
                                <div className="flex flex-col items-center py-10 text-stone-400 gap-3">
                                    <span className="material-symbols-outlined text-3xl animate-spin text-emerald-600">autorenew</span>
                                    <p className="text-[10px] font-black uppercase tracking-widest">Cargando empleados...</p>
                                </div>
                            ) : empleados.length === 0 ? (
                                <div className="text-center py-12 bg-stone-100/50 dark:bg-stone-800/50 rounded-2xl border border-dashed border-stone-300 dark:border-stone-700">
                                    <span className="material-symbols-outlined text-4xl text-stone-300 mb-2 block">group_add</span>
                                    <p className="text-stone-500 text-[10px] font-black uppercase tracking-widest">Sin empleados vinculados</p>
                                    <p className="text-stone-400 text-xs mt-1">Vinculá a tus empleados por DNI o email</p>
                                </div>
                            ) : (
                                <div className="space-y-3">
                                    {empleados.map((emp) => (
                                        <div
                                            key={emp.id}
                                            className={`flex items-center gap-3 p-4 rounded-2xl border transition-all ${
                                                emp.activo_empleado
                                                    ? 'bg-white dark:bg-stone-800 border-stone-200 dark:border-stone-700'
                                                    : 'bg-stone-100 dark:bg-stone-800/50 border-stone-200/50 dark:border-stone-700/50 opacity-60'
                                            }`}
                                        >
                                            {/* Avatar */}
                                            <div className={`size-10 rounded-full flex items-center justify-center shrink-0 ${
                                                emp.activo_empleado ? 'bg-emerald-100 dark:bg-emerald-900/40' : 'bg-stone-200 dark:bg-stone-700'
                                            }`}>
                                                <span className={`material-symbols-outlined text-xl ${
                                                    emp.activo_empleado ? 'text-emerald-600' : 'text-stone-400'
                                                }`}>person</span>
                                            </div>

                                            {/* Info */}
                                            <div className="flex-1 min-w-0">
                                                <p className="font-bold text-stone-800 dark:text-stone-100 text-sm truncate">{emp.nombre_apellido}</p>
                                                <p className="text-[10px] text-stone-500 dark:text-stone-400">
                                                    {emp.dni && `DNI ${emp.dni}`}{emp.dni && emp.email && ' · '}{emp.email}
                                                </p>
                                                {emp.fecha_vinculacion_comercio && (
                                                    <p className="text-[10px] text-stone-400 dark:text-stone-500">
                                                        Vinculado: {new Date(emp.fecha_vinculacion_comercio).toLocaleDateString('es-AR', { day: '2-digit', month: 'short', year: 'numeric' })}
                                                    </p>
                                                )}
                                            </div>

                                            {/* Badge estado */}
                                            <span className={`text-[9px] font-black uppercase px-2 py-1 rounded-full ${
                                                emp.activo_empleado
                                                    ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-400'
                                                    : 'bg-stone-200 text-stone-500 dark:bg-stone-700 dark:text-stone-400'
                                            }`}>
                                                {emp.activo_empleado ? 'Activo' : 'Inactivo'}
                                            </span>

                                            {/* Acciones */}
                                            <div className="flex items-center gap-1 shrink-0">
                                                <button
                                                    onClick={() => handleToggleEmpleado(emp.id)}
                                                    title={emp.activo_empleado ? 'Desactivar' : 'Activar'}
                                                    className="size-8 rounded-xl flex items-center justify-center text-stone-400 hover:text-amber-600 hover:bg-amber-50 dark:hover:bg-amber-900/20 transition-all active:scale-95"
                                                >
                                                    <span className="material-symbols-outlined text-[18px]">
                                                        {emp.activo_empleado ? 'pause_circle' : 'play_circle'}
                                                    </span>
                                                </button>
                                                <button
                                                    onClick={() => handleDesvincularEmpleado(emp.id, emp.nombre_apellido)}
                                                    title="Desvincular"
                                                    className="size-8 rounded-xl flex items-center justify-center text-stone-400 hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-900/20 transition-all active:scale-95"
                                                >
                                                    <span className="material-symbols-outlined text-[18px]">link_off</span>
                                                </button>
                                            </div>
                                        </div>
                                    ))}
                                </div>
                            )}

                            {/* Modal de vinculación */}
                            {showVincularModal && (
                                <div className="fixed inset-0 bg-black/60 z-[100] flex items-end">
                                    <div className="w-full bg-white dark:bg-slate-900 rounded-t-3xl p-6 max-h-[80vh] overflow-y-auto animate-in fade-in slide-in-from-bottom-4 duration-200">
                                        <div className="flex items-center justify-between mb-5">
                                            <div>
                                                <h2 className="text-lg font-bold text-stone-800 dark:text-stone-100">Vincular Empleado</h2>
                                                <p className="text-xs text-stone-500 dark:text-stone-400 mt-0.5">Ingresá el DNI o email del socio</p>
                                            </div>
                                            <button
                                                onClick={() => { setShowVincularModal(false); setVincularQuery({ dni: '', email: '' }); setVincularMsg({ type: '', text: '' }); }}
                                                className="text-slate-400 hover:text-slate-600"
                                            >
                                                <span className="material-symbols-outlined">close</span>
                                            </button>
                                        </div>

                                        <div className="space-y-4">
                                            <div>
                                                <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">DNI del empleado</label>
                                                <input
                                                    type="text"
                                                    inputMode="numeric"
                                                    maxLength={8}
                                                    placeholder="8 dígitos"
                                                    value={vincularQuery.dni}
                                                    onChange={e => setVincularQuery(q => ({ ...q, dni: e.target.value.replace(/\D/g, '') }))}
                                                    className="w-full h-12 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 px-4 text-sm focus:outline-none focus:ring-2 focus:ring-primary/50"
                                                />
                                            </div>
                                            <div className="flex items-center gap-3">
                                                <div className="flex-1 h-px bg-slate-200 dark:bg-slate-700" />
                                                <span className="text-xs text-slate-400 font-semibold">O</span>
                                                <div className="flex-1 h-px bg-slate-200 dark:bg-slate-700" />
                                            </div>
                                            <div>
                                                <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">Email del empleado</label>
                                                <input
                                                    type="email"
                                                    placeholder="nombre@ejemplo.com"
                                                    value={vincularQuery.email}
                                                    onChange={e => setVincularQuery(q => ({ ...q, email: e.target.value }))}
                                                    className="w-full h-12 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 px-4 text-sm focus:outline-none focus:ring-2 focus:ring-primary/50"
                                                />
                                            </div>

                                            {vincularMsg.text && (
                                                <div className={`p-3 rounded-xl text-xs font-bold text-center ${
                                                    vincularMsg.type === 'success' ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'
                                                }`}>
                                                    {vincularMsg.text}
                                                </div>
                                            )}

                                            <div className="flex gap-3 pt-2">
                                                <button
                                                    type="button"
                                                    onClick={() => { setShowVincularModal(false); setVincularQuery({ dni: '', email: '' }); setVincularMsg({ type: '', text: '' }); }}
                                                    className="flex-1 h-12 rounded-xl text-sm font-bold text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 transition-all"
                                                >
                                                    Cancelar
                                                </button>
                                                <button
                                                    type="button"
                                                    onClick={handleVincularEmpleado}
                                                    disabled={vincularLoading || (!vincularQuery.dni && !vincularQuery.email)}
                                                    className="flex-[2] h-12 bg-primary text-slate-900 rounded-xl text-sm font-bold shadow-sm active:scale-[0.98] disabled:opacity-50 transition-all flex items-center justify-center gap-2"
                                                >
                                                    {vincularLoading ? (
                                                        <><div className="h-4 w-4 border-2 border-slate-900/30 border-t-slate-900 rounded-full animate-spin" /> Vinculando...</>
                                                    ) : 'Vincular Empleado'}
                                                </button>
                                            </div>
                                        </div>
                                    </div>
                                </div>
                            )}
                        </div>
                    )}

                    {/* ── PANEL PUBLICACIONES ───────────────────────────────── */}
                    {activeTab === 'publicaciones' && (
                    <>
                    {/* Botón nueva oferta */}
                    <button
                        onClick={() => {
                            setEditingOfertaId(null);
                            setForm({
                                titulo: '',
                                subtitulo: '',
                                descripcion_corta: '',
                                descripcion: '',
                                tipo: 'promocion',
                                precio_lista: '',
                                precio_final: '',
                                porcentaje_descuento: '',
                                monto_descuento: '',
                                valor_descuento: '',
                                tipo_descuento: 'porcentaje',
                                whatsapp: '',
                                direccion: '',
                                localidad: '',
                                ubicacion: '',
                                categoria: '',
                                destacada: false,
                                imagenes_secundarias: [],
                                fecha_fin: '',
                                imagen_url: '',
                                instagram_url: '',
                                facebook_url: '',
                            });
                            setSelectedFile(null);
                            setShowForm(true);
                        }}
                        className="w-full mb-4 flex items-center justify-center gap-2 bg-primary hover:bg-primary/90 text-slate-900 font-bold py-3.5 rounded-2xl transition-all shadow-sm"
                    >
                        <span className="material-symbols-outlined">add_circle</span>
                        Nueva Oferta / Beneficio
                    </button>

                    {error && !showScanner && (
                        <div className="mb-3 p-3 bg-red-100 border border-red-300 text-red-700 rounded-xl text-sm">
                            {error}
                        </div>
                    )}

                    {/* Modal de nueva/editar oferta */}
                    {showForm && (
                        <div className="fixed inset-0 bg-black/60 z-[100] flex items-end">
                            <div className="w-full bg-white dark:bg-slate-900 rounded-t-3xl p-6 max-h-[90vh] overflow-y-auto">
                                <div className="flex items-center justify-between mb-5">
                                    <h2 className="text-lg font-bold">{editingOfertaId ? 'Editar Oferta' : 'Nueva Oferta'}</h2>
                                    <button onClick={closeForm} className="text-slate-400 hover:text-slate-600">
                                        <span className="material-symbols-outlined">close</span>
                                    </button>
                                </div>

                                <form onSubmit={handleSubmitOferta} className="flex flex-col gap-4">
                                    {/* Tipo */}
                                    <div>
                                        <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2 block">Tipo</label>
                                        <div className="grid grid-cols-3 gap-2">
                                            {(['promocion', 'descuento', 'beneficio'] as TipoOferta[]).map(t => {
                                                const cfg = TIPO_CONFIG[t];
                                                return (
                                                    <button
                                                        key={t}
                                                        type="button"
                                                        onClick={() => setForm({ ...form, tipo: t })}
                                                        className={`flex flex-col items-center gap-1 p-3 rounded-xl border-2 transition-all ${form.tipo === t
                                                            ? `border-current ${cfg.text} ${cfg.light}`
                                                            : 'border-slate-200 dark:border-slate-700'
                                                            }`}
                                                    >
                                                        <span className={`material-symbols-outlined text-xl ${form.tipo === t ? cfg.text : 'text-slate-400'}`}>{cfg.icon}</span>
                                                        <span className="text-xs font-semibold">{cfg.label}</span>
                                                    </button>
                                                );
                                            })}
                                        </div>
                                    </div>

                                    {/* Título */}
                                    <div>
                                        <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">Título *</label>
                                        <input
                                            className={inputClass}
                                            placeholder="Ej: 20% en productos de campo"
                                            value={form.titulo}
                                            onChange={e => setForm({ ...form, titulo: e.target.value })}
                                            required
                                        />
                                    </div>
                                    
                                    {/* Subtítulo */}
                                    <div>
                                        <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">Subtítulo (Opcional)</label>
                                        <input
                                            className={inputClass}
                                            placeholder="Ej: Especial por el mes de mayo"
                                            value={form.subtitulo}
                                            onChange={e => setForm({ ...form, subtitulo: e.target.value })}
                                        />
                                    </div>

                                    {/* Descripción corta */}
                                    <div>
                                        <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">Descripción corta (Opcional)</label>
                                        <textarea
                                            className="w-full rounded-xl text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-primary/50 border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 text-sm resize-none"
                                            rows={2}
                                            placeholder="Resumen rápido de la oferta..."
                                            value={form.descripcion_corta}
                                            onChange={e => setForm({ ...form, descripcion_corta: e.target.value })}
                                        />
                                    </div>

                                    {/* Descripción */}
                                    <div>
                                        <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">Descripción detallada</label>
                                        <textarea
                                            className="w-full rounded-xl text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-primary/50 border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 text-sm resize-none"
                                            rows={3}
                                            placeholder="Describí tu oferta o beneficio en detalle..."
                                            value={form.descripcion}
                                            onChange={e => setForm({ ...form, descripcion: e.target.value })}
                                        />
                                    </div>

                                    {/* Descuento — solo para tipo 'descuento' */}
                                    {form.tipo === 'descuento' && (
                                        <div>
                                            <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">Valor de descuento</label>
                                            <div className="flex gap-2">
                                                {/* Selector tipo */}
                                                <select
                                                    className="rounded-xl text-slate-900 dark:text-slate-100 border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 h-12 px-3 text-sm font-semibold shrink-0 focus:outline-none focus:ring-2 focus:ring-primary/50"
                                                    value={form.tipo_descuento}
                                                    onChange={e => setForm({ ...form, tipo_descuento: e.target.value })}
                                                >
                                                    <option value="porcentaje">%</option>
                                                    <option value="fijo">$ fijo</option>
                                                </select>
                                                {/* Input valor */}
                                                <div className="relative flex-1">
                                                    <input
                                                        className={inputClass + ' pr-10'}
                                                        type="number"
                                                        min="0.01"
                                                        step="0.01"
                                                        placeholder={form.tipo_descuento === 'fijo' ? 'Ej: 500' : 'Ej: 20'}
                                                        value={form.valor_descuento}
                                                        onChange={e => setForm({ ...form, valor_descuento: e.target.value })}
                                                    />
                                                    <span className="absolute right-4 top-1/2 -translate-y-1/2 text-slate-400 font-bold text-xs">
                                                        {form.tipo_descuento === 'fijo' ? '$' : '%'}
                                                    </span>
                                                </div>
                                            </div>
                                        </div>
                                    )}

                                    {/* Precios (Lista y Final) */}
                                    <div className="grid grid-cols-2 gap-4">
                                        <div>
                                            <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">Precio Lista (Opcional)</label>
                                            <input
                                                className={inputClass}
                                                type="number" step="0.01"
                                                placeholder="Ej: 1500"
                                                value={form.precio_lista}
                                                onChange={e => setForm({ ...form, precio_lista: e.target.value })}
                                            />
                                        </div>
                                        <div>
                                            <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">Precio Final (Opcional)</label>
                                            <input
                                                className={inputClass}
                                                type="number" step="0.01"
                                                placeholder="Ej: 1200"
                                                value={form.precio_final}
                                                onChange={e => setForm({ ...form, precio_final: e.target.value })}
                                            />
                                        </div>
                                    </div>

                                    {/* Imagen de la oferta */}
                                    <div>
                                        <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">Imagen de la Promoción (Opcional)</label>
                                        
                                        <div className="flex flex-col gap-3">
                                            {/* Subida local */}
                                            <div
                                                onClick={() => fileInputRef.current?.click()}
                                                className={`w-full h-32 rounded-xl border-2 border-dashed flex flex-col items-center justify-center gap-2 cursor-pointer transition-all relative overflow-hidden ${selectedFile || form.imagen_url ? 'border-primary' : 'border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800/50'}`}
                                            >
                                                {selectedFile || form.imagen_url ? (
                                                    <>
                                                        <img
                                                            src={selectedFile ? URL.createObjectURL(selectedFile) : form.imagen_url}
                                                            alt="Preview"
                                                            className="absolute inset-0 w-full h-full object-cover opacity-50"
                                                            onError={(e) => {
                                                                (e.target as HTMLImageElement).src = 'https://via.placeholder.com/400x200?text=Imagen+inv%C3%A1lida';
                                                            }}
                                                        />
                                                        <span className="relative z-10 text-xs font-bold text-slate-700 dark:text-slate-300 bg-white/80 dark:bg-slate-900/80 px-3 py-1 rounded-full shadow-sm">
                                                            Cambiar imagen local
                                                        </span>
                                                    </>
                                                ) : (
                                                    <>
                                                        <span className="material-symbols-outlined text-slate-400 text-3xl">add_photo_alternate</span>
                                                        <span className="text-xs font-semibold text-slate-400">Subir foto desde PC/Móvil (Opcional)</span>
                                                    </>
                                                )}
                                            </div>
                                            <input
                                                type="file"
                                                ref={fileInputRef}
                                                className="hidden"
                                                accept="image/*"
                                                onChange={(e) => {
                                                    if (e.target.files && e.target.files[0]) {
                                                        setSelectedFile(e.target.files[0]);
                                                        setForm({ ...form, imagen_url: '' }); // Limpiar URL si sube archivo
                                                    }
                                                }}
                                            />

                                            {/* Input URL */}
                                            <div className="flex items-center gap-2">
                                                <div className="h-px bg-slate-200 dark:bg-slate-700 flex-1"></div>
                                                <span className="text-[10px] text-slate-400 font-bold uppercase tracking-widest">O</span>
                                                <div className="h-px bg-slate-200 dark:bg-slate-700 flex-1"></div>
                                            </div>

                                            <div className="relative">
                                                <span className="absolute left-4 top-1/2 -translate-y-1/2 text-slate-400">
                                                    <span className="material-symbols-outlined text-lg">link</span>
                                                </span>
                                                <input
                                                    className={inputClass + ' pl-12'}
                                                    placeholder="Pegar URL de imagen web..."
                                                    value={form.imagen_url}
                                                    onChange={e => {
                                                        setForm({ ...form, imagen_url: e.target.value });
                                                        if (e.target.value) {
                                                            setSelectedFile(null); // Limpiar archivo si usa URL
                                                        }
                                                    }}
                                                />
                                            </div>
                                        </div>
                                    </div>

                                    {/* Información Local y Contacto */}
                                    <div className="grid grid-cols-2 gap-4">
                                        <div>
                                            <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">Dirección (Opcional)</label>
                                            <input
                                                className={inputClass}
                                                placeholder="Ej: Av. Principal 123"
                                                value={form.direccion}
                                                onChange={e => setForm({ ...form, direccion: e.target.value })}
                                            />
                                        </div>
                                        <div>
                                            <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">Localidad (Opcional)</label>
                                            <input
                                                className={inputClass}
                                                placeholder="Ej: Rauch"
                                                value={form.localidad}
                                                onChange={e => setForm({ ...form, localidad: e.target.value })}
                                            />
                                        </div>
                                    </div>

                                    <div>
                                        <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">WhatsApp específico para esta oferta (Opcional)</label>
                                        <input
                                            className={inputClass}
                                            placeholder="Ej: 5493794123456"
                                            value={form.whatsapp}
                                            onChange={e => setForm({ ...form, whatsapp: e.target.value })}
                                        />
                                        <p className="text-[11px] text-slate-400 mt-1">
                                            Si lo dejás vacío, se usará automáticamente el WhatsApp principal de tu comercio (si está activado).
                                        </p>
                                    </div>

                                    {/* Links de Redes Sociales */}
                                    <div className="grid grid-cols-1 gap-4">
                                        <div>
                                            <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">Link de Instagram (Opcional)</label>
                                            <div className="relative">
                                                <span className="absolute left-4 top-1/2 -translate-y-1/2 text-slate-400">
                                                    <i className="fa-brands fa-instagram text-lg"></i>
                                                </span>
                                                <input
                                                    className={inputClass + ' pl-12'}
                                                    placeholder="instagram.com/tutienda"
                                                    value={form.instagram_url}
                                                    onChange={e => setForm({ ...form, instagram_url: e.target.value })}
                                                />
                                            </div>
                                            <p className="text-[11px] text-slate-400 mt-1 pl-1">Solo links de <strong>instagram.com</strong> — con o sin https://</p>
                                        </div>
                                        <div>
                                            <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">Link de Facebook (Opcional)</label>
                                            <div className="relative">
                                                <span className="absolute left-4 top-1/2 -translate-y-1/2 text-slate-400">
                                                    <i className="fa-brands fa-facebook text-lg"></i>
                                                </span>
                                                <input
                                                    className={inputClass + ' pl-12'}
                                                    placeholder="facebook.com/tutienda"
                                                    value={form.facebook_url}
                                                    onChange={e => setForm({ ...form, facebook_url: e.target.value })}
                                                />
                                            </div>
                                            <p className="text-[11px] text-slate-400 mt-1 pl-1">Solo links de <strong>facebook.com</strong> — con o sin https://</p>
                                        </div>
                                    </div>

                                    {/* Fecha de fin */}
                                    <div>
                                        <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1 block">Válido hasta (opcional)</label>
                                        <input
                                            className={inputClass}
                                            type="date"
                                            value={form.fecha_fin}
                                            onChange={e => setForm({ ...form, fecha_fin: e.target.value })}
                                        />
                                    </div>
                                    
                                    <label className="flex items-center gap-2 mt-2">
                                        <input
                                            type="checkbox"
                                            checked={form.destacada}
                                            onChange={(e) => setForm({ ...form, destacada: e.target.checked })}
                                            className="w-5 h-5 rounded text-primary focus:ring-primary border-slate-300"
                                        />
                                        <span className="text-sm font-bold text-slate-700 dark:text-slate-300">Marcar como Promoción Destacada</span>
                                    </label>

                                    {error && <p className="text-red-500 text-sm">{error}</p>}

                                    <button
                                        type="submit"
                                        disabled={submitting}
                                        className="w-full bg-primary hover:bg-primary/90 text-slate-900 font-bold py-4 rounded-xl transition-all disabled:opacity-50 mt-2"
                                    >
                                        {submitting ? 'Guardando...' : (editingOfertaId ? 'Guardar Cambios' : 'Publicar Oferta')}
                                    </button>
                                </form>
                            </div>
                        </div>
                    )}



                    {/* Filtros */}
                    <div className="flex gap-2 overflow-x-auto pb-1 mb-4 scrollbar-hide">
                        {(['todas', 'promocion', 'descuento', 'beneficio'] as const).map(f => (
                            <button
                                key={f}
                                onClick={() => setFiltro(f)}
                                className={`shrink-0 px-4 py-1.5 rounded-full text-xs font-bold transition-all ${filtro === f
                                    ? 'bg-slate-900 dark:bg-white text-white dark:text-slate-900'
                                    : 'bg-slate-100 dark:bg-slate-800 text-slate-500'
                                    }`}
                            >
                                {f === 'todas' ? 'Todas' : TIPO_CONFIG[f].labelPlural}
                            </button>
                        ))}
                    </div>

                    {/* Lista de ofertas */}
                    {loading ? (
                        <div className="flex flex-col gap-3">
                            {[1, 2, 3].map(i => (
                                <div key={i} className="h-28 rounded-2xl bg-slate-200 dark:bg-slate-800 animate-pulse" />
                            ))}
                        </div>
                    ) : ofertasFiltradas.length === 0 ? (
                        <div className="flex flex-col items-center justify-center py-12 px-6 text-center text-slate-400 bg-slate-50 dark:bg-slate-900/50 rounded-3xl border border-dashed border-slate-200 dark:border-slate-800">
                            <span className="material-symbols-outlined text-5xl mb-3 opacity-50">inventory_2</span>
                            <p className="font-semibold text-slate-600 dark:text-slate-300">Aún no publicaste ofertas</p>
                            <p className="text-xs mt-1">Beneficiá a los socios publicando acá.</p>
                        </div>
                    ) : (
                        <div className="flex flex-col gap-3">
                            {ofertasFiltradas.map(oferta => {
                                const cfg = TIPO_CONFIG[oferta.tipo];
                                return (
                                    <div
                                        key={oferta.id}
                                        className={`rounded-2xl border p-4 transition-all ${oferta.activo ? cfg.light : 'bg-slate-100 dark:bg-slate-800/50 border-slate-200 dark:border-slate-700 opacity-60'
                                            }`}
                                    >
                                        <div className="flex items-start justify-between gap-3">
                                            <div className="flex items-start gap-3 flex-1 min-w-0">
                                                <div className={`w-14 h-14 rounded-xl ${cfg.color} flex items-center justify-center shrink-0 overflow-hidden`}>
                                                    {oferta.imagen_url ? (
                                                        <img src={oferta.imagen_url} alt={oferta.titulo} className="w-full h-full object-cover" />
                                                    ) : (
                                                        <span className="material-symbols-outlined text-white text-2xl">{cfg.icon}</span>
                                                    )}
                                                </div>
                                                <div className="flex-1 min-w-0">
                                                    <div className="flex items-center gap-2 flex-wrap mb-0.5">
                                                        <span className={`text-[11px] font-bold px-2 py-0.5 rounded-full ${cfg.badge}`}>
                                                            {cfg.label}
                                                        </span>
                                                        {/* F3: Display con campo canónico */}
                                                        {oferta.valor_descuento ? (
                                                            <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-slate-200 text-slate-700 dark:bg-slate-700 dark:text-slate-200">
                                                                -{oferta.valor_descuento}
                                                                {oferta.tipo_descuento === 'fijo' ? ' $' : '%'}
                                                            </span>
                                                        ) : null}
                                                        {!oferta.activo && (
                                                            <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-slate-300 text-slate-600">
                                                                Pausada
                                                            </span>
                                                        )}
                                                    </div>
                                                    <h3 className="font-bold text-sm truncate">{oferta.titulo}</h3>
                                                    {oferta.descripcion && (
                                                        <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 line-clamp-2">{oferta.descripcion}</p>
                                                    )}
                                                    {oferta.fecha_fin && (
                                                        <p className="text-xs text-slate-400 mt-1">
                                                            <span className="material-symbols-outlined text-xs">schedule</span>{' '}
                                                            Hasta {new Date(oferta.fecha_fin).toLocaleDateString('es-AR')}
                                                        </p>
                                                    )}
                                                </div>
                                            </div>

                                            {/* Acciones */}
                                            <div className="flex flex-col gap-1.5 shrink-0">
                                                <button
                                                    onClick={() => handleEditOferta(oferta)}
                                                    className="w-9 h-9 rounded-xl bg-blue-100 text-blue-600 hover:bg-blue-200 flex items-center justify-center transition-all"
                                                    title="Editar"
                                                >
                                                    <span className="material-symbols-outlined text-lg">edit</span>
                                                </button>
                                                <button
                                                    onClick={() => toggleOferta(oferta.id, oferta.activo)}
                                                    className={`w-9 h-9 rounded-xl flex items-center justify-center transition-all ${oferta.activo
                                                        ? 'bg-emerald-100 text-emerald-600 hover:bg-emerald-200'
                                                        : 'bg-slate-200 text-slate-500 hover:bg-slate-300'
                                                        }`}
                                                    title={oferta.activo ? 'Pausar' : 'Activar'}
                                                >
                                                    <span className="material-symbols-outlined text-lg">
                                                        {oferta.activo ? 'pause_circle' : 'play_circle'}
                                                    </span>
                                                </button>
                                                <button
                                                    onClick={() => deleteOferta(oferta.id)}
                                                    className="w-9 h-9 rounded-xl bg-red-100 text-red-500 hover:bg-red-200 flex items-center justify-center transition-all"
                                                    title="Eliminar"
                                                >
                                                    <span className="material-symbols-outlined text-lg">delete</span>
                                                </button>
                                            </div>
                                        </div>
                                    </div>
                                );
                            })}
                        </div>
                    )}

                    <div className="mt-8 mb-8">
                        <GestionDependientes />
                    </div>
                    </>
                    )}

                </main>

                {/* FULL SCREEN SCANNER MODAL */}
                {showScanner && (
                    <div className="fixed inset-0 z-[100] bg-black flex flex-col items-center justify-center">

                        {/* Header Scanner */}
                        <div className="absolute top-0 left-0 right-0 p-6 flex justify-between items-center z-10 bg-gradient-to-b from-black/80 to-transparent">
                            <div className="text-white">
                                <h2 className="font-bold text-lg">Escanear Pasaporte</h2>
                                <p className="text-xs opacity-70">Enfoque el QR del socio</p>
                            </div>
                            <button
                                onClick={stopScanner}
                                className="size-12 rounded-full bg-white/10 flex items-center justify-center text-white backdrop-blur-md"
                            >
                                <span className="material-symbols-outlined">close</span>
                            </button>
                        </div>

                        {/* Camera Viewport or Error */}
                        {error ? (
                            <div className="text-white text-center p-8">
                                <span className="material-symbols-outlined text-6xl text-red-500 mb-4 block">no_photography</span>
                                <p className="font-bold">{error}</p>
                                <button onClick={stopScanner} className="mt-8 bg-white/20 px-6 py-2 rounded-full text-sm font-bold">Volver</button>
                            </div>
                        ) : (
                            <div className="w-full max-w-md w-full relative">
                                {/* The HTML5 QR Code div */}
                                <div id="qr-reader" className="w-full !border-0 overflow-hidden rounded-3xl overflow-hidden [&>video]:object-cover [&>video]:h-[60vh] shadow-2xl"></div>

                                {/* Overlay mask for scanning area guide */}
                                <div className="absolute inset-0 border-[60px] border-black/50 pointer-events-none rounded-3xl"></div>
                                <div className="absolute inset-0 ring-2 ring-primary/50 pointer-events-none m-[60px] rounded-2xl">
                                    <div className="absolute top-0 left-0 w-8 h-8 border-t-4 border-l-4 border-primary rounded-tl-xl -translate-x-1 -translate-y-1"></div>
                                    <div className="absolute top-0 right-0 w-8 h-8 border-t-4 border-r-4 border-primary rounded-tr-xl translate-x-1 -translate-y-1"></div>
                                    <div className="absolute bottom-0 left-0 w-8 h-8 border-b-4 border-l-4 border-primary rounded-bl-xl -translate-x-1 translate-y-1"></div>
                                    <div className="absolute bottom-0 right-0 w-8 h-8 border-b-4 border-r-4 border-primary rounded-br-xl translate-x-1 translate-y-1"></div>
                                </div>
                            </div>
                        )}

                    </div>
                )}

                {/* Result Overlay EXTRAÍDO FUERA DEL MODAL DE ESCÁNER */}
                {scanResult && (
                    <div className="fixed inset-0 z-[110]">
                        <div className={`absolute inset-0 flex flex-col justify-end p-4 pb-12 z-20 ${scanResult.valido ? 'bg-emerald-600/90' : 'bg-red-600/95'} backdrop-blur-md animate-in fade-in slide-in-from-bottom-10`}>

                            <div className="bg-white rounded-3xl p-8 text-center shadow-2xl relative overflow-hidden">
                                <div className={`absolute top-0 left-0 right-0 h-4 ${scanResult.valido ? 'bg-emerald-500' : 'bg-red-500'}`}></div>

                                <span className={`material-symbols-outlined text-7xl mb-4 mt-2 ${scanResult.valido ? 'text-emerald-500' : 'text-red-500'}`}>
                                    {scanResult.valido ? 'verified' : 'cancel'}
                                </span>

                                <h2 className="text-2xl font-black text-slate-900 mb-2 uppercase">
                                    {scanResult.valido ? 'SOCIO VALIDADO' : 'CARNET INVÁLIDO'}
                                </h2>

                                <p className={`text-sm font-bold m-4 p-3 rounded-xl border ${scanResult.valido ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-red-50 text-red-700 border-red-200'}`}>
                                    {scanResult.mensaje}
                                </p>

                                {scanResult.socio && (
                                    <div className="bg-slate-50 p-4 rounded-2xl mt-4 mb-8 text-left border border-slate-100">
                                        <p className="text-xs text-slate-500 uppercase tracking-wider mb-1">Datos del Socio</p>
                                        <p className="font-bold text-slate-900 text-lg uppercase leading-tight">{scanResult.socio.nombre_apellido}</p>
                                        <p className="text-slate-600 font-mono mt-1">DNI/CUIT: {scanResult.socio.dni || 'No provisto'}</p>

                                        <div className="mt-3 p-2 bg-slate-100/50 rounded-xl border border-slate-200">
                                            <p className="text-[10px] text-slate-400 font-bold uppercase tracking-wider mb-1">Tipo de Miembro</p>
                                            <p className="text-sm font-bold text-primary dark:text-primary-light uppercase">
                                                {scanResult.socio.rol === 'SOCIO'
                                                    ? scanResult.socio.titular_id
                                                        ? `Grupo Familiar - ${scanResult.socio.tipo_vinculo || 'Adherente'}`
                                                        : 'Socio Común'
                                                    : scanResult.socio.titular_id
                                                        ? 'Empleado de Comercio'
                                                        : 'Comercio Titular'
                                                }
                                            </p>
                                        </div>

                                        <div className="flex gap-2 mt-3 pt-3 border-t border-slate-200">
                                            <span className="text-[10px] font-bold px-2 py-1 bg-slate-200 text-slate-700 rounded uppercase">
                                                {scanResult.socio.municipio || 'Sin Municipio'}
                                            </span>
                                            <span className={`text-[10px] font-bold px-2 py-1 rounded uppercase ${scanResult.socio.estado === 'APROBADO' ? 'bg-emerald-100 text-emerald-700' : 'bg-orange-100 text-orange-700'}`}>
                                                ESTADO: {scanResult.socio.estado}
                                            </span>
                                        </div>
                                    </div>
                                )}

                                <div className="flex gap-3">
                                    {scanResult.valido && (
                                        <button
                                            onClick={() => { setScanResult(null); stopScanner(); }}
                                            className="flex-1 bg-emerald-600 hover:bg-emerald-700 text-white font-bold py-4 rounded-xl shadow-lg transition-transform active:scale-95"
                                        >
                                            Aplicar Beneficio
                                        </button>
                                    )}
                                    <button
                                        onClick={() => { setScanResult(null); startScanner(); }}
                                        className={`flex-1 font-bold py-4 rounded-xl transition-transform active:scale-95 ${scanResult.valido ? 'bg-slate-100 text-slate-700' : 'bg-slate-900 text-white shadow-xl'}`}
                                    >
                                        Escanear otro
                                    </button>
                                </div>
                                {!scanResult.valido && (
                                    <button onClick={() => { setScanResult(null); stopScanner(); }} className="w-full text-slate-500 text-sm font-bold mt-4 py-2 uppercase tracking-widest">
                                        Cerrar Lector
                                    </button>
                                )}
                            </div>
                        </div>
                    </div>
                )}

                {!(showForm || showScanner || scanResult) && <BottomNav />}
            </div>
        </div>
    );
}

