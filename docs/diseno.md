# Diseño: Plataforma de planificación de ahorros

> Sistema de **organización y seguimiento** de ahorros. No es un banco: no mueve
> dinero real ni afirma que los montos estén depositados en alguna cuenta.

## Alcance

**Incluido**
- Cuentas de usuario con registro e inicio de sesión.
- Un espacio personal por usuario (se crea solo al registrarse).
- Propósitos con nombre libre, de dos tipos: **ahorros** (juntar un monto antes
  de una fecha) y **pagos** (cuotas fijas con fechas de vencimiento).
- **Planificador por prioridad**: la persona indica cuánto puede apartar por
  período y en qué orden le importan sus propósitos; el sistema reparte y avisa
  qué no alcanza a cumplirse.
- Movimientos: aportes, retiros y correcciones (con auditoría).
- Simulador: cambiar capacidad, plazos o prioridades y ver cómo cambia el plan.
- Presupuestos por categoría (planificado vs. real).
- Dashboard, estadísticas y gráficos.

**Fuera de alcance (por ahora)**
- Espacios compartidos (ahorrar en grupo). Existieron en una versión anterior y se
  quitaron para enfocar la app en una sola persona; las tablas `espacios` y `miembros`
  se mantienen porque son la base de los permisos.
- Recordatorios, avisos, notificaciones y desafíos.

---

## Arquitectura

```
┌─────────────────┐  requests+JSON  ┌──────────────────┐        ┌───────────────┐
│   Streamlit     │ ──────────────▶ │      Flask       │ ─────▶ │ Base de datos │
│   (cliente)     │ ◀────────────── │    (servidor)    │ ◀───── │ SQLite → PG   │
│  muestra datos  │                 │ reglas, permisos │        │               │
└─────────────────┘                 └──────────────────┘        └───────────────┘
```

Regla: **Streamlit nunca toca la base de datos.** Todo pasa por Flask, que es
quien verifica quién eres y qué puedes ver (misma separación front-end /
back-end que en PyQt, Semana 13).

### Estructura de carpetas

Se ejecuta siempre desde `mi_proyecto/`:
`python -m backend.servidor` (servidor) y `python -m tests.probar_objetivos` (pruebas).

```
mi_proyecto/
├── backend/               ← paquete de Python (tiene __init__.py)
│   ├── servidor.py        ← crea la app, registra Blueprints y manejadores de error
│   ├── db.py              ← esquema SQL, conexión y transaccion(inmediata=...)
│   ├── modelos.py         ← Movimiento → Aporte/Retiro/Correccion; Objetivo → Ahorro/Pago
│   ├── excepciones.py     ← ErrorApp → OperacionInvalida (400), Prohibido (403), NoEncontrado (404),
│   │                         Conflicto (409), SaldoInsuficiente (400)
│   ├── permisos.py        ← cargar_espacio / cargar_objetivo / exigir_dueno: LA regla de permisos
│   ├── validaciones.py    ← leer_entero, leer_texto, leer_fecha, leer_opcion
│   ├── seguridad.py       ← hash de contraseñas, tokens, @requiere_login
│   ├── fechas.py          ← hoy(), sumar_meses, sumar_periodos
│   ├── categorias.py      ← lee categorias.json
│   ├── categorias.json    ← lista fija de categorías
│   ├── planificador.py    ← el planificador por prioridad (funciones puras)
│   └── rutas/             ← Blueprints: auth, espacios, objetivos, plan, presupuestos
├── app.py                 ← entrada de Streamlit: login, elegir espacio, navegación
├── frontend/
│   ├── api.py             ← el ÚNICO lugar que usa requests: token, URL y errores
│   ├── comun.py           ← formato de dinero, colores, estilo de los gráficos
│   ├── estilos.css
│   ├── paginas/           ← las 4 del menú: inicio, propositos, analisis, cuenta
│   │                         (+ ingreso, sin sesión)
│   └── secciones/         ← piezas que las páginas combinan, cada una con mostrar() o
│                             funciones: plan (capacidad, mes a mes, simulador),
│                             estadisticas, presupuestos, espacios, perfil
├── .streamlit/config.toml ← tema (colores) de Streamlit
├── wsgi.py                ← entrada del backend al publicarlo
├── tests/                 ← probar_modelos, _auth, _objetivos, _planificador, _presupuestos, _ahorrado, _disponible, _extra
└── docs/                  ← diseno.md y publicar.md
```

