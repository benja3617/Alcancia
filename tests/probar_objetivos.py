"""Pruebas de la etapa 4: propósitos, movimientos, prioridades, preferencias y permisos.

Ejecutar desde mi_proyecto con:  python -m tests.probar_objetivos
Usa una base de datos temporal: no toca backend/ahorros.db.
"""

from tests.utilidades import Estado, comprobar, con_token, datos, resumen, seccion  # primero: base de datos temporal

import threading  # noqa: E402
from datetime import timedelta  # noqa: E402

from backend.fechas import hoy  # noqa: E402
from backend.servidor import app  # noqa: E402

cliente = app.test_client()
EN_6_MESES = (hoy() + timedelta(days=180)).isoformat()
AYER = (hoy() - timedelta(days=1)).isoformat()
MANANA = (hoy() + timedelta(days=1)).isoformat()

# Se llena en la primera sección y lo usan las demás
estado = Estado()


def registrar_y_entrar(email: str, nombre: str) -> tuple[str, int]:
    """Crea una cuenta, inicia sesión y retorna (token, id de su espacio personal)."""
    cliente.post("/api/registro", json={"email": email, "nombre": nombre, "password": "secreto123"})
    token = cliente.post("/api/login", json={"email": email, "password": "secreto123"}).get_json()["token"]
    espacios = cliente.get("/api/espacios", headers=con_token(token)).get_json()
    return token, espacios[0]["id"]


def crear(token: str, espacio_id: int, **campos):
    return cliente.post(f"/api/espacios/{espacio_id}/objetivos", json=campos, headers=con_token(token))


def mover(token: str, objetivo_id: int, **campos):
    return cliente.post(f"/api/objetivos/{objetivo_id}/movimientos", json=campos, headers=con_token(token))


# ---------------------------------------------------------------------------

@seccion
def preparar():
    """Preparación: Ana y Bruno con sus espacios personales"""
    estado["ana"], estado["espacio_ana"] = registrar_y_entrar("ana@mail.cl", "Ana")
    estado["bruno"], estado["espacio_bruno"] = registrar_y_entrar("bruno@mail.cl", "Bruno")
    r = cliente.get("/api/espacios", headers=con_token(estado["ana"]))
    comprobar("Ana ve 1 espacio", len(r.get_json()), 1)
    comprobar("es su espacio personal", r.get_json()[0]["nombre"], "Mi espacio")
    comprobar("es su espacio personal", r.get_json()[0]["tipo"], "individual")


@seccion
def categorias():
    """Bloque 3: categorías en JSON"""
    r = cliente.get("/api/categorias")
    comprobar("GET /api/categorias → 200", r.status_code, 200)
    lista = datos(r, 200, "GET /api/categorias")
    ids = {c["id"] for c in lista}
    for esperada in ("viajes", "porque_si", "otro", "deudas"):
        comprobar(f"incluye la categoría '{esperada}'", esperada in ids, True)
    comprobar("cada categoría tiene id, nombre e icono",
              all(set(c) == {"id", "nombre", "icono"} for c in lista), True)


