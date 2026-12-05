import React, { useState, useEffect, useRef } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { MessageSquare, X, Send, User, ChevronRight, Info, Calendar, CreditCard, Gift, Loader2, Image as ImageIcon, Paperclip, Trash2, Copy, Check, Languages } from 'lucide-react';
import avatarImg from '../assets/vaquita.webp';
import { useAuth } from '../context/AuthContext';
import { compressImage } from '../utils/compressImage';

interface Message {
    id: string;
    text: string;
    sender: 'bot' | 'user';
    timestamp: Date;
    image?: string;
    actions?: { type: 'whatsapp'; url: string; label: string }[];
}

const PREDEFINED_OPTIONS = [
    { id: 'quienes', label: '¿Quiénes somos?', query: '¿Quiénes son y qué hacen?', icon: <Info size={14} /> },
    { id: 'guarani', label: 'Guaraní', query: 'Quiero aprender guaraní o traducir una frase', icon: <Languages size={14} /> },
    { id: 'carnet', label: 'Mi Carnet Digital', icon: <CreditCard size={14} />, response: '¡Hola! Para ver tu Carnet Digital, entrá a la tarjeta "Ñande Pasaporte" en Inicio. Ahí vas a encontrar tu credencial y tu código QR para identificarte.' },
    { id: 'mercado', label: 'Mercado Agroganadero', icon: <Info size={14} />, url: 'https://www.mercadoagroganadero.com.ar/dll/hacienda1.dll/haciinfo000502', response: 'Redirigiendo al Mercado Agroganadero...' },
    { id: 'rosgan', label: 'Rosgan', icon: <Info size={14} />, url: 'https://www.rosgan.com.ar/', response: 'Redirigiendo a Rosgan...' },
    { id: 'eventos', label: 'Agenda y Novedades', icon: <Calendar size={14} />, response: 'Podés consultar los próximos eventos, fiestas patronales, actividades y novedades institucionales desde "Agenda Rural" en Inicio o en el botón "NOVEDADES" del menú inferior.' },
    { id: 'beneficios', label: 'Beneficios', icon: <Gift size={14} />, response: 'Como socio podés consultar beneficios de comercios, profesionales e instituciones en "Beneficios del Socio" y conocer a las entidades en "Instituciones Adheridas" desde Inicio.' },
    { id: 'ayuda', label: 'Soporte', icon: <Info size={14} />, isSoporte: true },
];

