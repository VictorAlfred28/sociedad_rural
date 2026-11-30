import React, { useRef, useState } from 'react';
import { toast } from 'react-hot-toast';
import { compressImage } from '../../utils/compressImage';
import {
    ALLOWED_IMAGE_MIME_TYPES,
    CarpetaMediaInstitucion,
    MAX_IMAGES_PER_PUBLICACION,
    MAX_IMAGE_SIZE_BYTES,
    MAX_IMAGE_SIZE_MB,
} from '../../types/institucionContenido';
import { deleteInstitucionMedia, uploadInstitucionMedia } from '../../services/institucionContenidoApi';

interface ImageGalleryUploaderProps {
    token: string;
    carpeta: CarpetaMediaInstitucion;
    images: string[];
    onChange: (urls: string[]) => void;
    maxImages?: number;
    label?: string;
    helperText?: string;
}

export function ImageGalleryUploader({
    token,
    carpeta,
    images,
    onChange,
    maxImages = MAX_IMAGES_PER_PUBLICACION,
    label = 'Fotografías e imágenes',
    helperText,
}: ImageGalleryUploaderProps) {
    const inputRef = useRef<HTMLInputElement | null>(null);
    const [uploadingCount, setUploadingCount] = useState(0);
    const [progressText, setProgressText] = useState('');

    const remaining = Math.max(0, maxImages - images.length);
    const isSingle = maxImages === 1;

    const validateFile = (file: File): string | null => {
        const mimeOk = (ALLOWED_IMAGE_MIME_TYPES as readonly string[]).includes(file.type.toLowerCase());
        const ext = file.name.split('.').pop()?.toLowerCase() || '';
        const extOk = ['jpg', 'jpeg', 'png', 'webp', 'avif'].includes(ext);

        if (!mimeOk && !extOk) {
            return `"${file.name}": formato no permitido. Usá JPG, PNG, WebP o AVIF.`;
        }
        if (file.size > MAX_IMAGE_SIZE_BYTES) {
            return `"${file.name}" supera el límite de ${MAX_IMAGE_SIZE_MB} MB.`;
        }
        return null;
    };

    const handleFilesSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
        const fileList = e.target.files;
        if (!fileList || fileList.length === 0) return;

        const selected = Array.from(fileList);
        e.target.value = '';

        const toProcess = isSingle ? selected.slice(0, 1) : selected.slice(0, remaining);
        if (!isSingle && selected.length > remaining) {
            toast.error(`Solo podés agregar ${remaining} imagen(es) más (máximo ${maxImages} por publicación).`);
        }

        const validFiles: File[] = [];
        for (const f of toProcess) {
            const err = validateFile(f);
            if (err) {
                toast.error(err);
            } else {
                validFiles.push(f);
            }
        }
        if (validFiles.length === 0) return;

        setUploadingCount(validFiles.length);
        const uploadedUrls: string[] = [];

        for (let i = 0; i < validFiles.length; i++) {
            const origFile = validFiles[i];
            setProgressText(`Optimizando y subiendo imagen ${i + 1} de ${validFiles.length}...`);
            try {
                // Comprimir en cliente (excepto AVIF para preservarlo íntegro)
                const isAvif = origFile.type === 'image/avif' || origFile.name.toLowerCase().endsWith('.avif');
                const maxDim = carpeta === 'logo' ? 640 : 1600;
                const fileToSend = isAvif
                    ? origFile
                    : await compressImage(origFile, maxDim, maxDim, 0.84, 900);

                const res = await uploadInstitucionMedia(token, fileToSend, carpeta);
                uploadedUrls.push(res.url);
            } catch (err: any) {
                toast.error(err?.message || `No se pudo subir "${origFile.name}".`);
            }
        }

        setUploadingCount(0);
        setProgressText('');

        if (uploadedUrls.length > 0) {
            if (isSingle) {
                onChange([uploadedUrls[0]]);
            } else {
                onChange([...images, ...uploadedUrls].slice(0, maxImages));
            }
            toast.success(
                uploadedUrls.length === 1
                    ? 'Imagen cargada y optimizada correctamente.'
                    : `${uploadedUrls.length} imágenes cargadas correctamente.`
            );
        }
    };

    const handleRemoveImage = async (urlToRemove: string) => {
        onChange(images.filter((u) => u !== urlToRemove));
        // Best-effort cleanup para evitar huérfanos en Storage si fue recién subida
        try {
            await deleteInstitucionMedia(token, urlToRemove);
        } catch {
            // Si la imagen pertenecía a una versión guardada, el backend la limpiará al confirmar PUT
        }
    };

    return (
        <div className="space-y-2.5">
            <div className="flex items-center justify-between gap-2">
                <label className="text-xs font-bold text-stone-700 dark:text-stone-300">
                    {label} {!isSingle && <span className="text-stone-400">({images.length}/{maxImages})</span>}
                </label>
                <span className="text-[11px] text-stone-400">JPG, PNG, WebP · máx {MAX_IMAGE_SIZE_MB} MB</span>
            </div>

            {helperText && <p className="text-[11px] text-stone-500 dark:text-stone-400">{helperText}</p>}

            {/* Grilla de vistas previas */}
            {images.length > 0 && (
                <div className={isSingle ? 'flex items-center gap-3' : 'grid grid-cols-3 sm:grid-cols-5 gap-2.5'}>
                    {images.map((url, idx) => (
                        <div
                            key={url}
                            className={`relative group rounded-xl overflow-hidden border border-stone-200 dark:border-stone-700 bg-stone-100 dark:bg-stone-900 ${
                                isSingle
                                    ? carpeta === 'logo'
                                        ? 'w-24 h-24 shrink-0'
                                        : 'w-full h-36'
                                    : 'aspect-square'
                            }`}
                        >
                            <img
                                src={url}
                                alt={`Imagen ${idx + 1}`}
                                loading="lazy"
                                className="w-full h-full object-cover"
                            />
                            <button
                                type="button"
                                onClick={() => handleRemoveImage(url)}
                                className="absolute top-1.5 right-1.5 w-7 h-7 rounded-full bg-black/70 hover:bg-red-600 text-white flex items-center justify-center shadow-md transition-colors"
                                title="Quitar imagen"
                            >
                                <span className="material-symbols-outlined text-base">close</span>
                            </button>
                            {!isSingle && idx === 0 && (
                                <span className="absolute bottom-1 left-1 px-1.5 py-0.5 rounded bg-black/65 text-white text-[9px] font-bold uppercase">
                                    Principal
                                </span>
                            )}
                        </div>
                    ))}
                </div>
            )}

            {/* Indicador de progreso */}
            {uploadingCount > 0 && (
                <div className="p-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800/50 flex items-center gap-2.5 text-xs font-semibold text-emerald-800 dark:text-emerald-300">
                    <div className="w-4 h-4 border-2 border-emerald-600 border-t-transparent rounded-full animate-spin shrink-0" />
                    <span>{progressText || 'Subiendo imágenes...'}</span>
                </div>
            )}

            {/* Botón selector compatible con Android / Web */}
            {(isSingle || remaining > 0) && (
                <button
                    type="button"
                    disabled={uploadingCount > 0}
                    onClick={() => inputRef.current?.click()}
                    className="w-full py-3 px-4 rounded-xl border-2 border-dashed border-emerald-500/50 hover:border-emerald-600 bg-emerald-50/40 dark:bg-emerald-950/15 text-emerald-800 dark:text-emerald-300 text-xs font-bold flex items-center justify-center gap-2 transition-colors disabled:opacity-50"
                >
                    <span className="material-symbols-outlined text-lg">add_photo_alternate</span>
                    {isSingle
                        ? images.length > 0
                            ? 'Reemplazar imagen'
                            : 'Seleccionar imagen desde el dispositivo'
                        : images.length > 0
                        ? `Agregar más fotos (quedan ${remaining})`
                        : `Seleccionar fotografías (hasta ${maxImages})`}
                </button>
            )}

            <input
                ref={inputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp,image/avif"
                multiple={!isSingle}
                className="hidden"
                onChange={handleFilesSelected}
            />
        </div>
    );
}
