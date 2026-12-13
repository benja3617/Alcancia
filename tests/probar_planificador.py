"""Pruebas de la etapa 5: el planificador por prioridad y sus rutas.

Ejecutar desde mi_proyecto con:  python -m tests.probar_planificador
"""

from tests.utilidades import Estado, comprobar, con_token, datos, resumen, seccion

from datetime import date, timedelta  # noqa: E402
from itertools import islice  # noqa: E402

from backend.fechas import hoy, sumar_periodos  # noqa: E402
from backend.planificador import (  # noqa: E402
    PropositoPlan,
    periodos,
    periodos_hasta,
    pide_ahorro,
    pide_pago,
    plan_completo,
    planificar,
)
from backend.servidor import app  # noqa: E402

ENERO = date(2027, 1, 1)


def ejemplo() -> list[PropositoPlan]:
    """El ejemplo de siempre: curso (pago), celular y viaje, en ese orden de prioridad."""
    vencimientos = tuple(sumar_periodos(date(2027, 1, 5), i, "mensual") for i in range(6))
    return [
        PropositoPlan(1, "Curso", "pago", 1, 120000, 0, vencimientos[-1], 20000, vencimientos),
        PropositoPlan(2, "Celular", "ahorro", 2, 300000, 0, date(2027, 3, 31)),
        PropositoPlan(3, "Viaje", "ahorro", 3, 600000, 0, date(2027, 6, 30)),
    ]


def por_nombre(plan: dict) -> dict:
    return {r["nombre"]: r for r in plan["resumen"]}


# ---------------------------------------------------------------------------

@seccion
def piezas():
    """Bloques 2 y 3: períodos y cuánto pide cada propósito"""
    primeros = list(islice(periodos(date(2027, 1, 31), "mensual"), 3))
    comprobar("los meses no se corren (31 ene → 28 feb → 31 mar)",
              [inicio for inicio, _ in primeros], [date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31)])
    comprobar("períodos semanales de 7 días", next(periodos(ENERO, "semanal")), (ENERO, date(2027, 1, 8)))

    comprobar("períodos hasta fin de marzo (desde enero)", periodos_hasta(ENERO, 0, date(2027, 3, 31), "mensual"), 3)
    comprobar("períodos hasta una fecha ya pasada", periodos_hasta(ENERO, 0, date(2026, 12, 1), "mensual"), 0)
    comprobar("contando desde el período 2", periodos_hasta(ENERO, 2, date(2027, 3, 31), "mensual"), 1)

    comprobar("pide_ahorro redondea hacia arriba (1000 en 3)", pide_ahorro(1000, 3), 334)
    comprobar("pide_ahorro sin nada que juntar", pide_ahorro(0, 3), 0)
    comprobar("pide_ahorro con la fecha pasada pide todo", pide_ahorro(500, 0), 500)

    # Cuotas semanales (8 de 10.000 desde el 4 de enero) planificadas por MES:
    # en enero vencen 4 cuotas (4, 11, 18 y 25), así que enero debe pedir 40.000
    vencimientos = tuple(sumar_periodos(date(2027, 1, 4), i, "semanal") for i in range(8))
    comprobar("pago semanal planificado por mes: enero cubre 4 cuotas",
              pide_pago(0, 10000, vencimientos, ENERO, 0, "mensual"), 40000)
    comprobar("pago al día pide solo lo que viene", pide_pago(40000, 10000, vencimientos, ENERO, 1, "mensual"), 40000)


@seccion
def ejemplo_alcanza():
    """Bloque 4: el ejemplo con $200.000 al mes"""
    plan = plan_completo(ejemplo(), 200000, "mensual", ENERO)
    p = plan["periodos"]
    comprobar("necesita 220.000 el primer mes", plan["necesario_primer_periodo"], 220000)
    comprobar("por eso 'alcanza' es False al comienzo", plan["alcanza"], False)
    comprobar("mes 1: curso, celular y viaje reciben 20k, 100k y 80k",
              [a["asignado"] for a in p[0]["asignaciones"]], [20000, 100000, 80000])
    comprobar("mes 1: el viaje avisa que va atrasado", len(p[0]["avisos"]), 1)
    comprobar("mes 4: el celular ya terminó y el viaje se pone al día",
              {a["nombre"]: a["asignado"] for a in p[3]["asignaciones"]}, {"Curso": 20000, "Viaje": 120000})
    comprobar("mes 4: sobran 60.000 (quedan libres)", p[3]["sobrante"], 60000)
    comprobar("nunca se asigna más que la capacidad",
              all(periodo["total_asignado"] <= 200000 for periodo in p), True)

    r = por_nombre(plan)
    comprobar("el celular se completa en marzo", r["Celular"]["fecha_estimada"], "2027-03-01")
    comprobar("el viaje se pone al día y llega a tiempo", r["Viaje"]["cumple_plazo"], True)
    comprobar("el curso no deja ninguna cuota sin pagar", r["Curso"]["cumple_plazo"], True)