@seccion
def crear_ahorro():
    """Bloque 8: crear un ahorro"""
    ana, esp = estado["ana"], estado["espacio_ana"]
    r = crear(ana, esp, tipo="ahorro", nombre="Viaje al sur", categoria="viajes",
              monto_meta=600000, fecha_limite=EN_6_MESES, monto_inicial=100000)
    comprobar("crear ahorro → 201", r.status_code, 201)
    viaje = datos(r, 201, "crear un ahorro")
    estado["viaje"] = viaje["id"]
    comprobar("el monto inicial quedó como saldo", viaje["saldo"], 100000)
    comprobar("falta", viaje["falta"], 500000)
    comprobar("primer propósito → prioridad 1", viaje["prioridad"], 1)
    comprobar("sin icono → usa el de la categoría", viaje["icono"], "✈️")

    r = crear(ana, esp, tipo="ahorro", nombre="Porque sí", categoria="porque_si", monto_meta=50000)
    comprobar("ahorro sin fecha límite → 201", r.status_code, 201)
    porque_si = datos(r, 201, "crear un ahorro sin fecha")
    comprobar("segundo propósito → prioridad 2", porque_si["prioridad"], 2)
    estado["porque_si"] = porque_si["id"]

    invalidos = {
        "fecha límite en el pasado": dict(tipo="ahorro", nombre="X", monto_meta=1000, fecha_limite=AYER),
        "categoría inexistente": dict(tipo="ahorro", nombre="X", monto_meta=1000, categoria="dragones"),
        "monto inicial mayor que la meta": dict(tipo="ahorro", nombre="X", monto_meta=1000, monto_inicial=2000),
        "sin nombre": dict(tipo="ahorro", monto_meta=1000),
        "tipo inválido": dict(tipo="rifa", nombre="X", monto_meta=1000),
        "meta decimal": dict(tipo="ahorro", nombre="X", monto_meta=10.5),
        "meta booleana": dict(tipo="ahorro", nombre="X", monto_meta=True),
        "fecha con formato malo": dict(tipo="ahorro", nombre="X", monto_meta=1000, fecha_limite="31/12/2027"),
    }
    for descripcion, campos in invalidos.items():
        r = crear(ana, esp, **campos)
        comprobar(f"{descripcion} → 400", r.status_code, 400)
    comprobar("los errores vienen como JSON con 'error'", "error" in (r.get_json() or {}), True)


@seccion
def crear_pago():
    """Bloque 8: crear un pago en cuotas"""
    ana, esp = estado["ana"], estado["espacio_ana"]
    r = crear(ana, esp, tipo="pago", nombre="Curso de inglés", categoria="educacion",
              monto_cuota=20000, cantidad_cuotas=6, fecha_primera_cuota="2027-01-31",
              frecuencia_cuota="mensual")
    comprobar("crear pago → 201", r.status_code, 201)
    curso = datos(r, 201, "crear un pago")
    estado["curso"] = curso["id"]
    comprobar("meta = 6 × 20.000", curso["monto_meta"], 120000)
    comprobar("fecha límite = última cuota", curso["fecha_limite"], "2027-06-30")
    comprobar("próxima cuota", curso["proxima_cuota"], {"numero": 1, "fecha": "2027-01-31", "monto": 20000})
    comprobar("tercer propósito → prioridad 3", curso["prioridad"], 3)

    base = dict(tipo="pago", nombre="X", monto_cuota=1000, cantidad_cuotas=3,
                fecha_primera_cuota="2027-01-01", frecuencia_cuota="mensual")
    for descripcion, cambio in {
        "0 cuotas": {"cantidad_cuotas": 0},
        "frecuencia inválida": {"frecuencia_cuota": "diaria"},
        "sin fecha de primera cuota": {"fecha_primera_cuota": None},
    }.items():
        comprobar(f"pago con {descripcion} → 400", crear(ana, esp, **{**base, **cambio}).status_code, 400)


@seccion
def movimientos():
    """Bloque 9: aportes, retiros y correcciones"""
    ana = estado["ana"]
    viaje, curso, porque_si = estado["viaje"], estado["curso"], estado["porque_si"]

    r = mover(ana, viaje, tipo="aporte", monto=50000, descripcion="Sueldo")
    comprobar("aporte → 201", r.status_code, 201)
    datos(r, 201, "registrar un aporte")
    comprobar("aporte → saldo actualizado", r.get_json()["objetivo"]["saldo"], 150000)
    aporte_id = r.get_json()["movimiento"]["id"]

    r = mover(ana, viaje, tipo="retiro", monto=30000, fecha=AYER)
    comprobar("retiro con fecha de ayer → 201", r.status_code, 201)
    comprobar("retiro → saldo", r.get_json()["objetivo"]["saldo"], 120000)

    r = mover(ana, viaje, tipo="correccion", monto=-5000, descripcion="Me equivoqué al anotar", corrige_a=aporte_id)
    comprobar("corrección → 201", r.status_code, 201)
    comprobar("corrección → saldo", r.get_json()["objetivo"]["saldo"], 115000)
    comprobar("corrección guarda a qué corrige", r.get_json()["movimiento"]["corrige_a"], aporte_id)

    r = mover(ana, viaje, tipo="retiro", monto=999999)
    comprobar("retiro mayor al saldo → 400", r.status_code, 400)
    comprobar("el mensaje explica el saldo", "Saldo insuficiente" in r.get_json()["error"], True)

    r = mover(ana, curso, tipo="aporte", monto=50000)
    comprobar("aporte a un pago → 201", r.status_code, 201)
    comprobar("2 cuotas cubiertas", r.get_json()["objetivo"]["cuotas_pagadas"], 2)
    comprobar("retiro en un pago → 400", mover(ana, curso, tipo="retiro", monto=1000).status_code, 400)

    otro_mov = mover(ana, porque_si, tipo="aporte", monto=1000).get_json()["movimiento"]["id"]
    invalidos = {
        "corrección sin descripción": dict(tipo="correccion", monto=-100),
        "corrección de 0": dict(tipo="correccion", monto=0, descripcion="x"),
        "corrige_a de OTRO propósito": dict(tipo="correccion", monto=-100, descripcion="x", corrige_a=otro_mov),
        "corrige_a en un aporte": dict(tipo="aporte", monto=100, corrige_a=aporte_id),
        "fecha futura": dict(tipo="aporte", monto=100, fecha=MANANA),
        "aporte de 0": dict(tipo="aporte", monto=0),
        "aporte negativo": dict(tipo="aporte", monto=-100),
        "tipo inválido": dict(tipo="regalo", monto=100),
    }
    for descripcion, campos in invalidos.items():
        comprobar(f"{descripcion} → 400", mover(ana, viaje, **campos).status_code, 400)


