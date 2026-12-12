"""Pruebas de los ajustes al plan: ahorro sin fecha con monto propio, períodos de
calendario, el botón "Ahorrado" y la parte de cada integrante.

Ejecutar desde mi_proyecto con:  python -m tests.probar_ahorrado
"""

from tests.utilidades import Estado, comprobar, con_token, datos, resumen, seccion

from datetime import date, timedelta  # noqa: E402

from backend.fechas import hoy, inicio_periodo  # noqa: E402
from backend.planificador import PropositoPlan, plan_completo, planificar  # noqa: E402
from backend.servidor import app  # noqa: E402

ENERO = date(2027, 1, 1)
cliente = app.test_client()
estado = Estado()


def h(nombre: str) -> dict:
    return con_token(estado[nombre])


@seccion
def calendario():
    """Períodos de calendario"""
    comprobar("mensual: empieza el día 1", inicio_periodo(date(2027, 3, 17), "mensual"), date(2027, 3, 1))
    comprobar("semanal: empieza el lunes (17-03-2027 es miércoles)",
              inicio_periodo(date(2027, 3, 17), "semanal"), date(2027, 3, 15))
    comprobar("un lunes es su propio inicio", inicio_periodo(date(2027, 3, 15), "semanal"), date(2027, 3, 15))


@seccion
def sin_fecha_con_monto():
    """Ahorro sin fecha con un monto elegido: compite por prioridad"""
    propositos = [
        PropositoPlan(1, "Gusto", "ahorro", 1, 100000, 0, aporte_periodo=30000),
        PropositoPlan(2, "Viaje", "ahorro", 2, 300000, 0, date(2027, 3, 31)),
        PropositoPlan(3, "Fondo", "ahorro", 3, 50000, 0),  # sin fecha y sin monto
    ]
    primero = next(planificar(propositos, 120000, "mensual", ENERO))
    comprobar("prioridad 1 sin fecha recibe su monto ANTES que el viaje", primero.asignado.get(1), 30000)
    comprobar("el viaje recibe lo que queda", primero.asignado.get(2), 90000)
    comprobar("el que no tiene monto ni fecha no recibe nada", primero.asignado.get(3), None)

    primero = next(planificar(propositos, 200000, "mensual", ENERO))
    comprobar("si sobra, el que no tiene monto se lleva el sobrante", primero.asignado.get(3), 50000)

    plan = plan_completo(propositos, None, "mensual", ENERO)
    comprobar("sin capacidad, el monto elegido cuenta en lo necesario",
              plan["necesario_primer_periodo"], 130000)
    gusto = next(r for r in plan["resumen"] if r["nombre"] == "Gusto")
    comprobar("y se puede estimar cuándo termina (100.000 a 30.000/mes → 4.º mes)",
              gusto["fecha_estimada"], "2027-04-01")

    casi = [PropositoPlan(1, "Casi", "ahorro", 1, 100000, 90000, aporte_periodo=30000)]
    comprobar("no pide más de lo que le falta",
              next(planificar(casi, 50000, "mensual", ENERO)).asignado.get(1), 10000)


@seccion
def descuenta_lo_aportado():
    """Lo ya aportado en el período actual se descuenta"""
    # Viaje: 300.000 en 3 meses → 100.000 al mes. Ya aportó 60.000 este mes.
    viaje = PropositoPlan(1, "Viaje", "ahorro", 1, 300000, 60000, date(2027, 3, 31), aportado_periodo=60000)
    plan = plan_completo([viaje], 200000, "mensual", ENERO)
    enero = plan["periodos"][0]["asignaciones"][0]
    comprobar("el plan del mes sigue siendo 100.000 (no se recalcula como mes nuevo)", enero["asignado"], 100000)
    comprobar("ya aportado: 60.000", enero["aportado"], 60000)
    comprobar("pendiente: 40.000", enero["pendiente"], 40000)
    comprobar("febrero pide 100.000 (cuenta con que se cumple enero)",
              plan["periodos"][1]["asignaciones"][0]["asignado"], 100000)

    viaje = PropositoPlan(1, "Viaje", "ahorro", 1, 300000, 150000, date(2027, 3, 31), aportado_periodo=150000)
    plan = plan_completo([viaje], 200000, "mensual", ENERO)
    comprobar("si aportó de más, pendiente 0", plan["periodos"][0]["total_pendiente"], 0)
    comprobar("y lo extra adelanta los meses siguientes (75.000 en vez de 100.000)",
              plan["periodos"][1]["asignaciones"][0]["asignado"], 75000)


# ------------------------------- rutas -------------------------------------

@seccion
def preparar():
    """Preparación: Ana con dos propósitos y capacidad 150.000"""
    for nombre in ("Ana", "Bruno"):
        email = f"{nombre.lower()}@ahorro.cl"
        cliente.post("/api/registro", json={"email": email, "nombre": nombre, "password": "secreto123"})
        estado[nombre] = datos(cliente.post("/api/login", json={"email": email, "password": "secreto123"}),
                               200, f"login {nombre}")["token"]
    esp = cliente.get("/api/espacios", headers=h("Ana")).get_json()[0]["id"]
    estado["esp"] = esp
    cliente.patch("/api/yo", headers=h("Ana"), json={"capacidad": 150000, "frecuencia": "mensual"})

    viaje = datos(cliente.post(f"/api/espacios/{esp}/objetivos", headers=h("Ana"), json={
        "tipo": "ahorro", "nombre": "Viaje", "monto_meta": 600000,
        "fecha_limite": (hoy() + timedelta(days=150)).isoformat()}), 201, "crear viaje")
    gusto = datos(cliente.post(f"/api/espacios/{esp}/objetivos", headers=h("Ana"), json={
        "tipo": "ahorro", "nombre": "Gusto", "monto_meta": 500000, "aporte_periodo": 40000}), 201, "crear gusto")
    estado["viaje"], estado["gusto"] = viaje["id"], gusto["id"]
    comprobar("el ahorro guarda su monto por período", gusto["aporte_periodo"], 40000)

    comprobar("un pago no acepta aporte_periodo → 400",
              cliente.post(f"/api/espacios/{esp}/objetivos", headers=h("Ana"), json={
                  "tipo": "pago", "nombre": "X", "monto_cuota": 1000, "cantidad_cuotas": 2,
                  "fecha_primera_cuota": "2027-02-01", "frecuencia_cuota": "mensual",
                  "aporte_periodo": 5}).status_code, 400)
    editado = datos(cliente.patch(f"/api/objetivos/{gusto['id']}", headers=h("Ana"),
                                  json={"aporte_periodo": 30000}), 200, "editar monto")
    comprobar("se puede editar", editado["aporte_periodo"], 30000)
    editado = datos(cliente.patch(f"/api/objetivos/{gusto['id']}", headers=h("Ana"),
                                  json={"aporte_periodo": None}), 200, "quitar monto")
    comprobar("y quitar (null)", editado["aporte_periodo"], None)
    cliente.patch(f"/api/objetivos/{gusto['id']}", headers=h("Ana"), json={"aporte_periodo": 40000})


@seccion
def plan_de_calendario():
    """El plan empieza el día 1 del mes"""
    plan = datos(cliente.get(f"/api/espacios/{estado['esp']}/plan", headers=h("Ana")), 200, "plan")
    comprobar("desde = día 1 de este mes", plan["desde"], hoy().replace(day=1).isoformat())
    comprobar("el primer período termina el día 1 del mes siguiente", plan["periodos"][0]["fin"][8:], "01")
    estado["pendiente_inicial"] = plan["periodos"][0]["total_pendiente"]

    # El monto inicial es dinero que ya se tenía: no cuenta como "aportado este mes"
    otro = datos(cliente.post("/api/espacios", headers=h("Ana"), json={"nombre": "Prueba", "capacidad": 50000}),
                 201, "espacio de prueba")["id"]
    cliente.post(f"/api/espacios/{otro}/objetivos", headers=h("Ana"), json={
        "tipo": "ahorro", "nombre": "Con inicial", "monto_meta": 300000, "monto_inicial": 100000,
        "fecha_limite": (hoy() + timedelta(days=150)).isoformat()})
    inicial = datos(cliente.get(f"/api/espacios/{otro}/plan", headers=h("Ana")), 200, "plan con inicial")
    comprobar("el monto inicial no cuenta como aportado este mes",
              inicial["periodos"][0]["asignaciones"][0]["aportado"], 0)
    comprobar("al comienzo, todo lo asignado está pendiente",
              plan["periodos"][0]["total_pendiente"], plan["periodos"][0]["total_asignado"])


@seccion
def ahorrado_por_prioridad():
    """Botón Ahorrado: no alcanzó, se paga por prioridad"""
    url = f"/api/espacios/{estado['esp']}/plan/registrar"
    plan = cliente.get(f"/api/espacios/{estado['esp']}/plan", headers=h("Ana")).get_json()
    primero = plan["periodos"][0]["asignaciones"]
    orden = [a["id"] for a in primero]
    comprobar("orden de reparto = prioridad: viaje (1) y después gusto (2)",
              orden, [estado["viaje"], estado["gusto"]])
    del_primero = primero[0]["pendiente"]

    r = datos(cliente.post(url, headers=h("Ana"), json={"modo": "prioridad", "monto": del_primero + 5000}),
              201, "registrar por prioridad")
    comprobar("el primero se cubre completo", r["registrados"][0]["monto"], del_primero)
    comprobar("el segundo recibe lo que quedó (5.000)", r["registrados"][1]["monto"], 5000)
    comprobar("el resto queda pendiente en el plan",
              r["plan"]["periodos"][0]["total_pendiente"], estado["pendiente_inicial"] - del_primero - 5000)

    mov = cliente.get(f"/api/objetivos/{orden[0]}", headers=h("Ana")).get_json()["movimientos"][-1]
    comprobar("se guarda como aporte con descripción del mes", mov["descripcion"].startswith("Ahorro de "), True)
    comprobar("monto 0 → 400", cliente.post(url, headers=h("Ana"), json={"modo": "prioridad", "monto": 0}).status_code, 400)
    comprobar("modo desconocido → 400", cliente.post(url, headers=h("Ana"), json={"modo": "todo"}).status_code, 400)


@seccion
def ahorrado_completo():
    """Botón Ahorrado: aparté todo lo que faltaba"""
    url = f"/api/espacios/{estado['esp']}/plan/registrar"
    r = datos(cliente.post(url, headers=h("Ana"), json={"modo": "completo"}), 201, "registrar completo")
    comprobar("ya no queda nada pendiente este mes", r["plan"]["periodos"][0]["total_pendiente"], 0)
    comprobar("apretarlo de nuevo → 400 (no se registra dos veces)",
              cliente.post(url, headers=h("Ana"), json={"modo": "completo"}).status_code, 400)
    plan = cliente.get(f"/api/espacios/{estado['esp']}/plan", headers=h("Ana")).get_json()
    comprobar("el total aportado este mes = lo que pedía el plan",
              sum(a["aportado"] for a in plan["periodos"][0]["asignaciones"]), estado["pendiente_inicial"])


@seccion
def ahorrado_manual():
    """Botón Ahorrado: montos manuales"""
    url = f"/api/espacios/{estado['esp']}/plan/registrar"
    viaje, gusto = estado["viaje"], estado["gusto"]
    r = datos(cliente.post(url, headers=h("Ana"), json={"modo": "manual", "montos": {str(viaje): 25000, str(gusto): 0}}),
              201, "registrar manual")
    comprobar("solo se registran los montos mayores que 0", [x["id"] for x in r["registrados"]], [viaje])
    for descripcion, cuerpo in {
        "sin montos": {"modo": "manual", "montos": {}},
        "todo en 0": {"modo": "manual", "montos": {str(viaje): 0}},
        "id ajeno": {"modo": "manual", "montos": {"99999": 10}},
        "más de lo que falta": {"modo": "manual", "montos": {str(gusto): 10**9}},
        "monto negativo": {"modo": "manual", "montos": {str(viaje): -5}},
        "montos no es objeto": {"modo": "manual", "montos": [1, 2]},
    }.items():
        comprobar(f"manual con {descripcion} → 400", cliente.post(url, headers=h("Ana"), json=cuerpo).status_code, 400)
    comprobar("Bruno no puede registrar en el espacio de Ana → 404",
              cliente.post(url, headers=h("Bruno"), json={"modo": "completo"}).status_code, 404)


@seccion
def por_persona():
    """Espacio compartido: total y parte de cada integrante"""
    casa = datos(cliente.post("/api/espacios", headers=h("Ana"), json={"nombre": "Casa", "capacidad": 90001}),
                 201, "crear casa")["id"]
    cliente.post(f"/api/espacios/{casa}/miembros", headers=h("Ana"), json={"email": "bruno@ahorro.cl"})
    cliente.post(f"/api/espacios/{casa}/objetivos", headers=h("Bruno"), json={
        "tipo": "ahorro", "nombre": "Sillón", "monto_meta": 900010, "aporte_periodo": 90001})
    plan = datos(cliente.get(f"/api/espacios/{casa}/plan", headers=h("Bruno")), 200, "plan casa")
    primero = plan["periodos"][0]
    comprobar("2 integrantes", plan["integrantes"], 2)
    comprobar("total del grupo este mes", primero["total_asignado"], 90001)
    comprobar("a cada uno le toca la mitad, redondeado hacia arriba", primero["por_persona"], 45001)

    personal = cliente.get(f"/api/espacios/{estado['esp']}/plan", headers=h("Ana")).get_json()
    comprobar("en el espacio personal, 1 integrante", personal["integrantes"], 1)


if __name__ == "__main__":
    calendario()
    sin_fecha_con_monto()
    descuenta_lo_aportado()
    preparar()
    plan_de_calendario()
    ahorrado_por_prioridad()
    ahorrado_completo()
    ahorrado_manual()
    por_persona()
    resumen()
