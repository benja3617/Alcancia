"""Rutas del cuadre del mes: ingresos, gastos fijos y sus pagos.

Son de la PERSONA (usuario_id), no de un espacio: cada uno ve y cambia solo lo suyo.
Un id ajeno responde 404, igual que en el resto de la API.

El cuadre en sí (GET /api/espacios/<id>/cuadre) vive en plan.py, porque necesita el plan.
Aquí están también las funciones que leen la base para calcular la capacidad.
"""

from flask import Blueprint, g, jsonify, request

from backend.cuadre import PASOS, GastoFijo, capacidad, clave_mes, fijos_mensual, ingreso_esperado, vencimientos
from backend.db import transaccion
from backend.excepciones import Conflicto, NoEncontrado, OperacionInvalida
from backend.fechas import hoy
from backend.seguridad import requiere_login
from backend.validaciones import leer_entero, leer_fecha, leer_json, leer_opcion, leer_texto

bp = Blueprint("cuadre", __name__)

ORIGENES_INGRESO = ("pago", "bono", "aguinaldo", "regalo", "venta", "otro")
MAXIMO = 10**10


# ---------------- Lectura (la usan también plan.py) ----------------
def gastos_de(conexion, usuario_id: int) -> list[GastoFijo]:
    filas = conexion.execute(
        "SELECT id, nombre, monto, frecuencia, mes_inicio, dia FROM gastos_fijos "
        "WHERE usuario_id = ? ORDER BY dia, id", (usuario_id,)).fetchall()
    return [GastoFijo(**dict(f)) for f in filas]


def ingresos_por_mes(conexion, usuario_id: int) -> dict[str, int]:
    """{"2026-12": 350000, …}: lo registrado en cada mes (sin el sueldo fijo)."""
    filas = conexion.execute(
        "SELECT substr(fecha, 1, 7) AS mes, SUM(monto) AS total FROM ingresos "
        "WHERE usuario_id = ? GROUP BY mes", (usuario_id,)).fetchall()
    return {f["mes"]: f["total"] for f in filas}


def capacidad_de(conexion, usuario_id: int, frecuencia: str) -> dict:
    """La capacidad calculada y todos los números que la explican."""
    persona = conexion.execute("SELECT sueldo, porcentaje_ahorro FROM usuarios WHERE id = ?",
                               (usuario_id,)).fetchone()
    gastos = gastos_de(conexion, usuario_id)
    por_mes = ingresos_por_mes(conexion, usuario_id)
    esperado, fuente = ingreso_esperado(persona["sueldo"], por_mes, hoy())
    fijos = fijos_mensual(gastos)
    return {
        "sueldo": persona["sueldo"],
        "porcentaje": persona["porcentaje_ahorro"],
        "ingreso_esperado": esperado,
        "fuente": fuente,  # sueldo, promedio, este_mes o sin_datos
        "fijos_mensual": fijos,
        "libre": None if esperado is None else max(esperado - fijos, 0),
        "capacidad": capacidad(esperado, fijos, persona["porcentaje_ahorro"], frecuencia),
        "gastos": gastos,
        "ingresos_por_mes": por_mes,
    }


def pagos_de(conexion, usuario_id: int, desde_mes: str) -> dict[tuple[int, str], int]:
    """{(gasto_id, "2026-12"): monto real} de los pagos desde un mes."""
    filas = conexion.execute(
        "SELECT p.gasto_id, p.mes, p.monto FROM pagos_fijos p "
        "JOIN gastos_fijos gf ON gf.id = p.gasto_id "
        "WHERE gf.usuario_id = ? AND p.mes >= ?", (usuario_id, desde_mes)).fetchall()
    return {(f["gasto_id"], f["mes"]): f["monto"] for f in filas}


def calendario(conexion, usuario_id: int, gastos: list[GastoFijo], meses: int = 12) -> list[dict]:
    """Los vencimientos desde este mes, cada uno con si ya se pagó y cuánto."""
    hoy_ = hoy()
    pagos = pagos_de(conexion, usuario_id, clave_mes(hoy_.year, hoy_.month))
    resultado = []
    for fecha, gasto in vencimientos(gastos, hoy_, meses):
        mes = clave_mes(fecha.year, fecha.month)
        pagado = pagos.get((gasto.id, mes))
        resultado.append({
            "fecha": fecha.isoformat(), "mes": mes, "gasto_id": gasto.id, "nombre": gasto.nombre,
            "estimado": gasto.monto, "pagado": pagado,
            "atrasado": pagado is None and fecha < hoy_,
        })
    return resultado


