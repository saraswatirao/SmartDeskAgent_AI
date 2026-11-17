"""Discover navigation and a read-only browser of approved knowledge documents."""

from pathlib import Path

import streamlit as st

from smartdesk.app.service import ApplicationService
from smartdesk.kb.documents import KBValidationError, load_documents
from smartdesk.ui.activity_monitor import activity_monitor
from smartdesk.ui.answer_quality import answer_quality
from smartdesk.ui.retrieval_checks import retrieval_checks
from smartdesk.ui.routing_checks import routing_checks
from smartdesk.ui.session_info import session_info

ARCHITECTURE_IMAGE = (
    Path(__file__).resolve().parents[3] / "docs/architecture/smartdesk-architecture.png"
)


def process_flow() -> None:
    with st.container(border=True):
        st.subheader("Your journey with SmartDesk")
        st.write("Get help first. Create a ticket only when needed, after you confirm.")
        st.html("""
        <div class="sd-journey" aria-label="SmartDesk employee journey">
          <div class="sd-journey-start">
            <div class="sd-journey-step"><span>1</span>Ask a question</div>
            <div class="sd-journey-arrow" aria-hidden="true">→</div>
            <div class="sd-journey-step"><span>2</span>Get an answer with sources</div>
          </div>
          <div class="sd-journey-optional">
            <div class="sd-journey-condition">↓ If you still need support</div>
            <div class="sd-journey-support">
              <div class="sd-journey-step"><span>3</span>Review or edit a ticket draft</div>
              <div class="sd-journey-arrow" aria-hidden="true">→</div>
              <div class="sd-journey-step"><span>4</span>Confirm ticket creation</div>
              <div class="sd-journey-arrow" aria-hidden="true">→</div>
              <div class="sd-journey-step"><span>5</span>Track it in My tickets</div>
            </div>
          </div>
        </div>
        """)


def architecture_diagram() -> None:
    with st.container(border=True):
        st.subheader("System architecture")
        st.write("The components and services behind SmartDesk.")
        if ARCHITECTURE_IMAGE.is_file():
            st.image(str(ARCHITECTURE_IMAGE), width="stretch")
        else:
            st.info("The architecture diagram is currently unavailable.")


def knowledge_base(root: Path) -> None:
    st.subheader("Knowledge Base")
    st.write("Browse the documents behind SmartDesk answers.")
    try:
        documents = load_documents(root)
    except (KBValidationError, OSError):
        st.error("The knowledge documents couldn't be loaded. Please try again later.")
        return
    selected = st.session_state.get("sd-kb-document")
    document = next((d for d in documents if d.metadata.document_id == selected), None)
    if document is not None:
        if st.button("Back to documents", key="sd-kb-back", icon=":material/arrow_back:"):
            st.session_state.pop("sd-kb-document", None)
            st.rerun()
        with st.container(border=True, height=560):
            st.subheader(document.metadata.title)
            st.caption(f"{document.metadata.domain} · {document.metadata.document_id}")
            if document.purpose.strip():
                st.markdown(document.purpose)
            for section in document.sections:
                if section.faq_entries:
                    entries = [(q, a) for q, a in section.faq_entries if a.strip()]
                    if entries:
                        st.markdown(f"## {section.heading}")
                        for question, answer in entries:
                            st.markdown(f"### {question}")
                            st.markdown(answer)
                elif section.body.strip():
                    st.markdown(f"## {section.heading}")
                    st.markdown(section.body)
        return
    if not documents:
        st.info("No approved knowledge documents are available yet.")
        return
    for domain in ("IT Support", "HR Policies", "Onboarding", "Payroll & Compensation"):
        with st.expander(domain, expanded=domain == "IT Support"):
            group = [d for d in documents if d.metadata.domain == domain]
            if not group:
                st.caption("No approved documents in this category yet.")
            for item in group:
                with st.container(horizontal=True, vertical_alignment="center"):
                    with st.container():
                        st.markdown(f"**{item.metadata.title}**")
                        st.caption(f"{item.metadata.document_id} · {item.metadata.domain}")
                    if st.button("View", key=f"sd-kb-view-{item.metadata.document_id}"):
                        st.session_state["sd-kb-document"] = item.metadata.document_id
                        st.rerun()


def discover_page(root: Path, service: ApplicationService, session_id: str) -> None:
    st.title("Discover SmartDesk")
    how, session, activity, quality = st.tabs(
        ["How It Works", "Your Session", "Activity Monitor", "Quality Checks"]
    )
    with how, st.container(key="sd-how-subtabs"):
        flow, architecture, kb = st.tabs(["Process Flow", "Architecture", "Knowledge Base"])
        with flow:
            process_flow()
        with architecture:
            architecture_diagram()
        with kb:
            knowledge_base(root)
    with session:
        session_info(service, session_id)
    with activity:
        activity_monitor(session_id)
    with quality, st.container(key="sd-quality-subtabs"):
        routing, answers, retrieval = st.tabs(["Routing", "Answer Quality", "Retrieval"])
        with routing:
            routing_checks(service.session_view(session_id).email or f"local:{session_id}")
        with answers:
            answer_quality(service, session_id)
        with retrieval:
            retrieval_checks(service, session_id)
