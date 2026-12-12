"""Cuenta: tus datos y preferencias, y los espacios que compartes con otras personas."""

import streamlit as st

from frontend.secciones import espacios, perfil

st.title("⚙️ Cuenta")
pestana_perfil, pestana_espacios = st.tabs(["🙋 Mi cuenta", "👥 Espacios compartidos"])
with pestana_perfil:
    perfil.mostrar()
with pestana_espacios:
    espacios.mostrar()
