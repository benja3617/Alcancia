"""El cuadre del mes: cuánto entra, cuánto se va en gastos fijos y cuánto queda.

Funciones puras (sin base de datos ni Flask), igual que el planificador: reciben
números y fechas, devuelven números y fechas. Así se prueban fácil.

Las ideas:
  - Un gasto fijo vence cada `paso` meses (mensual 1, bimestral 2, … anual 12),
    contando desde su `mes_inicio`. Ej: contribuciones, trimestral desde abril →
    abril, julio, octubre, enero.
  - Su costo MENSUAL es el monto dividido por el paso: el permiso de circulación
    ($120.000 al año) cuesta $10.000 al mes. Así lo anual no pilla desprevenido.
  - La capacidad (cuánto apartar para metas y cuotas) ya no se escribe a mano:
        libre     = ingreso esperado del mes − gastos fijos (mensualizados)
        capacidad = libre × porcentaje que la persona elige / 100
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from math import ceil

PASOS = {"mensual": 1, "bimestral": 2, "trimestral": 3, "semestral": 6, "anual": 12}
SEMANAS_POR_MES = 52 / 12


@dataclass(frozen=True)
class GastoFijo:
    id: int
    nombre: str
    monto: int          # lo estimado cada vez que vence
    frecuencia: str     # una clave de PASOS
    mes_inicio: int     # 1–12: un mes en que vence
    dia: int            # 1–31: día del mes en que vence (si el mes es más corto, el último día)

    @property
    def paso(self) -> int:
        return PASOS[self.frecuencia]

    @property
    def mensual(self) -> int:
        """Lo que cuesta al mes, con lo anual (o trimestral…) repartido. Hacia arriba."""
        return ceil(self.monto / self.paso)

    def vence_en(self, anio: int, mes: int) -> bool:
        # Meses contados desde el año 0: así la resta funciona cruzando años
        return (anio * 12 + mes - self.mes_inicio) % self.paso == 0

    def fecha_en(self, anio: int, mes: int) -> date:
        ultimo = calendar.monthrange(anio, mes)[1]
        return date(anio, mes, min(self.dia, ultimo))


def sumar_meses(anio: int, mes: int, n: int) -> tuple[int, int]:
    total = anio * 12 + (mes - 1) + n
    return total // 12, total % 12 + 1


def clave_mes(anio: int, mes: int) -> str:
    return f"{anio:04d}-{mes:02d}"


def vencimientos(gastos: list[GastoFijo], desde: date, meses: int = 12) -> list[tuple[date, GastoFijo]]:
    """Cada vencimiento desde el mes de `desde` y los `meses` siguientes, por fecha.

    Generador de comprensión + sorted (Semana 8): no guarda nada que no se pida.
    """
    lista = [(g.fecha_en(a, m), g)
             for n in range(meses)
             for a, m in [sumar_meses(desde.year, desde.month, n)]
             for g in gastos if g.vence_en(a, m)]
    return sorted(lista, key=lambda par: (par[0], par[1].id))


def fijos_mensual(gastos: list[GastoFijo]) -> int:
    return sum(g.mensual for g in gastos)


def ingreso_esperado(sueldo: int | None, ingresos_por_mes: dict[str, int], hoy: date) -> tuple[int | None, str]:
    """Con cuánto se cuenta cada mes, y de dónde sale ese número.

    - Con sueldo fijo: el sueldo (lo extra que entre no se da por seguro).
    - Sin sueldo: el promedio de los últimos 3 meses CERRADOS que tuvieron ingresos.
    - Si todavía no hay meses cerrados: lo que lleva entrado este mes.
    - Si no hay nada: None (el plan muestra lo que haría falta).
    """
    if sueldo:
        return sueldo, "sueldo"
    cerrados = [ingresos_por_mes[clave_mes(*sumar_meses(hoy.year, hoy.month, -n))] for n in (1, 2, 3)
                if ingresos_por_mes.get(clave_mes(*sumar_meses(hoy.year, hoy.month, -n)), 0) > 0]
    if cerrados:
        return sum(cerrados) // len(cerrados), "promedio"
    este_mes = ingresos_por_mes.get(clave_mes(hoy.year, hoy.month), 0)
    if este_mes > 0:
        return este_mes, "este_mes"
    return None, "sin_datos"


def capacidad(esperado: int | None, fijos: int, porcentaje: int, frecuencia: str) -> int | None:
    """Cuánto apartar por período para metas y cuotas (None si no hay ingresos)."""
    if esperado is None:
        return None
    libre = max(esperado - fijos, 0)
    por_mes = libre * porcentaje // 100
    if frecuencia == "semanal":
        return int(por_mes / SEMANAS_POR_MES)  # hacia abajo: mejor quedarse corto que pasarse
    return por_mes
