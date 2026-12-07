import os
import re
import secrets
import logging
from datetime import datetime, timedelta, timezone, date
from typing import Optional
from uuid import uuid4
import pytz
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, UploadFile, status

from core.config import (
    SUPABASE_URL,
    TZ_ARGENTINA,
    ESTADOS_ACTIVOS,
    ESTADOS_BLOQUEANTES,
    MSG_TITULAR_RESTRINGIDO,
)
from core.database import supabase, supabase_anon
from core.logging_utils import log_secure
from core.rate_limit import limiter
from core.security import get_current_user, get_profile_with_titular
from core.validators import normalize_whatsapp_number, sanitizar_y_validar_telefono
from services.audit_service import registrar_auditoria
from services.image_optimizer import optimizar_imagen_para_storage
from services.push_service import enviar_notificacion_push_inapp
from schemas.auth import ChangePasswordRequest
from schemas.users import UpdateProfileRequest, AddDependienteRequest, UpdateDependienteRequest

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Perfil"])


@router.put("/api/perfil")
def update_profile(
    req: UpdateProfileRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    """
    Actualiza los datos del perfil del usuario autenticado.
    Vulnerabilidad de Mass Assignment parcheada mediante Dict Exclude.
    """
    req.telefono = sanitizar_y_validar_telefono(req.telefono)
    try:
        update_data = req.dict(exclude_unset=True)
        if not update_data:
            return {"message": "Sin cambios"}

        perfil_ant = (
            supabase.table("profiles").select("*").eq("id", current_user.id).execute()
        )
        datos_anteriores = perfil_ant.data[0] if perfil_ant.data else None

        if "email" in update_data:
            try:
                # Update email in Supabase Auth
                supabase.auth.admin.update_user_by_id(
                    current_user.id,
                    {"email": update_data["email"], "email_confirm": True},
                )
            except Exception as e:
                raise HTTPException(
                    status_code=400,
                    detail="Error interno del servidor",
                )

        if "whatsapp" in update_data or "whatsapp_habilitado" in update_data:
            wa_hab = (
                bool(update_data["whatsapp_habilitado"])
                if "whatsapp_habilitado" in update_data
                else bool((datos_anteriores or {}).get("whatsapp_habilitado"))
            )
            wa_raw = (
                update_data.get("whatsapp")
                if "whatsapp" in update_data
                else (datos_anteriores or {}).get("whatsapp")
            )
            wa_num = normalize_whatsapp_number(wa_raw)
            if wa_hab and not wa_num:
                fallback_tel = update_data.get("telefono") or (datos_anteriores or {}).get("telefono")
                wa_num = normalize_whatsapp_number(fallback_tel)
            if wa_hab and not wa_num:
                raise HTTPException(
                    status_code=400,
                    detail="Ingresá un número de WhatsApp válido para habilitar el botón.",
                )
            update_data["whatsapp"] = wa_num
            update_data["whatsapp_habilitado"] = wa_hab

        res = (
            supabase.table("profiles")
            .update(update_data)
            .eq("id", current_user.id)
            .execute()
        )
        if not res.data:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")

        if (datos_anteriores or {}).get("rol") == "COMERCIO" and (
            "whatsapp" in update_data or "whatsapp_habilitado" in update_data or "telefono" in update_data
        ):
            comercio_sync = {
                k: update_data[k]
                for k in ("whatsapp", "whatsapp_habilitado", "telefono")
                if k in update_data
            }
            if comercio_sync:
                try:
                    supabase.table("comercios").update(comercio_sync).eq("id", current_user.id).execute()
                except Exception:
                    pass

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=current_user.id,
            email_usuario=current_user.email,
            rol_usuario=None,
            accion="UPDATE",
            tabla="profiles",
            registro_id=current_user.id,
            datos_anteriores=datos_anteriores,
            datos_nuevos=update_data,
            modulo="Perfil",
            request=request,
        )
        return {"message": "Perfil actualizado", "user": res.data[0]}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.post("/api/perfil/cambiar-password")
