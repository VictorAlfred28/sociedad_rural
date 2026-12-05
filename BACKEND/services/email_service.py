import os
import smtplib
import html
import logging
from typing import Optional
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import requests

logger = logging.getLogger(__name__)


def enviar_email_html(destinatario: str, asunto: str, html_body: str) -> bool:
    """
    Envía un email HTML. Intenta Resend API primero (si hay RESEND_API_KEY).
    Fallback a SMTP (si hay SMTP_HOST + SMTP_USER + SMTP_PASS).
    Nunca lanza excepción — retorna True si éxito, False si falla.
    """
    resend_key = os.getenv("RESEND_API_KEY", "")
    if resend_key:
        return _enviar_via_resend(destinatario, asunto, html_body, resend_key)
    return _enviar_via_smtp(destinatario, asunto, html_body)


def _enviar_via_resend(destinatario: str, asunto: str, html_body: str, api_key: str) -> bool:
    """Envía usando la API HTTP de Resend (resend.com)."""
    from_email = os.getenv("RESEND_FROM", os.getenv("SMTP_FROM", "noreply@sociedadruraldelnorte.com"))
    try:
        r = requests.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "from": from_email,
                "to": [destinatario],
                "subject": asunto,
                "html": html_body,
            },
            timeout=12,
        )
        if r.status_code in (200, 201):
            logger.info(f"[RESEND] Email enviado a {destinatario}")
            return True
        logger.warning(f"[RESEND] Error {r.status_code}: {r.text[:200]}")
        return _enviar_via_smtp(destinatario, asunto, html_body)
    except requests.exceptions.Timeout:
        logger.warning(f"[RESEND] Timeout enviando a {destinatario}. Usando fallback SMTP.")
        return _enviar_via_smtp(destinatario, asunto, html_body)
    except requests.exceptions.ConnectionError:
        logger.warning(f"[RESEND] Error de conexión enviando a {destinatario}. Usando fallback SMTP.")
        return _enviar_via_smtp(destinatario, asunto, html_body)
    except requests.exceptions.RequestException as e:
        logger.warning(f"[RESEND] Error HTTP enviando a {destinatario}: {e}. Usando fallback SMTP.")
        return _enviar_via_smtp(destinatario, asunto, html_body)
    except Exception as e:
        logger.error(f"[RESEND] Excepción: {e}")
        return _enviar_via_smtp(destinatario, asunto, html_body)


def _enviar_via_smtp(destinatario: str, asunto: str, html_body: str) -> bool:
    """Envía usando SMTP estándar (starttls / ssl). Requiere SMTP_HOST, SMTP_USER, SMTP_PASS."""
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587").strip() or "587")
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_PASS", "").strip()
    if "gmail.com" in smtp_host.lower():
        smtp_pass = smtp_pass.replace(" ", "")
    smtp_from = os.getenv("SMTP_FROM", smtp_user).strip() or smtp_user

    if not all([smtp_host, smtp_user, smtp_pass]):
        logger.warning(f"[EMAIL] Sin proveedor configurado. No se envió email a {destinatario}")
        return False

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = asunto
        msg["From"] = smtp_from
        msg["To"] = destinatario
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        envelope_from = smtp_from.split("<")[-1].strip(">").strip() if "<" in smtp_from else smtp_from

        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15) as server:
                server.ehlo()
                server.login(smtp_user, smtp_pass)
                server.sendmail(envelope_from, destinatario, msg.as_string())
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(smtp_user, smtp_pass)
                server.sendmail(envelope_from, destinatario, msg.as_string())

        logger.info(f"[SMTP] Email enviado a {destinatario}")
        return True
    except Exception as e:
        logger.error(f"[SMTP] Error enviando a {destinatario}: {str(e)}")
        return False


