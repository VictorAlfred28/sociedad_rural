export const MAX_IMAGES_PER_PUBLICACION = 5;
export const MAX_IMAGE_SIZE_MB = 5;
export const MAX_IMAGE_SIZE_BYTES = MAX_IMAGE_SIZE_MB * 1024 * 1024;
export const ALLOWED_IMAGE_MIME_TYPES = [
    'image/jpeg',
    'image/jpg',
    'image/png',
    'image/webp',
    'image/avif',
] as const;

export type TipoPublicacion = 'actividad' | 'servicio' | 'novedad';
export type EstadoPublicacion = 'borrador' | 'publicado' | 'oculto';
export type CarpetaMediaInstitucion = 'logo' | 'portada' | 'actividad' | 'servicio' | 'novedad';
export type TabInstitucion = 'informacion' | 'actividades' | 'servicios' | 'novedades' | 'contacto';

export interface InstitucionPerfilCompleto {
    id: string;
    denominacion: string;
    cuit?: string | null;
    tipo_institucion?: string | null;
    personeria_juridica?: string | null;
    domicilio_fisico: string;
    municipio?: string | null;
    barrio?: string | null;
    provincia?: string | null;
    telefono: string;
    whatsapp?: string | null;
    email: string;
    presidente_nombre: string;
    presidente_dni?: string | null;
    presidente_telefono?: string | null;
    cupo_empleados: number;
    logo_url?: string | null;
    imagen_portada_url?: string | null;
    sitio_web?: string | null;
    instagram_url?: string | null;
    facebook_url?: string | null;
    ubicacion_maps?: string | null;
    descripcion?: string | null;
    info_adicional?: string | null;
    estado?: string;
}

export interface PublicacionInstitucion {
    id: string;
    institucion_id: string;
    tipo: TipoPublicacion;
    titulo: string;
    descripcion: string;
    fecha_evento?: string | null;
    horario?: string | null;
    lugar?: string | null;
    info_adicional?: string | null;
    imagenes: string[];
    estado: EstadoPublicacion;
    motivo_moderacion?: string | null;
    created_at: string;
    updated_at?: string;
    institucion?: {
        id: string;
        denominacion: string;
        municipio?: string | null;
        tipo_institucion?: string | null;
        logo_url?: string | null;
    };
}

export interface PublicacionPayload {
    tipo?: TipoPublicacion;
    titulo: string;
    descripcion: string;
    fecha_evento?: string | null;
    horario?: string | null;
    lugar?: string | null;
    info_adicional?: string | null;
    imagenes: string[];
    estado: 'borrador' | 'publicado';
}

export const TAB_LABELS_INSTITUCION: { id: TabInstitucion; label: string; icon: string }[] = [
    { id: 'informacion', label: 'Información', icon: 'info' },
    { id: 'actividades', label: 'Actividades', icon: 'event' },
    { id: 'servicios', label: 'Servicios', icon: 'handyman' },
    { id: 'novedades', label: 'Novedades', icon: 'campaign' },
    { id: 'contacto', label: 'Contacto', icon: 'contact_phone' },
];
