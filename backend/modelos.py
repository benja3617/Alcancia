"""Modelos del dominio: movimientos y propósitos (Semana 4: abstractas + polimorfismo)."""

from abc import ABC, abstractmethod
from datetime import date

from backend.excepciones import OperacionInvalida, SaldoInsuficiente
from backend.fechas import sumar_periodos


# Descripción con que se guarda el dinero que un propósito ya tenía al crearse.
# No es ahorro del período: el planificador no lo cuenta como "aportado este mes".
MONTO_INICIAL = "Monto inicial"


class Movimiento(ABC):
    """Un movimiento de dinero en un objetivo. No se instancia directo: usa una subclase."""

    # Atributo de clase: cada subclase lo redefine ("aporte", "retiro", "correccion")
    tipo: str = ""
    # Plata extra: de dónde vino ("bono", "regalo"…). None = ahorro normal del plan
    origen: str | None = None

    def __init__(self, id, objetivo_id, usuario_id, monto, fecha, descripcion=None):
        self.id = id
        self.objetivo_id = objetivo_id
        self.usuario_id = usuario_id
        self.monto = monto
        self.fecha = fecha
        self.descripcion = descripcion

    @property
    @abstractmethod
    def efecto(self) -> int:
        """Cuánto suma (positivo) o resta (negativo) al saldo del objetivo."""

    def to_dict(self) -> dict:
        """Convierte el movimiento en un diccionario listo para JSON (Semana 10)."""
        return {
            "id": self.id,
            "objetivo_id": self.objetivo_id,
            "usuario_id": self.usuario_id,
            "tipo": self.tipo,
            "monto": self.monto,
            "efecto": self.efecto,
            "fecha": self.fecha,
            "descripcion": self.descripcion,
            "origen": self.origen,
        }

    def __repr__(self) -> str:
        return f"{type(self).__name__}(id={self.id}, monto={self.monto}, fecha={self.fecha!r})"


class Aporte(Movimiento):
    tipo = "aporte"

    @property
    def efecto(self) -> int:
        return self.monto


class Retiro(Movimiento):
    tipo = "retiro"

    @property
    def efecto(self) -> int:
        return -self.monto


class Correccion(Movimiento):
    tipo = "correccion"

    def __init__(self, id, objetivo_id, usuario_id, monto, fecha, descripcion=None, corrige_a=None):
        super().__init__(id, objetivo_id, usuario_id, monto, fecha, descripcion)
        self.corrige_a = corrige_a  # id del movimiento que se está corrigiendo

    @property
    def efecto(self) -> int:
        # El monto ya viene con su signo (+ o -)
        return self.monto

    def to_dict(self) -> dict:
        datos = super().to_dict()
        datos["corrige_a"] = self.corrige_a
        return datos


# Diccionario tipo -> clase, en vez de una cadena de if/elif
CLASES_POR_TIPO = {
    "aporte": Aporte,
    "retiro": Retiro,
    "correccion": Correccion,
}


def movimiento_desde_fila(fila) -> Movimiento:
    """Crea la subclase correcta de Movimiento a partir de una fila de la tabla movimientos."""
    tipo = fila["tipo"]
    clase = CLASES_POR_TIPO.get(tipo)
    if clase is None:
        raise ValueError(f"Tipo de movimiento desconocido: {tipo!r}")

    datos = {
        "id": fila["id"],
        "objetivo_id": fila["objetivo_id"],
        "usuario_id": fila["usuario_id"],
        "monto": fila["monto"],
        "fecha": fila["fecha"],
        "descripcion": fila["descripcion"],
    }
    if clase is Correccion:
        datos["corrige_a"] = fila["corrige_a"]
    movimiento = clase(**datos)
    # .keys(): sirve igual para filas de sqlite3 y para diccionarios de prueba antiguos
    movimiento.origen = fila["origen"] if "origen" in fila.keys() else None
    return movimiento


class Objetivo:
    """Base de los propósitos. El saldo NO se guarda: se calcula desde los movimientos.

    No se usa directo: se crea un ObjetivoAhorro o un ObjetivoPago.
    """

    tipo: str = ""

    def __init__(self, id, espacio_id, nombre, monto_meta, *, categoria="otro",
                 descripcion=None, icono=None, prioridad=1, fecha_limite: date | None = None,
                 estado="activo", completado_en=None, aporte_periodo: int | None = None):
        self.id = id
        self.espacio_id = espacio_id
        self.nombre = nombre
        self.monto_meta = monto_meta
        self.categoria = categoria
        self.descripcion = descripcion
        self.icono = icono
        self.prioridad = prioridad
        self.fecha_limite = fecha_limite
        self.estado = estado
        self.completado_en = completado_en
        self.aporte_periodo = aporte_periodo  # solo ahorros sin fecha (ver planificador)
        self.movimientos: list[Movimiento] = []

    @property
    def saldo(self) -> int:
        # Generador dentro de sum(): no crea una lista intermedia (Semana 8)
        return sum(m.efecto for m in self.movimientos)

    @property
    def falta(self) -> int:
        return max(self.monto_meta - self.saldo, 0)

    @property
    def porcentaje(self) -> int:
        # División entera: el progreso solo llega a 100 cuando de verdad se completa
        return min(self.saldo * 100 // self.monto_meta, 100)

    def agregar(self, movimiento: Movimiento) -> None:
        """Agrega un movimiento, salvo que deje el saldo en negativo."""
        if self.saldo + movimiento.efecto < 0:
            raise SaldoInsuficiente(self.saldo, -movimiento.efecto)
        self.movimientos.append(movimiento)

    def __iter__(self):
        # Permite escribir: for m in objetivo  (Semana 5)
        return iter(self.movimientos)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "espacio_id": self.espacio_id,
            "tipo": self.tipo,
            "nombre": self.nombre,
            "descripcion": self.descripcion,
            "categoria": self.categoria,
            "icono": self.icono,
            "prioridad": self.prioridad,
            "monto_meta": self.monto_meta,
            "fecha_limite": self.fecha_limite.isoformat() if self.fecha_limite else None,
            "estado": self.estado,
            "completado_en": self.completado_en,
            "aporte_periodo": self.aporte_periodo,
            "saldo": self.saldo,
            "falta": self.falta,
            "porcentaje": self.porcentaje,
        }

    def __repr__(self) -> str:
        return (f"{type(self).__name__}(id={self.id}, nombre={self.nombre!r}, "
                f"saldo={self.saldo}/{self.monto_meta})")


