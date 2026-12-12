"""Pruebas de las etapas 7, 8 y 9: espacios compartidos, estadísticas y presupuestos.

Ejecutar desde mi_proyecto con:  python -m tests.probar_compartidos
"""

from tests.utilidades import Estado, comprobar, con_token, datos, resumen, seccion

import sqlite3  # noqa: E402

from backend import db  # noqa: E402
from backend.servidor import app  # noqa: E402

cliente = app.test_client()
estado = Estado()


def h(nombre: str) -> dict:
    return con_token(estado[nombre])


@seccion
def preparar():
    """Preparación: Ana, Bruno y Carla tienen cuenta"""
    for nombre in ("Ana", "Bruno", "Carla"):
        email = f"{nombre.lower()}@mail.cl"
        cliente.post("/api/registro", json={"email": email, "nombre": nombre, "password": "secreto123"})
        respuesta = cliente.post("/api/login", json={"email": email, "password": "secreto123"})
        estado[nombre] = datos(respuesta, 200, f"login de {nombre}")["token"]
    estado["personal_ana"] = cliente.get("/api/espacios", headers=h("Ana")).get_json()[0]["id"]
    comprobar("tres cuentas listas", len([k for k in estado if k in ("Ana", "Bruno", "Carla")]), 3)


@seccion
def crear_compartido():
    """Etapa 8: crear un espacio compartido"""
    esp = datos(cliente.post("/api/espacios", headers=h("Ana"),
                             json={"nombre": "Casa", "capacidad": 300000}), 201, "crear espacio")
    estado["casa"] = esp["id"]
    comprobar("es compartido", esp["tipo"], "compartido")
    comprobar("Ana queda como dueña", esp["rol"], "dueno")
    comprobar("la frecuencia por defecto es mensual", esp["frecuencia"], "mensual")
    comprobar("sin nombre → 400", cliente.post("/api/espacios", headers=h("Ana"), json={}).status_code, 400)

    lista = cliente.get("/api/espacios", headers=h("Ana")).get_json()
    comprobar("Ana ve 2 espacios, el personal primero", [e["tipo"] for e in lista], ["individual", "compartido"])


@seccion
def integrantes():
    """Etapa 8: agregar y sacar integrantes"""
    casa = estado["casa"]
    url = f"/api/espacios/{casa}/miembros"
    comprobar("Bruno aún no ve la casa → 404",
              cliente.get(f"/api/espacios/{casa}", headers=h("Bruno")).status_code, 404)

    esp = datos(cliente.post(url, headers=h("Ana"), json={"email": "  BRUNO@mail.cl "}), 201, "agregar a Bruno")
    comprobar("Bruno queda como integrante", [i["rol"] for i in esp["integrantes"]], ["dueno", "integrante"])
    comprobar("no se muestran emails de los integrantes", "email" in esp["integrantes"][1], False)
    comprobar("agregarlo de nuevo → 409", cliente.post(url, headers=h("Ana"), json={"email": "bruno@mail.cl"}).status_code, 409)
    comprobar("email sin cuenta → 404", cliente.post(url, headers=h("Ana"), json={"email": "nadie@mail.cl"}).status_code, 404)
    comprobar("Bruno (integrante) no puede agregar a nadie → 403",
              cliente.post(url, headers=h("Bruno"), json={"email": "carla@mail.cl"}).status_code, 403)
    comprobar("Carla (ajena) no puede agregar → 404",
              cliente.post(url, headers=h("Carla"), json={"email": "carla@mail.cl"}).status_code, 404)
    comprobar("el espacio personal no se comparte → 400",
              cliente.post(f"/api/espacios/{estado['personal_ana']}/miembros", headers=h("Ana"),
                           json={"email": "bruno@mail.cl"}).status_code, 400)

    vista = datos(cliente.get(f"/api/espacios/{casa}", headers=h("Bruno")), 200, "Bruno ve la casa")
    comprobar("Bruno ahora ve la casa, con rol integrante", vista["rol"], "integrante")

    # Carla entra y luego se sale por su cuenta
    carla_id = datos(cliente.post(url, headers=h("Ana"), json={"email": "carla@mail.cl"}), 201, "agregar a Carla")["integrantes"][2]["id"]
    estado["carla_id"] = carla_id
    bruno_id = vista["integrantes"][1]["id"]
    estado["bruno_id"] = bruno_id
    comprobar("Bruno no puede sacar a Carla → 403",
              cliente.delete(f"{url}/{carla_id}", headers=h("Bruno")).status_code, 403)
    comprobar("Carla se sale sola → 204", cliente.delete(f"{url}/{carla_id}", headers=h("Carla")).status_code, 204)
    comprobar("Carla ya no la ve → 404", cliente.get(f"/api/espacios/{casa}", headers=h("Carla")).status_code, 404)
    ana_id = vista["integrantes"][0]["id"]
    comprobar("la dueña no puede salirse → 400", cliente.delete(f"{url}/{ana_id}", headers=h("Ana")).status_code, 400)


