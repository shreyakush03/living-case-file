"""Matter inbox: what arrived, what it changes, and what needs approval."""
from __future__ import annotations

import streamlit as st

from evals.memory_eval import deliver
from lcf.config import Settings
from lcf.llm import LLMError, make_client
from lcf.watch import ASSERTIONS, FLAGS, QUESTIONS, Watch
from lcf.tools import MATTER_TOOLS, Tools

MATTER = "A"
UPDATES = (  # the supplied documents that arrive after the matter opens, in story order
    ("Horizon's corrected reply and the meeting", [("matter-a-response", "v2"),
                                                   ("matter-a-meeting", "v2")]),
    ("Court notice and two client messages", [("matter-a-court-notice", "v1"),
                                              ("matter-a-informal-date", "v1"),
                                              ("matter-a-bank-update", "v1")]),
    ("Amended court notice", [("matter-a-court-notice", "v2")]),
)


def inbox_screen(store, actor, names: dict, today: str) -> None:
    watch = Watch(store, actor, MATTER, None, names=names)
    on_file = [f"{d['doc_id']}:{d['version']}" for d in store.documents(actor)
               if d["matter"] == MATTER]
    unread = [s for s in on_file if store.get_value(f"read:{MATTER}:{s}") is None]
    read_before = len(unread) < len(on_file)

    waiting = next((u for u in UPDATES if not store.document(*u[1][-1])), None)
    if waiting and st.button(f"Deliver the next update: {waiting[0]}"):
        deliver(store, waiting[1])
        st.rerun()

    if unread:
        st.write("Not yet reviewed: " + ", ".join(unread))
        label = "Review these" if read_before else "Read what is already on file"
        if st.button(f"{label} ({Settings.from_env().model})", type="primary"):
            try:
                with st.spinner("Reading the documents"):
                    watch.client = make_client(Settings.from_env())
                    if read_before:
                        st.session_state["review"] = watch.review(unread, today)
                    else:
                        watch.baseline(unread)
                st.rerun()
            except LLMError as error:
                st.error(str(error))
    else:
        st.caption("Everything on file has been reviewed.")

    if last := st.session_state.get("review"):
        st.subheader("Last review")
        rows = [{"Change": c["kind"], "Subject": c["subject"],
                 "Was": c.get("before", {}).get("value", ""), "Now says": c["after"]["value"],
                 "Source": c["after"]["document"], "Quotation": c["after"]["quote"]}
                for c in last["changes"]]
        if rows:
            st.dataframe(rows, hide_index=True)
            if any(c["kind"] == "disputes" for c in last["changes"]):
                st.info("A disputed value changes nothing until a stronger source confirms it.")
        else:
            st.write("Nothing new in these documents.")

    if flags := store.records(FLAGS, actor):
        st.subheader("Work affected")
        st.dataframe([{"Item": k, "Why": r["value"]["because"]} for k, r in flags.items()],
                     hide_index=True)
    if questions := store.records(QUESTIONS, actor):
        st.subheader("Questions for the team")
        for record in questions.values():
            st.text(record["value"]["question"])

    st.subheader("Proposals")
    proposals = watch.proposals()
    done = {entry["action_id"] for entry in store.ledger()}
    if not proposals:
        st.caption("Nothing proposed yet.")
    for proposal in reversed(proposals):
        number = proposal["proposal_id"]
        note = store.get_value(f"note:{number}", {})
        with st.container(border=True):
            st.write(f"**{proposal['operation'].replace('_', ' ').capitalize()}**")
            st.json(proposal["payload"])
            st.caption(f"Based on {', '.join(proposal['sources'])}. Owner "
                       f"{note.get('owner', 'not set')}. Priority {note.get('priority', 'normal')}.")
            if note.get("reason"):
                st.text(note["reason"])
            if f"proposal-{number}" in done:
                st.success("Approved and saved")
            elif proposal["status"] != "needs_approval":
                st.caption(f"This proposal was {proposal['status']}.")
            elif not actor.can_approve:
                st.caption("Waiting for someone who is allowed to approve.")
            else:
                yes, no = st.columns(2)
                if yes.button("Approve", key=f"inbox-yes-{number}"):
                    tools = Tools(store, actor, available=MATTER_TOOLS, max_calls=0,
                                  matter=MATTER)
                    outcome = tools.approve(number)
                    st.session_state["inbox-note"] = outcome.get("reason") or outcome["status"]
                    st.rerun()
                if no.button("Reject", key=f"inbox-no-{number}"):
                    store.set_proposal_status(number, "cancelled", f"rejected by {actor.actor_id}")
                    st.rerun()
    if message := st.session_state.pop("inbox-note", None):
        st.info(message)
    if held := store.records(ASSERTIONS, actor):
        with st.expander("What the file currently holds, and where it comes from"):
            st.dataframe([{"Subject": k, "Value": r["value"]["value"],
                           "Source": r["value"]["document"], "Quotation": r["value"]["quote"]}
                          for k, r in held.items()], hide_index=True)