class ObjetivoAhorro(Objetivo):
    """Juntar un monto, opcionalmente antes de una fecha."""

    tipo = "ahorro"


class ObjetivoPago(Objetivo):
    """Cuotas fijas: la meta es cuota × cantidad y la fecha límite es la última cuota."""

    tipo = "pago"

    def __init__(self, id, espacio_id, nombre, *, monto_cuota: int, cantidad_cuotas: int,
                 fecha_primera_cuota: date, frecuencia_cuota: str, **otros):
        self.monto_cuota = monto_cuota
        self.cantidad_cuotas = cantidad_cuotas
        self.fecha_primera_cuota = fecha_primera_cuota
        self.frecuencia_cuota = frecuencia_cuota
        ultima = sumar_periodos(fecha_primera_cuota, cantidad_cuotas - 1, frecuencia_cuota)
        super().__init__(id, espacio_id, nombre, monto_cuota * cantidad_cuotas,
                         fecha_limite=ultima, **otros)

    def agregar(self, movimiento: Movimiento) -> None:
        # Polimorfismo: misma llamada, regla extra solo para pagos
        if isinstance(movimiento, Retiro):
            raise OperacionInvalida("En un pago no se pueden hacer retiros")
        super().agregar(movimiento)

    @property
    def cuotas_pagadas(self) -> int:
        return min(self.saldo // self.monto_cuota, self.cantidad_cuotas)

    def fechas_de_cuotas(self):
        """Generador: entrega (número, fecha) de cada cuota, una a la vez (Semana 8)."""
        for i in range(self.cantidad_cuotas):
            yield i + 1, sumar_periodos(self.fecha_primera_cuota, i, self.frecuencia_cuota)

    @property
    def proxima_cuota(self) -> dict | None:
        """La primera cuota que todavía no está cubierta, o None si ya se pagó todo."""
        for numero, fecha in self.fechas_de_cuotas():
            if numero > self.cuotas_pagadas:
                return {"numero": numero, "fecha": fecha.isoformat(), "monto": self.monto_cuota}
        return None

    def to_dict(self) -> dict:
        datos = super().to_dict()
        datos.update({
            "monto_cuota": self.monto_cuota,
            "cantidad_cuotas": self.cantidad_cuotas,
            "fecha_primera_cuota": self.fecha_primera_cuota.isoformat(),
            "frecuencia_cuota": self.frecuencia_cuota,
            "cuotas_pagadas": self.cuotas_pagadas,
            "proxima_cuota": self.proxima_cuota,
        })
        return datos


def _a_fecha(texto: str | None) -> date | None:
    return date.fromisoformat(texto) if texto else None


def objetivo_desde_fila(fila) -> Objetivo:
    """Crea un ObjetivoAhorro u ObjetivoPago a partir de una fila de la tabla objetivos."""
    comunes = {
        "categoria": fila["categoria"],
        "descripcion": fila["descripcion"],
        "icono": fila["icono"],
        "prioridad": fila["prioridad"],
        "estado": fila["estado"],
        "completado_en": fila["completado_en"],
        # .keys(): sirve igual para filas de sqlite3 y para diccionarios de prueba antiguos
        "aporte_periodo": fila["aporte_periodo"] if "aporte_periodo" in fila.keys() else None,
    }
    if fila["tipo"] == "ahorro":
        return ObjetivoAhorro(fila["id"], fila["espacio_id"], fila["nombre"], fila["monto_meta"],
                              fecha_limite=_a_fecha(fila["fecha_limite"]), **comunes)
    if fila["tipo"] == "pago":
        return ObjetivoPago(fila["id"], fila["espacio_id"], fila["nombre"],
                            monto_cuota=fila["monto_cuota"],
                            cantidad_cuotas=fila["cantidad_cuotas"],
                            fecha_primera_cuota=_a_fecha(fila["fecha_primera_cuota"]),
                            frecuencia_cuota=fila["frecuencia_cuota"], **comunes)
    raise ValueError(f"Tipo de objetivo desconocido: {fila['tipo']!r}")
