import { sanitizePhone } from './validations';

/** Detecta móviles y tablets para abrir WhatsApp App vs Web. */
export function isMobileOrTablet(): boolean {
  if (typeof navigator === 'undefined') return false;
  const ua = navigator.userAgent || navigator.vendor || '';
  return /android|iphone|ipad|ipod|webos|blackberry|iemobile|opera mini|mobile|tablet/i.test(ua);
}

/**
 * Normaliza un número argentino al formato internacional exigido por WhatsApp:
 * `549XXXXXXXXXX` (ej: `3795-007104` -> `5493795007104`).
 */
export function normalizeWhatsAppAr(raw?: string | null): string | null {
  if (!raw) return null;
  let digits = sanitizePhone(String(raw));
  if (!digits) return null;

  // Quitar 0 inicial de larga distancia nacional (ej: 03794123456 -> 3794123456)
  if (digits.length === 11 && digits.startsWith('0')) {
    digits = digits.slice(1);
  }
  // Quitar prefijo móvil "15" tras característica de 3 o 4 dígitos
  if (digits.length === 12 && !digits.startsWith('54')) {
    const idx15 = digits.indexOf('15', 2);
    if (idx15 >= 2 && idx15 <= 4) {
      digits = digits.slice(0, idx15) + digits.slice(idx15 + 2);
    }
  }

  if (digits.length === 10) {
    return `549${digits}`;
  }
  if (digits.length === 12 && digits.startsWith('54') && !digits.startsWith('549')) {
    return `549${digits.slice(2)}`;
  }
  if (digits.length < 8) {
    return null;
  }
  return digits;
}

/** Normaliza teléfono para wa.me / web.whatsapp.com (compatibilidad con Profesionales). */
export function normalizeWhatsAppPhone(phone: string): string | null {
  return normalizeWhatsAppAr(phone);
}

/** URL de WhatsApp según dispositivo (App en móvil/Android, WhatsApp Web en desktop). */
export function getWhatsAppUrl(phone: string, message?: string): string | null {
  const digits = normalizeWhatsAppPhone(phone);
  if (!digits) return null;

  const base = isMobileOrTablet()
    ? `https://wa.me/${digits}`
    : `https://web.whatsapp.com/send?phone=${digits}`;

  if (!message || !message.trim()) return base;
  const sep = base.includes('?') ? '&' : '?';
  return `${base}${sep}text=${encodeURIComponent(message.trim())}`;
}

/** Abre WhatsApp App en móvil o WhatsApp Web en desktop. */
export function openWhatsAppSmart(phone: string, message?: string): boolean {
  const url = getWhatsAppUrl(phone, message);
  if (!url) return false;
  window.open(url, '_blank', 'noopener,noreferrer');
  return true;
}

export function buildComercioWhatsAppMessage(nombreComercio?: string | null): string {
  const nombre = (nombreComercio || 'el comercio').trim();
  return `Hola ${nombre}! Soy socio de la Sociedad Rural del Norte de Corrientes y quería hacerte una consulta.`;
}

export function buildOfertaWhatsAppMessage(
  nombreComercio?: string | null,
  tituloOferta?: string | null,
  isVencida = false
): string {
  const nombre = (nombreComercio || 'el comercio').trim();
  const titulo = (tituloOferta || 'una promoción').trim();
  if (isVencida) {
    return `Hola ${nombre}! Vi "${titulo}" en la app de la Sociedad Rural del Norte de Corrientes y quería consultar si sigue vigente o el precio actual para socios.`;
  }
  return `Hola ${nombre}! Soy socio de la Sociedad Rural del Norte de Corrientes y te escribo desde la app para consultar por "${titulo}" (precio y disponibilidad).`;
}

export function buildWhatsAppUrl(rawNumber?: string | null, message?: string): string | null {
  if (!rawNumber) return null;
  return getWhatsAppUrl(rawNumber, message);
}

export function openWhatsAppChat(rawNumber?: string | null, message?: string): boolean {
  if (!rawNumber) return false;
  return openWhatsAppSmart(rawNumber, message);
}
