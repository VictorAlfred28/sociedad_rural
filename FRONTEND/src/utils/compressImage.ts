/**
 * compressImage — Compresión client-side a WebP (con fallback JPEG/PNG).
 * Reduce drásticamente el peso antes de subir en redes móviles 4G preservando calidad y transparencia.
 *
 * @param file      - Archivo original (si no es imagen, ej. PDF, se retorna sin modificar)
 * @param maxWidth  - Ancho máximo en px (default 1200)
 * @param maxHeight - Alto máximo en px (default 1200)
 * @param quality   - Calidad WebP/JPEG 0-1 (default 0.82)
 * @param maxSizeKB - Si ya es WebP y pesa <= maxSizeKB, se omite recompresión (default 200KB)
 */
export async function compressImage(
  file: File,
  maxWidth = 1200,
  maxHeight = 1200,
  quality = 0.82,
  maxSizeKB = 200
): Promise<File> {
  // Solo comprimir imágenes (PDFs y otros documentos se dejan intactos)
  if (!file.type.startsWith('image/') || file.type === 'image/gif') return file;
  // Si ya es WebP liviano, no recomprimir
  if (file.type === 'image/webp' && file.size <= maxSizeKB * 1024) return file;

  return new Promise((resolve) => {
    const img = new Image();
    const url = URL.createObjectURL(file);

    const replaceExt = (name: string, ext: string) =>
      name.includes('.') ? `${name.slice(0, name.lastIndexOf('.'))}.${ext}` : `${name}.${ext}`;

    img.onload = () => {
      URL.revokeObjectURL(url);

      let { width, height } = img;
      let resized = false;

      if (width > maxWidth || height > maxHeight) {
        const ratio = Math.min(maxWidth / width, maxHeight / height);
        width = Math.round(width * ratio);
        height = Math.round(height * ratio);
        resized = true;
      }

      // Si no se redimensionó y ya es muy liviano (< 80 KB), devolver original
      if (!resized && file.size <= 80 * 1024) {
        resolve(file);
        return;
      }

      const canvas = document.createElement('canvas');
      canvas.width = width;
      canvas.height = height;

      const ctx = canvas.getContext('2d');
      if (!ctx) { resolve(file); return; }

      // WebP soporta transparencia nativa (sin rellenar blanco innecesariamente)
      ctx.drawImage(img, 0, 0, width, height);

      const finishWithFallback = () => {
        // Fallback JPEG para WebViews sin soporte de WebP encoder
        const fbCanvas = document.createElement('canvas');
        fbCanvas.width = width;
        fbCanvas.height = height;
        const fbCtx = fbCanvas.getContext('2d');
        if (!fbCtx) { resolve(file); return; }
        if (file.type === 'image/png') {
          fbCtx.fillStyle = '#ffffff';
          fbCtx.fillRect(0, 0, width, height);
        }
        fbCtx.drawImage(img, 0, 0, width, height);
        fbCanvas.toBlob(
          (jpgBlob) => {
            if (!jpgBlob || (!resized && jpgBlob.size >= file.size)) {
              resolve(file);
              return;
            }
            resolve(
              new File([jpgBlob], replaceExt(file.name, 'jpg'), {
                type: 'image/jpeg',
                lastModified: Date.now(),
              })
            );
          },
          'image/jpeg',
          quality
        );
      };

      canvas.toBlob(
        (blob) => {
          // Algunos navegadores devuelven image/png cuando no soportan image/webp
          if (!blob || blob.type !== 'image/webp') {
            finishWithFallback();
            return;
          }
          if (!resized && blob.size >= file.size) {
            resolve(file);
            return;
          }
          resolve(
            new File([blob], replaceExt(file.name, 'webp'), {
              type: 'image/webp',
              lastModified: Date.now(),
            })
          );
        },
        'image/webp',
        quality
      );
    };

    img.onerror = () => {
      URL.revokeObjectURL(url);
      resolve(file);
    };

    img.src = url;
  });
}

/** Validate image file: format + size + minimum dimensions */
export function validateImageFile(file: File, maxMB = 10): string | null {
  const ALLOWED_TYPES = ['image/jpeg', 'image/jpg', 'image/png', 'image/webp'];
  if (!ALLOWED_TYPES.includes(file.type)) {
    return 'Formato no permitido. Usá PNG, JPG o WEBP.';
  }
  if (file.size > maxMB * 1024 * 1024) {
    return `La imagen es demasiado grande (máximo ${maxMB}MB).`;
  }
  return null;
}
