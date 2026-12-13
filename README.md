# 🐷 Alcancía

Plataforma para **planificar ahorros**. Defines para qué ahorras (un viaje, algo que
quieres comprar, una deuda en cuotas… o porque sí), en qué orden de prioridad, y el
sistema te dice **cuánto apartar para cada cosa cada semana o mes**.

- **Ahorros** con o sin fecha límite, y **pagos** en cuotas fijas.
- **Planificador por prioridad**: si el dinero no alcanza, se reparte en el orden que tú decides.
- **Cuánto te queda este mes**, calculado: sueldo o lo que te entra, menos tus **gastos fijos** (con lo anual repartido) y lo que pide tu plan.
- **Gastos fijos** con calendario de 12 meses y "Pagado ✓", y un botón **Me entró plata**.
- **Estadísticas** con pandas y Plotly, y **presupuestos** (planificado vs. gastado).

## Cómo ejecutarlo (en tu computador)

Necesitas dos terminales, ambas dentro de `mi_proyecto` y con el entorno activado:

```powershell
.\.venv\Scripts\Activate.ps1
```

**Terminal 1: el backend (Flask)**
```powershell
python -m backend.servidor
```

**Terminal 2: el frontend (Streamlit)**
```powershell
streamlit run app.py
```

Se abre el navegador en `http://localhost:8501`. Crea una cuenta y listo.

## Pruebas

```powershell
python -m tests.probar_modelos
python -m tests.probar_auth
python -m tests.probar_objetivos
python -m tests.probar_planificador
python -m tests.probar_presupuestos
python -m tests.probar_ahorrado
python -m tests.probar_extra
python -m tests.probar_cuadre
```

Las pruebas usan una base de datos temporal: nunca tocan tus datos.

## Estructura

```
mi_proyecto/
├── app.py              ← entrada del frontend (login + navegación)
├── frontend/           ← Streamlit: api.py (habla con Flask), comun.py, paginas/ (menú), secciones/
├── backend/            ← Flask: servidor, base de datos, modelos, planificador, rutas/
├── tests/              ← pruebas de cada etapa
└── docs/               ← diseno.md (cómo funciona) y publicar.md (cómo subirlo a internet)
```

El diseño completo, con las decisiones y los temas de IIC2233 que usa cada parte,
está en [docs/diseno.md](docs/diseno.md).
