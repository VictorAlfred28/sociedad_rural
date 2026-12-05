import logging
import os
import re
import secrets
import traceback
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import uuid4

import requests

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    status,
)

from core.config import (
    DEBUG_AUTH,
    ENV,
    ESTADOS_ACTIVOS,
    ESTADOS_BLOQUEANTES,
    IS_DEV,
    MSG_TITULAR_RESTRINGIDO,
    SUPABASE_ANON_KEY,
    SUPABASE_URL,
)
from core.database import supabase, supabase_anon
from core.logging_utils import log_debug, log_secure
from core.rate_limit import limiter
from core.security import get_current_user, get_user_role_names, is_root_admin
from core.validators import (
    normalize_social_url,
    normalize_whatsapp_number,
    normalize_whatsapp_url,
    sanitizar_y_validar_telefono,
    slugify,
)
from schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    RefreshSessionRequest,
    RegisterRequest,
)
from schemas.comercio import ComercioDTO
from services.audit_service import registrar_auditoria
from services.email_service import (
    _html_aprobacion,
    _html_verificacion,
    enviar_email_html,
)
from services.inscripcion_service import (
    enviar_aviso_inscripcion_whatsapp,
    obtener_info_inscripcion,
    obtener_monto_inscripcion,
    subir_comprobante_inscripcion,
)
from services.push_service import notificar_admins_nuevo_registro

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Autenticación"])


# 2.5 ENDPOINT CHECK EMAIL — Verificación en tiempo real
@router.get("/api/check-email")
@limiter.limit("10/minute")
def check_email(email: str, type: str = "socio", request: Request = None):
    """
    Verifica si un email ya existe en el sistema.
    Usado por el frontend para validación en tiempo real (onBlur).
    
    Query params:
      - email: dirección de correo a verificar
      - type: 'socio' | 'comercio' (para mensajes diferenciados, misma tabla)
    
    Response: { "exists": bool }
    """
    try:
        result = supabase.table("profiles").select("id").eq("email", email.lower().strip()).execute()
        return {"exists": bool(result.data)}
    except Exception as e:
        logger.error(f"[check-email] Error: {e}")
        # En caso de error, retornamos exists=False para no bloquear el registro
        return {"exists": False}


