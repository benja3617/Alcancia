"""Excepciones propias de la app (Semana 5: jerarquía de excepciones)."""


class ErrorApp(Exception):
    """Base de todos los errores "esperables" de la app.

    Cada subclase dice con qué código HTTP se responde. El servidor captura
    cualquier ErrorApp en un solo lugar (servidor.py) y lo convierte en JSON.
    """

    codigo_http = 400


class OperacionInvalida(ErrorApp):
    """Los datos enviados no sirven: falta un campo, un tipo incorrecto, una regla rota."""

    codigo_http = 400


class NoEncontrado(ErrorApp):
    """No existe, o existe pero no eres miembro: en ambos casos se responde igual."""

    codigo_http = 404


class SaldoInsuficiente(ErrorApp):
    """Se lanza cuando un movimiento dejaría el saldo de un objetivo en negativo."""

    codigo_http = 400

    def __init__(self, saldo: int, intento: int) -> None:
        self.saldo = saldo
        self.intento = intento  # cuánto se intentó restar (número positivo)
        mensaje = f"Saldo insuficiente: hay {saldo} y se intentó restar {intento}"
        super().__init__(mensaje)