export const Chatbot: React.FC = () => {
    const [isOpen, setIsOpen] = useState(false);
    const [messages, setMessages] = useState<Message[]>([
        {
            id: 'welcome',
            text: '¡Hola! Soy SapucAI, el asistente de la Sociedad Rural del Norte de Corrientes. Podés preguntarme quiénes somos, qué ofrece la app, consultarme sobre el campo o pedir ayuda para aprender y traducir guaraní.',
            sender: 'bot',
            timestamp: new Date(),
        }
    ]);
    const [inputText, setInputText] = useState('');
    const [isLoading, setIsLoading] = useState(false);
    const [selectedImage, setSelectedImage] = useState<{ url: string, path: string } | null>(null);
    const [isUploadingImage, setIsUploadingImage] = useState(false);
    const [copiedMsgId, setCopiedMsgId] = useState<string | null>(null);
    const { token, user } = useAuth();
    const isAdminUser = user?.rol === 'ADMIN';
    const visibleOptions = isAdminUser
        ? PREDEFINED_OPTIONS.filter((option) => !option.isSoporte)
        : PREDEFINED_OPTIONS;

    // Posición persistida de la burbuja flotante con imán a bordes laterales
    const FAB_SIZE = 64;
    const EDGE_MARGIN = 16;
    const MIN_BOTTOM = 96;
    const TOP_SAFE_MARGIN = 76;
    const STORAGE_KEY = 'sapucai_fab_pos_v1';

    const clampBottom = (value: number) => {
        if (typeof window === 'undefined') return 112;
        const maxBottom = Math.max(MIN_BOTTOM, window.innerHeight - FAB_SIZE - TOP_SAFE_MARGIN);
        return Math.min(Math.max(value, MIN_BOTTOM), maxBottom);
    };

    const [fabPos, setFabPos] = useState<{ side: 'left' | 'right'; bottom: number }>(() => {
        try {
            const raw = localStorage.getItem(STORAGE_KEY);
            if (raw) {
                const parsed = JSON.parse(raw);
                if ((parsed?.side === 'left' || parsed?.side === 'right') && typeof parsed?.bottom === 'number') {
                    return { side: parsed.side, bottom: clampBottom(parsed.bottom) };
                }
            }
        } catch {
            // Ignorar storage bloqueado
        }
        return { side: 'right', bottom: 112 };
    });

    const [dragCoords, setDragCoords] = useState<{ x: number; y: number } | null>(null);
    const dragStateRef = useRef<{
        pointerId: number;
        startX: number;
        startY: number;
        originLeft: number;
        originTop: number;
        moved: boolean;
    } | null>(null);
    const suppressNextClickRef = useRef(false);

    useEffect(() => {
        const handleResize = () => {
            setFabPos((prev) => ({ ...prev, bottom: clampBottom(prev.bottom) }));
        };
        window.addEventListener('resize', handleResize);
        return () => window.removeEventListener('resize', handleResize);
    }, []);

    const handleFabPointerDown = (e: React.PointerEvent<HTMLButtonElement>) => {
        if (e.button !== 0 && e.pointerType === 'mouse') return;
        const rect = e.currentTarget.getBoundingClientRect();
        dragStateRef.current = {
            pointerId: e.pointerId,
            startX: e.clientX,
            startY: e.clientY,
            originLeft: rect.left,
            originTop: rect.top,
            moved: false,
        };
        try {
            e.currentTarget.setPointerCapture(e.pointerId);
        } catch {
            // Algunos WebViews antiguos no soportan setPointerCapture
        }
    };

    const handleFabPointerMove = (e: React.PointerEvent<HTMLButtonElement>) => {
        const st = dragStateRef.current;
        if (!st || st.pointerId !== e.pointerId) return;

        const dx = e.clientX - st.startX;
        const dy = e.clientY - st.startY;
        if (!st.moved && Math.hypot(dx, dy) < 8) return;

        st.moved = true;
        const maxX = Math.max(EDGE_MARGIN, window.innerWidth - FAB_SIZE - EDGE_MARGIN);
        const maxY = Math.max(TOP_SAFE_MARGIN, window.innerHeight - FAB_SIZE - MIN_BOTTOM);
        const nextX = Math.min(Math.max(st.originLeft + dx, EDGE_MARGIN), maxX);
        const nextY = Math.min(Math.max(st.originTop + dy, TOP_SAFE_MARGIN), maxY);
        setDragCoords({ x: nextX, y: nextY });
    };

    const finalizeFabDrag = (e: React.PointerEvent<HTMLButtonElement>) => {
        const st = dragStateRef.current;
        if (!st || st.pointerId !== e.pointerId) return;
        dragStateRef.current = null;
        try {
            if (e.currentTarget.hasPointerCapture(e.pointerId)) {
                e.currentTarget.releasePointerCapture(e.pointerId);
            }
        } catch {
            // Ignorar
        }

        if (!st.moved) {
            setDragCoords(null);
            return;
        }

        suppressNextClickRef.current = true;
        setTimeout(() => {
            suppressNextClickRef.current = false;
        }, 120);

        const maxX = Math.max(EDGE_MARGIN, window.innerWidth - FAB_SIZE - EDGE_MARGIN);
        const maxY = Math.max(TOP_SAFE_MARGIN, window.innerHeight - FAB_SIZE - MIN_BOTTOM);
        const finalX = Math.min(Math.max(st.originLeft + (e.clientX - st.startX), EDGE_MARGIN), maxX);
        const finalY = Math.min(Math.max(st.originTop + (e.clientY - st.startY), TOP_SAFE_MARGIN), maxY);

        const snappedSide: 'left' | 'right' =
            finalX + FAB_SIZE / 2 < window.innerWidth / 2 ? 'left' : 'right';
        const snappedBottom = clampBottom(window.innerHeight - finalY - FAB_SIZE);

        const nextPos = { side: snappedSide, bottom: snappedBottom };
        setFabPos(nextPos);
        setDragCoords(null);
        try {
            localStorage.setItem(STORAGE_KEY, JSON.stringify(nextPos));
        } catch {
            // Ignorar storage bloqueado
        }
    };

    const handleFabClick = () => {
        if (suppressNextClickRef.current) return;
        setIsOpen((prev) => !prev);
    };

    const messagesEndRef = useRef<HTMLDivElement>(null);
    const fileInputRef = useRef<HTMLInputElement>(null);

    const handleCopyMessage = async (id: string, text: string) => {
        try {
            if (navigator.clipboard?.writeText) {
                await navigator.clipboard.writeText(text);
            } else {
                const ta = document.createElement('textarea');
                ta.value = text;
                ta.style.position = 'fixed';
                ta.style.opacity = '0';
                document.body.appendChild(ta);
                ta.select();
                document.execCommand('copy');
                document.body.removeChild(ta);
            }
            setCopiedMsgId(id);
            setTimeout(() => setCopiedMsgId((prev) => (prev === id ? null : prev)), 2000);
        } catch {
            // Silencioso si el navegador bloquea el portapapeles
        }
    };

    const scrollToBottom = () => {
        messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    };

    useEffect(() => {
        if (isOpen) {
            setTimeout(scrollToBottom, 100);
        }
    }, [messages, isOpen]);

    const handleOptionClick = async (option: any) => {
        if (option.url) {
            window.open(option.url, '_blank');
            return;
        }
        
        if (option.isSoporte) {
            if (isAdminUser) return;
            const userMsg: Message = {
                id: Date.now().toString(),
                text: option.label,
                sender: 'user',
                timestamp: new Date(),
            };
            setMessages(prev => [...prev, userMsg]);
            setIsLoading(true);
            
            try {
                const apiUrl = import.meta.env.VITE_API_URL || 'https://backend.agentech.ar';
                const resp = await fetch(`${apiUrl}/api/chatbot/soporte`, {
                    method: 'POST',
                    headers: {
                        'Authorization': `Bearer ${token}`,
                        'Content-Type': 'application/json'
                    },
                    body: JSON.stringify({
                        dispositivo: navigator.userAgent,
                        version_app: '1.0.0'
                    })
                });
                
                if (!resp.ok) {
                    const data = await resp.json();
                    if (resp.status === 429) {
                         throw new Error('Demasiadas solicitudes. Intenta en un minuto');
                    }
                    throw new Error(data.detail || 'Error al enviar consulta');
                }
                
                const botMsg: Message = {
                    id: (Date.now() + 1).toString(),
                    text: 'Tu consulta fue enviada al soporte.',
                    sender: 'bot',
                    timestamp: new Date(),
                    actions: [{
                        type: 'whatsapp',
                        url: 'https://wa.me/5493794352784?text=' + encodeURIComponent('Hola, necesito soporte técnico en Sociedad Rural Del Norte.'),
                        label: 'Continuar por WhatsApp'
                    }]
                };
                setMessages(prev => [...prev, botMsg]);
            } catch (err: any) {
                const errorMsg: Message = {
                    id: (Date.now() + 1).toString(),
                    text: `No pudimos registrar tu consulta: ${err.message}. Escribinos directamente por WhatsApp al +54 9 3794 35-2784.`,
                    sender: 'bot',
                    timestamp: new Date(),
                };
                setMessages(prev => [...prev, errorMsg]);
            } finally {
                setIsLoading(false);
            }
            return;
        }
        
        if (option.response) {
            const userMsg: Message = {
                id: Date.now().toString(),
                text: option.label,
                sender: 'user',
                timestamp: new Date(),
            };
            setMessages(prev => [...prev, userMsg]);
            
            setTimeout(() => {
                const botMsg: Message = {
                    id: (Date.now() + 1).toString(),
                    text: option.response,
                    sender: 'bot',
                    timestamp: new Date(),
                };
                setMessages(prev => [...prev, botMsg]);
            }, 600);
        } else {
            handleSendMessage(option.query || option.label);
        }
    };

    const handleImageChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0];
        if (!file) return;

        if (file.size > 5 * 1024 * 1024) {
            alert('La imagen es demasiado grande (máx 5MB).');
            return;
        }

        setIsUploadingImage(true);
        try {
            const compressedFile = await compressImage(file, 1200, 1200, 0.80, 200);
            const formData = new FormData();
            formData.append('file', compressedFile);

            const apiUrl = import.meta.env.VITE_API_URL || 'https://backend.agentech.ar';
            const response = await fetch(`${apiUrl}/api/chat/upload-image`, {
                method: 'POST',
                headers: { 'Authorization': `Bearer ${token}` },
                body: formData
            });

            const data = await response.json();
            if (!response.ok) throw new Error(data.detail || 'Error en subida');

            setSelectedImage({ url: data.image_url, path: data.path });
        } catch (error: any) {
            console.error('Error en subida:', error);
            alert(`Error: ${error.message}`);
        } finally {
            setIsUploadingImage(false);
            if (fileInputRef.current) fileInputRef.current.value = '';
        }
    };

    const handleSendMessage = async (textToSend?: string) => {
        const text = textToSend || inputText;
        if ((!text.trim() && !selectedImage) || isLoading) return;

        const userMsg: Message = {
            id: Date.now().toString(),
            text: text,
            sender: 'user',
            timestamp: new Date(),
            image: selectedImage?.url
        };

        setMessages(prev => [...prev, userMsg]);
        if (!textToSend) setInputText('');
        const currentImage = selectedImage;
        setSelectedImage(null);
        setIsLoading(true);

        try {
            const apiUrl = import.meta.env.VITE_API_URL || 'https://backend.agentech.ar';
            const response = await fetch(`${apiUrl}/api/chat`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`
                },
                body: JSON.stringify({
                    message: text,
                    mode: 'Básico',
                    image_url: currentImage?.url
                })
            });

            const data = await response.json();
            if (!response.ok) throw new Error(data.detail || 'Error de conexión');

            const botMsg: Message = {
                id: (Date.now() + 1).toString(),
                text: data.response,
                sender: 'bot',
                timestamp: new Date(),
            };
            setMessages(prev => [...prev, botMsg]);
        } catch (error: any) {
            const errorMsg: Message = {
                id: (Date.now() + 1).toString(),
                text: error?.message || 'Lo siento, tuve un problema técnico. Reintentá en unos momentos.',
                sender: 'bot',
                timestamp: new Date(),
            };
            setMessages(prev => [...prev, errorMsg]);
        } finally {
            setIsLoading(false);
        }
    };

    return (
        <>
            {/* Ventana del Chat (posicionamiento inteligente y responsivo según lado de la burbuja) */}
            <div
                className={`fixed bottom-28 z-50 pointer-events-none flex flex-col ${
                    fabPos.side === 'left' ? 'left-4 sm:left-6 items-start' : 'right-4 sm:right-6 items-end'
                }`}
            >
                <div className="pointer-events-auto">
                    <AnimatePresence>
                        {isOpen && (
                            <motion.div
                                initial={{
                                    opacity: 0,
                                    y: 20,
                                    scale: 0.92,
                                    originX: fabPos.side === 'left' ? 0 : 1,
                                    originY: 1,
                                }}
                                animate={{ opacity: 1, y: 0, scale: 1 }}
                                exit={{ opacity: 0, y: 20, scale: 0.92 }}
                                className="mb-3 w-[360px] max-w-[calc(100vw-2rem)] h-[550px] max-h-[calc(100dvh-10rem)] bg-[#f4eedd] dark:bg-stone-900 rounded-[2.5rem] shadow-[0_20px_50px_rgba(36,91,49,0.18)] border border-stone-200/50 dark:border-stone-700/50 flex flex-col overflow-hidden"
                            >
                            {/* Header */}
                            <div className="bg-[#245b31] p-6 flex items-center justify-between text-white relative overflow-hidden">
                                {/* Ornamento botánico sutil en el fondo del header */}
                                <div className="absolute -top-4 -right-4 text-white/10 opacity-30 pointer-events-none rotate-12">
                                    <span className="material-symbols-outlined text-7xl select-none">eco</span>
                                </div>
                                
                                <div className="flex items-center gap-3 relative z-10">
                                    <div className="size-11 rounded-2xl bg-white/20 p-0.5 backdrop-blur-md border border-white/30 overflow-hidden shadow-inner">
                                        <img src={avatarImg} alt="SapucAI" loading="lazy" decoding="async" className="w-full h-full object-cover rounded-xl" />
                                    </div>
                                    <div>
                                        <h3 className="font-black text-xl tracking-tighter uppercase italic leading-none font-display">SapucAI</h3>
                                        <div className="flex items-center gap-1.5 mt-1">
                                            <span className="size-2 bg-emerald-400 rounded-full animate-pulse shadow-[0_0_10px_rgba(52,211,153,0.8)]" />
                                            <span className="text-[10px] font-black uppercase tracking-widest text-emerald-100/80">Experto Rural</span>
                                        </div>
                                    </div>
                                </div>
                                <button
                                    onClick={() => setIsOpen(false)}
                                    className="size-9 rounded-xl bg-white/10 flex items-center justify-center hover:bg-white/20 transition-all active:scale-90 relative z-10 border border-white/10"
                                >
                                    <X size={20} />
                                </button>
                            </div>

                            {/* Messages */}
                            <div className="flex-1 overflow-y-auto p-5 space-y-5 scroll-smooth custom-scrollbar">
                                {messages.map((msg) => (
                                    <motion.div
                                        key={msg.id}
                                        initial={{ opacity: 0, x: msg.sender === 'bot' ? -10 : 10, y: 5 }}
                                        animate={{ opacity: 1, x: 0, y: 0 }}
                                        className={`flex ${msg.sender === 'bot' ? 'justify-start' : 'justify-end'}`}
                                    >
                                        <div
                                            className={`max-w-[88%] p-4 rounded-[1.8rem] text-xs shadow-sm transition-all border ${msg.sender === 'bot'
                                                ? 'bg-white dark:bg-stone-800 text-stone-800 dark:text-stone-100 rounded-tl-none border-stone-200/60 dark:border-stone-700'
                                                : 'bg-[#245b31] text-white rounded-tr-none border-[#245b31]/10'
                                                }`}
                                        >
                                            {msg.image && (
                                                <div className="mb-3 rounded-2xl overflow-hidden border border-black/5 shadow-md">
                                                    <img src={msg.image} alt="Adjunto" className="w-full max-h-48 object-cover" />
                                                </div>
                                            )}
                                            <p className="leading-relaxed font-semibold whitespace-pre-wrap">{msg.text}</p>
                                            {msg.actions && msg.actions.length > 0 && (
                                                <div className="mt-3 flex flex-col gap-2">
                                                    {msg.actions.map((act, i) => (
                                                        <a 
                                                            key={i} 
                                                            href={act.url} 
                                                            target="_blank" 
                                                            rel="noopener noreferrer"
                                                            className="flex items-center justify-center gap-2 px-4 py-2 bg-[#25D366]/10 text-[#25D366] border border-[#25D366]/20 rounded-xl font-bold text-xs hover:bg-[#25D366] hover:text-white transition-all shadow-sm"
                                                        >
                                                            <span className="material-symbols-outlined text-[16px]">send_to_mobile</span>
                                                            {act.label}
                                                        </a>
                                                    ))}
                                                </div>
                                            )}
                                            <div className={`text-[8px] mt-2.5 font-black uppercase tracking-widest flex items-center justify-between gap-2 ${msg.sender === 'bot' ? 'text-stone-400' : 'text-emerald-100/60'}`}>
                                                <span className="flex items-center gap-1">
                                                    {msg.timestamp.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                                                    {msg.sender === 'user' && <span className="material-symbols-outlined text-[10px] leading-none">done_all</span>}
                                                </span>
                                                {msg.sender === 'bot' && msg.id !== 'welcome' && (
                                                    <button
                                                        type="button"
                                                        onClick={() => handleCopyMessage(msg.id, msg.text)}
                                                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-stone-100 dark:bg-stone-700/70 hover:bg-emerald-50 dark:hover:bg-emerald-900/40 text-stone-500 dark:text-stone-300 hover:text-emerald-700 dark:hover:text-emerald-300 transition-colors text-[9px] font-bold normal-case tracking-normal"
                                                        aria-label="Copiar respuesta"
                                                    >
                                                        {copiedMsgId === msg.id ? (
                                                            <>
                                                                <Check size={11} className="text-emerald-600" />
                                                                <span className="text-emerald-700 dark:text-emerald-300">Copiado</span>
                                                            </>
                                                        ) : (
                                                            <>
                                                                <Copy size={11} />
                                                                <span>Copiar</span>
                                                            </>
                                                        )}
                                                    </button>
                                                )}
                                            </div>
                                        </div>
                                    </motion.div>
                                ))}
                                {isLoading && (
                                    <div className="flex justify-start">
                                        <div className="bg-white dark:bg-stone-800 p-4 rounded-[1.5rem] rounded-tl-none border border-stone-200/60 dark:border-stone-700 shadow-sm flex items-center gap-3">
                                            <div className="flex gap-1">
                                                <motion.span animate={{ opacity: [0.3, 1, 0.3] }} transition={{ repeat: Infinity, duration: 1, delay: 0 }} className="size-1.5 bg-[#245b31] rounded-full" />
                                                <motion.span animate={{ opacity: [0.3, 1, 0.3] }} transition={{ repeat: Infinity, duration: 1, delay: 0.2 }} className="size-1.5 bg-[#245b31] rounded-full" />
                                                <motion.span animate={{ opacity: [0.3, 1, 0.3] }} transition={{ repeat: Infinity, duration: 1, delay: 0.4 }} className="size-1.5 bg-[#245b31] rounded-full" />
                                            </div>
                                            <span className="text-[9px] font-black uppercase tracking-widest text-stone-400">Analizando...</span>
                                        </div>
                                    </div>
                                )}
                                <div ref={messagesEndRef} />
                            </div>

                            {/* Tags / Quick Actions */}
                            <div className="px-4 py-3 border-t border-stone-200/40 dark:border-stone-700/40 bg-white/50 dark:bg-stone-800/50 backdrop-blur-sm overflow-x-auto scrollbar-hide">
                                <div className="flex gap-2">
                                    {visibleOptions.map((option) => (
                                        <button
                                            key={option.id}
                                            onClick={() => handleOptionClick(option)}
                                            className="whitespace-nowrap flex items-center gap-1.5 px-4 py-2 bg-white dark:bg-stone-900 hover:bg-[#245b31] text-stone-600 hover:text-white dark:text-stone-400 dark:hover:text-white rounded-full text-[10px] font-black uppercase tracking-tight transition-all border border-stone-200 dark:border-stone-700 hover:border-[#245b31] shadow-sm active:scale-95"
                                        >
                                            {option.icon}
                                            <span>{option.label}</span>
                                        </button>
                                    ))}
                                </div>
                            </div>

                            {/* Input Area */}
                            <div className="p-5 bg-white dark:bg-stone-800 border-t border-stone-200/50 dark:border-stone-700/50 shadow-[0_-5px_20px_rgba(0,0,0,0.02)]">
                                {selectedImage && (
                                    <div className="mb-4 relative inline-block">
                                        <motion.div 
                                            initial={{ scale: 0.8, opacity: 0 }}
                                            animate={{ scale: 1, opacity: 1 }}
                                            className="size-20 rounded-2xl overflow-hidden border-2 border-[#245b31] shadow-xl relative group"
                                        >
                                            <img src={selectedImage.url} alt="Preview" className="w-full h-full object-cover" />
                                            <div className="absolute inset-0 bg-black/20 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center">
                                                <button 
                                                    onClick={() => setSelectedImage(null)}
                                                    className="bg-red-500 text-white p-1.5 rounded-full shadow-lg transform hover:scale-110 transition-transform"
                                                >
                                                    <X size={12} />
                                                </button>
                                            </div>
                                        </motion.div>
                                    </div>
                                )}

                                <form 
                                    onSubmit={(e) => { e.preventDefault(); handleSendMessage(); }}
                                    className="flex items-center gap-2 bg-[#f4eedd]/50 dark:bg-stone-900 rounded-[1.5rem] px-4 py-2 border-2 border-transparent focus-within:border-[#245b31]/30 focus-within:bg-white transition-all shadow-inner"
                                >
                                    <button
                                        type="button"
                                        onClick={() => fileInputRef.current?.click()}
                                        className={`p-2 rounded-xl transition-all ${isUploadingImage ? 'animate-pulse text-[#245b31]' : 'text-stone-400 hover:text-[#245b31] hover:bg-[#245b31]/5'}`}
                                        title="Adjuntar imagen"
                                    >
                                        {isUploadingImage ? <Loader2 size={20} className="animate-spin" /> : <ImageIcon size={20} />}
                                    </button>
                                    <input
                                        type="file"
                                        ref={fileInputRef}
                                        onChange={handleImageChange}
                                        accept="image/*"
                                        className="hidden"
                                    />
                                    <input
                                        type="text"
                                        value={inputText}
                                        onChange={(e) => setInputText(e.target.value)}
                                        placeholder="Consultar experto rural..."
                                        className="flex-1 bg-transparent border-none focus:ring-0 text-[13px] py-2 text-stone-800 dark:text-stone-100 font-bold placeholder:text-stone-400 placeholder:font-medium tracking-tight"
                                    />
                                    <button
                                        type="submit"
                                        disabled={(!inputText.trim() && !selectedImage) || isLoading}
                                        className={`size-10 rounded-xl flex items-center justify-center transition-all ${
                                            (inputText.trim() || selectedImage) && !isLoading
                                                ? 'bg-[#245b31] text-white shadow-[0_5px_15px_rgba(36,91,49,0.3)] hover:scale-105 active:scale-95'
                                                : 'bg-stone-200 dark:bg-stone-700 text-stone-400 cursor-not-allowed'
                                        }`}
                                    >
                                        <Send size={18} />
                                    </button>
                                </form>
                                <div className="mt-3 flex items-center justify-center gap-1.5 opacity-40">
                                    <div className="h-[1px] w-4 bg-stone-300" />
                                    <span className="text-[8px] font-black uppercase tracking-[0.4em] text-stone-500 font-display italic">SapucAI Intelligence</span>
                                    <div className="h-[1px] w-4 bg-stone-300" />
                                </div>
                            </div>
                            </motion.div>
                        )}
                    </AnimatePresence>
                </div>
            </div>

            {/* Burbuja flotante arrastrable con imán a bordes laterales (se oculta al abrir el chat para no tapar el botón Enviar) */}
            <AnimatePresence>
                {!isOpen && (
                    <motion.button
                        key="sapucai-fab"
                        type="button"
                        initial={{ scale: 0.7, opacity: 0 }}
                        animate={{ scale: 1, opacity: 1 }}
                        exit={{ scale: 0.7, opacity: 0 }}
                        whileHover={dragCoords ? undefined : { scale: 1.05 }}
                        whileTap={dragCoords ? undefined : { scale: 0.95 }}
                        onPointerDown={handleFabPointerDown}
                        onPointerMove={handleFabPointerMove}
                        onPointerUp={finalizeFabDrag}
                        onPointerCancel={finalizeFabDrag}
                        onClick={handleFabClick}
                        aria-label="Abrir asistente SapucAI (arrastrable)"
                        title="SapucAI — Arrastrá para mover"
                        style={
                            dragCoords
                                ? {
                                      left: `${dragCoords.x}px`,
                                      top: `${dragCoords.y}px`,
                                      touchAction: 'none',
                                  }
                                : {
                                      bottom: `${fabPos.bottom}px`,
                                      ...(fabPos.side === 'left'
                                          ? { left: `${EDGE_MARGIN}px` }
                                          : { right: `${EDGE_MARGIN}px` }),
                                      touchAction: 'none',
                                  }
                        }
                        className={`fixed z-50 size-16 rounded-[1.8rem] shadow-2xl flex items-center justify-center border-4 select-none bg-[#245b31] border-white text-white ${
                            dragCoords
                                ? 'cursor-grabbing scale-105 shadow-[0_16px_36px_rgba(36,91,49,0.35)]'
                                : 'cursor-grab transition-[left,right,bottom] duration-300 ease-out'
                        }`}
                    >
                        <div className="w-full h-full relative p-0.5 pointer-events-none">
                            <img src={avatarImg} alt="SapucAI" draggable={false} loading="lazy" decoding="async" className="w-full h-full object-cover rounded-[1.4rem]" />
                            <div className="absolute -top-1 -right-1 bg-red-500 size-4 rounded-full border-2 border-white animate-bounce" />
                        </div>
                    </motion.button>
                )}
            </AnimatePresence>
        </>
    );
};
