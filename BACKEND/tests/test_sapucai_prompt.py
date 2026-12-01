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


def test_detector_guarani_reconoce_consultas_y_evita_falsos_positivos():
    from services.sapucai_guarani import es_consulta_guarani

    # Casos positivos directos
    assert es_consulta_guarani("Quiero aprender guaraní") is True
    assert es_consulta_guarani("¿Cómo se dice buenos días en guaraní?") is True
    assert es_consulta_guarani("Traducime: Mba'éichapa reiko") is True
    assert es_consulta_guarani("Qué significa rohayhu") is True
    assert es_consulta_guarani("Aguyje che irũ") is True
    assert es_consulta_guarani("Necesito ayuda con morfología para el profesorado de guaraní") is True
    assert es_consulta_guarani("Iporãiterei ko ára") is True

    # Continuidad de conversación por historial reciente
    assert es_consulta_guarani(
        "Dame otro ejercicio más fácil",
        history=[{"role": "user", "content": "Quiero practicar guaraní nivel primaria"}],
    ) is True

    # Casos negativos (NO deben activar gpt-4o de guaraní)
    assert es_consulta_guarani("¿Quiénes son y qué hacen?") is False
    assert es_consulta_guarani("Mi ternero tiene fiebre desde ayer") is False
    assert es_consulta_guarani("¿Dónde veo mi Ñande Pasaporte?") is False
    assert es_consulta_guarani("¿Cuánto sale la cuota mensual?") is False


def test_prompt_guarani_incluye_variedad_correntina_5_niveles_y_precision():
    from services.sapucai_prompt_builder import build_system_prompt

    prompt_base = build_system_prompt(include_guarani_full=False)
    prompt_guarani = build_system_prompt(include_guarani_full=True)

    # El base tiene solo el resumen corto, el completo inyecta el Modo 3 entero
    assert "MODO 3 — ENSEÑANZA Y TRADUCCIÓN DE GUARANÍ" not in prompt_base
    assert "MODO 3 — ENSEÑANZA Y TRADUCCIÓN DE GUARANÍ" in prompt_guarani

    # Variedad local y traducción bidireccional
    assert "guaraní de Corrientes" in prompt_guarani
    assert "Del guaraní al castellano" in prompt_guarani
    assert "Del castellano al guaraní" in prompt_guarani
    assert "en una línea sola que se pueda copiar" in prompt_guarani

    # Los 5 niveles de enseñanza
    assert "Nivel inicial y jardín" in prompt_guarani
    assert "Primaria" in prompt_guarani
    assert "Secundaria" in prompt_guarani
    assert "Profesorado de guaraní" in prompt_guarani
    assert "Jóvenes y adultos que empiezan por su cuenta" in prompt_guarani

    # Estudio y precisión estricta
    assert "quiero aprender guaraní" in prompt_guarani
    assert "sin pedirle su nivel de estudio" in prompt_guarani
    assert "No inventes traducciones, palabras, refranes, reglas gramaticales, etimologías, citas ni referencias" in prompt_guarani

    # Modos 1 y 2 siguen presentes sin regresión
    assert "MODO 1 — CONSULTAS INSTITUCIONALES" in prompt_guarani
    assert "MODO 2 — ASESORAMIENTO TÉCNICO" in prompt_guarani


def test_chat_service_enruta_guarani_a_gpt4o_y_mantiene_mini_en_resto():
    from unittest.mock import MagicMock, patch

    if "openai" not in sys.modules:
        fake_openai = types.ModuleType("openai")
        fake_openai.OpenAI = lambda *a, **kw: None
        fake_openai.AuthenticationError = Exception
        fake_openai.RateLimitError = Exception
        fake_openai.APIConnectionError = Exception
        fake_openai.APIStatusError = Exception
        sys.modules["openai"] = fake_openai

    import chat_service as cs

    fake_client = MagicMock()
    fake_resp = types.SimpleNamespace(
        choices=[types.SimpleNamespace(message=types.SimpleNamespace(content="Mba'éichapa"))],
        usage=types.SimpleNamespace(total_tokens=120),
    )
    fake_client.chat.completions.create.return_value = fake_resp

    svc = cs.ChatService(model="gpt-4o-mini", guarani_model="gpt-4o")
    svc._ready = True

    def _run_coro(coro):
        try:
            coro.send(None)
        except StopIteration as stop:
            return stop.value
        raise AssertionError("Coroutine did not finish synchronously")

    with patch.object(cs, "client", fake_client):
        # 1. Consulta de guaraní → gpt-4o, temp 0.35, max_tokens 1500, Modo 3 inyectado
        _run_coro(svc.get_response(history=[], user_message="¿Cómo se dice buen día en guaraní?"))
        kwargs_g = fake_client.chat.completions.create.call_args.kwargs
        assert kwargs_g["model"] == "gpt-4o"
        assert kwargs_g["temperature"] == 0.35
        assert kwargs_g["max_tokens"] == 1500
        assert "MODO 3 — ENSEÑANZA Y TRADUCCIÓN DE GUARANÍ" in kwargs_g["messages"][0]["content"]

        # 2. Consulta general institucional → gpt-4o-mini, temp 0.5, max_tokens 1000, sin Modo 3 completo
        _run_coro(svc.get_response(history=[], user_message="¿Quiénes son y dónde trabajan?"))
        kwargs_n = fake_client.chat.completions.create.call_args.kwargs
        assert kwargs_n["model"] == "gpt-4o-mini"
        assert kwargs_n["temperature"] == 0.5
        assert kwargs_n["max_tokens"] == 1000
        assert "MODO 3 — ENSEÑANZA Y TRADUCCIÓN DE GUARANÍ" not in kwargs_n["messages"][0]["content"]
