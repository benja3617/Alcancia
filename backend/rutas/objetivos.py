"""Rutas de propósitos (ahorros y pagos) y de sus movimientos.

Toda ruta de este archivo sigue el mismo patrón:
    1. leer y validar el JSON (validaciones.py → 400 si algo está mal)
    2. abrir una transacción
    3. cargar el espacio u objetivo CON PERMISO (permisos.py → 404 si no eres miembro)
    4. aplicar la regla de negocio (modelos.py)
    5. guardar y responder
"""

from collections import defaultdict
from datetime import datetime, timezone

from flask import Blueprint, g, jsonify, request

from backend.categorias import icono_de, ids_de_categorias
from backend.db import transaccion
from backend.excepciones import OperacionInvalida, Prohibido
from backend.fechas import hoy, sumar_periodos
from backend.modelos import CLASES_POR_TIPO, MONTO_INICIAL, Correccion, movimiento_desde_fila, objetivo_desde_fila
from backend.permisos import cargar_espacio, cargar_objetivo
from backend.seguridad import requiere_login
from backend.validaciones import leer_entero, leer_fecha, leer_json, leer_opcion, leer_texto

bp = Blueprint("objetivos", __name__)

MAXIMO_MONTO = 1_000_000_000_000  # un billón: suficiente, y evita números absurdos
ESTADOS = ("activo", "completado", "archivado")