@seccion
def ejemplo_no_alcanza():
    """Bloque 5: con $150.000 el viaje se atrasa"""
    plan = plan_completo(ejemplo(), 150000, "mensual", ENERO)
    r = por_nombre(plan)
    comprobar("curso a tiempo (prioridad 1)", r["Curso"]["cumple_plazo"], True)
    comprobar("celular a tiempo (prioridad 2)", r["Celular"]["cumple_plazo"], True)
    comprobar("viaje NO cumple (prioridad 3)", r["Viaje"]["cumple_plazo"], False)
    comprobar("viaje se completa en julio", r["Viaje"]["fecha_estimada"], "2027-07-01")
    comprobar("y se informa el atraso", r["Viaje"]["dias_atraso"] > 0, True)

    # Si el viaje pasa a prioridad 1, el que se atrasa es otro
    cambiado = [PropositoPlan(**{**vars(p), "prioridad": {1: 2, 2: 3, 3: 1}[p.prioridad]}) for p in ejemplo()]
    r = por_nombre(plan_completo(cambiado, 150000, "mensual", ENERO))
    comprobar("con el viaje primero, el viaje sí cumple", r["Viaje"]["cumple_plazo"], True)
    comprobar("…y ahora el celular es el que no alcanza", r["Celular"]["cumple_plazo"], False)


@seccion
def casos_borde():
    """Bloque 7: casos borde"""
    plan = plan_completo(ejemplo(), None, "mensual", ENERO)
    comprobar("sin capacidad: cada uno recibe lo que pide",
              all(a["pedido"] == a["asignado"] for per in plan["periodos"] for a in per["asignaciones"]), True)
    comprobar("sin capacidad: 'alcanza' es None", plan["alcanza"], None)
    comprobar("sin capacidad: sobrante None", plan["periodos"][0]["sobrante"], None)

    plan = plan_completo(ejemplo(), 0, "mensual", ENERO)
    comprobar("capacidad 0: se detiene en vez de simular 10 años", len(plan["periodos"]), 1)
    comprobar("capacidad 0: nada se completa", plan["completo"], False)

    listo = [PropositoPlan(1, "Listo", "ahorro", 1, 1000, 1000, date(2027, 6, 1))]
    plan = plan_completo(listo, 50000, "mensual", ENERO)
    comprobar("todo completo: no hay períodos que planificar", plan["periodos"], [])
    comprobar("todo completo: fecha estimada = hoy", plan["resumen"][0]["fecha_estimada"], "2027-01-01")

    vencido = [PropositoPlan(1, "Atrasado", "ahorro", 1, 90000, 0, date(2026, 12, 1))]
    plan = plan_completo(vencido, 50000, "mensual", ENERO)
    comprobar("fecha ya pasada: pide todo lo que falta", plan["periodos"][0]["asignaciones"][0]["pedido"], 90000)
    comprobar("fecha ya pasada: no cumple", plan["resumen"][0]["cumple_plazo"], False)

    cuota_vencida = (date(2026, 12, 5), date(2027, 1, 5))
    pago = [PropositoPlan(1, "Deuda", "pago", 1, 20000, 0, cuota_vencida[-1], 10000, cuota_vencida)]
    plan = plan_completo(pago, 50000, "mensual", ENERO)
    comprobar("pago con una cuota que ya estaba vencida → no cumple", plan["resumen"][0]["cumple_plazo"], False)

    pocos = [PropositoPlan(1, "Cuota cara", "pago", 1, 30000, 0, date(2027, 1, 20), 30000, (date(2027, 1, 20),))]
    plan = plan_completo(pocos, 10000, "mensual", ENERO)
    comprobar("cuota sin cubrir al vencer → aviso", "cuota 1 vence" in " ".join(plan["periodos"][0]["avisos"]), True)


@seccion
def sin_fecha():
    """Decisión 1a: un ahorro sin fecha recibe solo lo que sobra"""
    propositos = [
        PropositoPlan(1, "Gusto", "ahorro", 1, 100000, 0),  # prioridad 1, pero SIN fecha
        PropositoPlan(2, "Viaje", "ahorro", 2, 300000, 0, date(2027, 3, 31)),
    ]
    primero = next(planificar(propositos, 120000, "mensual", ENERO))
    comprobar("el viaje (con fecha) recibe primero lo que pide", primero.asignado.get(2), 100000)
    comprobar("el gusto (sin fecha) recibe lo que sobra", primero.asignado.get(1), 20000)
    comprobar("y no sobra nada", primero.sobrante, 0)
    plan = plan_completo(propositos, 120000, "mensual", ENERO)
    comprobar("'necesario' solo cuenta los que tienen plazo", plan["necesario_primer_periodo"], 100000)
    comprobar("…así que la capacidad sí alcanza", plan["alcanza"], True)

    plan = plan_completo(propositos, None, "mensual", ENERO)
    comprobar("sin capacidad, un ahorro sin fecha no tiene ritmo: no se estima",
              por_nombre(plan)["Gusto"]["fecha_estimada"], None)


# ------------------------------- rutas -------------------------------------

cliente = app.test_client()
estado = Estado()


