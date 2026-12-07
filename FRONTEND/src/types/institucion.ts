export interface InstitucionDTO {
    denominacion: string;
    cuit?: string | null;
    tipo_institucion: string;
    personeria_juridica?: string;
    domicilio_fisico: string;
    municipio: string;
    barrio?: string;
    provincia?: string;
    telefono: string;
    email: string;
    presidente_nombre: string;
    presidente_dni?: string;
    presidente_telefono?: string;
    cupo_empleados?: number;
    sitio_web?: string;
    instagram_url?: string;
    facebook_url?: string;
    descripcion?: string;
    password?: string;
}

export interface CupoInstitucion {
    usados: number;
    maximo: number;
    disponibles: number;
}

export interface EmpleadoInstitucion {
    id: string;
    nombre_apellido: string;
    dni: string;
    email?: string;
    telefono?: string;
    estado: string;
    numero_socio?: string | null;
    tipo_vinculo?: string | null;
    es_empleado_institucion?: boolean;
    activo_empleado_institucion: boolean;
    fecha_vinculacion_institucion?: string | null;
}

export const TIPOS_INSTITUCION = [
    'Asociación Civil',
    'Cooperativa',
    'Fundación',
    'Club / Entidad Deportiva',
    'Sindicato / Gremio',
    'Entidad Educativa',
    'Organismo Público / Ente',
    'Cámara / Federación',
    'Otra',
] as const;

export const CARGOS_EMPLEADO_INSTITUCION = [
    'Empleado Institución',
    'Directivo / Comisión',
    'Secretario / Administrativo',
    'Tesorero',
    'Coordinador / Encargado',
    'Personal Operativo',
] as const;