@seccion
def editar_espacio():
    """Etapa 8: el dueño configura el espacio"""
    casa = estado["casa"]
    esp = datos(cliente.patch(f"/api/espacios/{casa}", headers=h("Ana"),
                              json={"nombre": "Depto", "frecuencia": "semanal", "capacidad": 70000}),
                200, "editar espacio")
    comprobar("nombre, frecuencia y capacidad cambian", (esp["nombre"], esp["frecuencia"], esp["capacidad"]),
              ("Depto", "semanal", 70000))
    comprobar("Bruno no puede editar → 403",
              cliente.patch(f"/api/espacios/{casa}", headers=h("Bruno"), json={"nombre": "X"}).status_code, 403)
    comprobar("campo desconocido → 400",
              cliente.patch(f"/api/espacios/{casa}", headers=h("Ana"), json={"tipo": "individual"}).status_code, 400)
    comprobar("capacidad en el espacio personal → 400",
              cliente.patch(f"/api/espacios/{estado['personal_ana']}", headers=h("Ana"),
                            json={"capacidad": 5}).status_code, 400)
    comprobar("el personal sí se puede renombrar",
              cliente.patch(f"/api/espacios/{estado['personal_ana']}", headers=h("Ana"),
                            json={"nombre": "Lo mío"}).status_code, 200)


@seccion
def aportes_del_grupo():
    """Etapas 7 y 8: aportes por persona y plan del grupo"""
    casa = estado["casa"]
    objetivo = datos(cliente.post(f"/api/espacios/{casa}/objetivos", headers=h("Bruno"), json={
        "tipo": "ahorro", "nombre": "Refrigerador", "monto_meta": 400000}), 201, "Bruno crea un propósito")
    estado["refri"] = objetivo["id"]
    url = f"/api/objetivos/{objetivo['id']}/movimientos"
    datos(cliente.post(url, headers=h("Ana"), json={"tipo": "aporte", "monto": 50000}), 201, "aporte de Ana")
    datos(cliente.post(url, headers=h("Bruno"), json={"tipo": "aporte", "monto": 30000}), 201, "aporte de Bruno")

    movimientos = datos(cliente.get(f"/api/espacios/{casa}/movimientos", headers=h("Bruno")), 200, "movimientos")
    comprobar("dos movimientos con el nombre de quién aportó",
              [(m["usuario"], m["efecto"]) for m in movimientos], [("Ana", 50000), ("Bruno", 30000)])
    comprobar("cada fila trae el nombre del propósito", movimientos[0]["objetivo"], "Refrigerador")
    comprobar("Carla (ya no es miembro) no ve los movimientos → 404",
              cliente.get(f"/api/espacios/{casa}/movimientos", headers=h("Carla")).status_code, 404)

    plan = datos(cliente.get(f"/api/espacios/{casa}/plan", headers=h("Bruno")), 200, "plan del grupo")
    comprobar("el plan usa la capacidad DEL GRUPO, no la de Bruno", plan["capacidad"], 70000)
    comprobar("y su frecuencia", plan["frecuencia"], "semanal")
    comprobar("el saldo suma los aportes de ambos", plan["resumen"][0]["saldo_actual"], 80000)

    # Si se sale Bruno, su aporte se queda en el grupo
    cliente.delete(f"/api/espacios/{casa}/miembros/{estado['bruno_id']}", headers=h("Ana"))
    plan = datos(cliente.get(f"/api/espacios/{casa}/plan", headers=h("Ana")), 200, "plan tras salir Bruno")
    comprobar("al salir Bruno, su aporte sigue contando", plan["resumen"][0]["saldo_actual"], 80000)
    comprobar("y Bruno ya no puede aportar → 404",
              cliente.post(url, headers=h("Bruno"), json={"tipo": "aporte", "monto": 1}).status_code, 404)


