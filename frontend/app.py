"""Chat UI (ADR-013). Talks only to the HTTP API; knows nothing about any domain.

Run: uv run streamlit run frontend/app.py
"""

import os
from typing import Any

import httpx
import streamlit as st

API_URL = os.environ.get("KP_API_URL", "http://localhost:8000")
# Development identity until Phase 6 brings real sign-in.
USER_ID = os.environ.get("KP_UI_USER_ID", "dev-user")

STATUS_NOTES = {
    "abstained": "No answer from the sources",
    "needs_clarification": "A question back: answer it below",
    "escalated": "Passed on to a person",
}


def headers() -> dict[str, str]:
    return {"X-User-Id": USER_ID, "X-User-Role": st.session_state.get("role", "user")}


def api(method: str, path: str, **kwargs: Any) -> Any:
    response = httpx.request(method, API_URL + path, headers=headers(), timeout=180, **kwargs)
    if response.is_error:
        try:
            error = response.json()["error"]
        except (ValueError, KeyError):
            error = {"code": "http_error", "message": response.text, "request_id": "?"}
        raise RuntimeError(
            f"{error['message']} (code {error['code']}, request {error['request_id']})"
        )
    return response.json() if response.content else None


@st.cache_data(ttl=60)
def load_domains() -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = api("GET", "/api/v1/domains")
    return result


def version_banner(domain: dict[str, Any]) -> None:
    if not domain["versions"]:
        st.warning("No documents are indexed for this domain yet.")
        return
    lines = []
    for v in domain["versions"]:
        until = v["valid_until"] or "open-ended"
        lines.append(
            f"**{v['document_title']}** ({v['version_label']}), valid {v['valid_from']} to {until}"
        )
    st.info("Indexed: " + "  \n".join(lines))


def path_text(section_path: list[dict[str, Any]]) -> str:
    return " › ".join(  # noqa: RUF001
        " ".join(p for p in (ref["display_name"], ref["label"], ref["title"]) if p)
        for ref in section_path
    )


def show_citations(message: dict[str, Any]) -> None:
    for number, citation in enumerate(message.get("citations", []), start=1):
        page = f", p. {citation['page_start']}" if citation["page_start"] else ""
        with st.expander(f"[{number}] {path_text(citation['section_path'])}"):
            st.caption(f"{citation['document_title']} ({citation['version_label']}){page}")
            st.markdown(f"> {citation['supporting_text']}")
            st.markdown(f"[Open the original]({citation['source_url']})")
            section_id = citation.get("section_id")
            key = f"section-{message.get('id')}-{number}"
            if section_id and st.button("Show the whole section", key=key):
                try:
                    section = api(
                        "GET", f"/api/v1/domains/{message['domain_id']}/sections/{section_id}"
                    )
                    st.text(section["text"])
                except RuntimeError as exc:
                    st.warning(f"Could not load the section: {exc}")


def show_trace(message: dict[str, Any]) -> None:
    """How the answer came about: version, steps and (for curators) the passages used."""
    facts = []
    if message.get("version_label"):
        facts.append(f"Based on version {message['version_label']}")
    if message.get("effective_date"):
        facts.append(f"for {message['effective_date']}")
    if facts:
        st.caption(" ".join(facts))
    if message.get("workflow"):
        with st.expander("How this answer was made"):
            st.markdown(" → ".join(f"`{step}`" for step in message["workflow"]))
    if message.get("evidence"):
        with st.expander(f"Passages shown to the model ({len(message['evidence'])})"):
            for item in message["evidence"]:
                st.markdown(
                    f"**{item['label']}** {path_text(item['section_path'])}, "
                    f"score {item['score']:.2f}"
                )
                st.text(item["text"])


def show_answer(message: dict[str, Any]) -> None:
    note = STATUS_NOTES.get(message.get("status") or "")
    if note:
        st.caption(note)
    st.markdown(message["content"])
    if message.get("status") == "abstained" and message.get("abstention_reason"):
        st.caption(f"Why: {message['abstention_reason']}")
    show_citations(message)
    show_trace(message)
    message_id = message.get("id")
    if message_id and message.get("status") == "answered":
        up, down, _ = st.columns([1, 1, 10])
        for column, rating, label in ((up, 1, "👍"), (down, -1, "👎")):
            if column.button(label, key=f"{message_id}{rating}"):
                try:
                    api(
                        "POST",
                        "/api/v1/feedback",
                        json={"message_id": message_id, "rating": rating},
                    )
                    st.toast("Thanks for the feedback.")
                except RuntimeError as exc:
                    st.toast(f"Feedback not saved: {exc}")


def main() -> None:
    st.set_page_config(page_title="Knowledge assistant", page_icon="📄")
    try:
        domains = load_domains()
    except (RuntimeError, httpx.HTTPError) as exc:
        st.error(f"The API is not reachable at {API_URL}: {exc}")
        st.stop()
    if not domains:
        st.error("No domains are configured.")
        st.stop()

    # Test fixtures (ids starting with "_") go last.
    by_name = {d["name"]: d for d in sorted(domains, key=lambda d: d["id"].startswith("_"))}
    domain = by_name[st.sidebar.selectbox("Domain", list(by_name))]
    detail = st.sidebar.radio("Answer length", ["brief", "standard", "detailed"], index=1)
    st.session_state.role = st.sidebar.radio(
        "Role (development)", ["user", "curator"], help="Curators see the passages used."
    )
    if st.session_state.get("domain_id") != domain["id"]:
        st.session_state.update(domain_id=domain["id"], conversation_id=None, messages=[])

    st.title(domain["name"])
    version_banner(domain)
    st.caption(domain["disclaimer"])

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            if message["role"] == "assistant":
                show_answer(message)
            else:
                st.markdown(message["content"])

    question = st.chat_input("Ask a question")
    if not question:
        return
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"), st.spinner("Searching the sources..."):
        try:
            reply = api(
                "POST",
                "/api/v1/chat",
                json={
                    "domain_id": domain["id"],
                    "message": question,
                    "conversation_id": st.session_state.conversation_id,
                    "response_detail": detail,
                },
            )
        except (RuntimeError, httpx.HTTPError) as exc:
            st.error(f"Something went wrong: {exc}")
            st.session_state.messages.pop()
            return
    st.session_state.conversation_id = reply["conversation_id"]
    st.session_state.messages.append(
        {
            "role": "assistant",
            "id": reply["message_id"],
            "domain_id": domain["id"],
            "content": reply["answer"] or reply["clarification_question"] or "",
            **{
                key: reply.get(key)
                for key in (
                    "status",
                    "citations",
                    "abstention_reason",
                    "version_label",
                    "effective_date",
                    "workflow",
                    "evidence",
                )
            },
        }
    )
    st.rerun()


main()