# 3. ENDPOINT REGISTER (Integrado con Supabase Auth y Public Profiles)
@router.post("/api/register", status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
async def register(
    request: Request, background_tasks: BackgroundTasks
):
    logger.info(">>> INICIO REGISTER")
    try:
        content_type = request.headers.get("content-type", "")
        logger.info(f"Content-Type: {content_type}")
        socio_dict = {}
        constancia_file = None
        user_id = None
        
        if "multipart/form-data" in content_type:
            form = await request.form()
            # extract fields
            socio_dict = {
                "nombre_apellido": form.get("nombre_apellido"),
                "dni_cuit": form.get("dni_cuit"),
                "email": form.get("email"),
                "telefono": form.get("telefono"),
                "rol": form.get("rol"),
                "municipio": form.get("municipio"),
                "provincia": form.get("provincia"),
                "direccion": form.get("direccion"),
                "barrio": form.get("barrio"),
                "es_profesional": False,  # SIEMPRE False en registro público. Solo Gestión Integral puede marcar profesionales.
                "password": form.get("password"),
                "isStudent": str(form.get("isStudent", "")).lower() == "true",
            }
            # Remove None values
            socio_dict = {k: v for k, v in socio_dict.items() if v is not None}
            
            # File
            if "studentCertificate" in form:
                upload_file = form["studentCertificate"]
                if hasattr(upload_file, "filename") and upload_file.filename:
                    # Validar MIME
                    if upload_file.content_type not in ["image/png", "image/jpeg", "image/jpg", "application/pdf"]:
                        raise HTTPException(400, "Formato no permitido. Use PNG, JPG o PDF.")
                    
                    file_bytes = await upload_file.read()
                    if len(file_bytes) > 5 * 1024 * 1024:
                        raise HTTPException(400, "El archivo supera los 5MB permitidos.")
                    
                    constancia_file = {
                        "filename": upload_file.filename,
                        "content_type": upload_file.content_type,
                        "bytes": file_bytes
                    }
        else:
            body = await request.json()
            socio_dict = body
            
        try:
            socio = RegisterRequest(**socio_dict)
            log_secure("Payload validado", socio.dict(exclude={'password', 'studentCertificate'}))
        except Exception as e:
            logger.error(f"Error validando RegisterRequest")
            raise HTTPException(400, "Error en los datos enviados.")

        rol_asignado = (socio.rol or "SOCIO").upper().strip()

        if rol_asignado == "INSTITUCION":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "No tenés permisos para crear una cuenta de tipo Institución desde el registro público. "
                    "Solo un administrador autorizado puede darla de alta."
                ),
            )

        if rol_asignado not in ("SOCIO", "COMERCIO"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tipo de cuenta no permitido en el registro público. Solo se permite SOCIO o COMERCIO.",
            )

        if rol_asignado == "SOCIO" and socio.isStudent and not socio.studentCertificate and not constancia_file:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Para completar el registro como estudiante, es obligatorio adjuntar la constancia de alumno regular vigente."
            )

        if rol_asignado == "SOCIO":
            if not re.match(r'^\d{8}$', str(socio.dni_cuit)):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="El DNI debe contener exactamente 8 números"
                )

        # --- 1. Validaciones previas de duplicados en profiles ---
        try:
            log_secure("Verificando duplicados", {"email": socio.email, "dni": socio.dni_cuit})
            
            # Verificamos email
            existing_email = supabase.table("profiles").select("id").eq("email", socio.email).execute()
            if existing_email.data:
                logger.warning(f"Email ya registrado en profiles")
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="El correo ya se encuentra registrado"
                )
            
            # Verificamos DNI
            existing_dni = supabase.table("profiles").select("id").eq("dni", socio.dni_cuit).execute()
            if existing_dni.data:
                logger.warning(f"DNI/CUIT ya registrado en profiles")
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="El DNI o CUIT ya se encuentra registrado"
                )
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error en validación de duplicados")
            # Continuamos si es un error de red o similar, pero ya advertimos el fallo

        # 3.B: Crear usuario en Supabase Auth con manejo de huérfanos
        user_password = socio.password if socio.password else "SRNC2026!"
        default_passwords_list = ["comercio1234", "socio1234", "socio123", "SRNC2026!"]

        user_password_was_set = (
            socio.password is not None
            and len(socio.password) >= 8
            and (socio.password not in default_passwords_list)
        )

        user_id = None
        try:
            log_secure("Intentando create_user en Supabase Auth", {"email": socio.email})
            auth_response = supabase.auth.admin.create_user({
                "email": socio.email, 
                "password": user_password, 
                "email_confirm": True,
                "user_metadata": {
                    "nombre_apellido": socio.nombre_apellido,
                    "rol": rol_asignado
                }
            })
            user_id = auth_response.user.id
            logger.info(f"Usuario creado exitosamente en Auth.")
        except Exception as e:
            err_msg = str(e).lower()
            logger.warning(f"Fallo inicial en create_user")
            
            # Si el usuario ya existe en Auth (422), verificamos si es un huérfano (sin perfil)
            if "already registered" in err_msg or "already exists" in err_msg or "422" in err_msg:
                logger.info("Detectado usuario existente en Auth. Verificando huérfano...")
                
                try:
                    # 1. ¿Tiene perfil ya? (Doble verificación para evitar condiciones de carrera)
                    check_p = supabase.table("profiles").select("id").eq("email", socio.email).execute()
                    if check_p.data:
                        logger.warning(f"Confirmado: El email ya tiene un perfil completo.")
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Ya existe una cuenta con este correo electrónico."
                        )

                    # 2. Si no tiene perfil, buscamos el ID en Auth para limpiarlo
                    user_lookup = supabase.rpc("get_user_id_by_email", {"p_email": socio.email}).execute()
                    existing_uid = user_lookup.data
                    
                    if existing_uid:
                        log_secure("Limpiando huérfano", {"id": existing_uid})
                        supabase.auth.admin.delete_user(existing_uid)
                        
                        # 3. Reintentamos creación
                        auth_response = supabase.auth.admin.create_user({
                            "email": socio.email, 
                            "password": user_password, 
                            "email_confirm": True,
                            "user_metadata": {
                                "nombre_apellido": socio.nombre_apellido,
                                "rol": rol_asignado
                            }
                        })
                        user_id = auth_response.user.id
                    else:
                        logger.error("Auth dice que existe pero no pudimos obtener el ID.")
                        raise e
                except HTTPException:
                    raise
                except Exception as clean_err:
                    logger.error(f"Error crítico al procesar usuario existente/huérfano")
                    raise e
            else:
                raise e

        # ── Subida constancia estudiante ─────────────────────────────
        constancia_url = None
        if socio.isStudent:
            if constancia_file:
                try:
                    bucket_name = "constancias-estudiantes"
                    try:
                        supabase.storage.create_bucket(bucket_name, public=True)
                    except Exception:
                        pass
                    
                    from services.image_optimizer import optimizar_imagen_para_storage

                    opt_bytes, ext, opt_mime = optimizar_imagen_para_storage(
                        constancia_file["bytes"],
                        filename=constancia_file["filename"],
                        content_type=constancia_file["content_type"],
                        max_dim=1600,
                        quality=82,
                    )
                    if ext not in ["pdf", "png", "jpg", "jpeg", "webp"]:
                        ext = "pdf" if "pdf" in opt_mime else "png"

                    filename = f"{user_id}_constancia_{uuid4().hex[:6]}.{ext}"
                    supabase.storage.from_(bucket_name).upload(
                        file=opt_bytes,
                        path=filename,
                        file_options={"content-type": opt_mime},
                    )
                    constancia_url = supabase.storage.from_(bucket_name).get_public_url(filename)
                except Exception as e:
                    logger.error(f"Error uploading student certificate")
            elif socio.studentCertificate:
                try:
                    import base64

                    bucket_name = "constancias-estudiantes"
                    try:
                        supabase.storage.create_bucket(bucket_name, public=True)
                    except Exception:
                        pass

                    header, encoded = socio.studentCertificate.split(",", 1)
                    file_bytes = base64.b64decode(encoded)

                    ext = "pdf" if "pdf" in header.lower() else "png"
                    filename = f"{user_id}_constancia_{uuid4().hex[:6]}.{ext}"

                    content_type = (
                        "application/pdf" if ext == "pdf" else "image/png"
                    )

                    supabase.storage.from_(bucket_name).upload(
                        file=file_bytes,
                        path=filename,
                        file_options={"content-type": content_type},
                    )

                    constancia_url = (
                        supabase.storage.from_(bucket_name).get_public_url(filename)
                    )

                except Exception as e:
                    logger.error(f"Error uploading student certificate")

        # 3.C: Insertar en profiles
        estado_asignado = "PENDIENTE"
        profile_data = {
            "id": user_id,
            "nombre_apellido": socio.nombre_apellido,
            "dni": socio.dni_cuit,
            "email": socio.email,
            "telefono": socio.telefono,
            "rol": rol_asignado,
            "estado": estado_asignado,
            "municipio": socio.municipio,
            "provincia": socio.provincia,
            "direccion": socio.direccion,
            "rubro": socio.rubro,
            "barrio": socio.barrio,
            "es_profesional": False,  # SIEMPRE False en registro público. Solo admins pueden asignar este flag.
            "password_changed": user_password_was_set,
            "es_estudiante": socio.isStudent,
            "constancia_estudiante_url": constancia_url,
            "email_verificado": False,
            "email_verificacion_token": secrets.token_urlsafe(32),
            "email_verificacion_expira": (
                datetime.now() + timedelta(hours=48)
            ).isoformat(),
            # SEGURIDAD: El registro público NUNCA puede crear usuarios profesionales.
            # Los profesionales SOLO son dados de alta desde el panel de Gestión Integral.
            "registration_source": "public",
        }

        # ── Insert + rollback ───────────────────────────────────────
        try:
            log_secure("Insertando en 'profiles'", profile_data)
            supabase.table("profiles").insert(profile_data).execute()

            if rol_asignado == "COMERCIO":
                commerce_data = {
                    "id": user_id,
                    "nombre_comercio": socio.nombre_apellido,
                    "cuit": socio.dni_cuit,
                    "rubro": socio.rubro,
                    "direccion": socio.direccion,
                    "barrio": socio.barrio,
                }
                log_secure("Insertando en 'comercios'", commerce_data)
                supabase.table("comercios").insert(commerce_data).execute()

        except Exception as profile_err:
            logger.error(f"FALLA EN INSERT")
            try:
                log_secure("Rollback: eliminando user_id", {"user_id": user_id})
                supabase.auth.admin.delete_user(user_id)
            except Exception as e:
                logger.error(f"Error crítico en rollback")
            raise profile_err

        # ── Auditoría ───────────────────────────────────────────────
        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=user_id,
            email_usuario=socio.email,
            rol_usuario=rol_asignado,
            accion="CREATE",
            tabla="profiles",
            registro_id=user_id,
            datos_anteriores=None,
            datos_nuevos=profile_data,
            modulo="Registro Cuentas",
            request=request,
        )

        # ── Notificación admin ──────────────────────────────────────
        background_tasks.add_task(
            notificar_admins_nuevo_registro,
            nombre=socio.nombre_apellido,
            tipo_usuario=rol_asignado,
        )

        # ── Email verificación + WhatsApp aviso de inscripción ──────
        background_tasks.add_task(
            _enviar_email_verificacion_bg,
            email=socio.email,
            nombre=socio.nombre_apellido,
            token=profile_data["email_verificacion_token"],
        )
        tipo_label = "Estudiante" if socio.isStudent else ("Comercio" if rol_asignado == "COMERCIO" else "Socio")
        background_tasks.add_task(
            enviar_aviso_inscripcion_whatsapp,
            socio.telefono,
            socio.nombre_apellido,
            tipo_label,
        )

        # Filtrar campos sensibles del response (tokens, estado interno)
        safe_profile = {
            "id": profile_data.get("id"),
            "nombre_apellido": profile_data.get("nombre_apellido"),
            "email": profile_data.get("email"),
            "rol": profile_data.get("rol"),
            "estado": profile_data.get("estado"),
        }

        response_data = {
            "message": f"{rol_asignado.capitalize()} registrado correctamente.",
            "socio": safe_profile,
        }

        # NOTA: Eliminado auto-login para forzar verificación de email y aprobación administrativa
        return response_data

    except HTTPException as he:
        raise he
    except Exception as e:
        err_msg = str(e).lower()
        logger.error(f"EXCEPCIÓN CRÍTICA EN REGISTER: {e}", exc_info=True)

        if (
            "user already registered" in err_msg
            or ("already exists" in err_msg and "email" in err_msg)
            or ("duplicate key value" in err_msg and "profiles_email_key" in err_msg)
        ):
            friendly_detail = "El correo electrónico ya se encuentra registrado."

        elif "duplicate key value" in err_msg and ("profiles_dni_key" in err_msg or "dni" in err_msg):
            friendly_detail = "El DNI/Documento ya está asociado a otra cuenta."

        elif "duplicate key value" in err_msg and ("profiles_cuit_key" in err_msg or "cuit" in err_msg):
            friendly_detail = "El CUIT ingresado ya está asociado a otra cuenta."

        elif "password" in err_msg and "short" in err_msg:
            friendly_detail = "La contraseña es demasiado corta."

        else:
            friendly_detail = "Error al procesar el registro."

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=friendly_detail,
        )