@seccion
def presupuestos():
    """Etapa 9: presupuesto de un propósito"""
    esp = estado["personal_ana"]
    viaje = datos(cliente.post(f"/api/espacios/{esp}/objetivos", headers=h("Ana"), json={
        "tipo": "ahorro", "nombre": "Viaje al sur", "monto_meta": 600000}), 201, "crear viaje")["id"]
    url = f"/api/objetivos/{viaje}/presupuesto"

    p = datos(cliente.post(url, headers=h("Ana"), json={"categoria": "Transporte", "monto_planificado": 200000}),
              201, "ítem transporte")
    p = datos(cliente.post(url, headers=h("Ana"), json={"categoria": "Alojamiento", "monto_planificado": 250000}),
              201, "ítem alojamiento")
    transporte, alojamiento = (i["id"] for i in p["items"])
    comprobar("planificado total", p["total_planificado"], 450000)
    comprobar("parte de la meta sin asignar", p["sin_asignar"], 150000)
    comprobar("categoría repetida (sin importar mayúsculas) → 409",
              cliente.post(url, headers=h("Ana"), json={"categoria": "transporte", "monto_planificado": 1}).status_code, 409)

    datos(cliente.post(f"/api/presupuesto/{transporte}/gastos", headers=h("Ana"),
                       json={"monto": 185000, "descripcion": "Pasajes"}), 201, "gasto transporte")
    p = datos(cliente.post(f"/api/presupuesto/{alojamiento}/gastos", headers=h("Ana"),
                           json={"monto": 270000}), 201, "gasto alojamiento")
    por = {i["categoria"]: i for i in p["items"]}
    comprobar("transporte: sobran 15.000", por["Transporte"]["diferencia"], 15000)
    comprobar("alojamiento: se pasó por 20.000", por["Alojamiento"]["diferencia"], -20000)
    comprobar("se avisa qué ítems se excedieron", p["excedidos"], ["Alojamiento"])
    comprobar("total gastado", p["total_gastado"], 455000)
    comprobar("gasto con fecha futura → 400",
              cliente.post(f"/api/presupuesto/{transporte}/gastos", headers=h("Ana"),
                           json={"monto": 1, "fecha": "2999-01-01"}).status_code, 400)
    comprobar("gasto de 0 → 400",
              cliente.post(f"/api/presupuesto/{transporte}/gastos", headers=h("Ana"), json={"monto": 0}).status_code, 400)

    p = datos(cliente.patch(f"/api/presupuesto/{alojamiento}", headers=h("Ana"),
                            json={"monto_planificado": 280000}), 200, "subir alojamiento")
    comprobar("al subir lo planificado, ya no está excedido", p["excedidos"], [])
    comprobar("un ítem con gastos no se borra → 409",
              cliente.delete(f"/api/presupuesto/{alojamiento}", headers=h("Ana")).status_code, 409)

    gasto = p["gastos"][-1]["id"]
    comprobar("Bruno no ve el presupuesto de Ana → 404", cliente.get(url, headers=h("Bruno")).status_code, 404)
    comprobar("Bruno no puede registrar gastos → 404",
              cliente.post(f"/api/presupuesto/{transporte}/gastos", headers=h("Bruno"), json={"monto": 5}).status_code, 404)
    comprobar("Bruno no puede borrar un gasto ajeno → 404",
              cliente.delete(f"/api/gastos/{gasto}", headers=h("Bruno")).status_code, 404)

    p = datos(cliente.delete(f"/api/gastos/{gasto}", headers=h("Ana")), 200, "borrar gasto")
    comprobar("al borrar el gasto baja lo gastado", p["total_gastado"], 185000)
    p = datos(cliente.delete(f"/api/presupuesto/{alojamiento}", headers=h("Ana")), 200, "borrar ítem vacío")
    comprobar("un ítem sin gastos sí se borra", [i["categoria"] for i in p["items"]], ["Transporte"])
    estado["viaje"] = viaje


def contar(tabla: str, condicion: str, valor) -> int:
    with db.transaccion() as c:
        return c.execute(f"SELECT COUNT(*) FROM {tabla} WHERE {condicion}", (valor,)).fetchone()[0]


