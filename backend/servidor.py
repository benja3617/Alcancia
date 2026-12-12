from flask import Flask, jsonify, request
import math
app = Flask(__name__)


@app.get("/api/salud")
def salud():
    return jsonify({"estado": "ok"})


# ---------- A. Función pura: solo calcula ----------
def calcular_plan(meta: int, ahorrado: int, semanas: int) -> dict:
    falta = max(meta - ahorrado, 0)
    por_semana = math.ceil(falta / semanas)
    return {"falta": falta, "por_semana": por_semana}


# ---------- B. Ruta: lee, valida, llama y responde ----------
@app.post("/api/planificar")
def planificar() -> tuple:
    datos = request.get_json(silent=True)

    # C. No llegó JSON, o llegó pero no es un objeto {...} (por ejemplo, una lista)
    if not isinstance(datos, dict):
        return jsonify({"error": "Debes enviar un objeto JSON"}), 400

    # C. Falta algún campo
    for campo in ("meta", "ahorrado", "semanas"):
        if campo not in datos:
            return jsonify({"error": f"Falta el campo '{campo}'"}), 400

    meta = datos["meta"]
    ahorrado = datos["ahorrado"]
    semanas = datos["semanas"]

    # C. Alguno no es entero (10.5, "abc" y True se rechazan)
    for valor in (meta, ahorrado, semanas):
        if isinstance(valor, bool) or not isinstance(valor, int):
            return jsonify({"error": "meta, ahorrado y semanas deben ser enteros"}), 400

    # C. Rangos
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
