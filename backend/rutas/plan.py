"""Rutas del planificador: el plan real y el simulador.

Las dos usan exactamente la misma función pura (planificador.plan_completo).
La diferencia es solo de dónde salen los datos de entrada:
  - plan:     de la base de datos, tal cual están.
  - simular:  de la base de datos + los cambios que envía la persona ("¿y si...?").
              NADA se guarda.
"""

from dataclasses import replace

from flask import Blueprint, g, jsonify

from backend.db import transaccion
from backend.excepciones import OperacionInvalida
from backend.fechas import hoy
from backend.permisos import cargar_espacio, cargar_objetivos_activos
from backend.planificador import plan_completo, proposito_desde_objetivo
from backend.seguridad import requiere_login
from backend.validaciones import leer_entero, leer_fecha, leer_json, leer_opcion

bp = Blueprint("plan", __name__)


def _datos_base(espacio_id: int):
    """Propósitos activos (como PropositoPlan) + capacidad y frecuencia.

    - Espacio individual: las preferencias de la persona (PATCH /api/yo).
    - Espacio compartido: las del grupo, guardadas en el espacio (PATCH /api/espacios/<id>).
    """
    with transaccion() as conexion:
        espacio = cargar_espacio(conexion, g.usuario_id, espacio_id)
        objetivos = cargar_objetivos_activos(conexion, g.usuario_id, espacio_id)
        if espacio["tipo"] == "compartido":
            origen = espacio
        else:
            origen = conexion.execute(
                "SELECT capacidad, frecuencia FROM usuarios WHERE id = ?", (g.usuario_id,)
            ).fetchone()
    propositos = [proposito_desde_objetivo(o) for o in objetivos]
    return propositos, origen["capacidad"], origen["frecuencia"]


@bp.get("/api/espacios/<int:espacio_id>/plan")
@requiere_login
def ver_plan(espacio_id: int):
    """El plan con los datos guardados: capacidad, frecuencia y prioridades actuales."""
    propositos, capacidad, frecuencia = _datos_base(espacio_id)
    return jsonify(plan_completo(propositos, capacidad, frecuencia, hoy())), 200


def _leer_lista_de_ids(datos: dict, campo: str, validos: set[int]) -> list[int]:
    """Una lista de ids enteros, sin repetidos, todos dentro de `validos`."""
    valor = datos[campo]
    if not isinstance(valor, list) or not all(
        isinstance(x, int) and not isinstance(x, bool) for x in valor
    ):
        raise OperacionInvalida(f"'{campo}' debe ser una lista de ids (números enteros)")
    if len(valor) != len(set(valor)):
        raise OperacionInvalida(f"'{campo}' tiene ids repetidos")
    if not set(valor) <= validos:  # Semana 3: "es subconjunto de"
        raise OperacionInvalida(f"'{campo}' tiene ids que no son propósitos activos de este espacio")
    return valor


@bp.post("/api/espacios/<int:espacio_id>/plan/simular")
@requiere_login
def simular_plan(espacio_id: int):
    """El plan con cambios hipotéticos. Todos los campos son opcionales:

        {
          "capacidad": 250000,                  ← otra capacidad (null = sin definir)
          "frecuencia": "semanal",              ← otra frecuencia
          "orden": [7, 3, 5],                   ← otro orden de prioridad (todos los activos)
          "fechas_limite": {"3": "2027-12-31"}, ← otra fecha para un AHORRO (null = sin fecha)
          "excluir": [5]                        ← "¿y si no hago este?"
        }
    """
    datos = leer_json()
    propositos, capacidad, frecuencia = _datos_base(espacio_id)
    por_id = {p.id: p for p in propositos}
    ids = set(por_id)

    campos_validos = {"capacidad", "frecuencia", "orden", "fechas_limite", "excluir"}
    sobrantes = set(datos) - campos_validos
    if sobrantes:
        raise OperacionInvalida(f"Campos no reconocidos: {', '.join(sorted(sobrantes))}")

    if "capacidad" in datos:  # puede venir null a propósito
        capacidad = leer_entero(datos, "capacidad", minimo=0, obligatorio=False)
    if "frecuencia" in datos:
        frecuencia = leer_opcion(datos, "frecuencia", ("semanal", "mensual"))

    if "orden" in datos:
        orden = _leer_lista_de_ids(datos, "orden", ids)
        if set(orden) != ids:
            raise OperacionInvalida("'orden' debe incluir todos los propósitos activos del espacio")
        for prioridad, id_ in enumerate(orden, start=1):
            # Los PropositoPlan son inmutables (frozen): replace crea una copia cambiada
            por_id[id_] = replace(por_id[id_], prioridad=prioridad)

    if "fechas_limite" in datos:
        fechas = datos["fechas_limite"]
        if not isinstance(fechas, dict):
            raise OperacionInvalida("'fechas_limite' debe ser un objeto {id: fecha}")
        for clave in fechas:
            if not clave.isdigit() or int(clave) not in ids:
                raise OperacionInvalida(f"'{clave}' no es un propósito activo de este espacio")
            id_ = int(clave)
            if por_id[id_].tipo != "ahorro":
                raise OperacionInvalida("Solo se puede cambiar la fecha de un ahorro; la de un pago sale de sus cuotas")
            fecha = leer_fecha(fechas, clave, obligatorio=False)
            por_id[id_] = replace(por_id[id_], fecha_limite=fecha)

    if "excluir" in datos:
        for id_ in _leer_lista_de_ids(datos, "excluir", ids):
            del por_id[id_]

    plan = plan_completo(list(por_id.values()), capacidad, frecuencia, hoy())
    plan["simulacion"] = True
    return jsonify(plan), 200