def change_my_password(
    req: ChangePasswordRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    """
    Permite al usuario autenticado cambiar su propia contraseña.
    Usa admin API del backend (service role) para aplicar el cambio de forma segura.
    """
    try:
        # 1. Validar contraseña
        if len(req.new_password) < 6:
            raise HTTPException(
                status_code=400, detail="La contraseña debe tener al menos 6 caracteres"
            )

        # 2. Aplicar cambio mediante Admin API
        supabase.auth.admin.update_user_by_id(
            current_user.id, {"password": req.new_password}
        )

        # 3. Marcar como cambiada en profile
        supabase.table("profiles").update({
            "password_changed": True,
            "must_change_password": False
        }).eq("id", current_user.id).execute()

        # 4. Auditoría
        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=current_user.id,
            email_usuario=current_user.email,
            rol_usuario=None,
            accion="SELF_CHANGE_PASSWORD",
            tabla="auth.users",
            registro_id=current_user.id,
            datos_anteriores=None,
            datos_nuevos={"status": "Contraseña actualizada por el usuario"},
            modulo="Perfil",
            request=request,
        )

        return {"message": "Contraseña actualizada correctamente"}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=500, detail="Error interno del servidor"
        )


@router.get("/api/mis-dependientes")
def get_mis_dependientes(current_user=Depends(get_current_user)):
    """Retorna los adherentes/empleados del usuario actual."""
    try:
        res = (
            supabase.table("profiles")
            .select("*")
            .eq("titular_id", current_user.id)
            .order("created_at", desc=True)
            .execute()
        )
        return {"dependientes": res.data}
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.post("/api/agregar-dependiente", status_code=201)
def agregar_dependiente(
    req: AddDependienteRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    """Crea un perfil que depende del usuario en sesión."""
    req.telefono = sanitizar_y_validar_telefono(req.telefono)
    try:
        log_secure("Inicio agregar_dependiente", {"titular_id": current_user.id, "dni": req.dni_cuit})
        
        # 1. Obtener perfil titular para heredar Rol y otros datos
        titular_res = (
            supabase.table("profiles")
            .select("rol", "municipio", "rubro")
            .eq("id", current_user.id)
            .execute()
        )
        if not titular_res.data:
            raise HTTPException(status_code=404, detail="Titular no encontrado")
        titular = titular_res.data[0]
        rol_titular = titular.get("rol")

        # 1.5 Validar límite de familiares (solo para SOCIOS) y bloquear bypass de cupo para INSTITUCION
        if rol_titular == "INSTITUCION":
            raise HTTPException(
                status_code=400,
                detail="Las instituciones deben gestionar sus hasta 6 socios-empleados desde el panel Mi Institución.",
            )
        if rol_titular in ("SOCIO", "ADMIN"):
            familiares_res = (
                supabase.table("profiles")
                .select("id", count="exact")
                .eq("titular_id", current_user.id)
                .eq("user_type", "FAMILIAR")
                .execute()
            )
            count = familiares_res.count if hasattr(familiares_res, "count") else len(familiares_res.data)
            if count is not None and count >= 3:
                raise HTTPException(
                    status_code=400,
                    detail="Solo podés registrar hasta 3 familiares por socio."
                )

        # 2. Validaciones de duplicados en Profiles
        # Verificamos DNI
        check_dni = supabase.table("profiles").select("id").eq("dni", req.dni_cuit).execute()
        if check_dni.data:
            raise HTTPException(status_code=400, detail="El DNI/Documento ya está registrado en el sistema.")

        # Email final (real o ficticio)
        user_email = (
            req.email
            if req.email
            else f"dep.{req.dni_cuit}@sociedadrural.local"
        ).lower()

        # Verificamos Email en profiles
        check_email = supabase.table("profiles").select("id").eq("email", user_email).execute()
        if check_email.data:
            raise HTTPException(status_code=400, detail="El correo electrónico ya está registrado en el sistema.")

        # 3. Crear usuario en Auth (con manejo de huérfanos)
        user_id = None
        user_password = "SRNC2026!" # Password inicial estándar

        try:
            auth_response = supabase.auth.admin.create_user(
                {"email": user_email, "password": user_password, "email_confirm": True}
            )
            user_id = auth_response.user.id
        except Exception as auth_err:
            err_msg = str(auth_err).lower()
            if "already registered" in err_msg or "already exists" in err_msg or "422" in err_msg:
                # Verificamos si es un huérfano (existe en Auth pero no en Profiles)
                # Ya verificamos profiles arriba, así que si llega acá es un huérfano en Auth
                user_lookup = supabase.rpc("get_user_id_by_email", {"p_email": user_email}).execute()
                existing_uid = user_lookup.data
                if existing_uid:
                    logger.info(f"Limpiando huérfano detectado en Auth: {existing_uid}")
                    supabase.auth.admin.delete_user(existing_uid)
                    # Reintentar
                    auth_response = supabase.auth.admin.create_user(
                        {"email": user_email, "password": user_password, "email_confirm": True}
                    )
                    user_id = auth_response.user.id
                else:
                    raise HTTPException(status_code=400, detail="Error de consistencia en la cuenta. Contacte soporte.")
            else:
                logger.error(f"Error creando usuario en Auth: {auth_err}")
                raise HTTPException(status_code=400, detail="No se pudo crear la cuenta de usuario.")

        # 4. Insertar en Profiles
        # Seguridad: un familiar o dependiente SIEMPRE se crea con rol SOCIO
        # (nunca hereda ADMIN, COMERCIO ni INSTITUCION del titular).
        rol_dependiente = "SOCIO"
        es_empleado_comercial = False

        if rol_titular == "COMERCIO" and req.tipo_vinculo in ["Empleado", "Encargado"]:
            es_empleado_comercial = True

        profile_data = {
            "id": user_id,
            "nombre_apellido": req.nombre_apellido,
            "dni": req.dni_cuit,
            "email": user_email,
            "telefono": req.telefono,
            "rol": rol_dependiente,
            "estado": "PENDIENTE", 
            "municipio": titular.get("municipio"),
            "rubro": titular.get("rubro"),
            "titular_id": current_user.id,
            "tipo_vinculo": req.tipo_vinculo,
            "password_changed": False,
            "email_verificado": True,
            "user_type": "FAMILIAR",
            "must_change_password": True
        }
        
        if es_empleado_comercial:
            profile_data["es_empleado_comercial"] = True
            profile_data["empleado_comercio_id"] = current_user.id
            profile_data["activo_empleado"] = True
            from datetime import datetime, timezone
            profile_data["fecha_vinculacion_comercio"] = datetime.now(timezone.utc).isoformat()

        try:
            supabase.table("profiles").insert(profile_data).execute()
        except Exception as insert_err:
            logger.error(f"Falla en insert de profile dependiente: {insert_err}")
            # Rollback
            supabase.auth.admin.delete_user(user_id)
            raise HTTPException(status_code=400, detail="No se pudo vincular el perfil a su cuenta.")

        # 5. Auditoría
        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=current_user.id,
            email_usuario=current_user.email,
            rol_usuario=rol_titular,
            accion="CREATE",
            tabla="profiles",
            registro_id=user_id,
            datos_anteriores=None,
            datos_nuevos=profile_data,
            modulo="Gestión Dependientes",
            request=request,
        )

        return {
            "message": "Miembro vinculado correctamente. Pendiente de aprobación por Admin.",
            "dependiente": {
                "id": user_id,
                "nombre_apellido": req.nombre_apellido,
                "email": user_email,
                "rol": rol_dependiente,
                "estado": "PENDIENTE"
            }
        }

    except HTTPException as he:
        raise he
    except Exception as e:
        logger.exception("Error no controlado en agregar_dependiente")
        raise HTTPException(status_code=400, detail="Ocurrió un error inesperado al agregar el miembro.")