# 3.1 ENDPOINT REGISTER COMERCIO (Dedicado)
@router.post("/api/register/comercio", status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
def register_comercio(
    comercio: ComercioDTO, request: Request, background_tasks: BackgroundTasks
):
    try:
        rol_asignado = "COMERCIO"
        default_password = "SRNC2026!"
        user_password = comercio.password if comercio.password else default_password
        
        # --- 1. Validaciones previas de duplicados en profiles ---
        try:
            log_secure("Verificando duplicados comercio", {"email": comercio.email, "cuit": comercio.cuit})
            
            # Verificamos email
            existing_email = supabase.table("profiles").select("id").eq("email", comercio.email).execute()
            if existing_email.data:
                logger.warning(f"Email ya registrado en profiles")
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="El correo ya se encuentra registrado"
                )
            
            # Verificamos CUIT
            existing_cuit = supabase.table("profiles").select("id").eq("dni", comercio.cuit).execute()
            if existing_cuit.data:
                logger.warning(f"CUIT ya registrado en profiles")
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="El CUIT ya se encuentra registrado"
                )
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error en validación de duplicados comercio")

        # 3.B: Crear usuario en Supabase Auth con manejo de huérfanos
        user_id = None
        try:
            log_secure("Intentando create_user para comercio", {"email": comercio.email})
            auth_response = supabase.auth.admin.create_user({
                "email": comercio.email, 
                "password": user_password, 
                "email_confirm": True,
                "user_metadata": {
                    "nombre_comercio": comercio.nombre_comercio,
                    "rol": rol_asignado
                }
            })
            user_id = auth_response.user.id
        except Exception as e:
            err_msg = str(e).lower()
            logger.warning(f"Fallo inicial en create_user comercio")
            
            if "already registered" in err_msg or "already exists" in err_msg or "422" in err_msg:
                logger.info("Detectado usuario comercio existente en Auth. Verificando huérfano...")
                
                try:
                    # 1. ¿Tiene perfil?
                    check_p = supabase.table("profiles").select("id").eq("email", comercio.email).execute()
                    if check_p.data:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Ya existe una cuenta de comercio con este correo."
                        )

                    # 2. Si no tiene perfil, buscamos ID para limpiar
                    user_lookup = supabase.rpc("get_user_id_by_email", {"p_email": comercio.email}).execute()
                    existing_uid = user_lookup.data
                    
                    if existing_uid:
                        logger.info(f"Limpiando huérfano comercio ID: {existing_uid}")
                        supabase.auth.admin.delete_user(existing_uid)
                        
                        # 3. Reintentar
                        auth_response = supabase.auth.admin.create_user({
                            "email": comercio.email, 
                            "password": user_password, 
                            "email_confirm": True,
                            "user_metadata": {
                                "nombre_comercio": comercio.nombre_comercio,
                                "rol": rol_asignado
                            }
                        })
                        user_id = auth_response.user.id
                        logger.info(f"Usuario comercio recreado ID: {user_id}")
                    else:
                        raise e
                except HTTPException:
                    raise
                except Exception as clean_err:
                    logger.error(f"Error limpiando huérfano comercio: {clean_err}")
                    raise e
            else:
                raise e

        profile_data = {
            "id": user_id,
            "nombre_apellido": comercio.nombre_comercio,
            "dni": comercio.cuit,
            "email": comercio.email,
            "telefono": comercio.telefono,
            "rubro": comercio.rubro,
            "municipio": comercio.municipio,
            "barrio": comercio.barrio,
            "direccion": comercio.direccion,
            "provincia": comercio.provincia or "Corrientes",
            "rol": rol_asignado,
            "estado": "PENDIENTE",
            "password_changed": False,
            "email_verificado": False,
            "email_verificacion_token": secrets.token_urlsafe(32),
            "email_verificacion_expira": (
                datetime.now() + timedelta(hours=48)
            ).isoformat(),
            "registration_source": "public",
        }

        # ── Construir payload para tabla 'comercios' ─────────────────────────
        commerce_data = {
            "id": user_id,
            "nombre_comercio": comercio.nombre_comercio,
            "cuit": comercio.cuit,
            "rubro": comercio.rubro,
            "direccion": comercio.direccion,
            "municipio": comercio.municipio,
            "barrio": comercio.barrio,
            "telefono": comercio.telefono,
            "email": comercio.email,
        }

        try:
            log_secure("Insertando perfil de comercio", profile_data)
            supabase.table("profiles").insert(profile_data).execute()

            log_secure("Insertando datos de comercio", commerce_data)
            supabase.table("comercios").insert(commerce_data).execute()
            logger.info("[REGISTER_COMERCIO] Registro insertado exitosamente en DB")

        except Exception as profile_err:
            logger.error(
                f"[REGISTER_COMERCIO] Falla en insert DB: {type(profile_err).__name__}: {profile_err}\n"
                + traceback.format_exc()
            )
            try:
                if user_id:
                    logger.info(f"[REGISTER_COMERCIO] Rollback: eliminando user_id {user_id}")
                    supabase.auth.admin.delete_user(user_id)
            except Exception as e:
                logger.error(f"[REGISTER_COMERCIO] Error en rollback Auth: {e}")
            raise profile_err

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=user_id,
            email_usuario=comercio.email,
            rol_usuario=rol_asignado,
            accion="CREATE",
            tabla="profiles",
            registro_id=user_id,
            datos_anteriores=None,
            datos_nuevos=profile_data,
            modulo="Registro Cuentas",
            request=request,
        )

        # Notificar a los administradores
        background_tasks.add_task(
            notificar_admins_nuevo_registro,
            nombre=comercio.nombre_comercio,
            tipo_usuario="comercio",
        )

        # ── Email verificación + WhatsApp aviso de inscripción ──────
        background_tasks.add_task(
            _enviar_email_verificacion_bg,
            email=comercio.email,
            nombre=comercio.nombre_comercio,
            token=profile_data["email_verificacion_token"],
        )
        background_tasks.add_task(
            enviar_aviso_inscripcion_whatsapp,
            comercio.telefono,
            comercio.nombre_comercio,
            "Comercio",
        )

        safe_profile_comercio = {
            "id": profile_data.get("id"),
            "nombre_apellido": profile_data.get("nombre_apellido"),
            "email": profile_data.get("email"),
            "rol": profile_data.get("rol"),
            "estado": profile_data.get("estado"),
        }
        return {
            "message": "Comercio registrado correctamente. Pendiente de aprobación por Admin.",
            "socio": safe_profile_comercio,
        }

    except Exception as e:
        logger.error(
            f"[REGISTER_COMERCIO] Error interno procesando registro: "
            f"{type(e).__name__}: {e}\n{traceback.format_exc()}"
        )
        err_msg = str(e).lower()
        if (
            "user already registered" in err_msg
            or ("already exists" in err_msg and "email" in err_msg)
        ):
            friendly_detail = "Este correo electrónico ya se encuentra registrado. Podés iniciar sesión o recuperar tu contraseña."
        elif "duplicate key value" in err_msg and "cuit" in err_msg:
            friendly_detail = "El documento ingresado ya está asociado a un socio existente."
        elif "duplicate key value" in err_msg:
            friendly_detail = "Ya existe una cuenta con estos datos. Si olvidaste tu acceso, podés recuperarlo fácilmente."
        else:
            friendly_detail = "Error al procesar el registro del comercio."

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=friendly_detail
        )


