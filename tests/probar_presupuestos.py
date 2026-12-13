"""Pruebas del espacio personal, las estadísticas, los presupuestos y el borrado de propósitos.

(Antes este archivo probaba los espacios compartidos, que se quitaron de la app.)

Ejecutar desde mi_proyecto con:  python -m tests.probar_presupuestos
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
    """Preparación: Ana y Bruno tienen cuenta"""
    for nombre in ("Ana", "Bruno"):
        email = f"{nombre.lower()}@mail.cl"
        cliente.post("/api/registro", json={"email": email, "nombre": nombre, "password": "secreto123"})
        respuesta = cliente.post("/api/login", json={"email": email, "password": "secreto123"})
        estado[nombre] = datos(respuesta, 200, f"login de {nombre}")["token"]
    estado["personal_ana"] = cliente.get("/api/espacios", headers=h("Ana")).get_json()[0]["id"]
    comprobar("dos cuentas listas", len([k for k in estado if k in ("Ana", "Bruno")]), 2)


@seccion
def solo_espacio_personal():
    """Cada persona tiene solo su espacio personal"""
    lista = datos(cliente.get("/api/espacios", headers=h("Ana")), 200, "mis espacios")
    comprobar("Ana tiene un solo espacio, el personal", [e["tipo"] for e in lista], ["individual"])
    comprobar("ya no se pueden crear espacios → 405",
              cliente.post("/api/espacios", headers=h("Ana"), json={"nombre": "Casa"}).status_code, 405)
    comprobar("ni agregar integrantes → 404",
              cliente.post(f"/api/espacios/{estado['personal_ana']}/miembros", headers=h("Ana"),
                           json={"email": "bruno@mail.cl"}).status_code, 404)
    comprobar("Bruno no ve el plan de Ana → 404",
              cliente.get(f"/api/espacios/{estado['personal_ana']}/plan", headers=h("Bruno")).status_code, 404)


@seccion
def movimientos_del_espacio():
    """La tabla de movimientos para las estadísticas"""
    esp = estado["personal_ana"]
    bici = datos(cliente.post(f"/api/espacios/{esp}/objetivos", headers=h("Ana"), json={
        "tipo": "ahorro", "nombre": "Bici", "monto_meta": 100000}), 201, "crear bici")["id"]
    datos(cliente.post(f"/api/objetivos/{bici}/movimientos", headers=h("Ana"),
                       json={"tipo": "aporte", "monto": 30000}), 201, "aporte")
    datos(cliente.post(f"/api/objetivos/{bici}/movimientos", headers=h("Ana"),
                       json={"tipo": "retiro", "monto": 5000}), 201, "retiro")
    movimientos = datos(cliente.get(f"/api/espacios/{esp}/movimientos", headers=h("Ana")), 200, "movimientos")
    comprobar("cada fila trae su efecto en el saldo", [m["efecto"] for m in movimientos], [30000, -5000])
    comprobar("y el nombre del propósito", movimientos[0]["objetivo"], "Bici")
    comprobar("Bruno no ve los movimientos de Ana → 404",
              cliente.get(f"/api/espacios/{esp}/movimientos", headers=h("Bruno")).status_code, 404)
    cliente.delete(f"/api/objetivos/{bici}", headers=h("Ana"))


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
    solo_espacio_personal()
    movimientos_del_espacio()
    presupuestos()
    borrar_objetivos()
    migracion()
    resumen()