def _ahora() -> str:
    """Fecha y hora actual en el mismo formato que usa SQLite (UTC)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _siguiente_prioridad(conexion, espacio_id: int) -> int:
    """Un propósito nuevo (o reactivado) queda al final de la fila."""
    fila = conexion.execute(
        "SELECT COALESCE(MAX(prioridad), 0) + 1 AS siguiente FROM objetivos "
        "WHERE espacio_id = ? AND estado = 'activo'",
        (espacio_id,),
    ).fetchone()
    return fila["siguiente"]


# ---------- Crear ----------

@bp.post("/api/espacios/<int:espacio_id>/objetivos")
@requiere_login
def crear_objetivo(espacio_id: int):
    datos = leer_json()
    tipo = leer_opcion(datos, "tipo", ("ahorro", "pago"))
    nombre = leer_texto(datos, "nombre", maximo=80)
    descripcion = leer_texto(datos, "descripcion", obligatorio=False, maximo=500)
    categoria = leer_opcion(datos, "categoria", ids_de_categorias(), obligatorio=False, defecto="otro")
    icono = leer_texto(datos, "icono", obligatorio=False, maximo=8) or icono_de(categoria)
    monto_inicial = leer_entero(datos, "monto_inicial", minimo=0, maximo=MAXIMO_MONTO,
                                obligatorio=False, defecto=0)

    # Lo que cambia según el tipo
    cuotas = {"monto_cuota": None, "cantidad_cuotas": None,
              "fecha_primera_cuota": None, "frecuencia_cuota": None}
    if tipo == "ahorro":
        monto_meta = leer_entero(datos, "monto_meta", minimo=1, maximo=MAXIMO_MONTO)
        fecha_limite = leer_fecha(datos, "fecha_limite", obligatorio=False)
        if fecha_limite is not None and fecha_limite <= hoy():
            raise OperacionInvalida("La fecha límite debe ser posterior a hoy")
        aporte_periodo = leer_entero(datos, "aporte_periodo", minimo=1, maximo=MAXIMO_MONTO,
                                     obligatorio=False)
    else:
        if datos.get("aporte_periodo") is not None:
            raise OperacionInvalida("Un pago no usa 'aporte_periodo': lo que pide sale de sus cuotas")
        aporte_periodo = None
        monto_cuota = leer_entero(datos, "monto_cuota", minimo=1, maximo=MAXIMO_MONTO // 600)
        cantidad = leer_entero(datos, "cantidad_cuotas", minimo=1, maximo=600)
        primera = leer_fecha(datos, "fecha_primera_cuota")
        frecuencia = leer_opcion(datos, "frecuencia_cuota", ("semanal", "mensual"))
        monto_meta = monto_cuota * cantidad
        fecha_limite = sumar_periodos(primera, cantidad - 1, frecuencia)  # la última cuota
        cuotas = {"monto_cuota": monto_cuota, "cantidad_cuotas": cantidad,
                  "fecha_primera_cuota": primera.isoformat(), "frecuencia_cuota": frecuencia}

    if monto_inicial > monto_meta:
        raise OperacionInvalida("El monto inicial no puede ser mayor que la meta")

    with transaccion() as conexion:
        cargar_espacio(conexion, g.usuario_id, espacio_id)  # 404 si no es tu espacio
        cursor = conexion.execute(
            "INSERT INTO objetivos (espacio_id, tipo, nombre, descripcion, categoria, icono, "
            "  monto_meta, fecha_limite, prioridad, monto_cuota, cantidad_cuotas, "
            "  fecha_primera_cuota, frecuencia_cuota, creado_por, aporte_periodo) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (espacio_id, tipo, nombre, descripcion, categoria, icono, monto_meta,
             fecha_limite.isoformat() if fecha_limite else None,
             _siguiente_prioridad(conexion, espacio_id),
             cuotas["monto_cuota"], cuotas["cantidad_cuotas"],
             cuotas["fecha_primera_cuota"], cuotas["frecuencia_cuota"], g.usuario_id, aporte_periodo),
        )
        objetivo_id = cursor.lastrowid

        # El dinero inicial no es una columna: es el primer movimiento
        if monto_inicial > 0:
            conexion.execute(
                "INSERT INTO movimientos (objetivo_id, usuario_id, tipo, monto, fecha, descripcion) "
                "VALUES (?, ?, 'aporte', ?, ?, ?)",
                (objetivo_id, g.usuario_id, monto_inicial, hoy().isoformat(), MONTO_INICIAL),
            )
        objetivo = cargar_objetivo(conexion, g.usuario_id, objetivo_id)

    return jsonify(objetivo.to_dict()), 201


# ---------- Consultar ----------

@bp.get("/api/espacios/<int:espacio_id>/objetivos")
@requiere_login
def listar_objetivos(espacio_id: int):
    """Propósitos del espacio, ordenados por prioridad.

    ?estado=activo | completado | archivado | todos   (por defecto: todos menos archivados)
    """
    estado = request.args.get("estado")
    if estado is not None and estado not in (*ESTADOS, "todos"):
        raise OperacionInvalida("estado debe ser activo, completado, archivado o todos")

    with transaccion() as conexion:
        cargar_espacio(conexion, g.usuario_id, espacio_id)

        sql = "SELECT * FROM objetivos WHERE espacio_id = ?"
        parametros: list = [espacio_id]
        if estado is None:
            sql += " AND estado <> 'archivado'"
        elif estado != "todos":
            sql += " AND estado = ?"
            parametros.append(estado)
        sql += " ORDER BY estado <> 'activo', prioridad, id"  # activos primero
        filas = conexion.execute(sql, parametros).fetchall()

        # TODOS los movimientos del espacio en UNA consulta, y se reparten en Python.
        # (Hacer una consulta por objetivo sería mucho más lento con muchos objetivos)
        movimientos = conexion.execute(
            "SELECT mv.* FROM movimientos mv "
            "JOIN objetivos o ON o.id = mv.objetivo_id "
            "WHERE o.espacio_id = ? ORDER BY mv.fecha, mv.id",
            (espacio_id,),
        ).fetchall()

    por_objetivo = defaultdict(list)  # Semana 3: la lista se crea sola la primera vez
    for fila in movimientos:
        por_objetivo[fila["objetivo_id"]].append(movimiento_desde_fila(fila))

    resultado = []
    for fila in filas:
        objetivo = objetivo_desde_fila(fila)
        objetivo.movimientos = por_objetivo[objetivo.id]
        resultado.append(objetivo.to_dict())
    return jsonify(resultado), 200


@bp.get("/api/objetivos/<int:objetivo_id>")
@requiere_login
def ver_objetivo(objetivo_id: int):
    """Un propósito con su historial completo de movimientos."""
    with transaccion() as conexion:
        objetivo = cargar_objetivo(conexion, g.usuario_id, objetivo_id)
    datos = objetivo.to_dict()
    datos["movimientos"] = [m.to_dict() for m in objetivo]
    return jsonify(datos), 200


# ---------- Editar ----------

EDITABLES = {"nombre", "descripcion", "categoria", "icono", "fecha_limite", "monto_meta", "estado",
             "aporte_periodo"}
SOLO_AHORRO = {"fecha_limite", "monto_meta", "aporte_periodo"}  # en un pago salen de las cuotas


@bp.patch("/api/objetivos/<int:objetivo_id>")
@requiere_login
def editar_objetivo(objetivo_id: int):
    """Cambia solo los campos que vengan en el JSON."""
    datos = leer_json()

    # Semana 3: diferencia de conjuntos para encontrar campos que no se aceptan
    no_permitidos = set(datos) - EDITABLES
    if no_permitidos:
        raise OperacionInvalida(
            f"No se pueden editar: {', '.join(sorted(no_permitidos))}"
            + (". Para la prioridad usa PUT /api/espacios/<id>/prioridades"
               if "prioridad" in no_permitidos else "")
        )
    if not datos:
        raise OperacionInvalida("No enviaste ningún campo para editar")

    with transaccion() as conexion:
        objetivo = cargar_objetivo(conexion, g.usuario_id, objetivo_id)

        if objetivo.tipo == "pago" and set(datos) & SOLO_AHORRO:
            raise OperacionInvalida("En un pago, la meta, la fecha y lo que se aparta salen de las "
                                    "cuotas y no se editan")

        cambios: dict = {}
        if "nombre" in datos:
            cambios["nombre"] = leer_texto(datos, "nombre", maximo=80)
        if "descripcion" in datos:
            cambios["descripcion"] = leer_texto(datos, "descripcion", obligatorio=False, maximo=500)
        if "categoria" in datos:
            cambios["categoria"] = leer_opcion(datos, "categoria", ids_de_categorias())
        if "icono" in datos:
            cambios["icono"] = leer_texto(datos, "icono", obligatorio=False, maximo=8)
        if "monto_meta" in datos:
            cambios["monto_meta"] = leer_entero(datos, "monto_meta", minimo=1, maximo=MAXIMO_MONTO)
        if "fecha_limite" in datos:  # null = quitar la fecha
            fecha = leer_fecha(datos, "fecha_limite", obligatorio=False)
            if fecha is not None and fecha <= hoy():
                raise OperacionInvalida("La fecha límite debe ser posterior a hoy")
            cambios["fecha_limite"] = fecha.isoformat() if fecha else None
        if "aporte_periodo" in datos:  # null = quitarlo (vuelve a recibir solo lo que sobre)
            cambios["aporte_periodo"] = leer_entero(datos, "aporte_periodo", minimo=1,
                                                    maximo=MAXIMO_MONTO, obligatorio=False)
        if "estado" in datos:
            nuevo = leer_opcion(datos, "estado", ESTADOS)
            if nuevo != objetivo.estado:
                cambios["estado"] = nuevo
                cambios["completado_en"] = _ahora() if nuevo == "completado" else None
                if nuevo == "activo":  # vuelve al final de la fila de prioridades
                    cambios["prioridad"] = _siguiente_prioridad(conexion, objetivo.espacio_id)

        if cambios:
            # Los NOMBRES de columna vienen de nuestro propio conjunto EDITABLES (seguro);
            # los VALORES siempre van con ?, nunca pegados en el texto del SQL.
            asignaciones = ", ".join(f"{columna} = ?" for columna in cambios)
            conexion.execute(
                f"UPDATE objetivos SET {asignaciones} WHERE id = ?",
                (*cambios.values(), objetivo_id),
            )
        objetivo = cargar_objetivo(conexion, g.usuario_id, objetivo_id)

    return jsonify(objetivo.to_dict()), 200


@bp.delete("/api/objetivos/<int:objetivo_id>")
@requiere_login
def borrar_objetivo(objetivo_id: int):
    """Borra un propósito PARA SIEMPRE, con sus movimientos y su presupuesto.

    Es la única excepción a "los movimientos nunca se borran": la persona decidió
    que ese propósito ya no existe. (Archivar es la alternativa que se puede deshacer.)
    En un espacio compartido solo puede borrarlo el dueño o quien lo creó.
    """
    with transaccion(inmediata=True) as conexion:
        objetivo = cargar_objetivo(conexion, g.usuario_id, objetivo_id)  # 404 si no es tuyo
        espacio = cargar_espacio(conexion, g.usuario_id, objetivo.espacio_id)
        creador = conexion.execute(
            "SELECT creado_por FROM objetivos WHERE id = ?", (objetivo_id,)
        ).fetchone()["creado_por"]
        if espacio["rol"] != "dueno" and creador != g.usuario_id:
            raise Prohibido("Solo el dueño del espacio o quien creó el propósito puede borrarlo")

        # De "abajo hacia arriba": primero lo que apunta al objetivo, después el objetivo
        # (las claves foráneas no dejarían borrar un objetivo que todavía tiene hijos)
        conexion.execute(
            "DELETE FROM gastos WHERE item_id IN "
            "(SELECT id FROM presupuesto_items WHERE objetivo_id = ?)", (objetivo_id,))
        conexion.execute("DELETE FROM presupuesto_items WHERE objetivo_id = ?", (objetivo_id,))
        conexion.execute("DELETE FROM movimientos WHERE objetivo_id = ?", (objetivo_id,))
        conexion.execute("DELETE FROM objetivos WHERE id = ?", (objetivo_id,))

        # Las prioridades de los activos quedan seguidas otra vez: 1, 2, 3... sin huecos
        restantes = conexion.execute(
            "SELECT id FROM objetivos WHERE espacio_id = ? AND estado = 'activo' ORDER BY prioridad, id",
            (objetivo.espacio_id,),
        ).fetchall()
        conexion.executemany("UPDATE objetivos SET prioridad = ? WHERE id = ?",
                             [(i, fila["id"]) for i, fila in enumerate(restantes, start=1)])

    return jsonify({"borrado": {"id": objetivo_id, "nombre": objetivo.nombre,
                                "saldo": objetivo.saldo}}), 200


@bp.put("/api/espacios/<int:espacio_id>/prioridades")
@requiere_login
def reordenar_prioridades(espacio_id: int):
    """Recibe {"orden": [id, id, ...]} con TODOS los propósitos activos, del más al menos importante."""
    datos = leer_json()
    orden = datos.get("orden")
    if not isinstance(orden, list) or not all(
        isinstance(x, int) and not isinstance(x, bool) for x in orden
    ):
        raise OperacionInvalida("'orden' debe ser una lista de ids (números enteros)")
    if len(orden) != len(set(orden)):
        raise OperacionInvalida("'orden' tiene ids repetidos")

    with transaccion(inmediata=True) as conexion:
        cargar_espacio(conexion, g.usuario_id, espacio_id)
        activos = {
            fila["id"] for fila in conexion.execute(
                "SELECT id FROM objetivos WHERE espacio_id = ? AND estado = 'activo'",
                (espacio_id,),
            )
        }
        if set(orden) != activos:
            raise OperacionInvalida(
                "'orden' debe incluir exactamente los propósitos activos de este espacio"
            )
        # enumerate(..., start=1): el primero de la lista queda con prioridad 1
        conexion.executemany(
            "UPDATE objetivos SET prioridad = ? WHERE id = ?",
            [(prioridad, objetivo_id) for prioridad, objetivo_id in enumerate(orden, start=1)],
        )

    return jsonify([{"id": objetivo_id, "prioridad": p} for p, objetivo_id in enumerate(orden, start=1)]), 200


# ---------- Movimientos ----------

@bp.post("/api/objetivos/<int:objetivo_id>/movimientos")
@requiere_login
def registrar_movimiento(objetivo_id: int):
    datos = leer_json()
    tipo = leer_opcion(datos, "tipo", ("aporte", "retiro", "correccion"))

    if tipo == "correccion":
        monto = leer_entero(datos, "monto", minimo=-MAXIMO_MONTO, maximo=MAXIMO_MONTO)
        if monto == 0:
            raise OperacionInvalida("Una corrección no puede ser 0")
        descripcion = leer_texto(datos, "descripcion", maximo=300)  # obligatoria: es la auditoría
        corrige_a = leer_entero(datos, "corrige_a", minimo=1, obligatorio=False)
    else:
        monto = leer_entero(datos, "monto", minimo=1, maximo=MAXIMO_MONTO)
        descripcion = leer_texto(datos, "descripcion", obligatorio=False, maximo=300)
        if "corrige_a" in datos:
            raise OperacionInvalida("'corrige_a' solo se usa en correcciones")
        corrige_a = None

    fecha = leer_fecha(datos, "fecha", obligatorio=False) or hoy()
    if fecha > hoy():
        raise OperacionInvalida("No se pueden registrar movimientos con fecha futura")

    # inmediata=True: revisar el saldo y guardar el movimiento ocurren "de una",
    # sin que otra solicitud pueda meter un retiro entremedio (Semana 9: race condition)
    with transaccion(inmediata=True) as conexion:
        objetivo = cargar_objetivo(conexion, g.usuario_id, objetivo_id)

        if objetivo.estado != "activo":
            raise OperacionInvalida("Solo se pueden registrar movimientos en propósitos activos")
        if corrige_a is not None and corrige_a not in {m.id for m in objetivo}:
            raise OperacionInvalida("'corrige_a' debe ser un movimiento de este mismo propósito")

        clase = CLASES_POR_TIPO[tipo]
        argumentos = (None, objetivo_id, g.usuario_id, monto, fecha.isoformat(), descripcion)
        movimiento = clase(*argumentos, corrige_a=corrige_a) if clase is Correccion else clase(*argumentos)

        objetivo.agregar(movimiento)  # puede lanzar SaldoInsuficiente u OperacionInvalida

        cursor = conexion.execute(
            "INSERT INTO movimientos (objetivo_id, usuario_id, tipo, monto, fecha, descripcion, corrige_a) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (objetivo_id, g.usuario_id, tipo, monto, fecha.isoformat(), descripcion, corrige_a),
        )
        movimiento.id = cursor.lastrowid

    return jsonify({"movimiento": movimiento.to_dict(), "objetivo": objetivo.to_dict()}), 201