# 4. ENDPOINT LOGIN (Diferenciación de DNI y Email con Auth en Supabase)
@router.post("/api/login")
@limiter.limit("5/minute")
def login(
    credentials: LoginRequest, request: Request, background_tasks: BackgroundTasks
):
    identificador_limpio = credentials.identificador.strip()
    password = credentials.password

    # 4.A IDENTIFICAR TIPO DE INGRESO
    tipo_identificacion = "unknown"
    login_emails = []

    if "@" in identificador_limpio:
        tipo_identificacion = "email"
        login_emails.append(identificador_limpio)
    elif identificador_limpio.isdigit():
        tipo_identificacion = "dni"  # Numerico es DNI o CUIT

        # Si es DNI, necesitamos buscar el email en la tabla public.profiles
        try:
            response = (
                supabase.table("profiles")
                .select("email")
                .eq("dni", identificador_limpio)
                .execute()
            )
            if not response.data or len(response.data) == 0:
                raise HTTPException(
                    status_code=401, detail="Credenciales inválidas"
                )
            login_emails = [row["email"].strip() for row in response.data if row.get("email")]
        except Exception as e:
            if isinstance(e, HTTPException):
                raise e
            logger.error(f"Error fetching email from DNI: {e}", exc_info=True)
            raise HTTPException(status_code=401, detail="Credenciales inválidas")
    else:
        tipo_identificacion = "username"  # Alfanumérico se asume como nombre de usuario
        try:
            response = (
                supabase.table("profiles")
                .select("email")
                .eq("username", identificador_limpio)
                .execute()
            )
            if not response.data or len(response.data) == 0:
                raise HTTPException(
                    status_code=401,
                    detail="Credenciales inválidas",
                )
            login_emails = [row["email"].strip() for row in response.data if row.get("email")]
        except Exception as e:
            if isinstance(e, HTTPException):
                raise e
            logger.error(f"Error fetching email from username: {e}", exc_info=True)
            raise HTTPException(status_code=401, detail="Credenciales inválidas")

    if not login_emails:
        raise HTTPException(status_code=401, detail="Credenciales inválidas")

    logger.info(f"Login emails resolved: {login_emails}")
    # 4.B: AUTENTICAR CON SUPABASE AUTH
    try:
        logger.info("Authenticating with Supabase Auth...")
        # NOTA: Para login de usuarios finales, se DEBE usar la ANON_KEY.
        # La validación de SUPABASE_ANON_KEY ya se realiza al inicio del archivo.
        auth_client = supabase_anon  # Singleton — evita crear client por cada login

        auth_session = None
        auth_user = None
        last_auth_err = None
        login_email = None

        default_passwords = [
            "comercio1234",
            "socio1234",
            "socio123",
            "SRNC2026!",
            "Familia1234"
        ]

        for email_candidate in login_emails:
            try:
                auth_response = auth_client.auth.sign_in_with_password(
                    {"email": email_candidate, "password": password}
                )
                auth_session = auth_response.session
                auth_user = auth_response.user
                login_email = email_candidate
                break
            except Exception as auth_err:
                # Reintento si la contraseña tiene espacios por error de tipeo/copiado en contraseñas por defecto
                if "invalid login credentials" in str(auth_err).lower() and password.strip() in default_passwords and password != password.strip():
                    try:
                        logger.info("Reintentando login con contraseña sanitizada (posible espacio extra)")
                        auth_response = auth_client.auth.sign_in_with_password(
                            {"email": email_candidate, "password": password.strip()}
                        )
                        auth_session = auth_response.session
                        auth_user = auth_response.user
                        password = password.strip()  # Actualizamos para la validación posterior
                        login_email = email_candidate
                        break
                    except Exception as retry_err:
                        last_auth_err = retry_err
                else:
                    last_auth_err = auth_err
        
        if not auth_session:
            raise last_auth_err

        session = auth_session
        user = auth_user
        # 4.C: RECUPERAR PERFIL Y ESTADO usando el cliente global con permisos de Admin
        profile_res = supabase.table("profiles").select("*").eq("id", user.id).execute()
        if not profile_res.data:
            raise HTTPException(
                status_code=401, detail="Credenciales inválidas"
            )

        profile = profile_res.data[0]
        user_roles_list = get_user_role_names(user.id)
        es_raiz = is_root_admin(user.id, profile)
        profile["user_roles"] = user_roles_list
        profile["es_admin_raiz"] = es_raiz

        # Bloqueo 1: Email no verificado (mantiene seguridad; Admin Raíz siempre verificado)
        if not es_raiz and not profile.get("email_verificado", False):
            raise HTTPException(
                status_code=403,
                detail="EMAIL_NO_VERIFICADO",
            )

        # Bloqueo 2: Estado pendiente/suspendido/rechazado
        # Solo el Administrador Raíz está exento de bloqueos comerciales/de mora.
        # Socios comunes y administradores secundarios suspendidos continúan bloqueados.
        if profile.get("estado") not in ESTADOS_ACTIVOS:
            if es_raiz:
                logger.warning(
                    "[AUTH][ROOT_ADMIN] Discrepancia detectada en estado=%s para Admin Raíz (%s); "
                    "acceso concedido tras validación de credenciales reales.",
                    profile.get("estado"),
                    user.id,
                )
            else:
                raise HTTPException(
                    status_code=403,
                    detail=f"CUENTA_{profile.get('estado')}",
                )

        # Bloqueo 3 (FAMILIAR): propaga el estado bloqueante del titular.
        # Si el titular tiene un estado restringido, el familiar no puede acceder.
        if not es_raiz and profile.get("user_type") == "FAMILIAR" and profile.get("titular_id"):
            titular_res = (
                supabase.table("profiles")
                .select("id, nombre_apellido, estado")
                .eq("id", profile["titular_id"])
                .execute()
            )
            if titular_res.data:
                titular_profile = titular_res.data[0]
                if titular_profile.get("estado") in ESTADOS_BLOQUEANTES:
                    raise HTTPException(
                        status_code=403,
                        detail=MSG_TITULAR_RESTRINGIDO,
                    )

        # Validación: PRIMER LOGIN OBLIGATORIO SI USA PASS POR DEFECTO O FUE RESTABLECIDA POR ADMIN
        necesita_cambio_password = False
        if password in default_passwords or profile.get("password_changed") is False:
            necesita_cambio_password = True

        # Si es admin de algún tipo, registrar el acceso
        if (
            es_raiz
            or profile.get("rol") == "ADMIN"
            or "SUPERADMIN" in user_roles_list
            or "ADMINISTRADOR" in user_roles_list
        ):
            background_tasks.add_task(
                registrar_auditoria,
                usuario_id=user.id,
                email_usuario=login_email,
                rol_usuario=(
                    " | ".join(user_roles_list)
                    if user_roles_list
                    else profile.get("rol")
                ),
                accion="LOGIN_ADMIN",
                tabla="auth.users",
                registro_id=user.id,
                datos_anteriores=None,
                datos_nuevos={"metodo": tipo_identificacion, "roles": user_roles_list},
                modulo="Autenticación Administrativa",
                request=request,
            )

        return {
            "message": "Login exitoso",
            "tipo_identificacion_detectado": tipo_identificacion,
            "necesita_cambio_password": necesita_cambio_password,
            "socio": profile,
            "token": session.access_token,  # JWT real de Supabase devuelto al front
            "refresh_token": session.refresh_token,  # Para renovación automática del token
        }

    except Exception as e:
        logger.error(f"Error en login [{tipo_identificacion}]: {type(e).__name__}")
        error_msg = str(e).lower()

        if "invalid login credentials" in error_msg:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Los datos ingresados no coinciden con nuestros registros. Verificá la información e intentá nuevamente.",
            )
            
        if "too many requests" in error_msg or "rate limit" in error_msg or "banned" in error_msg:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="CUENTA_BLOQUEADA_TEMPORALMENTE",
            )
            
        if "email not confirmed" in error_msg:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="EMAIL_NO_VERIFICADO",
            )

        if isinstance(e, HTTPException):
            raise e

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error interno en el proceso de autenticación.",
        )