@router.put("/api/dependientes/{dependiente_id}")
def update_dependiente(
    dependiente_id: str,
    req: UpdateDependienteRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    """Actualiza los datos de un perfil que depende del usuario en sesión."""
    try:
        log_secure("Inicio update_dependiente", {"dep_id": dependiente_id, "titular_id": current_user.id})
        
        # 1. Verificar que el dependiente existe y pertenece al titular
        dep_res = supabase.table("profiles").select("*").eq("id", dependiente_id).eq("titular_id", current_user.id).execute()
        if not dep_res.data:
            raise HTTPException(status_code=404, detail="Dependiente no encontrado o no autorizado")
        
        old_data = dep_res.data[0]

        # 2. Preparar datos
        update_data = {k: v for k, v in req.dict(exclude_unset=True).items() if v is not None}
        if "dni_cuit" in update_data:
            update_data["dni"] = update_data.pop("dni_cuit")

        if not update_data:
            return {"message": "No hay datos para actualizar"}

        # 3. Ejecutar update
        try:
            supabase.table("profiles").update(update_data).eq("id", dependiente_id).execute()
        except Exception as up_err:
            logger.error(f"Error en update profile dependiente: {up_err}")
            raise HTTPException(status_code=400, detail="No se pudieron actualizar los datos.")

        # 4. Auditoría
        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=current_user.id,
            email_usuario=current_user.email,
            rol_usuario=None,
            accion="UPDATE",
            tabla="profiles",
            registro_id=dependiente_id,
            datos_anteriores=old_data,
            datos_nuevos=update_data,
            modulo="Gestión Dependientes",
            request=request,
        )

        return {"message": "Datos actualizados correctamente"}

    except HTTPException as he:
        raise he
    except Exception as e:
        logger.exception("Error no controlado en update_dependiente")
        raise HTTPException(status_code=400, detail="Error al actualizar el miembro.")


