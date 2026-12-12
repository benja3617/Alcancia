"""El plan: cuánto apartar para cada propósito, período a período. Y el simulador "¿y si…?"."""

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from frontend import api
from frontend.comun import (FRECUENCIA, TINTA_2, avisar, colores_por_id, dinero,
                            espacio_actual, estilo, fecha_corta, grafico)

espacio = espacio_actual()
compartido = espacio["tipo"] == "compartido"
st.title("🗓️ Plan y simulador")

try:
    plan = api.get(f"/api/espacios/{espacio['id']}/plan")
    objetivos = api.get(f"/api/espacios/{espacio['id']}/objetivos", estado="activo")
except api.ErrorAPI as e:
    st.error(e.mensaje)
    st.stop()

unidad = FRECUENCIA[plan["frecuencia"]]
colores = colores_por_id([o["id"] for o in objetivos])


# ---------------- Capacidad ----------------
def guardar_capacidad(capacidad: int | None, frecuencia: str) -> None:
    datos = {"capacidad": capacidad, "frecuencia": frecuencia}
    try:
        if compartido:
            api.patch(f"/api/espacios/{espacio['id']}", datos)
        else:
            api.patch("/api/yo", datos)
    except api.ErrorAPI as e:
        st.error(e.mensaje)
    else:
        avisar("Capacidad guardada: el plan se recalculó")
        st.rerun()


with st.container(border=True):
    quien = "el grupo puede" if compartido else "puedes"
    st.markdown(f"**¿Cuánto {quien} apartar?**")
    puede_editar = not compartido or espacio["rol"] == "dueno"
    c1, c2, c3, c4 = st.columns([1.4, 1, 1, 1], vertical_alignment="bottom")
    frecuencia = c2.selectbox("Cada", ["mensual", "semanal"], index=["mensual", "semanal"].index(plan["frecuencia"]),
                              format_func=FRECUENCIA.get, disabled=not puede_editar)
    sin_definir = c3.checkbox("Aún no lo sé", value=plan["capacidad"] is None, disabled=not puede_editar)
    capacidad = c1.number_input("Monto", min_value=0, step=10000, value=plan["capacidad"] or 0,
                                disabled=sin_definir or not puede_editar)
    if c4.button("Guardar", type="primary", width="stretch", disabled=not puede_editar):
        guardar_capacidad(None if sin_definir else int(capacidad), frecuencia)
    if compartido and not puede_editar:
        st.caption("Solo el dueño del espacio cambia la capacidad del grupo.")

if not objetivos:
    st.info("Crea un propósito para ver tu plan.", icon="🎯")
    st.stop()

# ---------------- Resumen ----------------
if plan["capacidad"] is None:
    st.info(f"Sin capacidad definida, el plan muestra lo que **haría falta**: "
            f"{dinero(plan['necesario_primer_periodo'])} este {unidad}.", icon="💡")
elif plan["alcanza"]:
    st.success(f"Tu capacidad alcanza para tener todo al día este {unidad}. 👏", icon="✅")
else:
    st.warning(f"Este {unidad} harían falta {dinero(plan['necesario_primer_periodo'])} y hay "
               f"{dinero(plan['capacidad'])}. Se reparte según la prioridad.", icon="⚖️")
if plan["llega_al_horizonte"]:
    st.error("Con esta capacidad hay propósitos que no se completan en 10 años.", icon="⛔")


def tabla_resumen(resumen: list[dict]) -> pd.DataFrame:
    filas = []
    for r in resumen:
        if r["cumple_plazo"] is True:
            estado = "✅ A tiempo"
        elif r["cumple_plazo"] is False:
            estado = f"⚠️ {r['dias_atraso']} días tarde" if r["fecha_estimada"] and r["dias_atraso"] else "⚠️ No cumple"
        else:
            estado = "Sin fecha"
        filas.append({
            "Prioridad": r["prioridad"], "Propósito": r["nombre"],
            "Lleva": dinero(r["saldo_actual"]), "Meta": dinero(r["monto_meta"]),
            "Fecha límite": fecha_corta(r["fecha_limite"]),
            "Se completa": fecha_corta(r["fecha_estimada"]) if r["fecha_estimada"] else "No alcanza",
            "Estado": estado,
        })
    return pd.DataFrame(filas)


st.subheader("¿Cuándo se completa cada uno?")
st.dataframe(tabla_resumen(plan["resumen"]), hide_index=True)