@router.post("/api/refresh")
@limiter.limit("30/minute")
def refresh_session(payload: RefreshSessionRequest, request: Request):
    """
    Renueva el access_token y rota el refresh_token mediante Supabase Auth (stateless).
    Permite sesiones persistentes en Web y App Android sin depender de claves
    Supabase embebidas en el build del Frontend.
    """
    refresh_token = (payload.refresh_token or "").strip()
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="REFRESH_TOKEN_INVALIDO",
        )

    try:
        resp = requests.post(
            f"{SUPABASE_URL}/auth/v1/token?grant_type=refresh_token",
            headers={
                "Content-Type": "application/json",
                "apikey": SUPABASE_ANON_KEY,
            },
            json={"refresh_token": refresh_token},
            timeout=15,
        )
    except requests.RequestException as net_err:
        logger.warning(f"[AUTH][REFRESH] Error de red con Supabase Auth: {type(net_err).__name__}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AUTH_TEMPORALMENTE_NO_DISPONIBLE",
        )

    if resp.status_code in (400, 401):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="REFRESH_TOKEN_INVALIDO",
        )

    if resp.status_code >= 500 or not resp.ok:
        logger.warning(f"[AUTH][REFRESH] Supabase Auth respondió HTTP {resp.status_code}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AUTH_TEMPORALMENTE_NO_DISPONIBLE",
        )

    try:
        data = resp.json()
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AUTH_TEMPORALMENTE_NO_DISPONIBLE",
        )

    new_access_token = data.get("access_token")
    new_refresh_token = data.get("refresh_token") or refresh_token
    auth_user = data.get("user") or {}
    user_id = auth_user.get("id")

    if not new_access_token or not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="REFRESH_TOKEN_INVALIDO",
        )

    # Recuperar perfil actualizado y validar vigencia de cuenta
    try:
        profile_res = supabase.table("profiles").select("*").eq("id", user_id).execute()
    except Exception as db_err:
        logger.warning(f"[AUTH][REFRESH] Error consultando perfil {user_id}: {type(db_err).__name__}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AUTH_TEMPORALMENTE_NO_DISPONIBLE",
        )

    if not profile_res.data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="REFRESH_TOKEN_INVALIDO",
        )

    profile = profile_res.data[0]
    user_roles_list = get_user_role_names(user_id)
    es_raiz = is_root_admin(user_id, profile)
    profile["user_roles"] = user_roles_list
    profile["es_admin_raiz"] = es_raiz

    if not es_raiz and profile.get("estado") not in ESTADOS_ACTIVOS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"CUENTA_{profile.get('estado')}",
        )

    if not es_raiz and profile.get("user_type") == "FAMILIAR" and profile.get("titular_id"):
        titular_res = (
            supabase.table("profiles")
            .select("id, nombre_apellido, estado")
            .eq("id", profile["titular_id"])
            .execute()
        )
        if titular_res.data and titular_res.data[0].get("estado") in ESTADOS_BLOQUEANTES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=MSG_TITULAR_RESTRINGIDO,
            )

    return {
        "token": new_access_token,
        "refresh_token": new_refresh_token,
        "socio": profile,
    }


