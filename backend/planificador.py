"""El planificador por prioridad: cuánto poner en cada propósito, en cada período.

Todo aquí son FUNCIONES PURAS (Semana 8): no leen la base de datos ni la hora,
no usan Flask. Reciben datos y retornan datos. Por eso se pueden probar con
cualquier fecha y cualquier escenario, y el simulador es gratis: es la misma
función con otros datos de entrada.

Decisiones de diseño (docs/diseno.md):
  - Se reparte en ORDEN DE PRIORIDAD: cada propósito recibe lo que pide, o lo
    que quede si no alcanza.
  - Un ahorro SIN fecha pide el monto por período que eligió la persona
    (aporte_periodo) y compite por prioridad. Si no lo eligió, recibe solo lo
    que sobra después de los demás.
  - Los períodos son de CALENDARIO (del 1 al fin de mes, o de lunes a domingo).
    Lo que ya se aportó en el período actual se descuenta de lo que falta apartar.
  - Lo que sobra en un período queda libre (no se adelanta automáticamente).
  - El dinero de un período se considera apartado al COMIENZO del período
    (por ejemplo, el día que llega el sueldo o la mesada).
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date

from backend.fechas import sumar_periodos
from backend.modelos import MONTO_INICIAL

# Para no simular para siempre si la capacidad no alcanza nunca: 10 años
HORIZONTE = {"semanal": 520, "mensual": 120}


# =====================================================================
# Bloque 1: qué entra y qué sale (Semana 3: estructuras de datos)
# =====================================================================
# @dataclass escribe solo el __init__, el __repr__ y el __eq__ a partir de los
# atributos anotados. Es como un namedtuple, pero con nombres y valores por defecto
# más cómodos. frozen=True lo hace inmutable, igual que una tupla.

@dataclass(frozen=True)
class PropositoPlan:
    """Un propósito tal como lo ve el planificador (sin movimientos, solo números)."""

    id: int
    nombre: str
    tipo: str               # "ahorro" o "pago"
    prioridad: int
    monto_meta: int
    saldo: int              # lo que ya lleva hoy
    fecha_limite: date | None = None
    monto_cuota: int | None = None                  # solo pagos
    vencimientos: tuple[date, ...] = ()             # solo pagos: fecha de cada cuota
    aporte_periodo: int | None = None               # solo ahorros sin fecha
    aportado_periodo: int = 0   # lo que ya se aportó en el período ACTUAL (va dentro de saldo)

    @property
    def tiene_plazo(self) -> bool:
        return self.tipo == "pago" or self.fecha_limite is not None

    @property
    def compite(self) -> bool:
        """¿Pide un monto propio cada período? (si no, solo recibe lo que sobra)"""
        return self.tiene_plazo or self.aporte_periodo is not None

    @property
    def saldo_inicio(self) -> int:
        """Lo que llevaba cuando empezó el período actual."""
        return self.saldo - self.aportado_periodo


@dataclass
class Periodo:
    """Una semana o un mes del plan."""

    numero: int                 # 1, 2, 3...
    inicio: date
    fin: date                   # el día en que empieza el siguiente (no incluido)
    pedido: dict[int, int]      # id → cuánto necesitaba para ir al día
    asignado: dict[int, int]    # id → cuánto le toca según el plan
    sobrante: int | None        # None si no hay capacidad definida
    avisos: list[str] = field(default_factory=list)
    cuotas_sin_cubrir: set[int] = field(default_factory=set)  # ids de pagos atrasados aquí
    aportado: dict[int, int] = field(default_factory=dict)    # solo el período actual: lo ya hecho

    @property
    def total_asignado(self) -> int:
        return sum(self.asignado.values())

    def pendiente(self, id_: int) -> int:
        """Lo que todavía falta apartar este período para cumplir el plan."""
        return max(self.asignado.get(id_, 0) - self.aportado.get(id_, 0), 0)

    def avance(self, id_: int) -> int:
        """Cuánto sube el saldo en este período: lo planificado, o lo aportado si fue más."""
        return max(self.asignado.get(id_, 0), self.aportado.get(id_, 0))


@dataclass
class ResumenProposito:
    """Cómo le va a cada propósito según el plan."""

    id: int
    nombre: str
    tipo: str
    prioridad: int
    monto_meta: int
    saldo_actual: int
    fecha_limite: date | None
    fecha_estimada: date | None     # None = no se alcanza dentro del horizonte
    cumple_plazo: bool | None       # None = no tiene plazo

    @property
    def dias_atraso(self) -> int:
        if self.fecha_limite is None or self.fecha_estimada is None:
            return 0
        return max((self.fecha_estimada - self.fecha_limite).days, 0)


def proposito_desde_objetivo(objetivo, inicio_periodo: date | None = None) -> PropositoPlan:
    """Convierte un ObjetivoAhorro / ObjetivoPago (modelos.py) en un PropositoPlan.

    Si se da `inicio_periodo`, se suma lo aportado desde esa fecha (el período actual).
    """
    aportado = 0
    if inicio_periodo is not None:
        desde = inicio_periodo.isoformat()  # las fechas ISO se pueden comparar como texto
        # El monto inicial era dinero que ya se tenía, y la plata extra llegó fuera del plan:
        # ninguno de los dos es "lo que apartaste este período"
        aportado = sum(m.efecto for m in objetivo
                       if str(m.fecha)[:10] >= desde and m.descripcion != MONTO_INICIAL
                       and m.origen is None)
    comunes = dict(id=objetivo.id, nombre=objetivo.nombre, tipo=objetivo.tipo,
                   prioridad=objetivo.prioridad, monto_meta=objetivo.monto_meta,
                   saldo=objetivo.saldo, fecha_limite=objetivo.fecha_limite,
                   aportado_periodo=aportado)
    if objetivo.tipo == "pago":
        return PropositoPlan(**comunes, monto_cuota=objetivo.monto_cuota,
                             vencimientos=tuple(fecha for _, fecha in objetivo.fechas_de_cuotas()))
    return PropositoPlan(**comunes, aporte_periodo=objetivo.aporte_periodo)


# =====================================================================
# Bloque 2: los períodos (Semana 8: generador infinito)
# =====================================================================

def periodos(desde: date, frecuencia: str) -> Iterator[tuple[date, date]]:
    """Entrega (inicio, fin) de cada período, uno tras otro, SIN FIN.

    Cada fecha se calcula desde `desde` (y no desde el período anterior) para que
    los meses no se "corran": 31 ene → 28 feb → 31 mar, y no 31 → 28 → 28.
    Quien lo usa decide cuándo parar (con un break, zip o islice).
    """
    k = 0
    while True:
        yield sumar_periodos(desde, k, frecuencia), sumar_periodos(desde, k + 1, frecuencia)
        k += 1


def periodos_hasta(desde: date, desde_numero: int, limite: date, frecuencia: str) -> int:
    """Cuántos períodos, contando desde el número `desde_numero` (0 = el primero),
    empiezan en o antes de `limite`. Es decir: cuántas veces más se puede apartar
    dinero antes de esa fecha."""
    # Se calcula directo (sin recorrer período por período): el planificador
    # llama a esta función miles de veces y tiene que ser rápida.
    if frecuencia == "semanal":
        ultimo = (limite - desde).days // 7
    else:
        ultimo = (limite.year - desde.year) * 12 + (limite.month - desde.month)
        if sumar_periodos(desde, ultimo, frecuencia) > limite:
            ultimo -= 1
    # `ultimo` = número del último período que empieza en o antes de `limite`
    return max(ultimo - desde_numero + 1, 0)


# =====================================================================
# Bloque 3: cuánto pide cada propósito (funciones puras)
# =====================================================================

def dividir_hacia_arriba(a: int, b: int) -> int:
    """a / b redondeado hacia arriba, solo con enteros (sin float)."""
    return -(-a // b)


def pide_ahorro(falta: int, periodos_restantes: int) -> int:
    """Cuánto apartar ESTE período para llegar a tiempo.

    Si ya no quedan períodos (la fecha pasó), pide todo lo que falta: va atrasado.
    """
    if falta <= 0:
        return 0
    if periodos_restantes <= 0:
        return falta
    return dividir_hacia_arriba(falta, periodos_restantes)


def pide_pago(saldo: int, monto_cuota: int, vencimientos: tuple[date, ...],
              desde: date, numero: int, frecuencia: str) -> int:
    """Cuánto apartar ESTE período para que ninguna cuota quede sin cubrir.

    Cada cuota es una mini-meta: "tener m cuotas cubiertas antes de su vencimiento".
    Se calcula cuánto pide cada mini-meta pendiente (igual que un ahorro) y se
    toma la MAYOR. Así funciona aunque la persona planifique por mes y las
    cuotas sean semanales (en un mes pueden vencer 4 o 5).
    """
    cubiertas = saldo // monto_cuota
    mayor = 0
    for m in range(cubiertas + 1, len(vencimientos) + 1):
        falta = m * monto_cuota - saldo
        restantes = periodos_hasta(desde, numero, vencimientos[m - 1], frecuencia)
        mayor = max(mayor, pide_ahorro(falta, restantes))
    return mayor


# =====================================================================
# Bloque 4: el motor de reparto (generador con estado)
# =====================================================================

def planificar(propositos: list[PropositoPlan], capacidad: int | None, frecuencia: str,
               desde: date, max_periodos: int | None = None) -> Iterator[Periodo]:
    """Simula el futuro período a período y entrega cada Periodo con su reparto.

    capacidad=None significa "aún no sé cuánto puedo apartar": cada propósito
    recibe exactamente lo que pide, y así se ve cuánto haría falta.

    Se detiene cuando todo está completo, cuando un período no logra asignar nada
    (por ejemplo, capacidad 0), o al llegar al horizonte.
    """
    limite = max_periodos if max_periodos is not None else HORIZONTE[frecuencia]
    # Saldos SIMULADOS: van cambiando. Parten desde el COMIENZO del período actual,
    # así lo aportado este mes cuenta como parte de lo que el plan pedía este mes.
    saldos = {p.id: p.saldo_inicio for p in propositos}
    orden = sorted(propositos, key=lambda p: (p.prioridad, p.id))
    compiten = [p for p in orden if p.compite]          # piden su propio monto
    sin_plazo = [p for p in orden if not p.compite]     # se llevan lo que sobre

    for numero, (inicio, fin) in enumerate(periodos(desde, frecuencia)):
        if numero >= limite:
            return
        if all(saldos[p.id] >= p.monto_meta for p in propositos):
            return

        # Cuotas que YA estaban vencidas antes de empezar el plan: se revisan con el
        # saldo de hoy, ANTES de repartir (lo que se aparte ahora ya llega tarde).
        previos, atrasados_previos = ([], set()) if numero > 0 else _cuotas_ya_vencidas(compiten, inicio)

        restante = capacidad
        pedido: dict[int, int] = {}
        asignado: dict[int, int] = {}

        def repartir(proposito: PropositoPlan, pide: int) -> None:
            nonlocal restante
            if pide <= 0:
                return
            pedido[proposito.id] = pide
            dar = pide if restante is None else min(pide, restante)
            if dar > 0:
                asignado[proposito.id] = dar
                if restante is not None:
                    restante -= dar

        # Primera pasada: los que piden su propio monto, en orden de prioridad
        for p in compiten:
            if saldos[p.id] >= p.monto_meta:
                continue
            if p.tipo == "pago":
                pide = pide_pago(saldos[p.id], p.monto_cuota, p.vencimientos, desde, numero, frecuencia)
            elif p.fecha_limite is not None:
                restantes = periodos_hasta(desde, numero, p.fecha_limite, frecuencia)
                pide = pide_ahorro(p.monto_meta - saldos[p.id], restantes)
            else:  # sin fecha, con el monto que eligió la persona (sin pasarse de la meta)
                pide = min(p.aporte_periodo, p.monto_meta - saldos[p.id])
            repartir(p, pide)

        # Segunda pasada: los que no tienen plazo se llevan lo que sobre
        if restante is not None:
            for p in sin_plazo:
                repartir(p, p.monto_meta - saldos[p.id])

        # En el período actual, lo ya aportado también cuenta (si fue más que lo planificado)
        aportado = {p.id: p.aportado_periodo for p in propositos if p.aportado_periodo} if numero == 0 else {}
        periodo = Periodo(numero=numero + 1, inicio=inicio, fin=fin, pedido=pedido,
                          asignado=asignado, sobrante=restante, aportado=aportado)
        for p in propositos:
            saldos[p.id] += periodo.avance(p.id)

        avisos, atrasados = _avisos(compiten, saldos, pedido, asignado, inicio, fin)
        periodo.avisos = previos + avisos
        periodo.cuotas_sin_cubrir = atrasados_previos | atrasados
        yield periodo

        if periodo.total_asignado == 0:
            return  # nada avanza: seguir simulando no cambiaría nada


def _cuotas_ya_vencidas(con_plazo: list[PropositoPlan], hoy: date) -> tuple[list[str], set[int]]:
    """Cuotas que vencieron antes de `hoy` y que el saldo actual no alcanza a cubrir."""
    avisos = []
    atrasados = set()
    for p in con_plazo:
        if p.tipo != "pago":
            continue
        for m, vence in enumerate(p.vencimientos, start=1):
            if vence < hoy and p.saldo < m * p.monto_cuota:
                atrasados.add(p.id)
                avisos.append(f"{p.nombre}: la cuota {m} venció el {vence.isoformat()} "
                              f"y no está cubierta")
    return avisos, atrasados


def _avisos(con_plazo: list[PropositoPlan], saldos: dict[int, int], pedido: dict[int, int],
            asignado: dict[int, int], inicio: date, fin: date) -> tuple[list[str], set[int]]:
    """Bloque 5 (parte 1): qué hay que avisar en este período.

    Retorna los textos de aviso y el conjunto de ids de pagos con alguna cuota
    vencida sin cubrir.
    """
    avisos = []
    atrasados = set()
    for p in con_plazo:
        if p.tipo == "pago":
            # ¿Vence en este período alguna cuota que quedó sin cubrir?
            for m, vence in enumerate(p.vencimientos, start=1):
                if inicio <= vence < fin and saldos[p.id] < m * p.monto_cuota:
                    atrasados.add(p.id)
                    falta = m * p.monto_cuota - saldos[p.id]
                    avisos.append(f"{p.nombre}: la cuota {m} vence el {vence.isoformat()} "
                                  f"y le faltan ${falta:,}".replace(",", "."))
        elif pedido.get(p.id, 0) > asignado.get(p.id, 0):
            falta = pedido[p.id] - asignado.get(p.id, 0)
            avisos.append(f"{p.nombre}: este período necesitaba ${falta:,} más "
                          f"para ir al día".replace(",", "."))
    return avisos, atrasados


# =====================================================================
# Bloque 5: el resumen por propósito
# =====================================================================

def resumir(propositos: list[PropositoPlan], plan: list[Periodo], desde: date) -> list[ResumenProposito]:
    """Para cada propósito: cuándo se completaría y si cumple su plazo."""
    resumenes = []
    for p in sorted(propositos, key=lambda p: (p.prioridad, p.id)):
        fecha_estimada = desde if p.saldo_inicio >= p.monto_meta else None
        saldo = p.saldo_inicio
        for periodo in plan:
            if fecha_estimada is not None:
                break
            saldo += periodo.avance(p.id)
            if saldo >= p.monto_meta:
                fecha_estimada = periodo.inicio

        if not p.tiene_plazo:
            cumple = None
        elif fecha_estimada is None:
            cumple = False
        elif p.tipo == "pago":
            # Un pago cumple solo si NINGUNA cuota venció sin cubrir
            cumple = not any(p.id in periodo.cuotas_sin_cubrir for periodo in plan)
        else:
            cumple = fecha_estimada <= p.fecha_limite

        resumenes.append(ResumenProposito(
            id=p.id, nombre=p.nombre, tipo=p.tipo, prioridad=p.prioridad,
            monto_meta=p.monto_meta, saldo_actual=p.saldo, fecha_limite=p.fecha_limite,
            fecha_estimada=fecha_estimada, cumple_plazo=cumple,
        ))
    return resumenes


def plan_completo(propositos: list[PropositoPlan], capacidad: int | None, frecuencia: str,
                  desde: date) -> dict:
    """Todo junto, listo para JSON: períodos, resumen y totales."""
    plan = list(planificar(propositos, capacidad, frecuencia, desde))
    resumen = resumir(propositos, plan, desde)
    nombres = {p.id: p.nombre for p in propositos}
    # Solo cuentan los que piden su propio monto: un ahorro sin fecha ni monto elegido
    # no tiene un "estar al día"
    compiten = {p.id for p in propositos if p.compite}
    necesario = sum(m for id_, m in plan[0].pedido.items() if id_ in compiten) if plan else 0
    pendientes = [p for p in propositos if p.saldo < p.monto_meta]

    return {
        "desde": desde.isoformat(),
        "frecuencia": frecuencia,
        "capacidad": capacidad,
        # Lo que haría falta apartar en el primer período para tener todo al día
        "necesario_primer_periodo": necesario,
        "alcanza": None if capacidad is None else capacidad >= necesario,
        "completo": all(r.fecha_estimada is not None for r in resumen),
        "llega_al_horizonte": len(plan) >= HORIZONTE[frecuencia] and bool(pendientes),
        "resumen": [
            {
                "id": r.id, "nombre": r.nombre, "tipo": r.tipo, "prioridad": r.prioridad,
                "monto_meta": r.monto_meta, "saldo_actual": r.saldo_actual,
                "fecha_limite": r.fecha_limite.isoformat() if r.fecha_limite else None,
                "fecha_estimada": r.fecha_estimada.isoformat() if r.fecha_estimada else None,
                "cumple_plazo": r.cumple_plazo, "dias_atraso": r.dias_atraso,
            }
            for r in resumen
        ],
        "periodos": [
            {
                "numero": periodo.numero,
                "inicio": periodo.inicio.isoformat(),
                "fin": periodo.fin.isoformat(),
                "asignaciones": [
                    {"id": id_, "nombre": nombres[id_], "pedido": periodo.pedido.get(id_, 0),
                     "asignado": periodo.asignado.get(id_, 0),
                     "aportado": periodo.aportado.get(id_, 0), "pendiente": periodo.pendiente(id_)}
                    for id_ in periodo.pedido
                ],
                "total_asignado": periodo.total_asignado,
                "total_pendiente": sum(periodo.pendiente(id_) for id_ in periodo.pedido),
                "sobrante": periodo.sobrante,
                "avisos": periodo.avisos,
            }
            for periodo in plan
        ],
    }
