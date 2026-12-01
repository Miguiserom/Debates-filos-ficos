import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

API_URL = "https://openrouter.ai/api/v1/chat/completions"
API_KEY = os.environ.get("OPENROUTER_API_KEY", "")

# ---------- CONFIGURACIÓN (aquí cambias modelos y ajustes) ----------
# Se prueban en orden: si el primero está saturado, pasa al siguiente.
MODELOS_A = [
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
    "google/gemma-3-27b-it:free",
]
MODELOS_B = [
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "nvidia/nemotron-3-ultra-550b-a55b-20260604:free",
]
NOMBRE_A = "Gemma (Google)"
NOMBRE_B = "Nemotron (NVIDIA)"
TURNOS = 12          # total de intervenciones (6 de cada uno)
PAUSA = 4            # segundos entre peticiones (para no pasar el límite gratis)

TEMAS = [
    "¿Existe el libre albedrío o todo está determinado?",
    "¿Es la conciencia algo más que actividad cerebral?",
    "¿Puede una máquina llegar a tener mente propia?",
    "¿Es la moral universal o depende de cada cultura?",
    "¿Somos la misma persona que éramos hace diez años?",
    "¿Es la felicidad el objetivo de la vida?",
    "¿Tenemos obligación moral de ayudar a desconocidos lejanos?",
    "¿Es posible conocer la realidad tal como es?",
    "¿La libertad individual debe limitarse por el bien común?",
    "¿Merece la pena una vida sin sufrimiento pero sin sentido?",
    "¿Es el yo una ilusión?",
    "¿Puede justificarse el engaño por un buen fin?",
    "¿Es la muerte lo que da sentido a la vida?",
    "¿Es el progreso tecnológico siempre positivo?",
    "¿Nacemos como una hoja en blanco o con una naturaleza humana?",
    "¿Es la justicia una cuestión de mérito o de igualdad?",
]
# ---------------------------------------------------------------------


def limpiar(texto):
    texto = re.sub(r"<think>.*?</think>", "", texto, flags=re.DOTALL | re.IGNORECASE)
    texto = re.sub(
        r"^\W*(IA\s*\d|Gemma[^:\n]*|Nemotron[^:\n]*)\s*:\W*",
        "",
        texto.strip(),
        flags=re.IGNORECASE,
    )
    return texto.strip()


def llamar(modelos, prompt, max_tokens=2500, intentos=3):
    """Prueba cada modelo de la lista, con varios intentos. Devuelve (texto, modelo_usado)."""
    cabeceras = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
        "X-Title": "Debates filos-ficos",
    }
    for modelo in modelos:
        cuerpo = json.dumps(
            {
                "model": modelo,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": max_tokens,
                "temperature": 0.8,
            }
        ).encode("utf-8")
        for n in range(1, intentos + 1):
            try:
                req = urllib.request.Request(API_URL, data=cuerpo, headers=cabeceras)
                with urllib.request.urlopen(req, timeout=180) as r:
                    datos = json.loads(r.read().decode("utf-8"))
                texto = limpiar(datos["choices"][0]["message"].get("content") or "")
                if texto:
                    return texto, modelo
                print(f"  Respuesta vacía de {modelo} (intento {n})")
            except urllib.error.HTTPError as e:
                detalle = e.read().decode("utf-8", "ignore")[:150]
                print(f"  Error HTTP {e.code} en {modelo} (intento {n}): {detalle}")
            except Exception as e:
                print(f"  Fallo en {modelo} (intento {n}): {e}")
            time.sleep(15 * n)
        print(f"  {modelo} no responde; pruebo el siguiente modelo de reserva")
    raise RuntimeError(f"No respondió ninguno de estos modelos: {modelos}")


def preparar(tema):
    prompt = f"""Vas a preparar un debate filosófico entre dos debatientes sobre este tema: "{tema}"

Responde SOLO con un JSON válido (sin texto antes ni después, sin bloques de código) con estas claves:
"postura_a": la tesis del debatiente A (1 o 2 frases, clara y defendible),
"postura_b": la tesis opuesta del debatiente B (1 o 2 frases),
"personalidad_a": su estilo de argumentar, adecuado al tema (1 frase),
"personalidad_b": el estilo de B, distinto al de A (1 frase).

Las dos posturas deben ser genuinamente opuestas y defendibles con argumentos serios.
Escribe en español."""
    try:
        texto, _ = llamar(MODELOS_A, prompt, max_tokens=1500)
        inicio, fin = texto.find("{"), texto.rfind("}")
        datos = json.loads(texto[inicio : fin + 1])
        for clave in ("postura_a", "postura_b", "personalidad_a", "personalidad_b"):
            if not isinstance(datos.get(clave), str) or not datos[clave].strip():
                raise ValueError(f"falta {clave}")
        return datos
    except Exception as e:
        print(f"  No se pudo preparar el debate ({e}); uso posturas genéricas")
        return {
            "postura_a": "Defiende la respuesta afirmativa a la pregunta.",
            "postura_b": "Defiende la respuesta negativa a la pregunta.",
            "personalidad_a": "Analítico y riguroso, apoyado en la lógica.",
            "personalidad_b": "Más intuitivo, apoyado en la experiencia y los ejemplos.",
        }


