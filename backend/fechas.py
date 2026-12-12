"""Ayudas para trabajar con fechas."""

import calendar
from datetime import date, timedelta


def hoy() -> date:
    """La fecha de hoy. Se usa siempre esta función (y no date.today() directo)
    para que las pruebas puedan "fingir" otra fecha."""
    return date.today()


def sumar_meses(fecha: date, meses: int) -> date:
    """Suma meses a una fecha, ajustando el día si el mes es más corto.

    31 de enero + 1 mes → 28 (o 29) de febrero, no un error.
    """
    indice = fecha.month - 1 + meses
    anio = fecha.year + indice // 12
    mes = indice % 12 + 1
    ultimo_dia = calendar.monthrange(anio, mes)[1]
    return date(anio, mes, min(fecha.day, ultimo_dia))


def inicio_periodo(fecha: date, frecuencia: str) -> date:
    """El comienzo del período de calendario que contiene `fecha`.

    mensual → el día 1 de ese mes · semanal → el lunes de esa semana.
    """
    if frecuencia == "semanal":
        return fecha - timedelta(days=fecha.weekday())  # weekday(): lunes = 0
    if frecuencia == "mensual":
        return fecha.replace(day=1)
    raise ValueError(f"Frecuencia desconocida: {frecuencia!r}")


def sumar_periodos(fecha: date, cantidad: int, frecuencia: str) -> date:
    """Avanza `cantidad` semanas o meses desde `fecha`."""
    if frecuencia == "semanal":
        return fecha + timedelta(weeks=cantidad)
    if frecuencia == "mensual":
        return sumar_meses(fecha, cantidad)
    raise ValueError(f"Frecuencia desconocida: {frecuencia!r}")