@seccion
def consultar():
    """Bloque 8: listado y detalle"""
    ana, esp, viaje = estado["ana"], estado["espacio_ana"], estado["viaje"]
    r = cliente.get(f"/api/espacios/{esp}/objetivos", headers=con_token(ana))
    comprobar("listado → 200", r.status_code, 200)
    lista = datos(r, 200, "listar propósitos")
    comprobar("ordenado por prioridad", [o["prioridad"] for o in lista], [1, 2, 3])
    comprobar("el listado trae el saldo calculado", lista[0]["saldo"], 115000)

    r = cliente.get(f"/api/objetivos/{viaje}", headers=con_token(ana))
    comprobar("detalle → 200", r.status_code, 200)
    tipos = [m["tipo"] for m in r.get_json()["movimientos"]]
    comprobar("el detalle trae el historial (inicial, retiro, aporte, corrección)", sorted(tipos),
              sorted(["aporte", "aporte", "retiro", "correccion"]))
    comprobar("propósito inexistente → 404",
              cliente.get("/api/objetivos/99999", headers=con_token(ana)).status_code, 404)


@seccion
def editar():
    """Bloque 8: editar, completar y archivar"""
    ana, esp = estado["ana"], estado["espacio_ana"]
    url = f"/api/objetivos/{estado['porque_si']}"

    r = cliente.patch(url, json={"nombre": "Darme un gusto", "monto_meta": 80000}, headers=con_token(ana))
    comprobar("editar nombre y meta → 200", r.status_code, 200)
    datos(r, 200, "editar un propósito")
    comprobar("nombre cambiado", r.get_json()["nombre"], "Darme un gusto")
    comprobar("meta cambiada", r.get_json()["monto_meta"], 80000)

    r = cliente.patch(f"/api/objetivos/{estado['curso']}", json={"monto_meta": 1}, headers=con_token(ana))
    comprobar("cambiar la meta de un pago → 400", r.status_code, 400)
    r = cliente.patch(url, json={"prioridad": 1}, headers=con_token(ana))
    comprobar("prioridad por PATCH → 400", r.status_code, 400)
    comprobar("y el mensaje indica la ruta correcta", "prioridades" in r.get_json()["error"], True)
    comprobar("PATCH vacío → 400", cliente.patch(url, json={}, headers=con_token(ana)).status_code, 400)

    r = cliente.patch(url, json={"estado": "completado"}, headers=con_token(ana))
    comprobar("completar → 200", r.status_code, 200)
    comprobar("completado guarda la fecha", r.get_json()["completado_en"] is not None, True)
    comprobar("no se registran movimientos en completados",
              mover(ana, estado["porque_si"], tipo="aporte", monto=100).status_code, 400)

    cliente.patch(url, json={"estado": "archivado"}, headers=con_token(ana))
    ids = [o["id"] for o in cliente.get(f"/api/espacios/{esp}/objetivos", headers=con_token(ana)).get_json()]
    comprobar("los archivados no salen en el listado normal", estado["porque_si"] in ids, False)
    ids = [o["id"] for o in cliente.get(f"/api/espacios/{esp}/objetivos?estado=todos",
                                        headers=con_token(ana)).get_json()]
    comprobar("pero sí con ?estado=todos", estado["porque_si"] in ids, True)

    r = cliente.patch(url, json={"estado": "activo"}, headers=con_token(ana))
    comprobar("reactivado → vuelve al final de la fila", r.get_json()["prioridad"], 4)


