"""Espacios compartidos: ahorrar en grupo (pareja, familia, amigos, la casa)."""

import pandas as pd
import streamlit as st

from frontend import api
from frontend.comun import FRECUENCIA, avisar, dinero, espacio_actual, fecha_corta


def mostrar() -> None:
    st.caption("En un espacio compartido todos ven los mismos propósitos, aportan y ordenan las "
               "prioridades. El plan usa la capacidad **del grupo**.")

    actual = espacio_actual()


    def hacer(funcion, *args, mensaje: str, ir_a: int | None = None) -> None:
        try:
            funcion(*args)
        except api.ErrorAPI as e:
            st.error(e.mensaje)
        else:
            if ir_a is not None:
                st.session_state["espacio_id"] = ir_a
            avisar(mensaje)
            st.rerun()


    # ---------------- Crear ----------------
    with st.expander("➕ Crear un espacio compartido", expanded=actual["tipo"] == "individual"):
        with st.form("crear_espacio"):
            c1, c2, c3 = st.columns([2, 1.3, 1])
            nombre = c1.text_input("Nombre", placeholder="Casa, viaje con amigos, pareja…", max_chars=60)
            capacidad = c2.number_input("¿Cuánto aparta el grupo?", min_value=0, step=10000, value=0,
                                        help="Puedes dejarlo en 0 y definirlo después.")
            frecuencia = c3.selectbox("Cada", ["mensual", "semanal"], format_func=FRECUENCIA.get)
            if st.form_submit_button("Crear espacio", type="primary"):
                try:
                    nuevo = api.post("/api/espacios", {"nombre": nombre, "capacidad": int(capacidad) or None,
                                                       "frecuencia": frecuencia})
                except api.ErrorAPI as e:
                    st.error(e.mensaje)
                else:
                    st.session_state["espacio_id"] = nuevo["id"]
                    avisar(f"Espacio «{nuevo['nombre']}» creado. Ahora agrega integrantes.")
                    st.rerun()

    # ---------------- El espacio elegido ----------------
    try:
        espacio = api.get(f"/api/espacios/{actual['id']}")
    except api.ErrorAPI as e:
        st.error(e.mensaje)
        return

    st.subheader(f"{'👥' if espacio['tipo'] == 'compartido' else '🙋'} {espacio['nombre']}")
    if espacio["tipo"] == "individual":
        st.info("Este es tu espacio personal: solo tú lo ves. Para compartir, crea un espacio "
                "compartido arriba y elígelo en la barra lateral.", icon="🔒")
        return

    es_dueno = espacio["rol"] == "dueno"
    c1, c2 = st.columns([1.2, 1], gap="large")

    with c1:
        st.markdown("**Integrantes**")
        tabla = pd.DataFrame([{
            "Nombre": i["nombre"] + (" (tú)" if i["id"] == st.session_state["usuario"]["id"] else ""),
            "Rol": "👑 Dueño" if i["rol"] == "dueno" else "Integrante",
            "Desde": fecha_corta(i["unido_en"]),
        } for i in espacio["integrantes"]])
        st.dataframe(tabla, hide_index=True)

        if es_dueno:
            with st.form("agregar", clear_on_submit=True):
                email = st.text_input("Agregar por email", placeholder="persona@mail.cl",
                                      help="La persona debe tener cuenta en Alcancía.")
                if st.form_submit_button("Agregar integrante"):
                    hacer(api.post, f"/api/espacios/{espacio['id']}/miembros", {"email": email},
                          mensaje="Integrante agregado")
            otros = [i for i in espacio["integrantes"] if i["rol"] != "dueno"]
            if otros:
                quitar = st.selectbox("Sacar a un integrante", [i["id"] for i in otros],
                                      format_func=lambda i: next(x["nombre"] for x in otros if x["id"] == i))
                if st.button("Sacar del espacio", help="Sus aportes pasados se quedan en el grupo."):
                    hacer(api.delete, f"/api/espacios/{espacio['id']}/miembros/{quitar}",
                          mensaje="Integrante removido")

    with c2:
        st.markdown("**Configuración**")
        st.caption(f"Capacidad del grupo: **{dinero(espacio['capacidad']) if espacio['capacidad'] is not None else 'sin definir'}** "
                   f"por {FRECUENCIA[espacio['frecuencia']]}. Se cambia en *Plan y simulador*.")
        if es_dueno:
            with st.form("renombrar"):
                nuevo_nombre = st.text_input("Nombre del espacio", value=espacio["nombre"], max_chars=60)
                if st.form_submit_button("Renombrar"):
                    hacer(api.patch, f"/api/espacios/{espacio['id']}", {"nombre": nuevo_nombre},
                          mensaje="Nombre actualizado")
        else:
            st.caption("Solo el dueño puede agregar personas o cambiar la configuración.")
            mi_id = st.session_state["usuario"]["id"]
            if st.button("🚪 Salir de este espacio"):
                hacer(api.delete, f"/api/espacios/{espacio['id']}/miembros/{mi_id}",
                      mensaje="Saliste del espacio", ir_a=None)
