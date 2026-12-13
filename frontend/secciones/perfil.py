"""Mi cuenta: sueldo, qué % va a metas, cada cuánto planifico, y cerrar sesión."""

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
        st.markdown("**¿Cuánto te entra y cuánto quieres apartar?**")
        tiene_sueldo = st.toggle("Tengo un sueldo fijo", value=yo["sueldo"] is not None)
        sueldo = st.number_input("Sueldo líquido mensual", min_value=0, step=10000, value=yo["sueldo"] or 0,
                                 help="Lo que te llega a la cuenta. Si no tienes sueldo fijo, la app usa el "
                                      "promedio de lo que registras con «💵 Me entró plata».")
        porcentaje = st.slider("De lo que te queda después de tus gastos fijos, ¿qué % va a metas y cuotas?",
                               min_value=0, max_value=100, value=yo["porcentaje_ahorro"], step=5, format="%d%%",
                               help="El resto es para el día a día (comida, micro, salidas). "
                                    "Tus cuotas salen de este %: si es muy bajo, el plan te avisa.")
        frecuencia = st.radio("Planifico mis metas", ["mensual", "semanal"], horizontal=True,
                              index=["mensual", "semanal"].index(yo["frecuencia"]),
                              format_func=lambda f: f"cada {FRECUENCIA[f]}")
        if st.form_submit_button("Guardar", type="primary"):
            if tiene_sueldo and not sueldo:
                st.error("Escribe tu sueldo, o desactiva «Tengo un sueldo fijo».")
            else:
                try:
                    api.patch("/api/yo", {"frecuencia": frecuencia, "porcentaje_ahorro": int(porcentaje),
                                          "sueldo": int(sueldo) if tiene_sueldo else None})
                except api.ErrorAPI as e:
                    st.error(e.mensaje)
                else:
                    texto = f"sueldo {dinero(int(sueldo))}" if tiene_sueldo else "sin sueldo fijo"
                    avisar(f"Guardado: {texto}, {porcentaje}% a metas y cuotas")
                    st.rerun()

    st.divider()
    if st.button("🚪 Cerrar sesión"):
        try:
            api.post("/api/logout")
        except api.ErrorAPI:
            pass  # aunque falle, en este navegador se cierra igual
        st.session_state.clear()
        st.rerun()
