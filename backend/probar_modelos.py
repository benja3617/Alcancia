"""Pruebas de los modelos. Ejecutar con: python backend/probar_modelos.py"""

import json

from excepciones import SaldoInsuficiente
from modelos import Aporte, Correccion, Movimiento, Objetivo, Retiro, movimiento_desde_fila

HOY = "2026-12-12"


def comprobar(descripcion: str, obtenido, esperado) -> None:
    estado = "✅" if obtenido == esperado else "❌"
    print(f"{estado} {descripcion}: obtenido={obtenido!r}, esperado={esperado!r}")
    assert obtenido == esperado


objetivo = Objetivo(id=1, nombre="Viaje a Brasil", monto_meta=1000)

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

print("\nTodas las pruebas pasaron 🎉")