from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

# ── EMAIL VERIFICATION BACKGROUND HELPER ────────────────────────────────────
def _enviar_email_verificacion_bg(email: str, nombre: str, token: str):
    frontend_url = os.getenv("FRONTEND_URL", "https://sociedadruraldelnorte.agentech.ar")
    url = f"{frontend_url}/verificar-email?token={token}"
    enviar_email_html(
        destinatario=email,
        asunto="Verificá tu correo e inscripción — Sociedad Rural Del Norte De Corrientes",
        html_body=_html_verificacion(nombre, url, monto_inscripcion=obtener_monto_inscripcion()),
    )


# ── INSCRIPCIÓN INICIAL ($5.000 POR ÚNICA VEZ) ──────────────────────────────
@router.get("/api/inscripcion/info")
@limiter.limit("60/minute")
def get_inscripcion_info(request: Request):
    """Retorna el monto vigente y los datos bancarios de la inscripción inicial por única vez."""
    return obtener_info_inscripcion()


@router.post("/api/inscripcion/comprobante")
@limiter.limit("10/minute")
async def upload_comprobante_inscripcion(
    request: Request,
    background_tasks: BackgroundTasks,
    user_id: str = Form(...),
    email: str = Form(...),
    file: UploadFile = File(...),
):
    """Permite adjuntar el comprobante de pago de la inscripción inicial ($5.000) mientras la cuenta está PENDIENTE."""
    return await subir_comprobante_inscripcion(
        user_id=user_id,
        email=email,
        file=file,
        request=request,
        background_tasks=background_tasks,
    )


