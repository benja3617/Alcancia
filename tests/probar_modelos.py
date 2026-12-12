"""Pruebas de los modelos (sin servidor ni base de datos).

Ejecutar desde mi_proyecto con:  python -m tests.probar_modelos
"""

from tests.utilidades import comprobar, resumen, seccion

import json  # noqa: E402
from datetime import date  # noqa: E402

from backend.excepciones import OperacionInvalida, SaldoInsuficiente  # noqa: E402
from backend.modelos import (  # noqa: E402
    Aporte,
    Correccion,
    Movimiento,
    ObjetivoAhorro,
    ObjetivoPago,
    Retiro,
    movimiento_desde_fila,
    objetivo_desde_fila,
)

HOY = "2026-12-12"


@seccion
def probar_movimientos():
    """Movimientos y saldo (etapa 2)"""
    objetivo = ObjetivoAhorro(id=1, espacio_id=1, nombre="Viaje a Brasil", monto_meta=1000)

    # Pasos 1 a 4
    objetivo.agregar(Aporte(1, 1, 1, 300, HOY))
    comprobar("1. aporte 300 → saldo", objetivo.saldo, 300)

    objetivo.agregar(Aporte(2, 1, 1, 200, HOY))
    comprobar("2. aporte 200 → saldo", objetivo.saldo, 500)

    objetivo.agregar(Retiro(3, 1, 1, 100, HOY))
    comprobar("3. retiro 100 → saldo", objetivo.saldo, 400)

    objetivo.agregar(Correccion(4, 1, 1, -50, HOY, "Aporte mal ingresado", corrige_a=1))
    comprobar("4. corrección -50 → saldo", objetivo.saldo, 350)
    comprobar("4. falta", objetivo.falta, 650)
    comprobar("4. porcentaje", objetivo.porcentaje, 35)

    # Paso 5: un retiro que deja el saldo negativo debe rechazarse
    try:
        objetivo.agregar(Retiro(5, 1, 1, 400, HOY))
        print("❌ 5. el retiro de 400 NO fue rechazado")
        raise AssertionError
    except SaldoInsuficiente as error:
        print(f"✅ 5. retiro 400 rechazado → {error}")
    comprobar("5. el saldo no cambió", objetivo.saldo, 350)

    # Paso 6: pasarse de la meta
    objetivo.agregar(Aporte(6, 1, 1, 2000, HOY))
    comprobar("6. aporte 2000 → saldo", objetivo.saldo, 2350)
    comprobar("6. falta (nunca negativa)", objetivo.falta, 0)
    comprobar("6. porcentaje (tope 100)", objetivo.porcentaje, 100)

    # Paso 7: iterar el objetivo
    tipos = [m.tipo for m in objetivo]
    comprobar("7. tipos al iterar", tipos, ["aporte", "aporte", "retiro", "correccion", "aporte"])

    # Paso 8: la clase abstracta no se puede instanciar
    try:
        Movimiento(9, 1, 1, 100, HOY)
        print("❌ 8. se pudo crear un Movimiento directo")
        raise AssertionError
    except TypeError:
        print("✅ 8. Movimiento(...) directo lanza TypeError")

    # Paso 9: se puede serializar a JSON
    texto = json.dumps(objetivo.to_dict())
    print(f"✅ 9. json.dumps funciona → {texto}")

    # Paso 10 (extra): crear la subclase correcta desde una fila de la base de datos
    fila = {
        "id": 7, "objetivo_id": 1, "usuario_id": 1, "tipo": "correccion",
        "monto": 25, "fecha": HOY, "descripcion": "ajuste", "corrige_a": 3,
    }
    movimiento = movimiento_desde_fila(fila)
    comprobar("10. desde fila → clase", type(movimiento).__name__, "Correccion")
    comprobar("10. desde fila → corrige_a", movimiento.corrige_a, 3)

    try:
        movimiento_desde_fila({**fila, "tipo": "regalo"})
        print("❌ 10. un tipo desconocido no lanzó error")
        raise AssertionError
    except ValueError as error:
        print(f"✅ 10. tipo desconocido → {error}")

