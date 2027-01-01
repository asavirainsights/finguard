"""FinGuard dashboard. Start with: python -m finguard dashboard"""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

st.set_page_config(page_title="FinGuard", page_icon=":material/shield:", layout="wide")
VIEWS = Path(__file__).resolve().parent / "views"
pages = [
    st.Page(VIEWS / "overview.py", title="Executive overview", icon=":material/dashboard:", default=True),
    st.Page(VIEWS / "fraud.py", title="Fraud analytics", icon=":material/monitoring:"),
    st.Page(VIEWS / "transactions.py", title="Transaction monitoring", icon=":material/search:"),
    st.Page(VIEWS / "models.py", title="Machine learning", icon=":material/model_training:"),
    st.Page(VIEWS / "engineering.py", title="Data engineering", icon=":material/account_tree:"),
    st.Page(VIEWS / "performance.py", title="Performance", icon=":material/speed:"),
]
ASSETS = Path(__file__).resolve().parent / "assets"
st.logo(str(ASSETS / "logo.svg"), size="large", icon_image=str(ASSETS / "icon.svg"))   # the icon is used when the sidebar is closed
navigation = st.navigation(pages)
with st.sidebar:
    st.caption("All transactions are simulated: PaySim, BankSim and a generated bank. No real customers.")
navigation.run()
