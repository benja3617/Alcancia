# Diseño: Plataforma de planificación de ahorros

> Sistema de **organización y seguimiento** de ahorros. No es un banco: no mueve
> dinero real ni afirma que los montos estén depositados en alguna cuenta.

## Alcance

**Incluido**
- Cuentas de usuario con registro e inicio de sesión.
- Espacios ilimitados por usuario: individuales y compartidos.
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
- Enlaces de invitación: a un espacio compartido se agrega a otra persona
  escribiendo el **email con el que ya se registró**.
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
│   ├── excepciones.py     ← ErrorApp → OperacionInvalida (400), NoEncontrado (404), SaldoInsuficiente (400)
│   ├── permisos.py        ← cargar_espacio / cargar_objetivo: LA regla de permisos
│   ├── validaciones.py    ← leer_entero, leer_texto, leer_fecha, leer_opcion
│   ├── seguridad.py       ← hash de contraseñas, tokens, @requiere_login
│   ├── fechas.py          ← hoy(), sumar_meses, sumar_periodos
│   ├── categorias.py      ← lee categorias.json
│   ├── categorias.json    ← lista fija de categorías
│   ├── planificador.py    ← el planificador por prioridad (funciones puras)
│   └── rutas/             ← Blueprints: auth.py, espacios.py, objetivos.py, plan.py
├── frontend/              ← (etapa 6) Streamlit
├── tests/                 ← probar_modelos, probar_auth, probar_objetivos, probar_planificador
└── docs/
```

### API (etapa 4)

| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/api/registro` | crear cuenta (+ "Mi espacio") |
| POST | `/api/login` · `/api/logout` | iniciar / cerrar sesión |
| GET · PATCH | `/api/yo` | ver mis datos · cambiar frecuencia y capacidad |
| GET | `/api/categorias` | lista de categorías (pública) |
| GET | `/api/espacios` | mis espacios |
| GET · POST | `/api/espacios/<id>/objetivos` | listar · crear propósito (ahorro o pago) |
| PUT | `/api/espacios/<id>/prioridades` | reordenar `{"orden": [ids]}` |
| GET · PATCH | `/api/objetivos/<id>` | detalle con movimientos · editar / completar / archivar |
| POST | `/api/objetivos/<id>/movimientos` | aporte, retiro o corrección |
| GET | `/api/espacios/<id>/plan` | el plan con los datos guardados |
| POST | `/api/espacios/<id>/plan/simular` | "¿y si…?": otra capacidad, frecuencia, orden, fechas o sin algún propósito. No guarda nada |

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
| tipo | texto | `individual` o `compartido` |
| creado_por | → usuarios.id | |
| creado_en | fecha-hora | |

### miembros  *(tabla puente usuarios ↔ espacios)*
| campo | tipo | notas |
|---|---|---|
| espacio_id | → espacios.id | clave primaria compuesta |
| usuario_id | → usuarios.id | clave primaria compuesta |
| rol | texto | `dueno` o `integrante` |
| unido_en | fecha-hora | |

Un espacio individual tiene exactamente 1 miembro (el dueño).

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
| creado_en | fecha-hora | cuándo se registró (auditoría) |

**Reglas**
- Los movimientos **nunca se editan ni se borran**. Un error se arregla con una
  `correccion`.
- `saldo = Σ aportes − Σ retiros + Σ correcciones`.
- Un retiro o corrección no puede dejar el saldo en negativo.

### plan_aportes  *(planificación por integrante)*
| campo | tipo | notas |
|---|---|---|
| objetivo_id | → objetivos.id | clave primaria compuesta |
| usuario_id | → usuarios.id | clave primaria compuesta |
| monto | entero | cuánto se compromete a aportar |
| frecuencia | texto | `semanal` o `mensual` |

### presupuesto_items
| campo | tipo | notas |
|---|---|---|
| id | entero | |
| objetivo_id | → objetivos.id | |
| categoria | texto | transporte, alojamiento, comida… |
| monto_planificado | entero | |

### gastos
| campo | tipo | notas |
|---|---|---|
| id | entero | |
| item_id | → presupuesto_items.id | |
| usuario_id | → usuarios.id | |
| monto | entero | |
| fecha | fecha | |
| descripcion | texto | opcional |

---

## El planificador por prioridad

Vive en `backend/planificador.py` y son **funciones puras**: no leen la base de
datos ni la hora. Por eso el simulador es la misma función con otros datos.

**Entradas**: los propósitos activos (como `PropositoPlan`: meta, saldo, prioridad,
fecha límite y, si es pago, el vencimiento de cada cuota), la `capacidad` y la
`frecuencia` de la persona, y la fecha de inicio.

**Decisiones**
- Se reparte en **orden de prioridad**: cada uno recibe lo que pide o lo que quede.
- Un ahorro **sin fecha** recibe solo **lo que sobra** después de los que tienen plazo.
- Lo que sobra en un período **queda libre**: se muestra, no se adelanta solo.
- El dinero de un período se considera apartado **al comienzo** del período.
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

**Se recalcula siempre** desde los saldos reales: si un mes se aportó menos, los
períodos siguientes piden más, y un propósito atrasado puede ponerse al día
cuando otro termina y libera dinero.

---

## Relaciones

```
sesiones >── usuarios ──< miembros >── espacios ──< objetivos ──< movimientos
                                                      │
                                                      ├──< plan_aportes >── usuarios
                                                      │
                                                      └──< presupuesto_items ──< gastos
```

`──<` = "uno a muchos". `>──<` vía tabla puente = "muchos a muchos".

- Un usuario está en **muchos** espacios, y un espacio tiene **muchos** usuarios → `miembros`.
- Un espacio tiene muchos objetivos. Un objetivo pertenece a un solo espacio.
- Un objetivo tiene muchos movimientos, ítems de presupuesto y planes de aporte.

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
8. **Espacios compartidos**: agregar integrante por email, aportes por persona, plan por integrante.
9. **Presupuestos**: ítems por categoría, gastos reales, comparación.
10. **Diseño y publicación**: estilos, PostgreSQL en la nube, desplegar backend y frontend.

---

## Contenidos de IIC2233 que usa cada parte

| Semana | Tema | Dónde aparece |
|---|---|---|
| 1–2 | Modularización, `pathlib`, anotaciones, git | Estructura del proyecto, ruta a la base de datos, tipos en funciones |
| 3 | `namedtuple`, `defaultdict`, sets | Aportes por integrante, IDs de miembros |
| 4 | Herencia, polimorfismo, clases abstractas, `@property`, decoradores, UML | `Movimiento` abstracto → `Aporte` / `Retiro` / `Correccion`; `saldo` como property; `@requiere_login` |
| 5 | Excepciones personalizadas, iteradores, generadores | `SaldoInsuficiente`, `PermisoDenegado` → códigos HTTP |
| 8 | Funciones puras, `map`/`filter`/`reduce`, generadores, `itertools` | Planificador por prioridad (generador de períodos), simulador, evolución del saldo con `accumulate` |
| 9 | Race conditions, `Lock` | Retiros simultáneos en espacios compartidos |
| 10 | JSON, HTTP, Flask, requests | Todo el servidor y la comunicación con Streamlit |
| 11 | Bytes, encoding | Hash de contraseñas con `hashlib`, tokens con `secrets` |
| 13–14 | Separación front-end / back-end | Streamlit muestra, Flask decide |
| 15 | Regex, pandas | Validar emails, dashboard y estadísticas |