# 4.1 VERIFICAR EMAIL POR TOKEN
@router.get("/api/verificar-email")
def verificar_email(token: str):
    """Valida el token de verificación de correo y marca email_verificado = true."""
    if not token:
        raise HTTPException(status_code=400, detail="Token requerido")

    res = (
        supabase.table("profiles")
        .select("id, nombre_apellido, email_verificado, email_verificacion_expira")
        .eq("email_verificacion_token", token)
        .execute()
    )

    if not res.data:
        raise HTTPException(status_code=404, detail="TOKEN_INVALIDO")

    profile = res.data[0]

    if profile.get("email_verificado"):
        return {"message": "Tu correo ya fue verificado anteriormente. Podés iniciar sesión."}

    # Verificar expiración
    expira_str = profile.get("email_verificacion_expira")
    if expira_str:
        expira = datetime.fromisoformat(expira_str.replace("Z", "+00:00"))
        if datetime.now(expira.tzinfo) > expira:
            raise HTTPException(status_code=400, detail="TOKEN_EXPIRADO")

    # Marcar verificado e invalidar el token
    supabase.table("profiles").update({
        "email_verificado": True,
        "email_verificacion_token": None,
        "email_verificacion_expira": None,
    }).eq("id", profile["id"]).execute()

    return {
        "message": "¡Correo verificado! Tu cuenta está en revisión por el administrador.",
        "nombre": profile.get("nombre_apellido"),
    }