def _html_verificacion(nombre: str, url: str, monto_inscripcion: Optional[float] = 5000) -> str:
    monto_val = int(monto_inscripcion) if monto_inscripcion is not None else 5000
    monto_fmt = f"{monto_val:,}".replace(",", ".")
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:540px;margin:0 auto;padding:32px 24px;">
      <h2 style="color:#245b31;margin-bottom:8px;">Verificación de correo e inscripción</h2>
      <p style="color:#444;font-size:15px;">Hola <strong>{nombre}</strong>,</p>
      <p style="color:#444;font-size:15px;">
        Gracias por registrarte en <strong>Sociedad Rural Del Norte De Corrientes</strong>.
        Para completar tu ingreso como socio, seguí estos dos pasos:
      </p>
      <div style="text-align:center;margin:24px 0;">
        <a href="{url}" style="background:#357a38;color:#fff;padding:14px 32px;border-radius:8px;text-decoration:none;font-weight:bold;font-size:15px;display:inline-block;">
          1. Verificar mi correo electrónico
        </a>
      </div>
      <div style="background:#f4f9f4;border:1px solid #cce3ce;border-radius:12px;padding:18px 20px;margin:20px 0;">
        <p style="margin:0 0 8px 0;color:#1f4e2a;font-size:15px;font-weight:bold;">
          2. Pago de inscripción por única vez: ${monto_fmt}
        </p>
        <p style="margin:0 0 10px 0;color:#444;font-size:14px;line-height:1.5;">
          Antes de que el administrador apruebe tu alta para formar parte de la institución, debés abonar la inscripción inicial por única vez de <strong>${monto_fmt}</strong> mediante transferencia bancaria:
        </p>
        <ul style="margin:0;padding-left:18px;color:#333;font-size:14px;line-height:1.7;">
          <li><strong>Alias:</strong> LAPIZ.FLAUTA.INCA</li>
          <li><strong>CBU:</strong> 0940024530011053490013</li>
          <li><strong>Titular:</strong> Sociedad Rural del Norte de Corrientes</li>
        </ul>
        <p style="margin:10px 0 0 0;color:#555;font-size:13px;">
          Una vez realizada la transferencia, adjuntá el comprobante en la pantalla de confirmación de registro o envialo a administración indicando tu DNI/CUIT.
        </p>
      </div>
      <p style="color:#888;font-size:12px;">El enlace de verificación expira en 48 horas. Si no te registraste, ignorá este mensaje.</p>
    </div>
    """


def _html_aprobacion(nombre: str, login_url: str) -> str:
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:520px;margin:0 auto;padding:32px 24px;">
      <h2 style="color:#245b31;margin-bottom:8px;">Tu cuenta fue aprobada ✅</h2>
      <p style="color:#444;font-size:15px;">Hola <strong>{nombre}</strong>,</p>
      <p style="color:#444;font-size:15px;">
        Tu cuenta en <strong>Sociedad Rural Del Norte De Corrientes</strong> fue aprobada por el administrador.
        Ya podés ingresar al portal.
      </p>
      <div style="text-align:center;margin:32px 0;">
        <a href="{login_url}" style="background:#357a38;color:#fff;padding:14px 32px;border-radius:8px;text-decoration:none;font-weight:bold;font-size:15px;">
          Ingresar al Portal
        </a>
      </div>
    </div>
    """


def _html_reset_password(nombre: str, temporary_password: str, login_url: str) -> str:
    safe_nombre = html.escape((nombre or "Usuario").strip())
    safe_pass = html.escape(temporary_password or "")
    safe_url = html.escape(login_url or "https://sociedadruraldelnorte.agentech.ar/login")
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:520px;margin:0 auto;padding:32px 24px;color:#333;">
      <h2 style="color:#245b31;margin-bottom:8px;">Restablecimiento de contraseña 🔑</h2>
      <p style="color:#444;font-size:15px;">Hola <strong>{safe_nombre}</strong>,</p>
      <p style="color:#444;font-size:15px;">
        La administración de <strong>Sociedad Rural Del Norte De Corrientes</strong> restableció tu contraseña de acceso.
      </p>
      <div style="background:#f4eedd;border:1px solid #d9cfb6;border-radius:10px;padding:18px;margin:24px 0;text-align:center;">
        <p style="margin:0 0 6px 0;font-size:12px;text-transform:uppercase;letter-spacing:1px;color:#666;">
          Tu contraseña provisoria es:
        </p>
        <p style="margin:0;font-size:22px;font-weight:bold;letter-spacing:1.5px;color:#245b31;font-family:monospace;">
          {safe_pass}
        </p>
      </div>
      <p style="color:#444;font-size:14px;">
        Al ingresar por primera vez, la app te pedirá <strong>cambiar esta clave por una contraseña personal nueva</strong>.
      </p>
      <div style="text-align:center;margin:28px 0;">
        <a href="{safe_url}" style="background:#357a38;color:#fff;padding:14px 32px;border-radius:8px;text-decoration:none;font-weight:bold;font-size:15px;">
          Ingresar a la App / Portal
        </a>
      </div>
      <p style="color:#777;font-size:12px;border-top:1px solid #eee;padding-top:14px;">
        Si no solicitaste este restablecimiento, comunicate de inmediato con la administración de la Sociedad Rural.
      </p>
    </div>
    """