def _gasto_dict(gasto: GastoFijo) -> dict:
    return {"id": gasto.id, "nombre": gasto.nombre, "monto": gasto.monto, "frecuencia": gasto.frecuencia,
            "mes_inicio": gasto.mes_inicio, "dia": gasto.dia, "mensual": gasto.mensual}


def _cargar_gasto(conexion, gasto_id: int) -> GastoFijo:
    fila = conexion.execute(
        "SELECT id, nombre, monto, frecuencia, mes_inicio, dia FROM gastos_fijos "
        "WHERE id = ? AND usuario_id = ?", (gasto_id, g.usuario_id)).fetchone()
    if fila is None:
        raise NoEncontrado("Ese gasto fijo no existe")
    return GastoFijo(**dict(fila))


def _leer_gasto(datos: dict, parcial: bool) -> dict:
    """Los campos de un gasto fijo, validados. `parcial`: solo los que vengan (PATCH)."""
    campos = {}
    if not parcial or "nombre" in datos:
        campos["nombre"] = leer_texto(datos, "nombre", maximo=60)
    if not parcial or "monto" in datos:
        campos["monto"] = leer_entero(datos, "monto", minimo=1, maximo=MAXIMO)
    if not parcial or "frecuencia" in datos:
        campos["frecuencia"] = leer_opcion(datos, "frecuencia", tuple(PASOS), obligatorio=False,
                                           defecto="mensual")
    if not parcial or "mes_inicio" in datos:
        campos["mes_inicio"] = leer_entero(datos, "mes_inicio", minimo=1, maximo=12,
                                           obligatorio=False, defecto=hoy().month)
    if not parcial or "dia" in datos:
        campos["dia"] = leer_entero(datos, "dia", minimo=1, maximo=31)
    return campos


# ---------------- Gastos fijos ----------------
@bp.get("/api/gastos-fijos")
@requiere_login
def listar_gastos():
    """Mis gastos fijos, lo que cuestan al mes y el calendario de los próximos 12 meses."""
    with transaccion() as conexion:
        gastos = gastos_de(conexion, g.usuario_id)
        cal = calendario(conexion, g.usuario_id, gastos)
    return jsonify({"gastos": [_gasto_dict(x) for x in gastos], "mensual": fijos_mensual(gastos),
                    "calendario": cal}), 200


@bp.post("/api/gastos-fijos")
@requiere_login
def crear_gasto():
    """{"nombre", "monto", "frecuencia", "mes_inicio" (opcional: este mes), "dia"}"""
    campos = _leer_gasto(leer_json(), parcial=False)
    with transaccion() as conexion:
        cursor = conexion.execute(
            "INSERT INTO gastos_fijos (usuario_id, nombre, monto, frecuencia, mes_inicio, dia) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (g.usuario_id, campos["nombre"], campos["monto"], campos["frecuencia"],
             campos["mes_inicio"], campos["dia"]))
        gasto = _cargar_gasto(conexion, cursor.lastrowid)
    return jsonify(_gasto_dict(gasto)), 201


@bp.patch("/api/gastos-fijos/<int:gasto_id>")
@requiere_login
def editar_gasto(gasto_id: int):
    campos = _leer_gasto(leer_json(), parcial=True)
    if not campos:
        raise OperacionInvalida("No hay nada que cambiar")
    with transaccion() as conexion:
        _cargar_gasto(conexion, gasto_id)  # 404 si no es tuyo
        asignaciones = ", ".join(f"{c} = ?" for c in campos)
        conexion.execute(f"UPDATE gastos_fijos SET {asignaciones} WHERE id = ?", (*campos.values(), gasto_id))
        gasto = _cargar_gasto(conexion, gasto_id)
    return jsonify(_gasto_dict(gasto)), 200


@bp.delete("/api/gastos-fijos/<int:gasto_id>")
@requiere_login
def borrar_gasto(gasto_id: int):
    """Borra el gasto y sus pagos (ya no se repite: no hay historial que cuidar)."""
    with transaccion() as conexion:
        _cargar_gasto(conexion, gasto_id)
        conexion.execute("DELETE FROM pagos_fijos WHERE gasto_id = ?", (gasto_id,))
        conexion.execute("DELETE FROM gastos_fijos WHERE id = ?", (gasto_id,))
    return "", 204


def _leer_mes(texto) -> tuple[int, int]:
    """"2026-12" → (2026, 12)."""
    try:
        anio, mes = (int(x) for x in str(texto).split("-"))
        if not 1 <= mes <= 12 or len(str(texto)) != 7:
            raise ValueError
    except ValueError:
        raise OperacionInvalida("'mes' debe ser AAAA-MM, por ejemplo \"2026-12\"") from None
    return anio, mes


