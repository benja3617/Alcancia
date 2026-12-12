"""Mi cuenta: cada cuánto recibo mi dinero, cuánto puedo apartar, y cerrar sesión."""

import streamlit as st

from frontend import api
from frontend.comun import FRECUENCIA, avisar, dinero


def mostrar() -> None:
    try:
        yo = api.get("/api/yo")
    except api.ErrorAPI as e:
        st.error(e.mensaje)
        return

    st.markdown(f"**{yo['nombre']}** · {yo['email']}")

    with st.form("preferencias"):
        st.markdown("**¿Cómo planificas tu espacio personal?**")
        frecuencia = st.radio("Recibo mi dinero", ["mensual", "semanal"], horizontal=True,
                              index=["mensual", "semanal"].index(yo["frecuencia"]),
                              format_func=lambda f: f"cada {FRECUENCIA[f]}")
        sin_definir = st.checkbox("Todavía no sé cuánto puedo apartar", value=yo["capacidad"] is None)
        capacidad = st.number_input("Puedo apartar por período", min_value=0, step=10000,
                                    value=yo["capacidad"] or 0,
                                    help="Lo que te queda después de tus gastos fijos. "
                                         "Si no lo sabes, el plan te dirá cuánto haría falta.")
        if st.form_submit_button("Guardar", type="primary"):
            try:
                api.patch("/api/yo", {"frecuencia": frecuencia,
                                      "capacidad": None if sin_definir else int(capacidad)})
            except api.ErrorAPI as e:
                st.error(e.mensaje)
            else:
                texto = "sin definir" if sin_definir else f"{dinero(int(capacidad))} por {FRECUENCIA[frecuencia]}"
                avisar(f"Guardado: {texto}")
                st.rerun()

    st.divider()
    if st.button("🚪 Cerrar sesión"):
        try:
            api.post("/api/logout")
        except api.ErrorAPI:
            pass  # aunque falle, en este navegador se cierra igual
        st.session_state.clear()
        st.rerun()
