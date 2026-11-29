import csv
import io
import os
import logging
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse

from core.config import BASE_DIR, TZ_ARGENTINA
from core.database import supabase
from core.security import get_current_admin

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Reportes"])


@router.get("/api/admin/reports/socios/excel")
def exportar_socios_excel(admin_user=Depends(get_current_admin)):
    """Genera un reporte en Excel (.xlsx) nativo con la lista de socios."""
    try:
        import pandas as pd

        logger.info("[REPORTS] Solicitando perfiles para rol: SOCIO, COMERCIO, ADMIN")
        res = (
            supabase.table("profiles")
            .select(
                "nombre_apellido, dni, email, telefono, estado, municipio, created_at, rol"
            )
            .in_("rol", ["SOCIO", "COMERCIO", "ADMIN"])
            .execute()
        )

        logger.info(f"[REPORTS] Datos encontrados: {len(res.data) if res.data else 0}")

        if not res.data:
            return JSONResponse(
                status_code=404, content={"detail": "No hay socios para exportar"}
            )

        df = pd.DataFrame(res.data)

        cols_map = {
            "nombre_apellido": "Nombre y Apellido",
            "dni": "DNI",
            "email": "Email",
            "telefono": "Teléfono",
            "estado": "Estado",
            "municipio": "Municipio",
            "created_at": "Fecha de Alta",
        }
        df = df[list(cols_map.keys())].rename(columns=cols_map)

        df["Fecha de Alta"] = pd.to_datetime(df["Fecha de Alta"]).dt.strftime(
            "%d/%m/%Y"
        )

        output = io.BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Socios")

            worksheet = writer.sheets["Socios"]
            for i, col in enumerate(df.columns):
                column_len = max(df[col].astype(str).str.len().max(), len(col)) + 2
                worksheet.column_dimensions[chr(65 + i)].width = min(column_len, 50)

        output.seek(0)

        return StreamingResponse(
            output,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": "attachment; filename=socios_sociedad_rural.xlsx"
            },
        )
    except Exception as e:
        logger.error(f"Error en reporte excel: {e}")
        raise HTTPException(status_code=500, detail="Error al generar el reporte Excel")


@router.get("/api/admin/reports/contabilidad/csv")
def exportar_contabilidad_csv(admin_user=Depends(get_current_admin)):
    """Genera un reporte CSV especializado para contabilidad con resumen de categorías."""
    try:
        res = (
            supabase.table("profiles")
            .select(
                "nombre_apellido, dni, email, telefono, estado, municipio, rol, es_profesional, titular_id, created_at, es_empleado_comercial, activo_empleado"
            )
            .execute()
        )

        if not res.data:
            raise HTTPException(status_code=404, detail="No hay datos para exportar")

        data = res.data

        conteos = {
            "Socio Común": 0,
            "Grupo Familiar": 0,
            "Profesional": 0,
            "Comercial": 0,
            "Empleados": 0,
            "Total General (Al día)": 0,
        }

        for p in data:
            rol = p.get("rol", "SOCIO")
            titular_id = p.get("titular_id")
            es_profesional = p.get("es_profesional", False)
            estado = p.get("estado", "PENDIENTE")
            es_empleado = p.get("es_empleado_comercial", False) and p.get("activo_empleado", True)

            if es_empleado:
                conteos["Empleados"] += 1
            elif rol == "COMERCIO":
                if titular_id:
                    conteos["Empleados"] += 1
                else:
                    conteos["Comercial"] += 1
            else:
                if titular_id:
                    conteos["Grupo Familiar"] += 1
                elif es_profesional:
                    conteos["Profesional"] += 1
                else:
                    conteos["Socio Común"] += 1

            if estado == "APROBADO":
                conteos["Total General (Al día)"] += 1

        output = io.StringIO()
        output.write("\ufeff")

        writer = csv.writer(output, delimiter=";", quoting=csv.QUOTE_MINIMAL)

        writer.writerow(["REPORTE DE CONTABILIDAD - SOCIEDAD RURAL DEL NORTE DE CORRIENTES"])
        writer.writerow(
            [
                "Fecha de Generación",
                datetime.now(TZ_ARGENTINA).strftime("%d/%m/%Y %H:%M:%S"),
            ]
        )
        writer.writerow([])

        writer.writerow(["DETALLE DE SOCIOS"])
        headers = [
            "Nombre y Apellido",
            "DNI/CUIT",
            "Email",
            "Teléfono",
            "Categoría",
            "Municipio",
            "Estado",
            "Fecha Alta",
        ]
        writer.writerow(headers)

        for p in data:
            rol = p.get("rol", "SOCIO")
            titular_id = p.get("titular_id")
            es_profesional = p.get("es_profesional", False)
            es_empleado = p.get("es_empleado_comercial", False) and p.get("activo_empleado", True)

            cat_label = "Socio Común"
            if es_empleado:
                cat_label = "Empleado Comercial"
            elif rol == "COMERCIO":
                cat_label = "Empleado Comercial" if titular_id else "Comercio"
            else:
                if titular_id:
                    cat_label = "Familiar (Adherente)"
                elif es_profesional:
                    cat_label = "Profesional"

            fecha_alta = (
                datetime.fromisoformat(p["created_at"].replace("Z", "+00:00")).strftime(
                    "%d/%m/%Y"
                )
                if p.get("created_at")
                else "-"
            )

            writer.writerow(
                [
                    p.get("nombre_apellido", "-"),
                    p.get("dni", "-"),
                    p.get("email", "-"),
                    p.get("telefono", "-"),
                    cat_label,
                    p.get("municipio", "No especificado"),
                    p.get("estado", "PENDIENTE"),
                    fecha_alta,
                ]
            )

        writer.writerow([])
        writer.writerow([])

        writer.writerow(["RESUMEN DE CATEGORÍAS"])
        writer.writerow(["Categoría", "Cantidad"])
        for cat, cant in conteos.items():
            writer.writerow([cat, cant])

        output.seek(0)
        return StreamingResponse(
            io.BytesIO(output.getvalue().encode("utf-8-sig")),
            media_type="text/csv",
            headers={
                "Content-Disposition": "attachment; filename=reporte_contabilidad_sr.csv"
            },
        )
    except Exception as e:
        logger.error(f"Error en reporte contabilidad: {e}")
        raise HTTPException(
            status_code=500, detail="Error al generar el reporte de contabilidad"
        )


