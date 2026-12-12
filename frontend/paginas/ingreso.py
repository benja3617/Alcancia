"""Ingresar o crear una cuenta."""

import streamlit as st

from frontend import api
from frontend.comun import avisar

_, centro, _ = st.columns([1, 1.3, 1])
with centro:
    st.title("🐷 Alcancía")
    st.caption("Decide para qué ahorras, en qué orden, y el plan te dice cuánto apartar cada mes.")

    ingresar, crear = st.tabs(["Ingresar", "Crear cuenta"])

    with ingresar, st.form("ingresar"):
        email = st.text_input("Email")
        password = st.text_input("Contraseña", type="password")
        if st.form_submit_button("Ingresar", type="primary", width="stretch"):
            try:
                respuesta = api.post("/api/login", {"email": email, "password": password})
            except api.ErrorAPI as e:
                st.error(e.mensaje)
            else:
                st.session_state["token"] = respuesta["token"]
                st.session_state["usuario"] = respuesta["usuario"]
                avisar(f"¡Hola, {respuesta['usuario']['nombre']}!")
                st.rerun()

    with crear, st.form("crear"):
        nombre = st.text_input("Tu nombre")
        email_nuevo = st.text_input("Email ", help="Con este email otras personas te pueden "
                                                  "agregar a un espacio compartido.")
        clave = st.text_input("Contraseña ", type="password", help="Mínimo 8 caracteres.")
        clave2 = st.text_input("Repite la contraseña", type="password")
        if st.form_submit_button("Crear cuenta", type="primary", width="stretch"):
            if clave != clave2:
                st.error("Las contraseñas no coinciden")
            else:
                try:
                    api.post("/api/registro", {"nombre": nombre, "email": email_nuevo, "password": clave})
                    respuesta = api.post("/api/login", {"email": email_nuevo, "password": clave})
                except api.ErrorAPI as e:
                    st.error(e.mensaje)
                else:
                    st.session_state["token"] = respuesta["token"]
                    st.session_state["usuario"] = respuesta["usuario"]
                    st.session_state["recien_registrado"] = True
                    avisar("Cuenta creada. ¡Bienvenido!")
                    st.rerun()