### API

| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/api/registro` | crear cuenta (+ "Mi espacio") |
| POST | `/api/login` · `/api/logout` | iniciar / cerrar sesión |
| GET · PATCH | `/api/yo` | ver mis datos · cambiar frecuencia y capacidad |
| GET | `/api/categorias` | lista de categorías (pública) |
| GET | `/api/espacios` | mi espacio personal (una lista de uno) |
| GET | `/api/espacios/<id>/movimientos` | todos los movimientos, para las estadísticas |
| GET · POST | `/api/espacios/<id>/objetivos` | listar · crear propósito (ahorro o pago) |
| PUT | `/api/espacios/<id>/prioridades` | reordenar `{"orden": [ids]}` |
| GET · PATCH | `/api/objetivos/<id>` | detalle con movimientos · editar / completar / archivar |
| POST | `/api/objetivos/<id>/movimientos` | aporte, retiro o corrección |
| GET | `/api/espacios/<id>/plan` | el plan con los datos guardados |
| POST | `/api/espacios/<id>/plan/simular` | "¿y si…?": otra capacidad, frecuencia, orden, fechas o sin algún propósito. No guarda nada |
| DELETE | `/api/objetivos/<id>` | borra un propósito **para siempre**, con sus movimientos y presupuesto |
| POST | `/api/espacios/<id>/plan/sobrante` | lo que sobró del período (ya cumplido): `{"destino": "disponible"}` o el id de un ahorro sin fecha. Una vez por período |
| POST | `/api/espacios/<id>/extra` | "🎁 Me llegó plata extra": `{"origen", "montos": {id: monto}, "disponible", "nota", "vista_previa"}`. Con `vista_previa: true` solo calcula el efecto |
| POST | `/api/espacios/<id>/plan/registrar` | botón "Ahorrado": `completo`, `prioridad` (con `monto`) o `manual` (con `montos`) |
| GET · POST | `/api/objetivos/<id>/presupuesto` | ver presupuesto · agregar ítem |
| PATCH · DELETE | `/api/presupuesto/<item_id>` | cambiar ítem · borrarlo (si no tiene gastos) |
| POST | `/api/presupuesto/<item_id>/gastos` | registrar un gasto |
| DELETE | `/api/gastos/<id>` | borrar un gasto (solo quien lo registró) |

Todas las rutas (salvo registro, login y categorías) exigen
`Authorization: Bearer <token>`. Los errores siempre llegan como `{"error": "..."}`.

**Concurrencia**: las rutas que "leen, deciden y escriben" (movimientos,
prioridades) usan `transaccion(inmediata=True)`, que reserva la base de datos
desde el inicio. La prueba de concurrencia lanza 10 retiros simultáneos: sin
esa reserva el saldo terminaba en −500; con ella, exactamente en 0.

---

## Entidades

### usuarios
| campo | tipo | notas |
|---|---|---|
| id | entero | clave primaria |
| email | texto | único, se usa para iniciar sesión y para ser agregado a espacios |
| nombre | texto | |
| password_hash | texto | **nunca** la contraseña real |
| frecuencia | texto | `semanal` o `mensual`: cómo planifica (según cómo recibe su dinero) |
| capacidad | entero | cuánto puede apartar **por período**; vacío = aún no lo define |
| creado_en | fecha-hora | |

### sesiones
| campo | tipo | notas |
|---|---|---|
| token | texto | clave primaria, generado con `secrets.token_urlsafe` |
| usuario_id | → usuarios.id | |
| creado_en | fecha-hora | |
| expira_en | fecha-hora | después de esta fecha el token deja de servir |

El cliente envía el token en `headers={"Authorization": "Bearer <token>"}`.

### espacios
| campo | tipo | notas |
|---|---|---|
| id | entero | |
| nombre | texto | "Mi espacio", "Viaje a Brasil con Ana" |
| tipo | texto | `individual` (el valor `compartido` quedó de una versión anterior) |
| creado_por | → usuarios.id | |
| creado_en | fecha-hora | |
| capacidad · frecuencia | | sin uso (eran de los espacios compartidos) |

El plan usa la capacidad y frecuencia de la persona (tabla `usuarios`).

### miembros  *(tabla puente usuarios ↔ espacios)*
| campo | tipo | notas |
|---|---|---|
| espacio_id | → espacios.id | clave primaria compuesta |
| usuario_id | → usuarios.id | clave primaria compuesta |
| rol | texto | `dueno` o `integrante` |
| unido_en | fecha-hora | |

Cada espacio tiene exactamente 1 miembro (su dueño). La tabla sigue porque todas las
rutas revisan el permiso con ella (ver "La regla de permisos").

### objetivos
| campo | tipo | notas |
|---|---|---|
| id | entero | |
| espacio_id | → espacios.id | la modalidad sale del espacio, no se repite aquí |
| tipo | texto | `ahorro` o `pago` |
| nombre | texto | libre: "Viaje al sur", "Porque sí" |
| descripcion | texto | opcional |
| categoria | texto | de una lista fija (viajes, tecnología, educación…) |
| icono | texto | un emoji o nombre de icono |
| monto_meta | entero | en la unidad mínima de la moneda |
| fecha_limite | fecha | ahorro: opcional · pago: fecha de la última cuota |
| aporte_periodo | entero | opcional, solo ahorros sin fecha: cuánto apartarle por período |
| prioridad | entero | 1 = lo más importante; la elige la persona |
| monto_cuota | entero | solo pagos |
| cantidad_cuotas | entero | solo pagos |
| fecha_primera_cuota | fecha | solo pagos |
| frecuencia_cuota | texto | solo pagos: `semanal` o `mensual` |
| estado | texto | `activo`, `completado`, `archivado` |
| creado_por | → usuarios.id | |
| creado_en | fecha-hora | |
| completado_en | fecha-hora | opcional |

No hay columna `saldo` ni `monto_inicial`: el monto inicial se registra como el
primer movimiento (tipo `aporte`).

**Reglas de los pagos**
- La base de datos exige que un pago tenga todos sus datos de cuotas y que
  `monto_meta = monto_cuota × cantidad_cuotas`. Un ahorro no puede tener cuotas.
- En un pago, un `aporte` significa "pagué / aparté para la cuota". No se
  permiten `retiro` en pagos.

### movimientos
| campo | tipo | notas |
|---|---|---|
| id | entero | |
| objetivo_id | → objetivos.id | |
| usuario_id | → usuarios.id | quién lo hizo |
| tipo | texto | `aporte`, `retiro`, `correccion` |
| monto | entero | aporte/retiro: positivo · corrección: puede ser + o − |
| fecha | fecha | cuándo ocurrió |
| descripcion | texto | opcional (obligatoria en correcciones) |
| corrige_a | → movimientos.id | opcional: qué movimiento se está corrigiendo |
| origen | texto | solo plata extra: `bono`, `aguinaldo`, `regalo`, `venta` u `otro`. Vacío = ahorro normal |
| creado_en | fecha-hora | cuándo se registró (auditoría) |

**Reglas**
- Los movimientos **nunca se editan ni se borran** uno por uno. Un error se arregla
  con una `correccion`. La única excepción es **borrar el propósito completo**: ahí
  se va todo su historial (la app pide confirmación y sugiere archivar, que se puede
  deshacer). Después, las prioridades de los activos se renumeran sin huecos.
- `saldo = Σ aportes − Σ retiros + Σ correcciones`.
- Un retiro o corrección no puede dejar el saldo en negativo.

> **Cambio respecto al diseño original**: se pensó ahorrar en grupo (espacios
> compartidos con integrantes). Se construyó y después se quitó para que la app sea
> simple y para una sola persona.

### presupuesto_items
| campo | tipo | notas |
|---|---|---|
| id | entero | |
| objetivo_id | → objetivos.id | |
| categoria | texto | nombre libre: transporte, alojamiento, comida… (único por objetivo) |
| monto_planificado | entero | ≥ 0 |

### gastos
| campo | tipo | notas |
|---|---|---|
| id | entero | |
| item_id | → presupuesto_items.id | |
| usuario_id | → usuarios.id | |
| monto | entero | > 0 |
| fecha | fecha | no futura |
| descripcion | texto | opcional |

A diferencia de los movimientos, un gasto **sí se puede borrar** (por quien lo
registró): no mueve dinero de un propósito, solo compara lo planificado con lo real.

**Migraciones**: `CREATE TABLE IF NOT EXISTS` no modifica tablas existentes, así que
`db._migrar()` agrega con `ALTER TABLE` las columnas nuevas que falten
(`COLUMNAS_NUEVAS`). Se ejecuta al iniciar el servidor y no borra datos.

---

## El planificador por prioridad

Vive en `backend/planificador.py` y son **funciones puras**: no leen la base de
datos ni la hora. Por eso el simulador es la misma función con otros datos.

**Entradas**: los propósitos activos (como `PropositoPlan`: meta, saldo, prioridad,
fecha límite y, si es pago, el vencimiento de cada cuota), la `capacidad` y la
`frecuencia` de la persona, y la fecha de inicio.

**Decisiones** (revisadas y confirmadas)
- Se reparte en **orden de prioridad estricto**: cada uno recibe lo que pide o lo que quede.
- Un ahorro **sin fecha** puede tener un **monto por período** (`aporte_periodo`) elegido
  por la persona: con él compite por prioridad como los demás. Sin él, recibe solo
  **lo que sobra**.
- Lo que sobra en un período **queda libre**: se muestra, no se adelanta solo.
- El dinero de un período se considera apartado **al comienzo** del período.
- Los períodos son de **calendario**: del día 1 al fin de mes, o de lunes a domingo.
  Lo que ya se aportó en el período actual se descuenta (el plan del mes no cambia
  al aportar: solo baja lo **pendiente**). El monto inicial de un propósito no cuenta
  como aporte del período.
- La **plata extra** (movimientos con `origen`) tampoco cuenta como aporte del
  período: sube el saldo, así el propósito termina antes o pide menos más adelante,
  pero lo que había que apartar este mes sigue pendiente.
- Sin capacidad definida, cada uno recibe lo que pide: así se ve cuánto haría falta.

**Cuánto pide cada propósito en un período**
- Ahorro con fecha: `ceil(falta / períodos que empiezan antes de la fecha)`.
  Si la fecha ya pasó, pide todo lo que falta.
- Pago: cada cuota es una **mini-meta** ("tener m cuotas cubiertas antes de su
  vencimiento"); se calcula lo que pide cada una y se toma la **mayor**. Así
  funciona aunque se planifique por mes y las cuotas sean semanales.

**El motor** (`planificar`) es un generador: simula período a período, reparte,
actualiza saldos simulados y entrega cada `Periodo`. Se detiene cuando todo está
completo, cuando un período no asigna nada (capacidad 0) o a los 10 años.

**Salidas** (`plan_completo`)
- `periodos`: por cada semana o mes, cuánto pidió y recibió cada propósito,
  cuánto sobra y avisos (cuotas sin cubrir, atrasos).
- `resumen`: por propósito, fecha estimada en que se completa, si cumple su plazo
  y cuántos días de atraso.
- `necesario_primer_periodo` y `alcanza`: cuánto haría falta para ir al día.

**Total disponible y lo que sobra.** Cada persona tiene un `disponible`: su plata libre,
que escribe ella misma (`PATCH /api/yo`). Cuando el período ya está cumplido y sobra algo
(capacidad − lo que repartió el plan), la persona elige: mandarlo a un ahorro sin fecha
("porque sí") o sumarlo al disponible. Si al ahorro le falta menos, el resto va al
disponible. La tabla `sobrantes` guarda a dónde se fue (UNIQUE por espacio y período).
Inicio muestra arriba: **total disponible**, **total ahorrado** (saldo de los ahorros) y
**total deuda** (lo que falta pagar de los pagos en cuotas).

**Botón "🎁 Me llegó plata extra"** (`/extra`). Para un bono, aguinaldo, regalo o venta.
La persona dice cuánto llegó, de dónde, y a dónde va: por prioridad (llena el propósito
más importante y sigue con el siguiente), a un propósito, repartido a mano o a su
disponible. Antes de guardar ve el efecto: la ruta con `vista_previa` corre el
planificador dos veces (antes y después de sumar) y devuelve la fecha estimada y lo que
pide cada propósito este período. En Análisis, la torta "origen" separa el ahorro del
plan, lo que ya se tenía (monto inicial) y cada tipo de plata extra.

**Botón "Ahorrado"** (`/plan/registrar`): guarda como aportes lo pendiente del período.
- `completo`: se apartó todo lo que decía el plan.
- `prioridad` + `monto`: no alcanzó; se cubre en el orden del plan y el resto queda pendiente.
- `manual` + `montos`: la persona indica cuánto fue a cada propósito.
Si no queda nada pendiente, responde 400: así no se registra dos veces.

**Se recalcula siempre** desde los saldos reales: si un mes se aportó menos, los
períodos siguientes piden más, y un propósito atrasado puede ponerse al día
cuando otro termina y libera dinero.

---

## Relaciones

```
sesiones >── usuarios ──< miembros >── espacios ──< objetivos ──< movimientos
                                                      │
                                                      └──< presupuesto_items ──< gastos
