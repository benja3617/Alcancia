"""Excepciones propias de la app (Semana 5)."""


class SaldoInsuficiente(Exception):
    """Se lanza cuando un movimiento dejaría el saldo de un objetivo en negativo."""

    def __init__(self, saldo: int, intento: int) -> None:
        self.saldo = saldo
        self.intento = intento  # cuánto se intentó restar (número positivo)
        mensaje = f"Saldo insuficiente: hay {saldo} y se intentó restar {intento}"
        super().__init__(mensaje)
