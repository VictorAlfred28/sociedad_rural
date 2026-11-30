import {
    CarpetaMediaInstitucion,
    EstadoPublicacion,
    InstitucionPerfilCompleto,
    PublicacionInstitucion,
    PublicacionPayload,
    TipoPublicacion,
} from '../types/institucionContenido';

const API = import.meta.env.VITE_API_URL || 'https://backend.agentech.ar';

async function parseResponse<T>(resp: Response): Promise<T> {
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
        const detail = Array.isArray(data?.detail)
            ? data.detail.map((d: any) => d.msg || d).join(' · ')
            : data?.detail;
        throw new Error(detail || 'Error al procesar la solicitud.');
    }
    return data as T;
}

export async function fetchMiInstitucionPerfil(token: string) {
    const resp = await fetch(`${API}/api/mi-institucion/perfil`, {
        headers: { Authorization: `Bearer ${token}` },
    });
    return parseResponse<{
        institucion: InstitucionPerfilCompleto;
        cupo: { usados: number; maximo: number; disponibles: number };
        conteos: Record<string, number>;
    }>(resp);
}

export async function updateMiInstitucionInformacion(
    token: string,
    payload: Partial<InstitucionPerfilCompleto>
) {
    const resp = await fetch(`${API}/api/mi-institucion/informacion`, {
        method: 'PUT',
        headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(payload),
    });
    return parseResponse<{ message: string; institucion: InstitucionPerfilCompleto }>(resp);
}

export async function updateMiInstitucionContacto(
    token: string,
    payload: Partial<InstitucionPerfilCompleto>
) {
    const resp = await fetch(`${API}/api/mi-institucion/contacto`, {
        method: 'PUT',
        headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(payload),
    });
    return parseResponse<{ message: string; institucion: InstitucionPerfilCompleto }>(resp);
}

export async function uploadInstitucionMedia(
    token: string,
    file: File,
    carpeta: CarpetaMediaInstitucion
) {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('carpeta', carpeta);

    const resp = await fetch(`${API}/api/mi-institucion/media`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        body: formData,
    });
    return parseResponse<{
        url: string;
        path: string;
        size_bytes: number;
        width: number;
        height: number;
    }>(resp);
}

export async function deleteInstitucionMedia(token: string, url: string) {
    const resp = await fetch(`${API}/api/mi-institucion/media`, {
        method: 'DELETE',
        headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ url }),
    });
    return parseResponse<{ status: string; eliminados: number }>(resp);
}

export async function fetchMisPublicaciones(
    token: string,
    tipo?: TipoPublicacion,
    estado?: EstadoPublicacion
) {
    const params = new URLSearchParams();
    if (tipo) params.set('tipo', tipo);
    if (estado) params.set('estado', estado);
    const qs = params.toString() ? `?${params.toString()}` : '';

    const resp = await fetch(`${API}/api/mi-institucion/publicaciones${qs}`, {
        headers: { Authorization: `Bearer ${token}` },
    });
    return parseResponse<{ publicaciones: PublicacionInstitucion[] }>(resp);
}

export async function createMiPublicacion(token: string, payload: PublicacionPayload) {
    const resp = await fetch(`${API}/api/mi-institucion/publicaciones`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(payload),
    });
    return parseResponse<{ message: string; publicacion: PublicacionInstitucion }>(resp);
}

export async function updateMiPublicacion(
    token: string,
    pubId: string,
    payload: Partial<PublicacionPayload>
) {
    const resp = await fetch(`${API}/api/mi-institucion/publicaciones/${pubId}`, {
        method: 'PUT',
        headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(payload),
    });
    return parseResponse<{ message: string; publicacion: PublicacionInstitucion }>(resp);
}

export async function deleteMiPublicacion(token: string, pubId: string) {
    const resp = await fetch(`${API}/api/mi-institucion/publicaciones/${pubId}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${token}` },
    });
    return parseResponse<{ status: string; message: string }>(resp);
}

export async function fetchDirectorioInstituciones(filters?: {
    municipio?: string;
    tipo_institucion?: string;
}) {
    const params = new URLSearchParams();
    if (filters?.municipio) params.set('municipio', filters.municipio);
    if (filters?.tipo_institucion) params.set('tipo_institucion', filters.tipo_institucion);
    const qs = params.toString() ? `?${params.toString()}` : '';
    const resp = await fetch(`${API}/api/instituciones${qs}`);
    return parseResponse<{ instituciones: InstitucionPerfilCompleto[] }>(resp);
}

export async function fetchPublicacionesPublicasInstituciones(filters?: {
    tipo?: TipoPublicacion;
    municipio?: string;
    limit?: number;
}) {
    const params = new URLSearchParams();
    if (filters?.tipo) params.set('tipo', filters.tipo);
    if (filters?.municipio) params.set('municipio', filters.municipio);
    if (filters?.limit) params.set('limit', String(filters.limit));
    const qs = params.toString() ? `?${params.toString()}` : '';
    const resp = await fetch(`${API}/api/instituciones/publicaciones${qs}`);
    return parseResponse<{ publicaciones: PublicacionInstitucion[] }>(resp);
}

export async function fetchPublicacionPublicaDetalle(pubId: string) {
    const resp = await fetch(`${API}/api/instituciones/publicaciones/${pubId}`);
    return parseResponse<{ publicacion: PublicacionInstitucion }>(resp);
}

export async function fetchInstitucionPerfilPublico(institucionId: string) {
    const resp = await fetch(`${API}/api/instituciones/${institucionId}/perfil`);
    return parseResponse<{
        institucion: InstitucionPerfilCompleto;
        actividades: PublicacionInstitucion[];
        servicios: PublicacionInstitucion[];
        novedades: PublicacionInstitucion[];
    }>(resp);
}

export async function fetchAdminInstitucionPublicaciones(
    token: string,
    filters?: { institucion_id?: string; tipo?: string; estado?: string }
) {
    const params = new URLSearchParams();
    if (filters?.institucion_id) params.set('institucion_id', filters.institucion_id);
    if (filters?.tipo && filters.tipo !== 'todas') params.set('tipo', filters.tipo);
    if (filters?.estado && filters.estado !== 'todos') params.set('estado', filters.estado);
    const qs = params.toString() ? `?${params.toString()}` : '';

    const resp = await fetch(`${API}/api/admin/instituciones/publicaciones${qs}`, {
        headers: { Authorization: `Bearer ${token}` },
    });
    return parseResponse<{ publicaciones: PublicacionInstitucion[] }>(resp);
}

export async function adminModerarPublicacion(
    token: string,
    pubId: string,
    estado: EstadoPublicacion,
    motivo_moderacion?: string
) {
    const resp = await fetch(`${API}/api/admin/instituciones/publicaciones/${pubId}/moderacion`, {
        method: 'PATCH',
        headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ estado, motivo_moderacion }),
    });
    return parseResponse<{ status: string; message: string; publicacion: PublicacionInstitucion }>(resp);
}

export async function adminEliminarPublicacion(token: string, pubId: string) {
    const resp = await fetch(`${API}/api/admin/instituciones/publicaciones/${pubId}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${token}` },
    });
    return parseResponse<{ status: string; message: string }>(resp);
}
