"""Cuenta: tus datos, cada cuánto recibes tu dinero, cuánto puedes apartar y cerrar sesión."""

import streamlit as st

from frontend.secciones import perfil

st.title("⚙️ Cuenta")
perfil.mostrar()