# ---------------- Gráfico período a período ----------------
periodos = plan["periodos"]
if periodos:
    st.subheader(f"Cuánto apartar cada {unidad}")
    nombres = {o["id"]: o["nombre"] for o in objetivos}
    etiquetas = [fecha_corta(p["inicio"]) for p in periodos]
    fig = go.Figure()
    for o in sorted(objetivos, key=lambda o: o["prioridad"]):
        montos = [next((a["asignado"] for a in p["asignaciones"] if a["id"] == o["id"]), 0) for p in periodos]
        if any(montos):
            fig.add_bar(x=etiquetas, y=montos, name=nombres[o["id"]], marker_color=colores[o["id"]],
                        marker_line=dict(color="#ffffff", width=2),
                        hovertemplate="%{x}<br>" + nombres[o["id"]] + ": $%{y:,.0f}<extra></extra>")
    if plan["capacidad"]:
        fig.add_hline(y=plan["capacidad"], line=dict(color=TINTA_2, width=1, dash="dot"),
                      annotation_text=f"capacidad {dinero(plan['capacidad'])}",
                      annotation_font_color=TINTA_2, annotation_position="top left")
    fig.update_layout(barmode="stack")
    grafico(estilo(fig, alto=380))

    if compartido and plan["integrantes"] > 1:
        st.caption(f"👥 Partes iguales entre {plan['integrantes']}: este {unidad} a cada uno le tocan "
                   f"**{dinero(periodos[0]['por_persona'])}**.")

    with st.expander("Ver la tabla completa, período por período"):
        con_plazo = {o["id"] for o in objetivos if o["tipo"] == "pago" or o["fecha_limite"] or o["aporte_periodo"]}
        filas = []
        for p in periodos:
            fila = {"Desde": fecha_corta(p["inicio"])}
            for a in p["asignaciones"]:
                atrasado = a["asignado"] < a["pedido"] and a["id"] in con_plazo
                fila[a["nombre"]] = dinero(a["asignado"]) + (" ⚠️" if atrasado else "")
            fila["Sobra"] = dinero(p["sobrante"]) if p["sobrante"] is not None else "—"
            if compartido and plan["integrantes"] > 1:
                fila["Por persona"] = dinero(p["por_persona"])
            fila["Avisos"] = " · ".join(p["avisos"])
            filas.append(fila)
        st.dataframe(pd.DataFrame(filas).fillna("—"), hide_index=True)
        st.caption(f"⚠️ = recibió menos de lo que necesitaba para ir al día. El primer {unidad} "
                   f"cuenta desde el {'día 1' if plan['frecuencia'] == 'mensual' else 'lunes'} "
                   "e incluye lo que ya aportaste.")

# ---------------- Simulador ----------------
st.divider()
st.subheader("🧪 Simulador: ¿y si…?")
st.caption("Prueba otra capacidad, otro orden o quitar un propósito. **No se guarda nada.**")

with st.form("simulador"):
    c1, c2 = st.columns(2)
    sim_capacidad = c1.number_input(f"Capacidad por {unidad}", min_value=0, step=10000,
                                    value=plan["capacidad"] or plan["necesario_primer_periodo"])
    sim_frecuencia = c2.selectbox("Frecuencia", ["mensual", "semanal"],
                                  index=["mensual", "semanal"].index(plan["frecuencia"]), format_func=FRECUENCIA.get)
    editor = pd.DataFrame([{
        "id": o["id"], "Incluir": True, "Prioridad": o["prioridad"], "Propósito": o["nombre"],
        "Fecha límite": date.fromisoformat(o["fecha_limite"]) if o["fecha_limite"] else None,
        "tipo": o["tipo"],
    } for o in objetivos])
    editado = st.data_editor(
        editor, hide_index=True, disabled=["Propósito"], column_order=["Incluir", "Prioridad", "Propósito", "Fecha límite"],
        column_config={
            "Prioridad": st.column_config.NumberColumn(min_value=1, step=1, help="1 = lo más importante"),
            "Fecha límite": st.column_config.DateColumn(format="DD/MM/YYYY",
                                                        help="Solo en ahorros (la de un pago sale de sus cuotas)"),
        },
    )
    simular = st.form_submit_button("Simular", type="primary")

if simular:
    incluidos = editado[editado["Incluir"]]
    orden = [int(i) for i in editado.sort_values(["Prioridad", "id"])["id"]]
    datos = {"capacidad": int(sim_capacidad), "frecuencia": sim_frecuencia, "orden": orden,
             "excluir": [int(i) for i in editado[~editado["Incluir"]]["id"]]}
    fechas = {}
    for _, fila in incluidos.iterrows():
        original = next(o for o in objetivos if o["id"] == fila["id"])
        nueva = fila["Fecha límite"]
        nueva = None if pd.isna(nueva) else pd.Timestamp(nueva).date().isoformat()
        if original["tipo"] == "ahorro" and nueva != original["fecha_limite"]:
            fechas[str(int(fila["id"]))] = nueva
    if fechas:
        datos["fechas_limite"] = fechas

    try:
        simulado = api.post(f"/api/espacios/{espacio['id']}/plan/simular", datos)
    except api.ErrorAPI as e:
        st.error(e.mensaje)
    else:
        antes = {r["id"]: r for r in plan["resumen"]}
        filas = []
        for r in simulado["resumen"]:
            a = antes.get(r["id"], {})
            filas.append({
                "Propósito": r["nombre"], "Prioridad": r["prioridad"],
                "Hoy: se completa": fecha_corta(a.get("fecha_estimada")) if a.get("fecha_estimada") else "No alcanza",
                "Simulado: se completa": fecha_corta(r["fecha_estimada"]) if r["fecha_estimada"] else "No alcanza",
                "Simulado: estado": {True: "✅ A tiempo", False: "⚠️ No cumple", None: "Sin fecha"}[r["cumple_plazo"]],
            })
        st.dataframe(pd.DataFrame(filas), hide_index=True)
        primero = simulado["periodos"][0] if simulado["periodos"] else None
        if primero:
            st.caption(f"En el primer {unidad} se apartarían {dinero(primero['total_asignado'])}"
                       + (f" y sobrarían {dinero(primero['sobrante'])}." if primero["sobrante"] else "."))
        st.caption("Para aplicar un orden, cámbialo en Propósitos. Para aplicar la capacidad, guárdala arriba.")
