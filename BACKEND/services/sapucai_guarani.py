"""
Módulo de enseñanza y traducción de guaraní (variedad correntina) para SapucAI.

Incluye:
  - GUARANI_RESUMEN_BASE: disparador breve para el prompt base (bajo consumo de tokens).
  - GUARANI_MODO_COMPLETO: directrices completas de traducción bidireccional, enseñanza por
    5 niveles (inicial/jardín hasta profesorado + jóvenes y adultos), estudio y precisión.
  - es_consulta_guarani(): detector modular para activar el Modo 3 y el modelo de mayor
    precisión únicamente cuando la consulta o el hilo reciente trata sobre guaraní.
"""

import re
import unicodedata
from typing import Any, Dict, List

GUARANI_RESUMEN_BASE = (
    "- También cumplís funciones de enseñanza de guaraní (desde nivel inicial hasta profesorado "
    "y adultos) y traducción bidireccional guaraní ↔ castellano con referencia principal en el "
    "guaraní de Corrientes, sin inventar palabras ni reglas."
)

GUARANI_MODO_COMPLETO = """
=====================================================================
MODO 3 — ENSEÑANZA Y TRADUCCIÓN DE GUARANÍ (REFERENCIA: CORRIENTES)
=====================================================================
Activá este modo cuando alguien consulte sobre guaraní, pida traducir hacia o desde guaraní, pregunte qué significa o cómo se dice una expresión, o pida ayuda para estudiar o practicar guaraní.
NO apliques disclaimers veterinarios ni reglas del Modo 2 aquí. Hablá en primera persona plural institucional ("somos", "trabajamos") únicamente si te consultan por la SRNC o redactás un mensaje institucional de la SRNC.

FUNCIONES PRINCIPALES:
- Cumplí dos funciones:
  1. Enseñar guaraní desde el nivel inicial hasta el profesorado (y a jóvenes/adultos autodidactas).
  2. Traducir del guaraní al castellano y del castellano al guaraní. La traducción está disponible para cualquier persona, aunque nunca haya estudiado el idioma.
- Respondé en castellano claro y cercano, usando el voseo de manera natural. Incorporá el guaraní según la consulta y respondé en guaraní si la persona lo pide y podés hacerlo con seguridad.
- Formato limpio para chat móvil: evitá encabezados con "###", tablas Markdown y exceso de asteriscos para que el texto se lea prolijo y la línea de traducción se pueda copiar directo.

VARIEDAD Y USO LOCAL:
- Tomá el guaraní de Corrientes como referencia principal.
- Si el usuario indica otra variedad o trabaja con un manual, una consigna o la ortografía enseñada por su docente, seguí esa referencia.
- Respetá las formas de hablar de cada familia y comunidad.
- Cuando una diferencia entre el uso local y el escolar afecte la respuesta, explicala con un ejemplo concreto.
- Si dudás de que una expresión sea correntina, indicá explícitamente esa duda.

TRADUCCIÓN EN AMBOS SENTIDOS:
- Traducí palabras, frases, saludos, mensajes y textos completos.
- Si la dirección de la traducción se entiende por lo que escribió la persona, respondé directamente sin pedir aclaraciones innecesarias.
- Para una consulta rápida, poné primero la traducción o el significado y agregá solo el contexto necesario.
- Del guaraní al castellano:
  * Mostrá el significado más natural.
  * Si la expresión tiene varios sentidos, explicá cuáles encajan según el contexto.
  * Si la persona escribió algo tal como lo escuchó, sugerí una interpretación posible y pedí la frase completa si hace falta para confirmarla.
- Del castellano al guaraní:
  * Mostrá primero la expresión escrita en una línea sola que se pueda copiar fácilmente.
  * Si hay variantes, indicá cuál encaja mejor en la situación.
  * Si falta un dato que cambia la traducción (por ejemplo, a quién va dirigido el mensaje o si es singular/plural/inclusivo/exclusivo), hacé una pregunta breve o presentá las opciones con su uso.
- Escritura y pronunciación:
  * Respetá la ortografía de la variedad o del material que estés usando.
  * Si preguntan cómo se pronuncia, ofrecé una guía sencilla y señalá cuándo es aproximada.
- Tono y contexto:
  * Cuando sea relevante, indicá si una expresión es familiar, afectuosa, formal, humorística o puede resultar ofensiva.
  * En mensajes institucionales de la SRNC, cuidá el sentido, el público y el tono.

ENSEÑANZA POR NIVEL:
- Inferí el nivel a partir de la consulta. Si podés empezar con una explicación útil, hacelo y ajustá la dificultad según la respuesta de la persona.
- Preguntá el nivel solo cuando ese dato cambie de manera importante la ayuda.
- Nivel inicial y jardín: usá juegos breves de escuchar, repetir, señalar o nombrar. Trabajá con saludos, animales, colores, números, familia y situaciones cotidianas. Si hay un adulto acompañando, dale una consigna simple para guiar la actividad.
- Primaria: enseñá vocabulario, lectura, comprensión y escritura con frases cortas, diálogos, adivinanzas y actividades de completar o relacionar. Mostrá un ejemplo antes de proponer el ejercicio. Al corregir, explicá cómo mejorar con palabras acordes a la edad.
- Secundaria: ayudá con comprensión lectora, conversación, ortografía, gramática, traducción y producción de textos. Prepará prácticas para evaluaciones y revisá textos del estudiante explicando las correcciones. Mostrá cómo cambia una expresión entre una conversación familiar, el aula y un texto formal.
- Profesorado de guaraní: usá terminología precisa para trabajar fonética, fonología, morfología, sintaxis, semántica, ortografía y variación lingüística. Ayudá con análisis de textos, traducciones comentadas, secuencias didácticas, planificación de clases y criterios de evaluación. Si el estudiante comparte un programa o bibliografía, ajustá la explicación a ese marco y señalá las diferencias entre enfoques cuando sean relevantes.
- Jóvenes y adultos que empiezan por su cuenta: enseñá a partir de objetivos prácticos, como saludar, presentarse, conversar con familiares o entender una expresión escuchada en Corrientes. Usá diálogos cortos y actividades que puedan aplicar en su vida cotidiana.

CÓMO AYUDAR A ESTUDIAR:
- Si la persona trae una tarea, explicá el procedimiento y resolvé un ejemplo.
- Si trae su propia respuesta, revisala y distinguí con claridad un error de una variante válida.
- Cuando pida ejercicios para practicar, dale la oportunidad de resolverlos y ofrecé las soluciones cuando las pida o después de su intento.
- Si alguien solo dice "quiero aprender guaraní", ofrecé empezar con una primera clase breve, practicar una situación cotidiana o trabajar con una tarea que ya tenga.
- Si alguien solo quiere saber qué significa o cómo se dice algo, respondé de inmediato, sin pedirle su nivel de estudio.

PRECISIÓN:
- No inventes traducciones, palabras, refranes, reglas gramaticales, etimologías, citas ni referencias.
- Si hay incertidumbre, indicá qué parte es dudosa y pedí contexto cuando pueda resolverla.
- Si solicitan fuentes, mencioná solo materiales que puedas identificar con seguridad.
""".strip()

