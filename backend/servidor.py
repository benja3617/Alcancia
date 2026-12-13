"""Crea la aplicación Flask y registra todas las rutas.

Ejecutar desde la carpeta mi_proyecto con:
    python -m backend.servidor
"""

import math

from flask import Flask, jsonify, request

from backend.db import crear_tablas
from backend.excepciones import ErrorApp
from backend.rutas import auth, cuadre, espacios, objetivos, plan, presupuestos

app = Flask(__name__)
app.json.ensure_ascii = False  # que "sesión" se vea como "sesión" y no como "sesión"
crear_tablas()  # asegura que la base de datos exista antes de atender solicitudes

# Cada Blueprint trae su grupo de rutas
app.register_blueprint(auth.bp)
app.register_blueprint(espacios.bp)
app.register_blueprint(objetivos.bp)
app.register_blueprint(plan.bp)
app.register_blueprint(cuadre.bp)
app.register_blueprint(presupuestos.bp)


@app.errorhandler(ErrorApp)
def manejar_error_app(error: ErrorApp):
    """Convierte cualquier ErrorApp lanzado en una ruta en una respuesta JSON.

    Gracias a esto, las rutas no necesitan try/except: solo hacen  raise NoEncontrado(...)
    """
    return jsonify({"error": str(error)}), error.codigo_http


@app.errorhandler(NotImplementedError)
def manejar_todo_pendiente(error: NotImplementedError):
    """Mientras haya TODOs sin completar, se responde 501 diciendo cuál falta."""
    return jsonify({"error": f"Falta completar un TODO: {error}"}), 501


@app.get("/api/salud")
def salud():
    return jsonify({"estado": "ok"})


# ---------- Etapa 1: calculadora simple (el planificador real llega en la etapa 5) ----------

def calcular_plan(meta: int, ahorrado: int, semanas: int) -> dict:
    falta = max(meta - ahorrado, 0)
    por_semana = math.ceil(falta / semanas)
    return {"falta": falta, "por_semana": por_semana}


@app.post("/api/planificar")
def planificar() -> tuple:
    datos = request.get_json(silent=True)

    if not isinstance(datos, dict):
        return jsonify({"error": "Debes enviar un objeto JSON"}), 400

    for campo in ("meta", "ahorrado", "semanas"):
        if campo not in datos:
            return jsonify({"error": f"Falta el campo '{campo}'"}), 400

    meta = datos["meta"]
    ahorrado = datos["ahorrado"]
    semanas = datos["semanas"]

    for valor in (meta, ahorrado, semanas):
        if isinstance(valor, bool) or not isinstance(valor, int):
            return jsonify({"error": "meta, ahorrado y semanas deben ser enteros"}), 400

    if meta <= 0:
        return jsonify({"error": "meta debe ser mayor que 0"}), 400
    if ahorrado < 0:
        return jsonify({"error": "ahorrado no puede ser negativo"}), 400
    if semanas <= 0:
        return jsonify({"error": "semanas debe ser mayor que 0"}), 400

    return jsonify(calcular_plan(meta, ahorrado, semanas)), 200


# Siempre al final: app.run() bloquea, así que todo lo que esté
# debajo de esta línea nunca se ejecutaría.
if __name__ == "__main__":
    app.run(debug=True, port=5000)