@router.get("/api/admin/reports/socios/pdf")
def exportar_socios_pdf(admin_user=Depends(get_current_admin)):
    """Genera un reporte PDF con diseño institucional de los socios."""
    try:
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.platypus import (
            SimpleDocTemplate,
            Table,
            TableStyle,
            Paragraph,
            Spacer,
            Image,
        )
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib import colors
        from reportlab.lib.units import cm

        res = (
            supabase.table("profiles")
            .select("nombre_apellido, dni, estado, telefono, municipio, rol")
            .in_("rol", ["SOCIO", "COMERCIO", "ADMIN"])
            .execute()
        )
        logger.info(f"[REPORTS-PDF] Datos encontrados: {len(res.data) if res.data else 0}")
        data = res.data

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), topMargin=20)
        elements = []

        styles = getSampleStyleSheet()

        logo_path = "logo.jpg" if os.path.exists("logo.jpg") else os.path.join(BASE_DIR, "logo.jpg")
        if os.path.exists(logo_path):
            img = Image(logo_path, width=4 * cm, height=4 * cm)
            img.hAlign = "CENTER"
            elements.append(img)
            elements.append(Spacer(1, 10))

        elements.append(
            Paragraph("<b>SOCIEDAD RURAL DEL NORTE DE CORRIENTES</b>", styles["Title"])
        )
        elements.append(
            Paragraph("<b>INFORME ESTATUTARIO DE SOCIOS</b>", styles["Heading2"])
        )
        elements.append(Spacer(1, 10))
        elements.append(
            Paragraph(
                f"Fecha de reporte: {datetime.now(TZ_ARGENTINA).strftime('%d/%m/%Y %H:%M')}",
                styles["Normal"],
            )
        )
        elements.append(Spacer(1, 20))

        table_data = [
            ["SOCIO / NOMBRE Y APELLIDO", "DNI", "ESTADO", "TELÉFONO", "MUNICIPIO"]
        ]
        for s in data:
            nombre = s.get("nombre_apellido") or "-"
            dni = s.get("dni") or "-"
            estado = s.get("estado") or "-"
            tel = s.get("telefono") or "-"
            muni = s.get("municipio") or "No especificado"

            table_data.append([str(nombre), str(dni), str(estado), str(tel), str(muni)])

        t = Table(table_data, colWidths=[200, 80, 100, 100, 150])
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.Color(0.1, 0.4, 0.2)),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                    ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 10),
                    ("BOTTOMPADDING", (0, 0), (-1, 0), 10),
                    ("TOPPADDING", (0, 0), (-1, 0), 10),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("FONTSIZE", (0, 1), (-1, -1), 9),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ]
            )
        )
        elements.append(t)

        elements.append(Spacer(1, 30))
        elements.append(
            Paragraph(
                "Documento emitido por el Sistema de Gestión Digital - Sociedad Rural Del Norte De Corrientes.",
                styles["Italic"],
            )
        )

        doc.build(elements)
        buffer.seek(0)

        return StreamingResponse(
            buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": "attachment; filename=reporte_socios.pdf"},
        )
    except Exception as e:
        logger.error(f"Error en reporte PDF: {e}")
        raise HTTPException(status_code=500, detail="Error al generar reporte PDF")
