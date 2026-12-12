"""Análisis: estadísticas de lo ahorrado y presupuestos de cada propósito, en pestañas."""

import streamlit as st

from frontend.secciones import estadisticas, presupuestos

st.title("📊 Análisis")
pestana_estadisticas, pestana_presupuestos = st.tabs(["📈 Estadísticas", "🧾 Presupuestos"])
with pestana_estadisticas:
    estadisticas.mostrar()
with pestana_presupuestos:
    presupuestos.mostrar()