@router.delete("/api/dependientes/{dependiente_id}")
def eliminar_dependiente(
    dependiente_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    """Desvincula y elimina a un adherente/empleado."""
    try:
        # Verificar que le pertenece
        check = (
            supabase.table("profiles")
            .select("*")
            .eq("id", dependiente_id)
            .eq("titular_id", current_user.id)
            .execute()
        )
        if not check.data:
            raise HTTPException(
                status_code=403,
                detail="No tienes permiso para eliminar este dependiente",
            )

        datos_anteriores = check.data[0]

        # Eliminar de Auth borrará de Profiles en cascada (o lo hacemos manual)
        supabase.auth.admin.delete_user(dependiente_id)

        background_tasks.add_task(
            registrar_auditoria,
            usuario_id=current_user.id,
            email_usuario=current_user.email,
            rol_usuario=None,
            accion="DELETE",
            tabla="profiles",
            registro_id=dependiente_id,
            datos_anteriores=datos_anteriores,
            datos_nuevos=None,
            modulo="Gestión Dependientes",
            request=request,
        )

        return {"message": "Dependiente eliminado"}
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail="Error interno del servidor")


# UploadFile y File ya importados al inicio del archivo


@router.post("/api/perfil/foto")
async def upload_foto(
    file: UploadFile = File(...), current_user=Depends(get_current_user)
):
    """
    Sube una foto al bucket 'perfiles' y actualiza la URL en el perfil.
    """
    try:
        # 1. Leer y optimizar contenido del archivo a WebP (máx 640px para avatares/logos)
        raw_content = await file.read()
        file_content, file_ext, content_type = optimizar_imagen_para_storage(
            raw_content,
            filename=file.filename,
            content_type=file.content_type,
            max_dim=640,
            quality=82,
        )
        file_path = f"{current_user.id}/profile.{file_ext}"

        # 2. Subir a Supabase Storage (Migrado a bucket único 'business-logos')
        logger.info(f"Uploading profile photo. Bucket: business-logos, Path: {file_path}")
        try:
            # Asegurarse de que el bucket existe antes de subir
            try:
                supabase.storage.get_bucket("business-logos")
            except Exception:
                logger.info("Bucket 'business-logos' not found, attempting to create...")
                try:
                    supabase.storage.create_bucket(
                        "business-logos", options={"public": True}
                    )
                    logger.info("Bucket 'business-logos' created successfully.")
                except Exception as create_err:
                    logger.error(f"Critical error: Could not create bucket: {create_err}")

            res_storage = supabase.storage.from_("business-logos").upload(
                path=file_path,
                file=file_content,
                file_options={"content-type": content_type, "upsert": "true"},
            )
            logger.info(f"Profile upload result: {res_storage}")
            # Limpiar variantes antiguas de extensión si cambió (ej. profile.jpg/png -> profile.webp)
            stale_paths = [
                f"{current_user.id}/profile.{old_ext}"
                for old_ext in ("jpg", "jpeg", "png", "webp")
                if old_ext != file_ext
            ]
            if stale_paths:
                try:
                    supabase.storage.from_("business-logos").remove(stale_paths)
                except Exception:
                    pass
        except Exception as storage_err:
            logger.error(f"Error subiendo foto al storage: {storage_err}")
            raise storage_err

        # 3. Obtener URL pública
        public_url = (
            f"{SUPABASE_URL}/storage/v1/object/public/business-logos/{file_path}"
        )

        # 4. Actualizar en la tabla profiles
        supabase.table("profiles").update({"foto_url": public_url}).eq(
            "id", current_user.id
        ).execute()

        return {"message": "Foto actualizada", "foto_url": public_url}

    except Exception as e:
        logger.error(f"Error subiendo foto de perfil: {str(e)}")
        raise HTTPException(status_code=500, detail="Error interno del servidor")


