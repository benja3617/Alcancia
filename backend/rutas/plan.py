"""Rutas del planificador: el plan real, el simulador y el botón "Ahorrado".

Las tres usan la misma función pura del planificador. Solo cambia de dónde salen
los datos de entrada:
  - plan:      de la base de datos, tal cual están.
  - simular:   de la base de datos + los cambios que envía la persona ("¿y si...?").
               NADA se guarda.
  - registrar: calcula lo que falta apartar este período y lo guarda como aportes.

Los períodos son de calendario: el plan empieza el día 1 del mes (o el lunes de la
semana) y descuenta lo que ya se aportó desde ese día.
"""

from dataclasses import replace

from flask import Blueprint, g, jsonify

from backend.db import transaccion
from backend.excepciones import Conflicto, OperacionInvalida
from backend.fechas import hoy, inicio_periodo
from backend.modelos import Aporte
from backend.permisos import cargar_espacio, cargar_objetivos_activos
from backend.planificador import plan_completo, planificar, proposito_desde_objetivo
from backend.seguridad import requiere_login
from backend.validaciones import leer_entero, leer_fecha, leer_json, leer_opcion

bp = Blueprint("plan", __name__)

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


def _cargar(conexion, espacio_id: int) -> dict:
    """Todo lo que necesita el planificador, leído con permiso: los propósitos activos
    del espacio y la capacidad y frecuencia de la persona (PATCH /api/yo)."""
    cargar_espacio(conexion, g.usuario_id, espacio_id)
    objetivos = cargar_objetivos_activos(conexion, g.usuario_id, espacio_id)
    persona = conexion.execute(
        "SELECT capacidad, frecuencia FROM usuarios WHERE id = ?", (g.usuario_id,)
    ).fetchone()
    return {"objetivos": objetivos, "capacidad": persona["capacidad"], "frecuencia": persona["frecuencia"]}


def _propositos(objetivos, frecuencia: str):
    """Los PropositoPlan y el día en que empieza el período actual."""
    desde = inicio_periodo(hoy(), frecuencia)
    return [proposito_desde_objetivo(o, desde) for o in objetivos], desde


def _sobrante_usado(conexion, espacio_id: int, desde) -> dict | None:
    """Si el sobrante de este período ya se usó: cuánto y a dónde (None si no)."""
    fila = conexion.execute(
        "SELECT s.monto, s.objetivo_id, o.nombre FROM sobrantes s "
        "LEFT JOIN objetivos o ON o.id = s.objetivo_id "
        "WHERE s.espacio_id = ? AND s.periodo_inicio = ?",
        (espacio_id, desde.isoformat()),
    ).fetchone()
    if fila is None:
        return None
    return {"monto": fila["monto"], "objetivo_id": fila["objetivo_id"],
            "destino": fila["nombre"] or "disponible"}


def _armar(propositos, capacidad, frecuencia, desde) -> dict:
    """El plan listo para JSON."""
    return plan_completo(propositos, capacidad, frecuencia, desde)


@bp.get("/api/espacios/<int:espacio_id>/plan")
@requiere_login
def ver_plan(espacio_id: int):
    """El plan con los datos guardados: capacidad, frecuencia y prioridades actuales."""
    with transaccion() as conexion:
        datos = _cargar(conexion, espacio_id)
        propositos, desde = _propositos(datos["objetivos"], datos["frecuencia"])
        usado = _sobrante_usado(conexion, espacio_id, desde)
    plan = _armar(propositos, datos["capacidad"], datos["frecuencia"], desde)
    plan["sobrante_usado"] = usado
    return jsonify(plan), 200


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