@seccion
def rutas_plan():
    """Bloque 6: GET /plan y POST /plan/simular"""
    for email, nombre in (("ana@mail.cl", "Ana"), ("bruno@mail.cl", "Bruno")):
        cliente.post("/api/registro", json={"email": email, "nombre": nombre, "password": "secreto123"})
        token = cliente.post("/api/login", json={"email": email, "password": "secreto123"}).get_json()["token"]
        estado[nombre] = token
    ana = con_token(estado["Ana"])
    esp = datos(cliente.get("/api/espacios", headers=ana), 200, "GET /api/espacios")[0]["id"]

    en_3_meses = (hoy() + timedelta(days=90)).isoformat()
    en_6_meses = (hoy() + timedelta(days=180)).isoformat()
    celular = datos(cliente.post(f"/api/espacios/{esp}/objetivos", headers=ana, json={
        "tipo": "ahorro", "nombre": "Celular", "monto_meta": 300000, "fecha_limite": en_3_meses}),
        201, "crear celular")["id"]
    viaje = datos(cliente.post(f"/api/espacios/{esp}/objetivos", headers=ana, json={
        "tipo": "ahorro", "nombre": "Viaje", "monto_meta": 600000, "fecha_limite": en_6_meses,
        "monto_inicial": 100000}), 201, "crear viaje")["id"]

    plan = datos(cliente.get(f"/api/espacios/{esp}/plan", headers=ana), 200, "GET plan")
    comprobar("sin capacidad definida: el plan responde igual", plan["capacidad"], None)
    comprobar("…y dice cuánto haría falta", plan["necesario_primer_periodo"] > 0, True)
    comprobar("el plan usa el saldo real (monto inicial)", por_nombre(plan)["Viaje"]["saldo_actual"], 100000)

    # La capacidad se calcula: sueldo 240.000, sin gastos fijos, 50% a metas → 120.000
    cliente.patch("/api/yo", json={"sueldo": 240000, "porcentaje_ahorro": 50}, headers=ana)
    plan = datos(cliente.get(f"/api/espacios/{esp}/plan", headers=ana), 200, "GET plan con capacidad")
    comprobar("el plan usa la capacidad calculada (240.000 × 50%)", plan["capacidad"], 120000)
    comprobar("prioridad 1 (celular) primero", plan["resumen"][0]["nombre"], "Celular")

    sim = datos(cliente.post(f"/api/espacios/{esp}/plan/simular", headers=ana,
                             json={"capacidad": 1000000}), 200, "simular más capacidad")
    comprobar("simular: con mucha capacidad todo cumple",
              all(r["cumple_plazo"] for r in sim["resumen"]), True)
    comprobar("simular: marcado como simulación", sim["simulacion"], True)

    sim = datos(cliente.post(f"/api/espacios/{esp}/plan/simular", headers=ana,
                             json={"orden": [viaje, celular]}), 200, "simular otro orden")
    comprobar("simular: otro orden de prioridad", sim["resumen"][0]["nombre"], "Viaje")

    sim = datos(cliente.post(f"/api/espacios/{esp}/plan/simular", headers=ana,
                             json={"excluir": [viaje]}), 200, "simular sin el viaje")
    comprobar("simular: excluir un propósito", [r["nombre"] for r in sim["resumen"]], ["Celular"])

    sim = datos(cliente.post(f"/api/espacios/{esp}/plan/simular", headers=ana,
                             json={"fechas_limite": {str(viaje): None}}), 200, "simular sin fecha")
    comprobar("simular: quitar la fecha de un ahorro", por_nombre(sim)["Viaje"]["cumple_plazo"], None)

    real = datos(cliente.get(f"/api/espacios/{esp}/plan", headers=ana), 200, "GET plan")
    comprobar("simular NO guarda nada: la capacidad real sigue igual", real["capacidad"], 120000)
    comprobar("…y el orden real tampoco cambió", real["resumen"][0]["nombre"], "Celular")

    url = f"/api/espacios/{esp}/plan/simular"
    for descripcion, cuerpo in {
        "orden incompleto": {"orden": [viaje]},
        "orden con id ajeno": {"orden": [viaje, celular, 99999]},
        "capacidad negativa": {"capacidad": -5},
        "campo desconocido": {"sueldo": 5},
        "fecha con formato malo": {"fechas_limite": {str(viaje): "mañana"}},
    }.items():
        comprobar(f"simular con {descripcion} → 400", cliente.post(url, headers=ana, json=cuerpo).status_code, 400)

    bruno = con_token(estado["Bruno"])
    comprobar("Bruno no puede ver el plan de Ana → 404",
              cliente.get(f"/api/espacios/{esp}/plan", headers=bruno).status_code, 404)
    comprobar("Bruno no puede simular en el espacio de Ana → 404",
              cliente.post(url, headers=bruno, json={}).status_code, 404)
    comprobar("sin token → 401", cliente.get(f"/api/espacios/{esp}/plan").status_code, 401)


if __name__ == "__main__":
    piezas()
    ejemplo_alcanza()
    ejemplo_no_alcanza()
    casos_borde()
    sin_fecha()
    rutas_plan()
    resumen()
