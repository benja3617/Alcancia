# Diseño: Plataforma de planificación de ahorros

> Sistema de **organización y seguimiento** de ahorros. No es un banco: no mueve
> dinero real ni afirma que los montos estén depositados en alguna cuenta.

## Alcance

**Incluido**
- Cuentas de usuario con registro e inicio de sesión.
- Espacios ilimitados por usuario: individuales y compartidos.
- Objetivos de ahorro con barra de progreso.
- Movimientos: aportes, retiros y correcciones (con auditoría).
- Planificador inteligente y simulador.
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

### Estructura de carpetas (se irá creando por etapas)

```
mi_proyecto/
├── backend/
│   ├── servidor.py        ← crea la app Flask y registra las rutas
│   ├── db.py              ← conexión a la base de datos (sqlite3)
│   ├── modelos.py         ← clases: Usuario, Espacio, Objetivo, Movimiento…
│   ├── excepciones.py     ← SaldoInsuficiente, PermisoDenegado…
│   ├── seguridad.py       ← hash de contraseñas, tokens, @requiere_login
│   ├── planificador.py    ← funciones puras del planificador
│   └── rutas/             ← endpoints agrupados por tema (Blueprints)
├── frontend/
│   ├── app.py             ← Streamlit
│   ├── pages/             ← una página por sección
│   └── api.py             ← funciones que llaman al servidor con requests
├── tests/
└── docs/
```

---

## Entidades

### usuarios
| campo | tipo | notas |
|---|---|---|
| id | entero | clave primaria |
| email | texto | único, se usa para iniciar sesión y para ser agregado a espacios |
| nombre | texto | |
| password_hash | texto | **nunca** la contraseña real |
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
| nombre | texto | |
| descripcion | texto | opcional |
| categoria | texto | de una lista fija (viajes, tecnología, educación…) |
| icono | texto | un emoji o nombre de icono |
| monto_meta | entero | en la unidad mínima de la moneda |
| fecha_limite | fecha | opcional |
| estado | texto | `activo`, `completado`, `archivado` |
| creado_por | → usuarios.id | |
| creado_en | fecha-hora | |
| completado_en | fecha-hora | opcional |

No hay columna `saldo` ni `monto_inicial`: el monto inicial se registra como el
primer movimiento (tipo `aporte`).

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
4. **Espacios individuales + objetivos + movimientos**, con la regla de permisos y el saldo calculado. Tests.
5. **Frontend Streamlit conectado**: login, crear objetivo, registrar movimientos, barra de progreso.
6. **Planificador y simulador** (Python puro + tests).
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
| 8 | Funciones puras, `map`/`filter`/`reduce`, generadores, `itertools` | Planificador, simulador, evolución del saldo con `accumulate` |
| 9 | Race conditions, `Lock` | Retiros simultáneos en espacios compartidos |
| 10 | JSON, HTTP, Flask, requests | Todo el servidor y la comunicación con Streamlit |
| 11 | Bytes, encoding | Hash de contraseñas con `hashlib`, tokens con `secrets` |
| 13–14 | Separación front-end / back-end | Streamlit muestra, Flask decide |
| 15 | Regex, pandas | Validar emails, dashboard y estadísticas |