@seccion
def prioridades():
    """Bloque 8: reordenar prioridades"""
    ana, esp = estado["ana"], estado["espacio_ana"]
    url = f"/api/espacios/{esp}/prioridades"
    viaje, curso, gusto = estado["viaje"], estado["curso"], estado["porque_si"]

    r = cliente.put(url, json={"orden": [curso, gusto, viaje]}, headers=con_token(ana))
    comprobar("reordenar → 200", r.status_code, 200)
    datos(r, 200, "reordenar prioridades")
    lista = cliente.get(f"/api/espacios/{esp}/objetivos", headers=con_token(ana)).get_json()
    comprobar("nuevo orden aplicado", [o["id"] for o in lista], [curso, gusto, viaje])
    comprobar("prioridades 1, 2, 3", [o["prioridad"] for o in lista], [1, 2, 3])

    for descripcion, orden in {
        "falta un propósito": [curso, viaje],
        "id repetido": [curso, curso, viaje],
        "id que no es de este espacio": [curso, gusto, viaje, 99999],
        "no es lista": "curso",
    }.items():
        r = cliente.put(url, json={"orden": orden}, headers=con_token(ana))
        comprobar(f"orden con {descripcion} → 400", r.status_code, 400)


@seccion
def preferencias():
    """Bloque 7: PATCH /api/yo"""
    ana = estado["ana"]
    r = cliente.patch("/api/yo", json={"sueldo": 800000, "porcentaje_ahorro": 30, "frecuencia": "semanal"},
                      headers=con_token(ana))
    comprobar("cambiar preferencias → 200", r.status_code, 200)
    datos(r, 200, "PATCH /api/yo")
    comprobar("sueldo guardado", r.get_json().get("sueldo"), 800000)
    comprobar("porcentaje guardado", r.get_json().get("porcentaje_ahorro"), 30)
    comprobar("frecuencia guardada", r.get_json().get("frecuencia"), "semanal")
    comprobar("no devuelve password_hash", "password_hash" in r.get_json(), False)

    r = cliente.patch("/api/yo", json={"sueldo": None}, headers=con_token(ana))
    comprobar("sueldo null = sin sueldo fijo", r.get_json().get("sueldo"), None)
    comprobar("cambiar solo el sueldo no borra la frecuencia", r.get_json().get("frecuencia"), "semanal")

    for descripcion, cuerpo in {
        "frecuencia inválida": {"frecuencia": "diaria"},
        "sueldo 0": {"sueldo": 0},
        "sueldo decimal": {"sueldo": 10.5},
        "porcentaje sobre 100": {"porcentaje_ahorro": 101},
        "porcentaje null": {"porcentaje_ahorro": None},
        "la capacidad ya no se escribe": {"capacidad": 100000},
        "el disponible ya no se escribe": {"disponible": 100000},
        "campo no editable": {"email": "otro@mail.cl"},
        "cuerpo vacío": {},
    }.items():
        r = cliente.patch("/api/yo", json=cuerpo, headers=con_token(ana))
        comprobar(f"{descripcion} → 400", r.status_code, 400)
    comprobar("sin token → 401", cliente.patch("/api/yo", json={"sueldo": 1}).status_code, 401)


