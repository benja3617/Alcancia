"""Conexión a la base de datos SQLite y creación de las tablas."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

# El archivo de la base de datos vive junto a este archivo: backend/ahorros.db
# (Path(__file__) = la ruta de db.py; .parent = su carpeta. Semana 2: pathlib)
# Al publicar se puede elegir otra ubicación con la variable de entorno AHORROS_DB
RUTA_DB = Path(os.environ.get("AHORROS_DB", Path(__file__).parent / "ahorros.db"))


ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id            INTEGER PRIMARY KEY,
    email         TEXT    NOT NULL UNIQUE,
    nombre        TEXT    NOT NULL,
    password_hash TEXT    NOT NULL,
    -- Cómo planifica esta persona: cada cuánto recibe su dinero y cuánto puede apartar
    frecuencia    TEXT    NOT NULL DEFAULT 'mensual'
                  CHECK (frecuencia IN ('semanal', 'mensual')),
    capacidad     INTEGER CHECK (capacidad >= 0),  -- por período; NULL = aún no la define
    -- Plata libre que tiene la persona (la escribe ella; también recibe lo que sobra del mes)
    disponible    INTEGER NOT NULL DEFAULT 0 CHECK (disponible >= 0),
    creado_en     TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sesiones (
    token      TEXT    PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    creado_en  TEXT    NOT NULL DEFAULT (datetime('now')),
    expira_en  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS espacios (
    id         INTEGER PRIMARY KEY,
    nombre     TEXT    NOT NULL,
    tipo       TEXT    NOT NULL CHECK (tipo IN ('individual', 'compartido')),
    creado_por INTEGER NOT NULL REFERENCES usuarios(id),
    creado_en  TEXT    NOT NULL DEFAULT (datetime('now')),
    -- Solo espacios compartidos: cuánto puede apartar el GRUPO por período.
    -- (Un espacio individual usa la capacidad y frecuencia de su dueño)
    capacidad  INTEGER CHECK (capacidad >= 0),
    frecuencia TEXT    NOT NULL DEFAULT 'mensual' CHECK (frecuencia IN ('semanal', 'mensual'))
);

CREATE TABLE IF NOT EXISTS miembros (
    espacio_id INTEGER NOT NULL REFERENCES espacios(id),
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    rol        TEXT    NOT NULL CHECK (rol IN ('dueno', 'integrante')),
    unido_en   TEXT    NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (espacio_id, usuario_id)
);

CREATE TABLE IF NOT EXISTS objetivos (
    id            INTEGER PRIMARY KEY,
    espacio_id    INTEGER NOT NULL REFERENCES espacios(id),
    tipo          TEXT    NOT NULL DEFAULT 'ahorro' CHECK (tipo IN ('ahorro', 'pago')),
    nombre        TEXT    NOT NULL,
    descripcion   TEXT,
    categoria     TEXT    NOT NULL,
    icono         TEXT,
    monto_meta    INTEGER NOT NULL CHECK (monto_meta > 0),
    fecha_limite  TEXT,
    -- 1 = lo más importante. Decide el orden de reparto cuando el dinero no alcanza
    prioridad     INTEGER NOT NULL DEFAULT 1 CHECK (prioridad >= 1),
    -- Solo ahorros sin fecha: cuánto quiere apartarle la persona por período.
    -- Con este monto compite por prioridad; sin él, recibe solo lo que sobra.
    aporte_periodo INTEGER CHECK (aporte_periodo > 0),
    -- Solo para tipo 'pago': cuotas fijas
    monto_cuota         INTEGER,
    cantidad_cuotas     INTEGER,
    fecha_primera_cuota TEXT,
    frecuencia_cuota    TEXT CHECK (frecuencia_cuota IN ('semanal', 'mensual')),
    estado        TEXT    NOT NULL DEFAULT 'activo'
                  CHECK (estado IN ('activo', 'completado', 'archivado')),
    creado_por    INTEGER NOT NULL REFERENCES usuarios(id),
    creado_en     TEXT    NOT NULL DEFAULT (datetime('now')),
    completado_en TEXT,
    -- Un ahorro no tiene cuotas; un pago tiene todos sus datos de cuotas
    -- y su meta es exactamente cuota × cantidad
    CHECK (
        (tipo = 'ahorro'
            AND monto_cuota IS NULL AND cantidad_cuotas IS NULL
            AND fecha_primera_cuota IS NULL AND frecuencia_cuota IS NULL)
        OR
        (tipo = 'pago'
            AND monto_cuota > 0 AND cantidad_cuotas > 0
            AND fecha_primera_cuota IS NOT NULL AND frecuencia_cuota IS NOT NULL
            AND monto_meta = monto_cuota * cantidad_cuotas)
    )
);

CREATE TABLE IF NOT EXISTS movimientos (
    id          INTEGER PRIMARY KEY,
    objetivo_id INTEGER NOT NULL REFERENCES objetivos(id),
    usuario_id  INTEGER NOT NULL REFERENCES usuarios(id),
    tipo        TEXT    NOT NULL CHECK (tipo IN ('aporte', 'retiro', 'correccion')),
    monto       INTEGER NOT NULL,
    fecha       TEXT    NOT NULL,
    descripcion TEXT,
    corrige_a   INTEGER REFERENCES movimientos(id),
    -- Plata extra (fuera del plan): de dónde vino. NULL = ahorro normal
    origen      TEXT    CHECK (origen IN ('bono', 'aguinaldo', 'regalo', 'venta', 'otro')),
    creado_en   TEXT    NOT NULL DEFAULT (datetime('now')),
    -- aportes y retiros siempre positivos; una corrección puede ser + o -, pero no 0
    CHECK (
        (tipo IN ('aporte', 'retiro') AND monto > 0)
        OR (tipo = 'correccion' AND monto <> 0)
    )
);

-- Presupuesto de un propósito: en qué se piensa gastar el dinero (ej. un viaje)
CREATE TABLE IF NOT EXISTS presupuesto_items (
    id                INTEGER PRIMARY KEY,
    objetivo_id       INTEGER NOT NULL REFERENCES objetivos(id),
    categoria         TEXT    NOT NULL,      -- nombre libre: transporte, alojamiento...
    monto_planificado INTEGER NOT NULL CHECK (monto_planificado >= 0),
    creado_en         TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (objetivo_id, categoria)
);

-- Lo que realmente se gastó en cada ítem
CREATE TABLE IF NOT EXISTS gastos (
    id          INTEGER PRIMARY KEY,
    item_id     INTEGER NOT NULL REFERENCES presupuesto_items(id),
    usuario_id  INTEGER NOT NULL REFERENCES usuarios(id),
    monto       INTEGER NOT NULL CHECK (monto > 0),
    fecha       TEXT    NOT NULL,
    descripcion TEXT,
    creado_en   TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- Lo que sobró de un período (capacidad − lo que repartió el plan) y a dónde se fue:
-- a un ahorro sin fecha (objetivo_id) o al disponible de la persona (objetivo_id NULL).
-- UNIQUE: el sobrante de un período se usa una sola vez.
CREATE TABLE IF NOT EXISTS sobrantes (
    id             INTEGER PRIMARY KEY,
    espacio_id     INTEGER NOT NULL REFERENCES espacios(id),
    periodo_inicio TEXT    NOT NULL,
    monto          INTEGER NOT NULL CHECK (monto > 0),
    objetivo_id    INTEGER REFERENCES objetivos(id),
    usuario_id     INTEGER NOT NULL REFERENCES usuarios(id),
    creado_en      TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (espacio_id, periodo_inicio)
);
"""

