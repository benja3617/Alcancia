"""Modelos del dominio: la familia de movimientos (Semana 4: abstractas + polimorfismo)."""

from abc import ABC, abstractmethod

from excepciones import SaldoInsuficiente


class Movimiento(ABC):
    """Un movimiento de dinero en un objetivo. No se instancia directo: usa una subclase."""

    # Atributo de clase: cada subclase lo redefine ("aporte", "retiro", "correccion")
    tipo: str = ""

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
    return clase(**datos)


class Objetivo:
    """Una meta de ahorro. El saldo NO se guarda: se calcula desde los movimientos."""

    def __init__(self, id, nombre, monto_meta):
        self.id = id
        self.nombre = nombre
        self.monto_meta = monto_meta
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
            "nombre": self.nombre,
            "monto_meta": self.monto_meta,
            "saldo": self.saldo,
            "falta": self.falta,
            "porcentaje": self.porcentaje,
        }

    def __repr__(self) -> str:
        return f"Objetivo(id={self.id}, nombre={self.nombre!r}, saldo={self.saldo}/{self.monto_meta})"
