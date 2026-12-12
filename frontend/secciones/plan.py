"""Piezas del plan que se muestran en Inicio: la capacidad, el detalle mes a mes y el simulador."""

from datetime import date

import pandas as pd
import streamlit as st

from frontend import api
from frontend.comun import FRECUENCIA, avisar, dinero, fecha_corta


# ---------------- Capacidad ----------------
def capacidad(espacio: dict, plan: dict) -> None:
    """Cuánto se puede apartar por período: la persona (espacio propio) o el grupo (compartido)."""
    compartido = espacio["tipo"] == "compartido"
    puede_editar = not compartido or espacio["rol"] == "dueno"
    quien = "el grupo puede" if compartido else "puedes"
    st.markdown(f"**¿Cuánto {quien} apartar?**")
    frecuencia = st.selectbox("Cada", ["mensual", "semanal"], index=["mensual", "semanal"].index(plan["frecuencia"]),
                              format_func=FRECUENCIA.get, disabled=not puede_editar)
    sin_definir = st.checkbox("Aún no lo sé", value=plan["capacidad"] is None, disabled=not puede_editar)
    monto = st.number_input("Monto", min_value=0, step=10000, value=plan["capacidad"] or 0,
                            disabled=sin_definir or not puede_editar)
    if st.button("Guardar", width="stretch", disabled=not puede_editar):
        datos = {"capacidad": None if sin_definir else int(monto), "frecuencia": frecuencia}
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
    if compartido and not puede_editar:
        st.caption("Solo el dueño del espacio cambia la capacidad del grupo.")


# ---------------- Mes a mes ----------------
def mes_a_mes(espacio: dict, plan: dict, objetivos: list[dict]) -> None:
    """La tabla período por período (lo que antes era el gráfico de barras)."""
    compartido = espacio["tipo"] == "compartido" and plan["integrantes"] > 1
    unidad = FRECUENCIA[plan["frecuencia"]]
    con_plazo = {o["id"] for o in objetivos if o["tipo"] == "pago" or o["fecha_limite"] or o["aporte_periodo"]}
    filas = []
    for p in plan["periodos"]:
        fila = {"Desde": fecha_corta(p["inicio"])}
        for a in p["asignaciones"]:
            atrasado = a["asignado"] < a["pedido"] and a["id"] in con_plazo
            fila[a["nombre"]] = dinero(a["asignado"]) + (" ⚠️" if atrasado else "")
        fila["Total"] = dinero(p["total_asignado"])
        fila["Sobra"] = dinero(p["sobrante"]) if p["sobrante"] is not None else "—"
        if compartido:
            fila["Por persona"] = dinero(p["por_persona"])
        filas.append(fila)
    st.dataframe(pd.DataFrame(filas).fillna("—"), hide_index=True)
    st.caption(f"⚠️ = recibió menos de lo que necesitaba para ir al día. El primer {unidad} "
               f"cuenta desde el {'día 1' if plan['frecuencia'] == 'mensual' else 'lunes'} "
               "e incluye lo que ya aportaste.")


# ---------------- Simulador ----------------
def simulador(espacio: dict, plan: dict, objetivos: list[dict]) -> None:
    """"¿Y si…?": otra capacidad, otro orden, otras fechas o sin algún propósito. No guarda nada."""
    unidad = FRECUENCIA[plan["frecuencia"]]
    st.caption("Prueba otra capacidad, otro orden o quitar un propósito. **No se guarda nada.**")
    with st.form("simulador"):
        c1, c2 = st.columns(2)
        sim_capacidad = c1.number_input(f"Capacidad por {unidad}", min_value=0, step=10000,
                                        value=plan["capacidad"] or plan["necesario_primer_periodo"])
        sim_frecuencia = c2.selectbox("Frecuencia", ["mensual", "semanal"],
                                      index=["mensual", "semanal"].index(plan["frecuencia"]),
                                      format_func=FRECUENCIA.get)
        editor = pd.DataFrame([{
            "id": o["id"], "Incluir": True, "Prioridad": o["prioridad"], "Propósito": o["nombre"],
            "Fecha límite": date.fromisoformat(o["fecha_limite"]) if o["fecha_limite"] else None,
            "tipo": o["tipo"],
        } for o in objetivos])
        editado = st.data_editor(
            editor, hide_index=True, disabled=["Propósito"],
            column_order=["Incluir", "Prioridad", "Propósito", "Fecha límite"],
            column_config={
                "Prioridad": st.column_config.NumberColumn(min_value=1, step=1, help="1 = lo más importante"),
                "Fecha límite": st.column_config.DateColumn(
                    format="DD/MM/YYYY", help="Solo en ahorros (la de un pago sale de sus cuotas)"),
            },
        )
        simular = st.form_submit_button("Simular", type="primary")

    if not simular:
        return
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
        return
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
