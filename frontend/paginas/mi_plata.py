"""Mi plata: a dónde se va tu dinero (gastos fijos y deudas) y lo que estás juntando."""

import streamlit as st

from frontend.secciones import a_donde_va, gastos_fijos, propositos

st.title("💸 Mi plata")
st.caption("Todo lo que se lleva tu dinero en un solo lugar: lo que pagas fijo, lo que debes y lo que ahorras.")

pestana_resumen, pestana_propositos, pestana_fijos = st.tabs(
    ["📊 A dónde se va", "🎯 Ahorros y deudas", "🧾 Gastos fijos"])
with pestana_resumen:
    a_donde_va.mostrar()
with pestana_propositos:
    propositos.mostrar()
with pestana_fijos:
    gastos_fijos.mostrar()