@router.get("/api/v1/perfil/estado-financiero")
def get_estado_financiero_perfil(current_user=Depends(get_current_user)):
    """
    Endpoint de solo lectura para la Fase 5 (Shadow Mode / Gradual Rollout).
    Retorna el estado financiero paralelo y los días de mora sin alterar la auth.
    """
    from services.financial_engine import calcular_dias_mora, calcular_estado_financiero
    

    socio_id = current_user.get("id")
    if not socio_id:
        raise HTTPException(status_code=401, detail="Usuario no identificado")
        
    # Obtener perfil y estado DB
    perfil_res = supabase.table("profiles").select("estado, estado_financiero, gracia_extendida_hasta").eq("id", socio_id).execute()
    if not perfil_res.data:
        raise HTTPException(status_code=404, detail="Perfil no encontrado")
        
    perfil = perfil_res.data[0]
    
    # Calcular mora real en vivo
    hoy = date.today()
    pagos_res = supabase.table("pagos_cuotas").select("fecha_vencimiento, estado_pago").eq("socio_id", socio_id).in_("estado_pago", ["PENDIENTE", "VENCIDO", "PENDIENTE_VALIDACION"]).execute()
    pagos = pagos_res.data or []
    
    tiene_pago_revision = any(pago["estado_pago"] == "PENDIENTE_VALIDACION" for pago in pagos)
    deudas_activas = [pago for pago in pagos if pago["estado_pago"] in ["PENDIENTE", "VENCIDO"]]
    
    max_dias_mora = 0
    if deudas_activas:
        deudas_activas.sort(key=lambda x: x["fecha_vencimiento"])
        vto_mas_antiguo = datetime.strptime(deudas_activas[0]["fecha_vencimiento"], "%Y-%m-%d").date()
        max_dias_mora = calcular_dias_mora(vto_mas_antiguo, hoy, solo_habiles=False)
        
    gracia_extendida = perfil.get("gracia_extendida_hasta")
    gracia_date = datetime.fromisoformat(gracia_extendida).date() if gracia_extendida else None
    
    estado_fin_calculado = calcular_estado_financiero(max_dias_mora, tiene_pago_revision, gracia_date)
    
    return {
        "estado_autoridad": perfil.get("estado"),
        "estado_financiero_db": perfil.get("estado_financiero"),
        "estado_financiero_calculado": estado_fin_calculado,
        "dias_mora": max_dias_mora,
        "dias_restantes_gracia": max(0, 40 - max_dias_mora) if max_dias_mora > 0 and max_dias_mora <= 40 else 0,
        "en_riesgo": estado_fin_calculado == "VENCIDO" and max_dias_mora >= 30,
        "tiene_pago_revision": tiene_pago_revision
    }