@seccion
def probar_pagos():
    """Bloque 5: ahorros y pagos en cuotas"""
    objetivo = ObjetivoAhorro(id=1, espacio_id=1, nombre="Viaje a Brasil", monto_meta=1000)
    comprobar("11. ObjetivoAhorro.tipo", objetivo.tipo, "ahorro")

    curso = ObjetivoPago(2, 1, "Curso de inglés", monto_cuota=20000, cantidad_cuotas=6,
                         fecha_primera_cuota=date(2027, 1, 31), frecuencia_cuota="mensual")
    comprobar("12. pago → tipo", curso.tipo, "pago")
    comprobar("12. pago → meta = cuota × cantidad", curso.monto_meta, 120000)
    comprobar("12. pago → fecha límite = última cuota (31 ene + 5 meses)", curso.fecha_limite, date(2027, 6, 30))

    fechas = list(curso.fechas_de_cuotas())
    comprobar("13. fechas_de_cuotas entrega 6 cuotas", len(fechas), 6)
    comprobar("13. cuota 2 cae el último día de febrero", fechas[1], (2, date(2027, 2, 28)))
    comprobar("13. fechas_de_cuotas es un generador", hasattr(curso.fechas_de_cuotas(), "__next__"), True)

    comprobar("14. sin pagos → cuotas pagadas", curso.cuotas_pagadas, 0)
    comprobar("14. sin pagos → próxima cuota", curso.proxima_cuota,
              {"numero": 1, "fecha": "2027-01-31", "monto": 20000})

    curso.agregar(Aporte(10, 2, 1, 50000, HOY))
    comprobar("15. con 50.000 → cuotas pagadas (2 completas)", curso.cuotas_pagadas, 2)
    comprobar("15. con 50.000 → próxima es la 3", curso.proxima_cuota["numero"], 3)

    try:
        curso.agregar(Retiro(11, 2, 1, 1000, HOY))
        print("❌ 16. un retiro en un pago NO fue rechazado")
        raise AssertionError
    except OperacionInvalida as error:
        print(f"✅ 16. retiro en pago rechazado → {error}")
    comprobar("16. el saldo del pago no cambió", curso.saldo, 50000)

    curso.agregar(Aporte(12, 2, 1, 70000, HOY))
    comprobar("17. todo pagado → próxima cuota", curso.proxima_cuota, None)
    comprobar("17. todo pagado → cuotas pagadas (tope 6)", curso.cuotas_pagadas, 6)

    datos = curso.to_dict()
    comprobar("18. to_dict del pago incluye cuotas_pagadas", datos.get("cuotas_pagadas"), 6)
    json.dumps(datos)
    print("✅ 18. el pago se puede serializar a JSON")

    fila_base = {"id": 3, "espacio_id": 1, "nombre": "X", "categoria": "otro", "descripcion": None,
                 "icono": None, "prioridad": 2, "estado": "activo", "completado_en": None}
    ahorro = objetivo_desde_fila({**fila_base, "tipo": "ahorro", "monto_meta": 5000,
                                  "fecha_limite": "2027-03-01", "monto_cuota": None,
                                  "cantidad_cuotas": None, "fecha_primera_cuota": None,
                                  "frecuencia_cuota": None})
    comprobar("19. desde fila ahorro → clase", type(ahorro).__name__, "ObjetivoAhorro")
    comprobar("19. desde fila ahorro → fecha como date", ahorro.fecha_limite, date(2027, 3, 1))
    pago = objetivo_desde_fila({**fila_base, "tipo": "pago", "monto_meta": 30000, "fecha_limite": "2027-01-15",
                                "monto_cuota": 10000, "cantidad_cuotas": 3,
                                "fecha_primera_cuota": "2027-01-01", "frecuencia_cuota": "semanal"})
    comprobar("19. desde fila pago → clase", type(pago).__name__, "ObjetivoPago")
    comprobar("19. pago semanal → última cuota 2 semanas después", pago.fecha_limite, date(2027, 1, 15))
    comprobar("19. desde fila → prioridad", pago.prioridad, 2)

if __name__ == "__main__":
    probar_movimientos()
    probar_pagos()
    resumen()