@seccion
def permisos():
    """Bloque 6: Bruno NO puede ver ni tocar nada de Ana"""
    bruno = estado["bruno"]
    viaje, esp_ana = estado["viaje"], estado["espacio_ana"]
    h = con_token(bruno)

    intentos = {
        "ver el propósito de Ana": cliente.get(f"/api/objetivos/{viaje}", headers=h),
        "editar el propósito de Ana": cliente.patch(f"/api/objetivos/{viaje}", json={"nombre": "jaja"}, headers=h),
        "aportar al propósito de Ana": mover(bruno, viaje, tipo="aporte", monto=1),
        "retirar del propósito de Ana": mover(bruno, viaje, tipo="retiro", monto=1),
        "listar los propósitos de Ana": cliente.get(f"/api/espacios/{esp_ana}/objetivos", headers=h),
        "crear en el espacio de Ana": crear(bruno, esp_ana, tipo="ahorro", nombre="X", monto_meta=1),
        "reordenar el espacio de Ana": cliente.put(f"/api/espacios/{esp_ana}/prioridades",
                                                   json={"orden": [viaje]}, headers=h),
    }
    for descripcion, r in intentos.items():
        comprobar(f"Bruno intenta {descripcion} → 404", r.status_code, 404)

    ajeno = cliente.get(f"/api/objetivos/{viaje}", headers=h).get_json()
    inexistente = cliente.get("/api/objetivos/99999", headers=h).get_json()
    comprobar("'no es tuyo' y 'no existe' se ven idénticos", ajeno, inexistente)

    r = cliente.get(f"/api/objetivos/{viaje}", headers=con_token(estado["ana"]))
    comprobar("el nombre del propósito de Ana no cambió", r.get_json()["nombre"], "Viaje al sur")
    comprobar("el saldo de Ana no cambió", r.get_json()["saldo"], 115000)

    espacios_bruno = cliente.get("/api/espacios", headers=h).get_json()
    comprobar("Bruno solo ve su propio espacio", [e["id"] for e in espacios_bruno], [estado["espacio_bruno"]])

    # Tres intentos más (bloque 10)
    r = cliente.patch(f"/api/objetivos/{viaje}", json={"estado": "completado"}, headers=h)
    comprobar("Bruno intenta marcar como completado el viaje de Ana → 404", r.status_code, 404)
    r = mover(bruno, viaje, tipo="correccion", monto=-1000, descripcion="jaja")
    comprobar("Bruno intenta corregir el saldo del viaje de Ana → 404", r.status_code, 404)
    r = cliente.get(f"/api/objetivos/{estado['curso']}", headers=h)
    comprobar("Bruno intenta ver el curso de Ana → 404", r.status_code, 404)
    r = cliente.get(f"/api/objetivos/{viaje}", headers=con_token(estado["ana"]))
    comprobar("después de todo, el viaje de Ana sigue activo", r.get_json()["estado"], "activo")


@seccion
def concurrencia():
    """Bloque 9: 10 retiros AL MISMO TIEMPO nunca dejan el saldo negativo"""
    ana, esp = estado["ana"], estado["espacio_ana"]
    objetivo = datos(crear(ana, esp, tipo="ahorro", nombre="Prueba de concurrencia",
                           monto_meta=1000, monto_inicial=500), 201, "crear un ahorro")["id"]

    # Barrera (Semana 9): todos los threads esperan aquí y arrancan juntos
    barrera = threading.Barrier(10)
    codigos: list[int] = []
    candado = threading.Lock()  # para que dos threads no hagan append a la vez

    def retirar():
        cliente_propio = app.test_client()  # un cliente por thread
        barrera.wait()
        r = cliente_propio.post(f"/api/objetivos/{objetivo}/movimientos",
                                json={"tipo": "retiro", "monto": 100}, headers=con_token(ana))
        with candado:
            codigos.append(r.status_code)

    threads = [threading.Thread(target=retirar) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    comprobar("exactamente 5 retiros aceptados (500 / 100)", codigos.count(201), 5)
    comprobar("los otros 5 rechazados por saldo", codigos.count(400), 5)
    saldo = cliente.get(f"/api/objetivos/{objetivo}", headers=con_token(ana)).get_json()["saldo"]
    comprobar("saldo final exactamente 0, nunca negativo", saldo, 0)


if __name__ == "__main__":
    preparar()
    categorias()
    crear_ahorro()
    crear_pago()
    movimientos()
    consultar()
    editar()
    prioridades()
    preferencias()
    permisos()
    concurrencia()
    resumen()