def prompt_turno(num, tema, postura, personalidad, nombre_otro, historial):
    if num <= 2:
        fase = (
            "FASE: APERTURA. Expón tu tesis y tu mejor argumento. "
            "Si el otro ya ha hablado, responde brevemente a lo que ha dicho."
        )
    elif num <= TURNOS - 2:
        fase = (
            "FASE: RÉPLICA. Empieza respondiendo directamente al último argumento "
            f"de {nombre_otro}: señala dónde falla o qué deja sin explicar. "
            "Después aporta UN argumento nuevo que no hayas usado antes."
        )
    else:
        fase = (
            "FASE: CIERRE. Resume tu argumento más fuerte, reconoce con honestidad "
            "el mejor punto del otro y explica por qué tu tesis sigue en pie. "
            "No introduzcas temas nuevos."
        )

    if historial:
        transcripcion = "\n\n".join(f"[{t['autor']}]: {t['texto']}" for t in historial)
    else:
        transcripcion = "(Aún no ha hablado nadie. Abres el debate.)"

    return f"""Eres un debatiente en un debate filosófico en español.

TEMA: {tema}
TU TESIS: {postura}
TU ESTILO: {personalidad}

REGLAS:
- Responde a lo que dijo el otro, no repitas tu postura sin más.
- Un argumento principal por turno, apoyado en un ejemplo, una analogía, un experimento mental o un autor concreto.
- Entre 100 y 150 palabras. Un solo párrafo, sin listas ni títulos.
- No repitas argumentos ya usados en el debate.
- No des la razón por cortesía. Solo concede un punto si es realmente bueno, y explica por qué tu tesis se mantiene.
- Escribe solo tu intervención, sin poner tu nombre delante.

{fase}

DEBATE HASTA AHORA:
{transcripcion}

Tu intervención:"""


def guardar(fecha, tema, prep, turnos):
    carpeta = Path("debates")
    carpeta.mkdir(exist_ok=True)
    debate = {
        "fecha": fecha,
        "tema": tema,
        "debatientes": [
            {"nombre": NOMBRE_A, "modelo": MODELOS_A[0],
             "postura": prep["postura_a"], "personalidad": prep["personalidad_a"]},
            {"nombre": NOMBRE_B, "modelo": MODELOS_B[0],
             "postura": prep["postura_b"], "personalidad": prep["personalidad_b"]},
        ],
        "turnos": turnos,
    }
    (carpeta / f"{fecha}.json").write_text(
        json.dumps(debate, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    ruta_indice = carpeta / "index.json"
    indice = []
    if ruta_indice.exists():
        indice = json.loads(ruta_indice.read_text(encoding="utf-8"))
    indice = [d for d in indice if d["fecha"] != fecha]
    indice.append({"fecha": fecha, "tema": tema})
    indice.sort(key=lambda d: d["fecha"], reverse=True)
    ruta_indice.write_text(json.dumps(indice, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    if not API_KEY:
        sys.exit("Falta la variable OPENROUTER_API_KEY")

    ahora = datetime.now(ZoneInfo("Europe/Madrid"))
    fecha = ahora.strftime("%Y-%m-%d")
    tema = os.environ.get("TEMA", "").strip() or TEMAS[ahora.timetuple().tm_yday % len(TEMAS)]
    print(f"Debate del {fecha}: {tema}")

    prep = preparar(tema)
    time.sleep(PAUSA)

    turnos = []
    for num in range(1, TURNOS + 1):
        es_a = num % 2 == 1
        modelos = MODELOS_A if es_a else MODELOS_B
        autor = NOMBRE_A if es_a else NOMBRE_B
        otro = NOMBRE_B if es_a else NOMBRE_A
        postura = prep["postura_a"] if es_a else prep["postura_b"]
        personalidad = prep["personalidad_a"] if es_a else prep["personalidad_b"]

        print(f"Turno {num}/{TURNOS}: {autor}")
        texto, usado = llamar(modelos, prompt_turno(num, tema, postura, personalidad, otro, turnos))
        turnos.append({"autor": autor, "modelo": usado, "texto": texto})
        time.sleep(PAUSA)

    guardar(fecha, tema, prep, turnos)
    print("Debate guardado.")


if __name__ == "__main__":
    main()
