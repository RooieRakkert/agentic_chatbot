"""Admin page (P6.E.4): the hand-off queue for curators, ingestion runs for admins.
The API checks the role on every call; this page only shows what it returns."""

import streamlit as st
from client import api

st.set_page_config(page_title="Admin", page_icon="🛠")
st.title("Admin")

st.header("Hand-off requests")
status = st.radio("Status", ["open", "closed"], horizontal=True)
try:
    requests = api("GET", "/api/v1/admin/review-requests", params={"status": status})
except RuntimeError as exc:
    st.warning(f"Not available: {exc}")
    requests = []
if not requests:
    st.caption("None.")
for request in requests:
    with st.container(border=True):
        st.caption(f"{request['created_at'][:16]} · {request['domain_id']} · {request['user_id']}")
        st.text(request["question"])
        if request["status"] == "open" and st.button("Mark as handled", key=request["id"]):
            api("POST", f"/api/v1/admin/review-requests/{request['id']}/close")
            st.rerun()

st.header("Ingestion runs")
try:
    runs = api("GET", "/api/v1/admin/ingestion-runs")
except RuntimeError as exc:
    st.warning(f"Not available: {exc}")
    runs = []
st.dataframe(
    [
        {
            "started": run["started_at"][:16],
            "domain": run["domain_id"],
            "status": run["status"],
            "parser": run["parser_version"],
            "chunks": run["stats"].get("chunk_count"),
            "error": run["error"],
        }
        for run in runs
    ],
    hide_index=True,
)
st.caption(
    "Corpus releases: `kp release list --domain <id>`. Evaluation reports: `data/evals/<domain>/`."
)