# 4.2 REENVIAR VERIFICACIÓN
@router.post("/api/reenviar-verificacion")
@limiter.limit("3/minute")
def reenviar_verificacion(request: Request, body: dict, background_tasks: BackgroundTasks):
    """Genera un nuevo token de verificación y reenvía el email."""
    email = (body.get("email") or "").strip().lower()
    if not email:
        raise HTTPException(status_code=400, detail="Email requerido")

    res = (
        supabase.table("profiles")
        .select("id, email, nombre_apellido, email_verificado")
        .ilike("email", email)
        .execute()
    )

    if not res.data:
        # No revelamos si el email existe o no (seguridad)
        return {"message": "Si el correo está registrado, recibirás un nuevo enlace de verificación."}

    profile = res.data[0]

    if profile.get("email_verificado"):
        return {"message": "Tu correo ya fue verificado. Podés iniciar sesión."}

    nuevo_token  = secrets.token_urlsafe(32)
    nueva_expira = (datetime.now() + timedelta(hours=48)).isoformat()

    supabase.table("profiles").update({
        "email_verificacion_token":  nuevo_token,
        "email_verificacion_expira": nueva_expira,
    }).eq("id", profile["id"]).execute()

    background_tasks.add_task(
        _enviar_email_verificacion_bg,
        email=profile.get("email") or email,
        nombre=profile.get("nombre_apellido", ""),
        token=nuevo_token,
    )

    return {"message": "Si el correo está registrado, recibirás un nuevo enlace de verificación."}



# (Endpoints municipios y comercios públicos migrados a routers/comercios_empleados.py)

# (Endpoints QR dinámico migrados a routers/qr.py)



@router.post("/api/change-password")
def change_password(
    req: ChangePasswordRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    try:
        if len(req.new_password) < 6:
            raise HTTPException(
                status_code=400, detail="La contraseña debe tener al menos 6 caracteres"
            )

        # Actualizar contraseña en Auth usando modo Admin ya que tenemos la Service Role key
        supabase.auth.admin.update_user_by_id(
            current_user.id, {"password": req.new_password}
        )

        # Marcar en profile como password_changed = True
        supabase.table("profiles").update({
            "password_changed": True,
            "must_change_password": False
        }).eq("id", current_user.id).execute()

        # Auditoría
        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=current_user.id,
            email_usuario=current_user.email,
            rol_usuario=None,
            accion="UPDATE",
            tabla="profiles",
            registro_id=current_user.id,
            datos_anteriores=None,
            datos_nuevos={"password_changed": True},
            modulo="Seguridad",
            request=request,
        )

        return {"message": "Contraseña actualizada correctamente"}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )

