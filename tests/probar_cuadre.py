"""Pruebas del cuadre del mes: ingresos, gastos fijos, capacidad calculada y "te quedan".

Ejecutar desde mi_proyecto con:  python -m tests.probar_cuadre
"""

from tests.utilidades import Estado, comprobar, con_token, datos, resumen, seccion

import sqlite3  # noqa: E402
from datetime import date, timedelta  # noqa: E402

from backend import db  # noqa: E402
from backend.cuadre import GastoFijo, capacidad, fijos_mensual, ingreso_esperado, vencimientos  # noqa: E402
from backend.fechas import hoy  # noqa: E402
from backend.servidor import app  # noqa: E402

cliente = app.test_client()
estado = Estado()
HOY = hoy()
MES = HOY.strftime("%Y-%m")


def h(nombre: str = "Ana") -> dict:
    return con_token(estado[nombre])


def cuadre(nombre: str = "Ana") -> dict:
    esp = cliente.get("/api/espacios", headers=h(nombre)).get_json()[0]["id"]
    return datos(cliente.get(f"/api/espacios/{esp}/cuadre", headers=h(nombre)), 200, f"cuadre de {nombre}")


# ---------------- Funciones puras ----------------
@seccion
def funciones_puras():
    """cuadre.py: vencimientos, costo mensual y capacidad"""
    contrib = GastoFijo(1, "Contribuciones", 100001, "trimestral", 4, 30)
    comprobar("trimestral desde abril vence en julio", contrib.vence_en(2027, 7), True)
    comprobar("…y en enero del año siguiente", contrib.vence_en(2028, 1), True)
    comprobar("…pero no en diciembre", contrib.vence_en(2026, 12), False)
    comprobar("lo mensual se redondea hacia arriba (100.001 / 3)", contrib.mensual, 33334)

    luz = GastoFijo(2, "Luz", 30000, "mensual", 1, 31)
    comprobar("día 31 en febrero cae el último día", luz.fecha_en(2027, 2), date(2027, 2, 28))
    comprobar("…y en un año bisiesto el 29", luz.fecha_en(2028, 2), date(2028, 2, 29))
    comprobar("gastos fijos al mes: 30.000 + 33.334", fijos_mensual([luz, contrib]), 63334)

    lista = vencimientos([contrib, luz], date(2026, 12, 15), meses=12)
    comprobar("12 meses: 12 de luz y 4 de contribuciones", len(lista), 16)
    comprobar("ordenados por fecha", [f for f, _ in lista] == sorted(f for f, _ in lista), True)
    comprobar("empieza en el mes de la fecha (diciembre)", lista[0][0].month, 12)

    hoy_ = date(2026, 12, 12)
    comprobar("con sueldo: se cuenta con el sueldo",
              ingreso_esperado(800000, {"2026-11": 50000}, hoy_), (800000, "sueldo"))
    comprobar("sin sueldo: promedio de los meses cerrados con ingresos (sep vacío no cuenta)",
              ingreso_esperado(None, {"2026-11": 300000, "2026-10": 500000, "2026-12": 1}, hoy_),
              (400000, "promedio"))
    comprobar("sin meses cerrados: lo de este mes",
              ingreso_esperado(None, {"2026-12": 120000}, hoy_), (120000, "este_mes"))
    comprobar("sin nada: None", ingreso_esperado(None, {}, hoy_), (None, "sin_datos"))

    comprobar("capacidad = (ingreso − fijos) × %", capacidad(900000, 400000, 50, "mensual"), 250000)
    comprobar("si los fijos superan el ingreso, 0 (no negativa)", capacidad(300000, 400000, 50, "mensual"), 0)
    comprobar("semanal: lo mensual dividido en 52/12 semanas", capacidad(900000, 400000, 50, "semanal"),
              int(250000 / (52 / 12)))
    comprobar("sin ingresos: None", capacidad(None, 0, 50, "mensual"), None)


# ---------------- Gastos fijos ----------------
@seccion
def preparar():
    """Preparación: Ana y Bruno"""
    for nombre in ("Ana", "Bruno"):
        email = f"{nombre.lower()}@cuadre.cl"
        cliente.post("/api/registro", json={"email": email, "nombre": nombre, "password": "secreto123"})
        estado[nombre] = datos(cliente.post("/api/login", json={"email": email, "password": "secreto123"}),
                               200, f"login {nombre}")["token"]
    yo = cliente.get("/api/yo", headers=h()).get_json()
    comprobar("una cuenta nueva no tiene sueldo y aparta el 50%", (yo["sueldo"], yo["porcentaje_ahorro"]),
              (None, 50))


@seccion
def gastos_fijos():
    """Crear, editar, validar y borrar gastos fijos"""
    url = "/api/gastos-fijos"
    arriendo = datos(cliente.post(url, headers=h(), json={"nombre": "Arriendo", "monto": 400000, "dia": 5}),
                     201, "crear arriendo")
    estado["arriendo"] = arriendo["id"]
    comprobar("por defecto es mensual y empieza este mes", (arriendo["frecuencia"], arriendo["mes_inicio"]),
              ("mensual", HOY.month))
    permiso = datos(cliente.post(url, headers=h(), json={
        "nombre": "Permiso de circulación", "monto": 120000, "frecuencia": "anual",
        "mes_inicio": 3, "dia": 31}), 201, "crear permiso")
    estado["permiso"] = permiso["id"]
    comprobar("el anual cuesta 10.000 al mes", permiso["mensual"], 10000)

    for descripcion, cuerpo in {
        "sin nombre": {"monto": 1, "dia": 1},
        "monto 0": {"nombre": "X", "monto": 0, "dia": 1},
        "frecuencia inventada": {"nombre": "X", "monto": 1, "dia": 1, "frecuencia": "diaria"},
        "día 32": {"nombre": "X", "monto": 1, "dia": 32},
        "mes 13": {"nombre": "X", "monto": 1, "dia": 1, "mes_inicio": 13},
        "sin día": {"nombre": "X", "monto": 1},
    }.items():
        comprobar(f"{descripcion} → 400", cliente.post(url, headers=h(), json=cuerpo).status_code, 400)

    lista = datos(cliente.get(url, headers=h()), 200, "listar")
    comprobar("dos gastos, 410.000 al mes", (len(lista["gastos"]), lista["mensual"]), (2, 410000))
    comprobar("el calendario trae 12 arriendos y 1 permiso", len(lista["calendario"]), 13)
    primero = lista["calendario"][0]
    comprobar("el arriendo de este mes ya pasó el día 5: atrasado", primero["atrasado"], HOY.day > 5)

    r = datos(cliente.patch(f"{url}/{estado['arriendo']}", headers=h(), json={"monto": 410000}), 200, "editar")
    comprobar("editar cambia solo lo que viene", (r["nombre"], r["monto"]), ("Arriendo", 410000))
    comprobar("editar sin nada → 400", cliente.patch(f"{url}/{estado['arriendo']}", headers=h(), json={}).status_code, 400)
    comprobar("Bruno no ve gastos de Ana", cliente.get(url, headers=h("Bruno")).get_json()["gastos"], [])
    comprobar("Bruno no puede editar el arriendo de Ana → 404",
              cliente.patch(f"{url}/{estado['arriendo']}", headers=h("Bruno"), json={"monto": 1}).status_code, 404)
    comprobar("ni borrarlo → 404", cliente.delete(f"{url}/{estado['arriendo']}", headers=h("Bruno")).status_code, 404)
    cliente.patch(f"{url}/{estado['arriendo']}", headers=h(), json={"monto": 400000})


@seccion
def pagos():
    """"Pagado ✓" con el monto real"""
    url = f"/api/gastos-fijos/{estado['arriendo']}/pagos"
    r = datos(cliente.post(url, headers=h(), json={"monto": 420000}), 201, "pagar arriendo")
    comprobar("por defecto, este mes", r["mes"], MES)
    comprobar("guarda la diferencia con lo estimado", r["diferencia"], 20000)
    comprobar("pagarlo de nuevo el mismo mes → 409", cliente.post(url, headers=h(), json={}).status_code, 409)
    comprobar("un mes en que no vence (permiso en otro mes) → 400",
              cliente.post(f"/api/gastos-fijos/{estado['permiso']}/pagos", headers=h(),
                           json={"mes": "2027-04"}).status_code, 400)
    comprobar("mes mal escrito → 400", cliente.post(url, headers=h(), json={"mes": "diciembre"}).status_code, 400)
    comprobar("Bruno no puede marcar el arriendo de Ana → 404",
              cliente.post(url, headers=h("Bruno"), json={}).status_code, 404)

    cal = cliente.get("/api/gastos-fijos", headers=h()).get_json()["calendario"]
    comprobar("el calendario muestra lo pagado y ya no está atrasado",
              (cal[0]["pagado"], cal[0]["atrasado"]), (420000, False))

    # Deshacer y volver a pagar con lo estimado
    comprobar("deshacer → 204", cliente.delete(f"{url}/{MES}", headers=h()).status_code, 204)
    comprobar("deshacer de nuevo → 404", cliente.delete(f"{url}/{MES}", headers=h()).status_code, 404)
    r = datos(cliente.post(url, headers=h(), json={}), 201, "pagar con lo estimado")
    comprobar("sin monto, se usa lo estimado", (r["monto"], r["diferencia"]), (400000, 0))
    cliente.delete(f"{url}/{MES}", headers=h())


@seccion
def ingresos():
    """"Me entró plata": registrar, listar y borrar"""
    r = datos(cliente.post("/api/ingresos", headers=h(), json={"monto": 50000, "origen": "venta",
                                                                "descripcion": "Ropa usada"}), 201, "ingreso")
    estado["ingreso"] = r["id"]
    comprobar("la fecha por defecto es hoy", r["fecha"], HOY.isoformat())
    sin_origen = datos(cliente.post("/api/ingresos", headers=h(), json={"monto": 1000}), 201, "sin origen")
    comprobar("sin origen queda como 'otro'", sin_origen["origen"], "otro")
    cliente.delete(f"/api/ingresos/{sin_origen['id']}", headers=h())

    for descripcion, cuerpo in {
        "monto 0": {"monto": 0},
        "origen inventado": {"monto": 1, "origen": "lotería"},
        "fecha futura": {"monto": 1, "fecha": (HOY + timedelta(days=1)).isoformat()},
    }.items():
        comprobar(f"{descripcion} → 400", cliente.post("/api/ingresos", headers=h(), json=cuerpo).status_code, 400)

    lista = datos(cliente.get("/api/ingresos", headers=h()), 200, "listar")
    comprobar("lista los de este mes", [x["monto"] for x in lista], [50000])
    comprobar("otro mes viene vacío", cliente.get("/api/ingresos", headers=h(), query_string={"mes": "2020-01"}).get_json(), [])
    comprobar("Bruno no ve los ingresos de Ana", cliente.get("/api/ingresos", headers=h("Bruno")).get_json(), [])
    comprobar("Bruno no puede borrarlos → 404",
              cliente.delete(f"/api/ingresos/{estado['ingreso']}", headers=h("Bruno")).status_code, 404)


# ---------------- El cuadre ----------------
@seccion
def cuadre_con_sueldo():
    """Te quedan = ingresos − fijos − ajuste − plan del mes"""
    cliente.patch("/api/yo", headers=h(), json={"sueldo": 900000, "porcentaje_ahorro": 50, "frecuencia": "mensual"})
    esp = cliente.get("/api/espacios", headers=h()).get_json()[0]["id"]
    # Una meta grande sin fecha: se lleva toda la capacidad
    cliente.post(f"/api/espacios/{esp}/objetivos", headers=h(), json={
        "tipo": "ahorro", "nombre": "Casa", "monto_meta": 50000000})

    c = cuadre()
    cap = c["capacidad"]
    comprobar("se cuenta con el sueldo", (cap["ingreso_esperado"], cap["fuente"]), (900000, "sueldo"))
    comprobar("libre = 900.000 − 410.000 de fijos", cap["libre"], 490000)
    comprobar("capacidad = 50% de lo libre", cap["capacidad"], 245000)
    plan = cliente.get(f"/api/espacios/{esp}/plan", headers=h()).get_json()
    comprobar("el plan usa esa capacidad", plan["capacidad"], 245000)

    comprobar("ingresos del mes = sueldo + lo registrado", c["ingresos"]["total"], 950000)
    comprobar("el plan del mes reparte la capacidad", c["plan_mes"], 245000)
    comprobar("te quedan 950.000 − 410.000 − 245.000", c["te_quedan"], 295000)
    comprobar("hasta el último día del mes", c["hasta"][:7], MES)

    # Si el arriendo costó 20.000 más de lo estimado, queda menos
    cliente.post(f"/api/gastos-fijos/{estado['arriendo']}/pagos", headers=h(), json={"monto": 420000})
    c = cuadre()
    comprobar("el ajuste por lo real pagado", c["fijos"]["ajuste"], 20000)
    comprobar("te quedan 20.000 menos", c["te_quedan"], 275000)

    # Ahorrar lo del plan no cambia lo que queda (ya estaba descontado)
    cliente.post(f"/api/espacios/{esp}/plan/registrar", headers=h(), json={"modo": "completo"})
    comprobar("después de apartar lo del plan, sigue igual", cuadre()["te_quedan"], 275000)

    # Plata extra a las metas no es plata del mes
    casa = plan["resumen"][0]["id"]
    cliente.post(f"/api/espacios/{esp}/extra", headers=h(), json={"origen": "regalo", "montos": {str(casa): 100000}})
    comprobar("un regalo directo a una meta no cambia lo que queda", cuadre()["te_quedan"], 275000)

    # Si los gastos superan lo que entra: te faltan
    cliente.patch("/api/yo", headers=h(), json={"sueldo": 300000})
    c = cuadre()
    comprobar("con sueldo bajo, la capacidad es 0", c["capacidad"]["capacidad"], 0)
    comprobar("te quedan negativo = te faltan", c["te_quedan"] < 0, True)


@seccion
def cuadre_sin_sueldo():
    """Sin sueldo fijo: se usa lo que entra"""
    c = cuadre("Bruno")
    comprobar("sin nada: sin capacidad", (c["capacidad"]["capacidad"], c["capacidad"]["fuente"]), (None, "sin_datos"))
    comprobar("sin nada: te quedan 0", c["te_quedan"], 0)

    cliente.post("/api/ingresos", headers=h("Bruno"), json={"monto": 300000, "origen": "pago"})
    c = cuadre("Bruno")
    comprobar("con un ingreso este mes: se usa ese", (c["capacidad"]["ingreso_esperado"], c["capacidad"]["fuente"]),
              (300000, "este_mes"))
    comprobar("capacidad = 50% de 300.000", c["capacidad"]["capacidad"], 150000)

    mes_pasado = (HOY.replace(day=1) - timedelta(days=1)).isoformat()
    cliente.post("/api/ingresos", headers=h("Bruno"), json={"monto": 200000, "fecha": mes_pasado})
    c = cuadre("Bruno")
    comprobar("con un mes cerrado: el promedio de los meses cerrados",
              (c["capacidad"]["ingreso_esperado"], c["capacidad"]["fuente"]), (200000, "promedio"))
    comprobar("pero lo que entró ESTE mes es lo que cuenta en el cuadre", c["ingresos"]["total"], 300000)

    cliente.patch("/api/yo", headers=h("Bruno"), json={"frecuencia": "semanal"})
    c = cuadre("Bruno")
    comprobar("planificando por semana, la capacidad es semanal", c["capacidad"]["capacidad"],
              int(100000 / (52 / 12)))


@seccion
def borrar_gasto():
    """Borrar un gasto fijo borra sus pagos"""
    url = f"/api/gastos-fijos/{estado['arriendo']}"
    comprobar("borrar → 204", cliente.delete(url, headers=h()).status_code, 204)
    with db.transaccion() as c:
        quedan = c.execute("SELECT COUNT(*) FROM pagos_fijos WHERE gasto_id = ?", (estado["arriendo"],)).fetchone()[0]
    comprobar("sus pagos se borraron", quedan, 0)
    comprobar("borrarlo de nuevo → 404", cliente.delete(url, headers=h()).status_code, 404)


@seccion
def migracion():
    """Una base antigua recibe sueldo y porcentaje"""
    vieja = db.RUTA_DB.with_name("vieja_cuadre.db")
    conexion = sqlite3.connect(vieja)
    conexion.executescript(
        "CREATE TABLE usuarios (id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, nombre TEXT NOT NULL, "
        "password_hash TEXT NOT NULL, frecuencia TEXT NOT NULL DEFAULT 'mensual', capacidad INTEGER, "
        "creado_en TEXT); "
        "INSERT INTO usuarios (email, nombre, password_hash) VALUES ('x@x.cl', 'X', 'h');")
    conexion.commit()
    conexion.close()
    original = db.RUTA_DB
    db.RUTA_DB = vieja
    try:
        db.crear_tablas()
        with db.transaccion() as c:
            fila = c.execute("SELECT sueldo, porcentaje_ahorro FROM usuarios").fetchone()
            tablas = {f[0] for f in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        db.RUTA_DB = original
    comprobar("el usuario antiguo queda sin sueldo y con 50%", tuple(fila), (None, 50))
    comprobar("se crean las tablas nuevas", {"ingresos", "gastos_fijos", "pagos_fijos"} <= tablas, True)


if __name__ == "__main__":
    funciones_puras()
    preparar()
    gastos_fijos()
    pagos()
    ingresos()
    cuadre_con_sueldo()
    cuadre_sin_sueldo()
    borrar_gasto()
    migracion()
    resumen()
