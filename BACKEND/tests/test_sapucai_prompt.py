import sys
import types
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def test_conocimiento_srnc_contiene_los_8_municipios_y_datos_oficiales():
    from services.sapucai_knowledge import (
        SRNC_IDENTIDAD,
        SRNC_LOGROS_CONFIRMADOS,
        SRNC_MUNICIPIOS,
    )

    assert len(SRNC_MUNICIPIOS) == 8
    esperados = {
        "Itatí",
        "Ramada Paso",
        "San Cosme",
        "Paso de la Patria",
        "Santa Ana",
        "Corrientes Capital",
        "Riachuelo",
        "El Sombrero",
    }
    assert set(SRNC_MUNICIPIOS) == esperados
    assert SRNC_IDENTIDAD["fecha_fundacion"] == "26 de diciembre de 2024"
    assert SRNC_IDENTIDAD["sede"] == "Itatí"
    assert len(SRNC_LOGROS_CONFIRMADOS) >= 5


def test_prompt_builder_separa_modo_institucional_y_tecnico_con_voseo():
    from services.sapucai_knowledge import SRNC_MUNICIPIOS
    from services.sapucai_prompt_builder import build_system_prompt

    prompt = build_system_prompt()

    # Identidad y voseo argentino
    assert "Sos SapucAI" in prompt
    assert "voseo" in prompt.lower()
    assert "primera persona del plural" in prompt.lower()

    # Todos los 8 municipios y logros clave
    for municipio in SRNC_MUNICIPIOS:
        assert municipio in prompt
    assert "26 de diciembre de 2024" in prompt
    assert "seguridad rural" in prompt.lower()
    assert "SENASA" in prompt
    assert "CPIAC" in prompt

    # Reglas de veracidad y separación de modos
    assert "MODO 1 — CONSULTAS INSTITUCIONALES" in prompt
    assert "MODO 2 — ASESORAMIENTO TÉCNICO" in prompt
    assert "NO mezcles las reglas de diagnóstico veterinario" in prompt
    assert "Nunca inventes datos institucionales" in prompt

    # Secciones reales de la app
    assert "Ñande Pasaporte" in prompt
    assert "Beneficios del Socio" in prompt
    assert "Instituciones Adheridas" in prompt

    # Preservación del alcance técnico / emergencias
    assert "EMERGENCIAS" in prompt
    assert "INTA" in prompt


def test_prompt_builder_soporta_contexto_adicional_opcional():
    from services.sapucai_prompt_builder import build_system_prompt

    prompt = build_system_prompt(extra_context="Próximo remate confirmado: 15 de diciembre en Itatí.")
    assert "CONTEXTO ADICIONAL VIGENTE" in prompt
    assert "15 de diciembre en Itatí" in prompt


def test_chat_service_usa_prompt_modular_y_mantiene_compatibilidad():
    # Asegurar importación aunque openai no esté configurado con API key
    if "openai" not in sys.modules:
        fake_openai = types.ModuleType("openai")
        fake_openai.OpenAI = lambda *a, **kw: None
        fake_openai.AuthenticationError = Exception
        fake_openai.RateLimitError = Exception
        fake_openai.APIConnectionError = Exception
        fake_openai.APIStatusError = Exception
        sys.modules["openai"] = fake_openai

    import chat_service as cs

    sys_msg = cs.chat_service.get_system_prompt()
    assert sys_msg["role"] == "system"
    assert "Sociedad Rural del Norte de Corrientes" in sys_msg["content"]
    assert "Ramada Paso" in sys_msg["content"]
    assert "El Sombrero" in sys_msg["content"]
    assert cs.SYSTEM_PROMPT == sys_msg["content"]