def _ids_de_objeto(valor, campo: str, validos: set[int]) -> dict[int, object]:
    """Un objeto JSON {"id": valor} → {id: valor}, revisando que cada id sea válido."""
    if not isinstance(valor, dict):
        raise OperacionInvalida(f"'{campo}' debe ser un objeto {{id: valor}}")
    resultado = {}
    for clave, contenido in valor.items():
        if not clave.isdigit() or int(clave) not in validos:
            raise OperacionInvalida(f"'{clave}' no es un propósito activo de este espacio")
        resultado[int(clave)] = contenido
    return resultado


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
    campos_validos = {"capacidad", "frecuencia", "orden", "fechas_limite", "excluir"}
    sobrantes = set(datos) - campos_validos
    if sobrantes:
        raise OperacionInvalida(f"Campos no reconocidos: {', '.join(sorted(sobrantes))}")

    with transaccion() as conexion:
        base = _cargar(conexion, espacio_id)
    capacidad, frecuencia = base["capacidad"], base["frecuencia"]
    if "capacidad" in datos:  # puede venir null a propósito
        capacidad = leer_entero(datos, "capacidad", minimo=0, obligatorio=False)
    if "frecuencia" in datos:
        frecuencia = leer_opcion(datos, "frecuencia", ("semanal", "mensual"))

    # Se arman DESPUÉS de saber la frecuencia: de ella depende dónde empieza el período
    propositos, desde = _propositos(base["objetivos"], frecuencia)
    por_id = {p.id: p for p in propositos}
    ids = set(por_id)

    if "orden" in datos:
        orden = _leer_lista_de_ids(datos, "orden", ids)
        if set(orden) != ids:
            raise OperacionInvalida("'orden' debe incluir todos los propósitos activos del espacio")
        for prioridad, id_ in enumerate(orden, start=1):
            # Los PropositoPlan son inmutables (frozen): replace crea una copia cambiada
            por_id[id_] = replace(por_id[id_], prioridad=prioridad)

    if "fechas_limite" in datos:
        fechas = datos["fechas_limite"]
        for id_ in _ids_de_objeto(fechas, "fechas_limite", ids):
            if por_id[id_].tipo != "ahorro":
                raise OperacionInvalida("Solo se puede cambiar la fecha de un ahorro; la de un pago sale de sus cuotas")
            fecha = leer_fecha(fechas, str(id_), obligatorio=False)
            por_id[id_] = replace(por_id[id_], fecha_limite=fecha)

    if "excluir" in datos:
        for id_ in _leer_lista_de_ids(datos, "excluir", ids):
            del por_id[id_]

    plan = _armar(list(por_id.values()), capacidad, frecuencia, desde)
    plan["simulacion"] = True
    return jsonify(plan), 200


@bp.post("/api/espacios/<int:espacio_id>/plan/registrar")
@requiere_login
def registrar_ahorrado(espacio_id: int):
    """El botón "Ahorrado": registra como aportes lo que falta apartar este período.

        {"modo": "completo"}                         ← aparté TODO lo que decía el plan
        {"modo": "prioridad", "monto": 120000}       ← aparté menos: cubrir por prioridad,
                                                       el resto queda pendiente
        {"modo": "manual", "montos": {"3": 50000}}   ← yo digo cuánto fue a cada uno
    """
    datos = leer_json()
    modo = leer_opcion(datos, "modo", ("completo", "prioridad", "manual"))

    # inmediata: calcular lo pendiente y guardar los aportes sin que nadie se meta entremedio
    with transaccion(inmediata=True) as conexion:
        base = _cargar(conexion, espacio_id)
        objetivos = {o.id: o for o in base["objetivos"]}
        propositos, desde = _propositos(base["objetivos"], base["frecuencia"])
        actual = next(planificar(propositos, base["capacidad"], base["frecuencia"], desde), None)

        # Lo que falta este período, EN ORDEN DE REPARTO (el mismo orden del plan)
        pendientes = {}
        if actual is not None:
            pendientes = {id_: actual.pendiente(id_) for id_ in actual.pedido if actual.pendiente(id_) > 0}

        sobrante = 0
        if modo == "completo":
            if not pendientes:
                raise OperacionInvalida("Este período ya está cumplido: no hay nada pendiente")
            montos = pendientes
        elif modo == "prioridad":
            if not pendientes:
                raise OperacionInvalida("Este período ya está cumplido: no hay nada pendiente")
            restante = leer_entero(datos, "monto", minimo=1, maximo=10**12)
            montos = {}
            for id_, falta in pendientes.items():  # los dicts mantienen el orden de inserción
                dar = min(falta, restante)
                if dar > 0:
                    montos[id_] = dar
                    restante -= dar
            sobrante = restante
        else:
            montos = {}
            for id_, valor in _ids_de_objeto(datos.get("montos"), "montos", set(objetivos)).items():
                monto = leer_entero({"monto": valor}, "monto", minimo=0, maximo=10**12)
                if monto > objetivos[id_].falta:
                    raise OperacionInvalida(f"A «{objetivos[id_].nombre}» le faltan solo "
                                            f"${objetivos[id_].falta:,}".replace(",", "."))
                if monto > 0:
                    montos[id_] = monto
            if not montos:
                raise OperacionInvalida("Indica al menos un monto mayor que 0")

        fecha = hoy()
        descripcion = f"Ahorro de {MESES[desde.month - 1]}" if base["frecuencia"] == "mensual" \
            else f"Ahorro de la semana del {desde.day}/{desde.month}"
        registrados = []
        for id_, monto in montos.items():
            aporte = Aporte(None, id_, g.usuario_id, monto, fecha.isoformat(), descripcion)
            objetivos[id_].agregar(aporte)  # mismas reglas que un aporte normal
            conexion.execute(
                "INSERT INTO movimientos (objetivo_id, usuario_id, tipo, monto, fecha, descripcion) "
                "VALUES (?, ?, 'aporte', ?, ?, ?)",
                (id_, g.usuario_id, monto, fecha.isoformat(), descripcion),
            )
            registrados.append({"id": id_, "nombre": objetivos[id_].nombre, "monto": monto})

    # El plan nuevo ya considera estos aportes como "aportado este período"
    nuevos, desde = _propositos(base["objetivos"], base["frecuencia"])
    plan = _armar(nuevos, base["capacidad"], base["frecuencia"], desde)
    with transaccion() as conexion:
        plan["sobrante_usado"] = _sobrante_usado(conexion, espacio_id, desde)
    return jsonify({"registrados": registrados, "total": sum(montos.values()),
                    "sobrante": sobrante, "plan": plan}), 201