```

`──<` = "uno a muchos". `>──<` vía tabla puente = "muchos a muchos".

- Un usuario está en **muchos** espacios, y un espacio tiene **muchos** usuarios → `miembros`.
- Un espacio tiene muchos objetivos. Un objetivo pertenece a un solo espacio.
- Un objetivo tiene muchos movimientos e ítems de presupuesto; un ítem tiene muchos gastos.

### Regla de permisos (la más importante)

> Antes de leer o escribir cualquier cosa de un objetivo, el backend comprueba:
> **¿existe una fila en `miembros` con este `usuario_id` y el `espacio_id` del objetivo?**
> Si no existe → error 404 (ni siquiera se revela que el objetivo existe).

---

## Etapas de desarrollo

Cada etapa termina con algo que funciona y se puede probar.

1. **Flask básico**: primer endpoint, ver JSON en el navegador y pedirlo con `requests`.
2. **Base de datos y modelos**: tablas `usuarios`, `espacios`, `miembros`, `objetivos`, `movimientos`.
3. **Autenticación**: registro, login, contraseñas con hash (`hashlib`), tokens (`secrets`), tabla `sesiones`.
4. **Espacios individuales + propósitos (ahorros y pagos) + movimientos**, con la regla de permisos y el saldo calculado. Tests.
5. **Planificador por prioridad y simulador** (Python puro + tests): el corazón de la app.
6. **Frontend Streamlit conectado**: login, crear propósitos, ordenar prioridades, ver el plan, registrar movimientos.
7. **Dashboard y estadísticas** con pandas y Plotly.
8. **Espacios compartidos** (se quitaron después: la app quedó para una sola persona).
9. **Presupuestos**: ítems por categoría, gastos reales, comparación.
10. **Diseño y publicación**: estilos, y guía para publicar en PythonAnywhere (backend,
    SQLite persistente) y Streamlit Community Cloud (frontend). Ver `docs/publicar.md`.

**Estado**: etapas 1 a 9 terminadas y probadas. La 10 tiene el código listo; falta
solo crear las cuentas y subirlo (pasos manuales en `docs/publicar.md`).

---

## Contenidos de IIC2233 que usa cada parte

| Semana | Tema | Dónde aparece |
|---|---|---|
| 1–2 | Modularización, `pathlib`, anotaciones, git | Estructura del proyecto, ruta a la base de datos, tipos en funciones |
| 3 | `namedtuple`, `defaultdict`, sets | Montos por propósito, IDs válidos al repartir |
| 4 | Herencia, polimorfismo, clases abstractas, `@property`, decoradores, UML | `Movimiento` abstracto → `Aporte` / `Retiro` / `Correccion`; `saldo` como property; `@requiere_login` |
| 5 | Excepciones personalizadas, iteradores, generadores | `SaldoInsuficiente`, `Prohibido`, `Conflicto` → códigos HTTP |
| 8 | Funciones puras, generadores, `itertools` | Planificador por prioridad (generador infinito de períodos y motor con estado), simulador |
| 9 | Race conditions, `Lock` | Dos pestañas guardando a la vez (`BEGIN IMMEDIATE`) |
| 10 | JSON, HTTP, Flask, requests | Todo el servidor y la comunicación con Streamlit |
| 11 | Bytes, encoding | Hash de contraseñas con `hashlib`, tokens con `secrets` |
| 13–14 | Separación front-end / back-end | Streamlit muestra, Flask decide |
| 15 | Regex, pandas | Validar emails; estadísticas con `groupby`, `cumsum` y `to_period` |