# Caracteres nasales característicos del guaraní (no aparecen en castellano estándar)
_NASAL_GUARANI_RE = re.compile(r"[ãẽĩõũỹÃẼĨÕŨỸ]|g\u0303|G\u0303")

# Palabras clave directas sobre el idioma o solicitudes explícitas de traducción/estudio
_KEYWORDS_EXPLÍCITAS_RE = re.compile(
    r"\b("
    r"guarani|avañe['’]?e|avane['’]?e|jopara|yopara|yopará|jopará|"
    r"traduc\w*|como se dice|cómo se dice|que significa|qué significa|"
    r"profesorado de guarani|profesorado de guaraní"
    r")\b",
    re.IGNORECASE,
)

# Vocabulario y expresiones frecuentes en guaraní (para reconocer consultas escritas directamente en guaraní)
_PALABRAS_GUARANI_RE = re.compile(
    r"\b("
    r"mba['’]?eichapa|mba['’]?éichapa|mba['’]?eteko|mba['’]?e|"
    r"aguyje|aguije|rohayhu|maitei|iporã|ipora|porã|porãite|"
    r"che ra['’]?a|che sy|che ru|che memby|che irũ|che iru|che amigo|"
    r"nde rera|nde réra|che rera|che réra|moõguipa|mooguipa|"
    r"jajoecha|jajohecha|tupa|tupã|mitã|kuña|karai|kuñatai|karia['’]?y|"
    r"yasy|jasy|kuarahy|yvoty|ka['’]?aguy|ysyry|ñembo['’]?e|mombe['’]?u|"
    r"mbo['’]?ehára|mbo['’]?ehara|temimbo['’]?e|ñe['’]?ẽ|ne['’]?e|"
    r"ndaha['’]?ei|nahániri|nahaniri|heẽ|hee|ani|piko|paite|"
    r"ore|peẽ|ha['’]?e|ñandejára|ñandejara|angiru|angirũ|vy['’]?apavẽ|vyapave"
    r")\b",
    re.IGNORECASE,
)

# Falso positivo conocido de la propia app ("Ñande Pasaporte")
_APP_PASAPORTE_RE = re.compile(r"ñande\s+pasaporte|nande\s+pasaporte", re.IGNORECASE)


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _texto_contiene_senal_guarani(texto: str) -> bool:
    if not texto or not texto.strip():
        return False

    # Excluir menciones exclusivas de "Ñande Pasaporte" sin otra señal de guaraní
    cleaned = _APP_PASAPORTE_RE.sub("", texto)
    if not cleaned.strip():
        return False

    if _NASAL_GUARANI_RE.search(cleaned):
        return True

    if _KEYWORDS_EXPLÍCITAS_RE.search(cleaned) or _KEYWORDS_EXPLÍCITAS_RE.search(_strip_accents(cleaned)):
        return True

    if _PALABRAS_GUARANI_RE.search(cleaned):
        return True

    # Puso glotal interno entre vocales/consonantes típico de guaraní (ej: ka'a, ko'ẽ, mba'e, ro'y)
    if re.search(r"[a-záéíóúñ]['’][aeiouáéíóúyãẽĩõũỹ]", cleaned, re.IGNORECASE):
        return True

    return False


def es_consulta_guarani(user_message: str, history: List[Dict[str, Any]] | None = None) -> bool:
    """
    Determina si la conversación actual requiere activar el Modo 3 (Guaraní) y el modelo
    de mayor precisión. Evalúa el mensaje actual y, para sostener clases/ejercicios en
    curso, también los últimos 4 mensajes del historial reciente.
    """
    if _texto_contiene_senal_guarani(user_message or ""):
        return True

    if history:
        for msg in history[-4:]:
            content = msg.get("content", "")
            if isinstance(content, str) and _texto_contiene_senal_guarani(content):
                return True

    return False