@bp.post("/api/espacios/<int:espacio_id>/plan/sobrante")
@requiere_login
def usar_sobrante(espacio_id: int):
    """Lo que sobró este período, ya apartado todo lo del plan, se va a un lugar:

        {"destino": "disponible"}   ← se suma a la plata libre de la persona
        {"destino": 7}              ← a un ahorro sin fecha ("porque sí"); si le falta
                                      menos que el sobrante, el resto va al disponible
    Solo una vez por período.
    """
    datos = leer_json()
    destino = datos.get("destino")

    with transaccion(inmediata=True) as conexion:
        base = _cargar(conexion, espacio_id)
        propositos, desde = _propositos(base["objetivos"], base["frecuencia"])
        if _sobrante_usado(conexion, espacio_id, desde):
            raise Conflicto("El sobrante de este período ya se usó")
        actual = next(planificar(propositos, base["capacidad"], base["frecuencia"], desde), None)
        if base["capacidad"] is None:
            raise OperacionInvalida("Primero indica cuánto puedes apartar por período")
        if actual is not None and any(actual.pendiente(i) for i in actual.pedido):
            raise OperacionInvalida("Primero aparta lo que pide el plan (botón 💰 Ahorrado)")
        sobrante = actual.sobrante if actual is not None else base["capacidad"]
        if not sobrante:
            raise OperacionInvalida("Este período no sobró nada")

        al_objetivo, objetivo = 0, None
        if destino != "disponible":
            if isinstance(destino, bool) or not isinstance(destino, int):
                raise OperacionInvalida("'destino' debe ser \"disponible\" o el id de un ahorro sin fecha")
            objetivo = next((o for o in base["objetivos"] if o.id == destino), None)
            if objetivo is None or objetivo.tipo != "ahorro" or objetivo.fecha_limite is not None:
                raise OperacionInvalida("El sobrante solo puede ir a un ahorro sin fecha de este espacio")
            al_objetivo = min(sobrante, objetivo.falta)
            if al_objetivo == 0:
                raise OperacionInvalida(f"«{objetivo.nombre}» ya está completo")
            descripcion = f"Sobrante de {MESES[desde.month - 1]}" if base["frecuencia"] == "mensual" \
                else f"Sobrante de la semana del {desde.day}/{desde.month}"
            objetivo.agregar(Aporte(None, objetivo.id, g.usuario_id, al_objetivo, hoy().isoformat(), descripcion))
            conexion.execute(
                "INSERT INTO movimientos (objetivo_id, usuario_id, tipo, monto, fecha, descripcion) "
                "VALUES (?, ?, 'aporte', ?, ?, ?)",
                (objetivo.id, g.usuario_id, al_objetivo, hoy().isoformat(), descripcion),
            )
        al_disponible = sobrante - al_objetivo
        if al_disponible:
            conexion.execute("UPDATE usuarios SET disponible = disponible + ? WHERE id = ?",
                             (al_disponible, g.usuario_id))
        conexion.execute(
            "INSERT INTO sobrantes (espacio_id, periodo_inicio, monto, objetivo_id, usuario_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (espacio_id, desde.isoformat(), sobrante, objetivo.id if al_objetivo else None, g.usuario_id),
        )
        disponible = conexion.execute("SELECT disponible FROM usuarios WHERE id = ?",
                                      (g.usuario_id,)).fetchone()[0]
    return jsonify({"sobrante": sobrante, "al_objetivo": al_objetivo, "al_disponible": al_disponible,
                    "disponible": disponible}), 201


# ---------------- Plata extra ----------------
ORIGENES = {"bono": "Bono", "aguinaldo": "Aguinaldo", "regalo": "Regalo",
            "venta": "Venta o trabajo extra", "otro": "Otro"}


