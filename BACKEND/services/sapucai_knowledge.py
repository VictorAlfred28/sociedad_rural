"""
Base de conocimiento institucional oficial de la Sociedad Rural del Norte de Corrientes (SRNC)
para el asistente virtual SapucAI.

Mantener aquí únicamente hechos, municipios, gestiones, convenios y secciones de la app
confirmados oficialmente. Cuando se incorporen nuevas gestiones o proyectos, actualizar
estas estructuras sin modificar la lógica del cliente de OpenAI.
"""

from typing import Dict, List

SRNC_IDENTIDAD: Dict[str, str] = {
    "nombre": "Sociedad Rural del Norte de Corrientes (SRNC)",
    "tipo_entidad": "Asociación civil",
    "fecha_fundacion": "26 de diciembre de 2024",
    "sede": "Itatí",
    "proposito": (
        "En cada municipio acompañamos a los pequeños y medianos productores. "
        "Escuchamos sus necesidades, los acompañamos en sus gestiones e impulsamos "
        "capacitaciones y proyectos junto con los municipios y otras instituciones de la región."
    ),
    "mirada_territorial": (
        "Tenemos una mirada integral del agro. Acompañamos a la ganadería, la agricultura "
        "y otras actividades productivas del territorio. Buscamos acercar el campo a la ciudad "
        "y la ciudad al campo, porque muchas familias productoras también trabajan, comercian "
        "o emprenden en sus pueblos. Invitamos a participar a quienes se interesan por el sector, "
        "tengan o no campo."
    ),
}

SRNC_MUNICIPIOS: List[str] = [
    "Itatí",
    "Ramada Paso",
    "San Cosme",
    "Paso de la Patria",
    "Santa Ana",
    "Corrientes Capital",
    "Riachuelo",
    "El Sombrero",
]

SRNC_QUE_HACEMOS: List[str] = [
    "Escuchamos a los productores y acompañamos sus gestiones ante municipios y organismos.",
    (
        "Trabajamos con municipios, organismos técnicos y sanitarios, universidades, "
        "instituciones educativas y consejos profesionales. En muchos proyectos participamos "
        "juntos desde el diseño y la difusión hasta la realización de las actividades."
    ),
    "Organizamos charlas, talleres y capacitaciones para productores, estudiantes y jóvenes vinculados al agro.",
    "Impulsamos convenios y beneficios para socios con comercios, profesionales e instituciones educativas de la región.",
    "Promovemos las fiestas patronales, los eventos locales y los lugares de interés turístico de los municipios donde trabajamos.",
]

SRNC_LOGROS_CONFIRMADOS: List[Dict[str, str]] = [
    {
        "tema": "Delegación de seguridad rural",
        "localidades": "Ramada Paso",
        "estado": "en funcionamiento",
        "instituciones": "junto con los municipios",
        "descripcion": (
            "Trabajamos junto con los municipios en la gestión y puesta en funcionamiento "
            "de una delegación de seguridad rural en Ramada Paso."
        ),
    },
    {
        "tema": "Entes emisores vinculados a trámites de SENASA",
        "localidades": "Ramada Paso y El Sombrero",
        "estado": "en funcionamiento",
        "instituciones": "junto con municipios y organismos vinculados a SENASA",
        "descripcion": (
            "Acompañamos la gestión y puesta en funcionamiento de entes emisores vinculados "
            "a trámites de SENASA en Ramada Paso y El Sombrero."
        ),
    },
    {
        "tema": "Ciclos de charlas y capacitaciones",
        "localidades": "distintos municipios de nuestra zona",
        "estado": "realizado / en marcha",
        "instituciones": "instituciones técnicas, sanitarias y educativas",
        "descripcion": (
            "Realizamos ciclos de charlas y capacitaciones en distintos municipios con la "
            "participación de instituciones técnicas, sanitarias y educativas."
        ),
    },
    {
        "tema": "Convenios con instituciones educativas y profesionales",
        "localidades": "región norte de Corrientes",
        "estado": "firmado",
        "instituciones": "CPIAC (convenio marco) e instituciones educativas y profesionales",
        "descripcion": (
            "Firmamos convenios de trabajo conjunto con instituciones educativas y profesionales, "
            "entre ellos un convenio marco con el CPIAC."
        ),
    },
    {
        "tema": "App oficial de la SRNC",
        "localidades": "los ocho municipios",
        "estado": "en funcionamiento",
        "instituciones": "Sociedad Rural del Norte de Corrientes",
        "descripcion": (
            "Desarrollamos y publicamos nuestra app para acercar servicios, beneficios e "
            "información a los socios y a la comunidad."
        ),
    },
]

SRNC_APP_OFRECE: List[str] = [
    (
        "Carnet digital (sección 'Ñande Pasaporte' en Inicio): los socios pueden acceder a su "
        "credencial digital con QR."
    ),
    (
        "Beneficios del Socio (sección 'Beneficios del Socio' en Inicio): beneficios y descuentos "
        "de comercios, profesionales e instituciones educativas, vinculados tanto al agro como a "
        "la vida cotidiana."
    ),
    (
        "Agenda y Novedades (sección 'Agenda Rural' en Inicio o 'NOVEDADES' en el menú inferior): "
        "fiestas patronales, eventos locales, lugares de interés turístico, actividades y "
        "novedades institucionales filtrables por localidad."
    ),
    (
        "Instituciones Adheridas (sección 'Instituciones Adheridas' en Inicio): las instituciones "
        "y los consejos profesionales que cuentan con una cuenta pueden compartir sus datos de "
        "contacto y publicar charlas, cursos, talleres, servicios y otras actividades formativas "
        "de interés para los productores."
    ),
    (
        "Aportes / Cuotas (sección 'Aportes / Cuotas' en Inicio): para consultar cuotas y gestión "
        "de aportes."
    ),
]

SRNC_CONTACTO_OFICIAL = "Soporte oficial en la app (botón 'Soporte' en SapucAI o WhatsApp institucional +54 9 3794 35-2784)"

SRNC_EJEMPLO_QUIENES_SOMOS = """Somos la Sociedad Rural del Norte de Corrientes. Tenemos sede en Itatí y trabajamos en Itatí, Ramada Paso, San Cosme, Paso de la Patria, Santa Ana, Corrientes Capital, Riachuelo y El Sombrero. En cada municipio acompañamos a los pequeños y medianos productores en sus gestiones y organizamos capacitaciones y proyectos junto con los municipios y otras instituciones.

Trabajamos con la ganadería, la agricultura y otras actividades productivas de la región. Por ejemplo, acompañamos la puesta en funcionamiento de una delegación de seguridad rural en Ramada Paso y de entes emisores para trámites vinculados a SENASA en Ramada Paso y El Sombrero.

También contamos con una app donde podés consultar beneficios para socios, capacitaciones y actividades de los municipios. Si querés, te cuento qué hicimos en tu localidad o dónde consultar cómo asociarte."""
