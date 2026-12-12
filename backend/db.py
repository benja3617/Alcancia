"""Conexión a la base de datos SQLite y creación de las tablas."""

import sqlite3
from pathlib import Path

# El archivo de la base de datos vive junto a este archivo: backend/ahorros.db
# (Path(__file__) = la ruta de db.py; .parent = su carpeta. Semana 2: pathlib)
RUTA_DB = Path(__file__).parent / "ahorros.db"


ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id            INTEGER PRIMARY KEY,
    email         TEXT    NOT NULL UNIQUE,
    nombre        TEXT    NOT NULL,
    password_hash TEXT    NOT NULL,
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
    creado_en  TEXT    NOT NULL DEFAULT (datetime('now'))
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
    nombre        TEXT    NOT NULL,
    descripcion   TEXT,
    categoria     TEXT    NOT NULL,
    icono         TEXT,
    monto_meta    INTEGER NOT NULL CHECK (monto_meta > 0),
    fecha_limite  TEXT,
    estado        TEXT    NOT NULL DEFAULT 'activo'
                  CHECK (estado IN ('activo', 'completado', 'archivado')),
    creado_por    INTEGER NOT NULL REFERENCES usuarios(id),
    creado_en     TEXT    NOT NULL DEFAULT (datetime('now')),
    completado_en TEXT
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
    creado_en   TEXT    NOT NULL DEFAULT (datetime('now')),
    -- aportes y retiros siempre positivos; una corrección puede ser + o -, pero no 0
    CHECK (
        (tipo IN ('aporte', 'retiro') AND monto > 0)
        OR (tipo = 'correccion' AND monto <> 0)
    )
);
"""


def conectar() -> sqlite3.Connection:
    """Abre una conexión nueva a la base de datos."""
    conexion = sqlite3.connect(RUTA_DB)
    # Cada fila se podrá leer como diccionario: fila["email"] en vez de fila[1]
    conexion.row_factory = sqlite3.Row
    # SQLite NO revisa las claves foráneas a menos que se lo pidas, en cada conexión
    conexion.execute("PRAGMA foreign_keys = ON")
    return conexion


def crear_tablas() -> None:
    """Crea las tablas que todavía no existan. Se puede llamar muchas veces."""
    with conectar() as conexion:
        conexion.executescript(ESQUEMA)


if __name__ == "__main__":
    crear_tablas()
    with conectar() as conexion:
        filas = conexion.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        ).fetchall()
    print(f"Base de datos en: {RUTA_DB}")
    print("Tablas:", [fila["name"] for fila in filas])
