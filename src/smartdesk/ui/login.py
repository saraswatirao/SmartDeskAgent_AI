"""Local sign-in screen. Raw passwords are never retained after a form submission."""

from collections.abc import Iterator
from contextlib import contextmanager

import streamlit as st

from smartdesk.app.service import ApplicationService
from smartdesk.auth import AccountStore, Identity
from smartdesk.ui import components as ui


@contextmanager
def authenticated_request(
    service: ApplicationService, store: AccountStore, token: str
) -> Iterator[None]:
    """Re-establish identity for fragment reruns, which do not execute the page entry point."""
    identity = store.resolve(token)
    if identity is None:
        raise PermissionError("Your sign-in session has expired. Please sign in again.")
    with service.authenticated(identity):
        yield


def clear_ui() -> None:
    for key in list(st.session_state):
        if key != "smartdesk_service":
            del st.session_state[key]


def sign_in(store: AccountStore) -> Identity | None:
    token = st.session_state.get("sd-auth-token")
    identity = store.resolve(token) if token else None
    if identity:
        return identity
    if token:
        clear_ui()
    with st.container(key="sd-login-brand"):
        st.html(ui.brand())
    with st.container(key="sd-login", border=True):
        st.markdown("# Sign in to SmartDesk")
        st.write("Access IT and HR support.")
        with st.form("sd-login-form", clear_on_submit=True, border=False):
            email = st.text_input("Email", placeholder="Enter your email address")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
        if submitted:
            token = store.login(email, password)
            if token:
                clear_ui()
                st.session_state["sd-auth-token"] = token
                st.rerun()
            st.error(
                "Sign-in failed. Check your email and password, or try again in a few minutes."
            )
        st.caption("Use your assigned account.")
        if not store.has_users():
            st.info(
                "No accounts have been created yet. Ask the administrator to create an account."
            )
    return None
