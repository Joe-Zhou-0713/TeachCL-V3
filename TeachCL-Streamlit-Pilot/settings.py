"""Read deployment settings from the environment or Streamlit Secrets."""

import os

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError


def get_setting(name, default=""):
    value = os.environ.get(name)
    if value is not None:
        return value.strip()
    try:
        return str(st.secrets.get(name, default)).strip()
    except StreamlitSecretNotFoundError:
        return default