@bp.post("/api/gastos-fijos/<int:gasto_id>/pagos")
@requiere_login
def pagar_gasto(gasto_id: int):
    """"Pagado ✓": {"mes": "2026-12" (opcional: este mes), "monto": lo real (opcional: lo estimado)}"""
    datos = leer_json()
    anio, mes = _leer_mes(datos.get("mes") or clave_mes(hoy().year, hoy().month))
    with transaccion(inmediata=True) as conexion:
        gasto = _cargar_gasto(conexion, gasto_id)
        if not gasto.vence_en(anio, mes):
            raise OperacionInvalida(f"«{gasto.nombre}» no vence en {clave_mes(anio, mes)}")
        monto = leer_entero(datos, "monto", minimo=1, maximo=MAXIMO, obligatorio=False, defecto=gasto.monto)
        clave = clave_mes(anio, mes)
        if conexion.execute("SELECT 1 FROM pagos_fijos WHERE gasto_id = ? AND mes = ?",
                            (gasto_id, clave)).fetchone():
            raise Conflicto(f"«{gasto.nombre}» ya está pagado en {clave}")
        conexion.execute("INSERT INTO pagos_fijos (gasto_id, mes, monto) VALUES (?, ?, ?)",
                         (gasto_id, clave, monto))
    return jsonify({"gasto_id": gasto_id, "mes": clave, "monto": monto,
                    "diferencia": monto - gasto.monto}), 201


@bp.delete("/api/gastos-fijos/<int:gasto_id>/pagos/<mes>")
@requiere_login
def deshacer_pago(gasto_id: int, mes: str):
    _leer_mes(mes)
    with transaccion() as conexion:
        _cargar_gasto(conexion, gasto_id)
        borradas = conexion.execute("DELETE FROM pagos_fijos WHERE gasto_id = ? AND mes = ?",
                                    (gasto_id, mes)).rowcount
    if not borradas:
        raise NoEncontrado("Ese pago no existe")
    return "", 204


# ---------------- Ingresos ----------------
def registrar_ingreso(conexion, monto: int, origen: str, descripcion: str | None, fecha: str) -> int:
    """Inserta un ingreso (lo usa también la plata extra que va "al mes")."""
    return conexion.execute(
        "INSERT INTO ingresos (usuario_id, monto, fecha, origen, descripcion) VALUES (?, ?, ?, ?, ?)",
        (g.usuario_id, monto, fecha, origen, descripcion)).lastrowid


@bp.get("/api/ingresos")
@requiere_login
def listar_ingresos():
    """Los ingresos de un mes (?mes=2026-12; por defecto este mes)."""
    anio, mes = _leer_mes(request.args.get("mes") or clave_mes(hoy().year, hoy().month))
    with transaccion() as conexion:
        filas = conexion.execute(
            "SELECT id, monto, fecha, origen, descripcion FROM ingresos "
            "WHERE usuario_id = ? AND substr(fecha, 1, 7) = ? ORDER BY fecha DESC, id DESC",
            (g.usuario_id, clave_mes(anio, mes))).fetchall()
    return jsonify([dict(f) for f in filas]), 200


@bp.post("/api/ingresos")
@requiere_login
def crear_ingreso():
    """"Me entró plata": {"monto", "origen" (opcional), "descripcion" (opcional), "fecha" (opcional: hoy)}"""
    datos = leer_json()
    monto = leer_entero(datos, "monto", minimo=1, maximo=MAXIMO)
    origen = leer_opcion(datos, "origen", ORIGENES_INGRESO, obligatorio=False, defecto="otro")
    descripcion = leer_texto(datos, "descripcion", obligatorio=False, maximo=120)
    fecha = leer_fecha(datos, "fecha", obligatorio=False) or hoy()
    if fecha > hoy():
        raise OperacionInvalida("La fecha no puede ser futura: registra la plata cuando llegue")
    with transaccion() as conexion:
        nuevo = registrar_ingreso(conexion, monto, origen, descripcion, fecha.isoformat())
    return jsonify({"id": nuevo, "monto": monto, "fecha": fecha.isoformat(), "origen": origen,
                    "descripcion": descripcion}), 201


@bp.delete("/api/ingresos/<int:ingreso_id>")
@requiere_login
def borrar_ingreso(ingreso_id: int):
    with transaccion() as conexion:
        borradas = conexion.execute("DELETE FROM ingresos WHERE id = ? AND usuario_id = ?",
                                    (ingreso_id, g.usuario_id)).rowcount
    if not borradas:
        raise NoEncontrado("Ese ingreso no existe")
    return "", 204