@seccion
def borrar_objetivos():
    """Borrar un propósito: todo su historial y presupuesto, y permisos"""
    viaje = estado["viaje"]
    esp = estado["personal_ana"]
    # Otro propósito, para ver que las prioridades se reordenan sin huecos
    otro = datos(cliente.post(f"/api/espacios/{esp}/objetivos", headers=h("Ana"), json={
        "tipo": "ahorro", "nombre": "Bicicleta", "monto_meta": 200000}), 201, "crear bicicleta")["id"]
    cliente.post(f"/api/objetivos/{viaje}/movimientos", headers=h("Ana"), json={"tipo": "aporte", "monto": 7000})
    comprobar("antes: el viaje tiene movimientos", contar("movimientos", "objetivo_id = ?", viaje) > 0, True)

    comprobar("Bruno no puede borrar el viaje de Ana → 404",
              cliente.delete(f"/api/objetivos/{viaje}", headers=h("Bruno")).status_code, 404)
    r = datos(cliente.delete(f"/api/objetivos/{viaje}", headers=h("Ana")), 200, "borrar viaje")
    comprobar("responde qué se borró y con cuánto saldo", (r["borrado"]["nombre"], r["borrado"]["saldo"]),
              ("Viaje al sur", 7000))
    comprobar("el viaje ya no existe → 404", cliente.get(f"/api/objetivos/{viaje}", headers=h("Ana")).status_code, 404)
    comprobar("sus movimientos se borraron", contar("movimientos", "objetivo_id = ?", viaje), 0)
    comprobar("su presupuesto se borró", contar("presupuesto_items", "objetivo_id = ?", viaje), 0)
    comprobar("borrarlo de nuevo → 404", cliente.delete(f"/api/objetivos/{viaje}", headers=h("Ana")).status_code, 404)
    activos = cliente.get(f"/api/espacios/{esp}/objetivos", headers=h("Ana"), query_string={"estado": "activo"}).get_json()
    comprobar("las prioridades quedan seguidas (1, 2, …)", [o["prioridad"] for o in activos],
              list(range(1, len(activos) + 1)))
    comprobar("los demás propósitos siguen ahí", otro in [o["id"] for o in activos], True)

    # Espacio compartido: Ana dueña, Carla integrante
    grupo = datos(cliente.post("/api/espacios", headers=h("Ana"), json={"nombre": "Paseo"}), 201, "crear paseo")["id"]
    cliente.post(f"/api/espacios/{grupo}/miembros", headers=h("Ana"), json={"email": "carla@mail.cl"})
    de_ana = datos(cliente.post(f"/api/espacios/{grupo}/objetivos", headers=h("Ana"), json={
        "tipo": "ahorro", "nombre": "Cabaña", "monto_meta": 100000}), 201, "Ana crea cabaña")["id"]
    de_carla = datos(cliente.post(f"/api/espacios/{grupo}/objetivos", headers=h("Carla"), json={
        "tipo": "ahorro", "nombre": "Asado", "monto_meta": 30000}), 201, "Carla crea asado")["id"]
    otro_de_carla = datos(cliente.post(f"/api/espacios/{grupo}/objetivos", headers=h("Carla"), json={
        "tipo": "ahorro", "nombre": "Bencina", "monto_meta": 20000}), 201, "Carla crea bencina")["id"]
    comprobar("Carla (integrante) no puede borrar lo que creó Ana → 403",
              cliente.delete(f"/api/objetivos/{de_ana}", headers=h("Carla")).status_code, 403)
    comprobar("Carla sí puede borrar lo que ella creó",
              cliente.delete(f"/api/objetivos/{de_carla}", headers=h("Carla")).status_code, 200)
    comprobar("la dueña puede borrar lo que creó otra persona",
              cliente.delete(f"/api/objetivos/{otro_de_carla}", headers=h("Ana")).status_code, 200)


@seccion
def migracion():
    """Base de datos antigua: se agregan las columnas nuevas sin perder datos"""
    vieja = db.RUTA_DB.with_name("vieja.db")
    conexion = sqlite3.connect(vieja)
    conexion.executescript(
        "CREATE TABLE espacios (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, tipo TEXT NOT NULL, "
        "creado_por INTEGER NOT NULL, creado_en TEXT); "
        "INSERT INTO espacios (nombre, tipo, creado_por) VALUES ('Antiguo', 'individual', 1);")
    conexion.commit()
    conexion.close()

    original = db.RUTA_DB
    db.RUTA_DB = vieja
    try:
        db.crear_tablas()
        db.crear_tablas()  # dos veces: no debe fallar
        with db.transaccion() as c:
            columnas = {f["name"] for f in c.execute("PRAGMA table_info(espacios)")}
            fila = c.execute("SELECT nombre, frecuencia, capacidad FROM espacios").fetchone()
    finally:
        db.RUTA_DB = original
    comprobar("se agregaron capacidad y frecuencia", {"capacidad", "frecuencia"} <= columnas, True)
    comprobar("el dato antiguo sigue ahí, con los valores por defecto",
              tuple(fila), ("Antiguo", "mensual", None))


if __name__ == "__main__":
    preparar()
    crear_compartido()
    integrantes()
    editar_espacio()
    aportes_del_grupo()
    presupuestos()
    borrar_objetivos()
    migracion()
    resumen()
