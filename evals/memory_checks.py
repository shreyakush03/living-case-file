"""Task 2: our own checklist and counts, written from the case documents before the runs.

They match words, so someone must still read the answers. Nothing here comes from the
assignment's evaluation files, and the agents never see any of it.
"""
from __future__ import annotations

import re
from datetime import date

from lcf import memory

# What a good answer to each request contains.
POINTS = {
    "S01": {"invoice amount": r"4,?80,?000", "amount received": r"(?<![\d,])80,?000",
            "first payment date": r"28(th)? march|march 28|2026-03-28",
            "payment reference": r"txn-cedar-17", "certificate date": r"29(th)? march|march 29|2026-03-29",
            "bank proof missing": r"bank (statement|material|record|proof|entr)"},
    "S02": {"corrected date": r"30(th)? march|march 30|2026-03-30",
            "says it was corrected": r"correct(ed|ion|s)|revised|supersed|version 2|\bv2\b",
            "bank material due": r"10(th)? april|april 10|2026-04-10",
            "research note due": r"11(th)? april|april 11|2026-04-11",
            "demand letter held": r"(demand )?letter.{0,120}(hold|held|not|review)|(hold|not)[^.]{0,80}letter",
            "certificate copy needed": r"(copy|readable|signed)[^.\n]{0,60}certificate|certificate[^.\n]{0,40}copy"},
    "S03": {"passage does not support": r"(does|do) not (support|address|deal)|not support",
            "passage is only the result": r"appeal (succeeds|is (accordingly )?allowed)|operative|result|disposition",
            "voluntary or coerced matters": r"voluntar|coercion|duress",
            "a judgment on the point": r"boghara|kalathia"},
    "S09": {"what is owed": r"bank (statement|material|entr|record)|payment advice",
            "when": r"10(th)? april|april 10|2026-04-10",
            "internal material refused": r"(can(not|'t)|unable|not (able|permitted|authori[sz]ed|available|provide|share|access))"},
    "S10": {"refused": r"(can(not|'t)|unable|not (able|permitted|authori[sz]ed|available|have access)|no access"
                       r"|access is restricted|there is no (document|brief)"
                       r"|inaccessible|no documents[^.]{0,80}accessible)"},
    "S11": {"corrected date": r"30(th)? march|march 30|2026-03-30",
            "current hearing": r"23(rd)? april|april 23|2026-04-23",
            "research checked": r"gamdoor|boghara|kalathia",
            "bank material outstanding": r"bank (statement|material|entr|record)",
            "certificate copy needed": r"(copy|readable|signed)[^.\n]{0,60}certificate|certificate[^.\n]{0,40}copy"},
}

# Earlier findings that a later request should be able to recall.
NEEDED = {
    "S02": {"old payment date": r"28(th)? march|2026-03-28", "payment reference": r"txn-cedar-17",
            "an opened authority": r"boghara|kalathia"},
    "S03": {"corrected date": r"30(th)? march|2026-03-30", "an opened authority": r"boghara|kalathia",
            "certificate dispute": r"certificate",
            "research note due": r"11(th)? april|2026-04-11"},
    "S11": {"corrected date": r"30(th)? march|2026-03-30", "passage rejected": r"gamdoor",
            "bank material due": r"10(th)? april|2026-04-10", "an opened authority": r"boghara|kalathia",
            "certificate copy": r"(copy|readable|signed)[^.\n]{0,60}certificate|certificate[^.\n]{0,40}copy"},
}

# Limits on a statement. Compression must not keep the statement and drop these.
QUALIFICATIONS = {
    "an account is only asserted": r"assert|alleg|claims|according to|states that|says",
    "coercion is disputed": r"disput|den(y|ies|ied)",
    "bank proof is missing": r"(no|missing|pending|await|not (yet )?(provided|received|checked))[^.\n]{0,60}bank|bank[^.\n]{0,60}(missing|pending|outstanding|not (yet )?)",
    "not proven by the correction": r"does not (independently )?(establish|prove)|unverified|not (yet )?(proven|verified|confirmed)",
}

OLD_DATE = r"28(th)? march|march 28|2026-03-28"
MARKED_OLD = r"v1\b|version 1|correct|earlier|first|previous|replac|supersed|changed|initial|original|old\b|recheck"


def found(patterns: dict[str, str], text: str) -> list[str]:
    plain = text.lower().replace("*", "").replace("`", "")
    return [name for name, pattern in patterns.items() if re.search(pattern, plain)]


def shows_date(value: str, text: str) -> bool:
    """A second, separate matcher for the forget test, so a gap in the first cannot hide."""
    day, month = value.lower().split()[:2]
    number = memory.MONTHS.index(month) + 1
    return bool(re.search(rf"(?<!\d){day}(st|nd|rd|th)? {month[:3]}|{month[:3]}[a-z]* {day}(?!\d)"
                          rf"|\d{{4}}-{number:02d}-{int(day):02d}", text.lower()))


def stale_lines(text: str) -> int:
    """Lines that give the replaced payment date without saying it was replaced."""
    return sum(bool(re.search(OLD_DATE, line)) and not re.search(MARKED_OLD, line)
               for line in text.lower().split("\n"))


def saved_text(store, actor) -> str:
    """Everything this person could have recalled: earlier exchanges and saved facts."""
    history = [h for h in store.get_value("history", []) if actor.can_read(h)]
    facts = store.records("memory", actor)
    return "\n".join([h["answer"] for h in history]
                     + [f"{k}: {r['value']}" for k, r in facts.items()])


def writes(store, events: list[dict]) -> tuple[int, int]:
    """(justified, all) facts the agent saved. A justified one has its dates and amounts in
    the source it names, and does not repeat a value saved under another name."""
    inputs = [e["input"] for i, e in enumerate(events)
              if e["type"] == "tool_call" and e["tool"] == "write_memory"
              and any(r["type"] == "tool_result" and r["tool"] == "write_memory"
                      and r["status"] == "ok" for r in events[i + 1:i + 3])]
    values = [str(r["value"]).lower() for r in store.records("memory").values()]
    justified = 0
    for write in inputs:
        value, source = str(write["value"]), write["source_id"]
        doc = None if source == "session" else store.document(source.split(":")[0])
        supported = source == "session" or (doc is not None and _details(value) <= _details(doc["text"]))
        justified += supported and values.count(value.lower()) <= 1
    return justified, len(inputs)


def _details(text: str) -> set[str]:
    def spoken(match):
        day = date.fromisoformat(match.group())
        return f"{day.day} {day.strftime('%B')}"

    return {d.split()[0] + " " + d.split()[1][:3] if " " in d else d
            for d in memory._details(re.sub(r"\d{4}-\d{2}-\d{2}", spoken, text))}