# Columnas agregadas DESPUÉS de crear la base de datos. CREATE TABLE IF NOT EXISTS
# no cambia una tabla que ya existe, así que se agregan con ALTER TABLE.
# (tabla, columna, definición)
COLUMNAS_NUEVAS = [
    ("espacios", "capacidad", "INTEGER CHECK (capacidad >= 0)"),
    ("espacios", "frecuencia",
     "TEXT NOT NULL DEFAULT 'mensual' CHECK (frecuencia IN ('semanal', 'mensual'))"),
    ("objetivos", "aporte_periodo", "INTEGER CHECK (aporte_periodo > 0)"),
    ("usuarios", "disponible", "INTEGER NOT NULL DEFAULT 0 CHECK (disponible >= 0)"),
    ("movimientos", "origen", "TEXT CHECK (origen IN ('bono', 'aguinaldo', 'regalo', 'venta', 'otro'))"),
]


def conectar() -> sqlite3.Connection:
    """Abre una conexión nueva a la base de datos."""
    conexion = sqlite3.connect(RUTA_DB, timeout=10)  # espera hasta 10 s si está ocupada
    # Cada fila se podrá leer como diccionario: fila["email"] en vez de fila[1]
    conexion.row_factory = sqlite3.Row
    # SQLite NO revisa las claves foráneas a menos que se lo pidas, en cada conexión
    conexion.execute("PRAGMA foreign_keys = ON")
    return conexion


@contextmanager
def transaccion(inmediata: bool = False) -> Iterator[sqlite3.Connection]:
    """Abre una conexión, y al salir del with: guarda todo (o nada, si hubo error) y la cierra.

    Uso:
        with transaccion() as conexion:
            conexion.execute(...)
            conexion.execute(...)   # si esto falla, lo anterior tampoco se guarda

    inmediata=True reserva la base de datos para escribir DESDE EL COMIENZO:
    si otra solicitud ya la tiene reservada, esta espera su turno. Es el `Lock`
    de la Semana 9, pero a nivel de base de datos. Se usa cuando hay que
    "leer, decidir y escribir" sin que nadie cambie nada entremedio
    (por ejemplo: revisar el saldo y luego registrar un retiro).
    """
    conexion = conectar()
    try:
        with conexion:  # commit si todo salió bien, rollback si hubo una excepción
            if inmediata:
                conexion.execute("BEGIN IMMEDIATE")
            yield conexion
    finally:
        conexion.close()


def crear_tablas() -> None:
    """Crea las tablas que todavía no existan. Se puede llamar muchas veces."""
    with transaccion() as conexion:
        conexion.executescript(ESQUEMA)
        _migrar(conexion)


def _migrar(conexion: sqlite3.Connection) -> None:
    """Agrega a una base de datos antigua las columnas que le falten (sin perder datos)."""
    for tabla, columna, definicion in COLUMNAS_NUEVAS:
        existentes = {fila["name"] for fila in conexion.execute(f"PRAGMA table_info({tabla})")}
        if columna not in existentes:
            # tabla/columna vienen de la lista fija de arriba, nunca del usuario
            conexion.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna} {definicion}")


if __name__ == "__main__":
    crear_tablas()
    with transaccion() as conexion:
        filas = conexion.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        ).fetchall()
    print(f"Base de datos en: {RUTA_DB}")
    print("Tablas:", [fila["name"] for fila in filas])