@bp.post("/api/espacios/<int:espacio_id>/extra")
@requiere_login
def plata_extra(espacio_id: int):
    """"🎁 Me llegó plata extra": dinero que llegó fuera de lo normal (un bono, un regalo…).

        {"origen": "bono",
         "montos": {"3": 50000, "7": 20000},   ← a qué propósitos va (puede ser ninguno)
         "disponible": 10000,                  ← lo que se suma a la plata libre (opcional)
         "nota": "bono de invierno",           ← opcional
         "vista_previa": true}                 ← true: solo calcula el efecto, no guarda nada

    Lo que va a un propósito se guarda como aporte marcado con su origen. Por eso NO
    cuenta como "lo que apartaste este período": lo del mes sigue pendiente igual, y el
    propósito avanza más rápido (o pide menos en los meses que vienen).
    """
    datos = leer_json()
    origen = leer_opcion(datos, "origen", tuple(ORIGENES))
    nota = datos.get("nota")
    if nota is not None and (not isinstance(nota, str) or len(nota.strip()) > 120):
        raise OperacionInvalida("'nota' debe ser un texto de hasta 120 caracteres")
    al_disponible = leer_entero(datos, "disponible", minimo=0, maximo=10**12, obligatorio=False) or 0
    vista_previa = datos.get("vista_previa", False)
    if not isinstance(vista_previa, bool):
        raise OperacionInvalida("'vista_previa' debe ser true o false")

    with transaccion(inmediata=True) as conexion:
        base = _cargar(conexion, espacio_id)
        objetivos = {o.id: o for o in base["objetivos"]}
        montos = {}
        for id_, valor in _ids_de_objeto(datos.get("montos", {}), "montos", set(objetivos)).items():
            monto = leer_entero({"monto": valor}, "monto", minimo=0, maximo=10**12)
            if monto > objetivos[id_].falta:
                raise OperacionInvalida(f"A «{objetivos[id_].nombre}» le faltan solo "
                                        f"${objetivos[id_].falta:,}".replace(",", "."))
            if monto > 0:
                montos[id_] = monto
        if not montos and not al_disponible:
            raise OperacionInvalida("Indica cuánto va a cada propósito o a tu disponible")

        propositos, desde = _propositos(base["objetivos"], base["frecuencia"])
        if vista_previa:
            return jsonify({"efectos": _efectos(propositos, montos, base, desde),
                            "al_disponible": al_disponible}), 200

        descripcion = f"Plata extra: {ORIGENES[origen]}" + (f" · {nota.strip()}" if nota and nota.strip() else "")
        fecha = hoy().isoformat()
        registrados = []
        for id_, monto in montos.items():
            aporte = Aporte(None, id_, g.usuario_id, monto, fecha, descripcion)
            aporte.origen = origen
            objetivos[id_].agregar(aporte)  # mismas reglas que un aporte normal
            conexion.execute(
                "INSERT INTO movimientos (objetivo_id, usuario_id, tipo, monto, fecha, descripcion, origen) "
                "VALUES (?, ?, 'aporte', ?, ?, ?, ?)",
                (id_, g.usuario_id, monto, fecha, descripcion, origen),
            )
            registrados.append({"id": id_, "nombre": objetivos[id_].nombre, "monto": monto})
        if al_disponible:
            conexion.execute("UPDATE usuarios SET disponible = disponible + ? WHERE id = ?",
                             (al_disponible, g.usuario_id))
        disponible = conexion.execute("SELECT disponible FROM usuarios WHERE id = ?",
                                      (g.usuario_id,)).fetchone()[0]
    return jsonify({"registrados": registrados, "total": sum(montos.values()) + al_disponible,
                    "al_disponible": al_disponible, "disponible": disponible}), 201


def _efectos(propositos, montos: dict[int, int], base: dict, desde) -> list[dict]:
    """Para cada propósito que recibe plata: cuándo terminaba y cuánto pedía este período,
    antes y después de sumarla."""
    def resumen(lista) -> dict[int, dict]:
        plan = plan_completo(lista, base["capacidad"], base["frecuencia"], desde)
        este = {a["id"]: a["asignado"] for a in plan["periodos"][0]["asignaciones"]} if plan["periodos"] else {}
        return {r["id"]: {"fecha_estimada": r["fecha_estimada"], "este_periodo": este.get(r["id"], 0)}
                for r in plan["resumen"]}

    antes = resumen(propositos)
    # La plata extra sube el saldo pero no lo "aportado este período" (frozen: se crea uno nuevo)
    despues = resumen([replace(p, saldo=p.saldo + montos.get(p.id, 0)) for p in propositos])
    nombres = {p.id: p.nombre for p in propositos}
    return [{"id": id_, "nombre": nombres[id_], "monto": monto,
             "antes": antes.get(id_), "despues": despues.get(id_)} for id_, monto in montos.items()]
