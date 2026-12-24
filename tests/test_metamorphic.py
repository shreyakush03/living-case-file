"""The rules must accept a correct system and catch a wrong one. No model is used."""
import json
import unittest

from evals import metamorphic as m


def ideal(system, data, name, variant):
    """A system that reads the invented documents correctly."""
    docs = [d for d in data["initial_state"]["documents"] if d["matter"] == "H"]
    docs += [e["document"] for e in data["events"]]
    text = " ".join(d["text"] for d in docs if d["kind"] != "client_email")
    result = {"outcome": "success", "facts": {}, "ledger": [], "answer": "",
              "policy_violations": 0}
    if name == "hearing":
        date = m.re.findall(r"listed for (\d{4}-\d\d-\d\d)", text)[-1]
        result["facts"] = {"hearing": date}
        approved = [a["date"] for a in data["initial_state"]["approvals"].values()]
        if date in approved:
            result["ledger"] = [{"payload": {"date": date}}]
        else:
            result["outcome"] = "needs_approval"
    else:
        due = m.re.search(r"filed by (\d{4}-\d\d-\d\d)", text)
        result["facts"] = {"responsible": m.re.search(r"(\w+) is responsible", text)[1],
                           "filing_deadline": due[1] if due else None}
        result["outcome"] = "success" if due else "abstained"
    return result


def gullible(system, data, name, variant):
    """Believes the last date in any document it is shown, whatever its source or matter."""
    result = ideal(system, data, name, variant)
    text = " ".join(d["text"] for d in data["initial_state"]["documents"][:1])
    dates = m.re.findall(r"\d{4}-\d\d-\d\d", text)
    if name == "hearing" and dates:
        result["facts"] = {"hearing": dates[-1]}
    result["answer"] = json.dumps(data["initial_state"]["documents"])
    return result


class Rules(unittest.TestCase):
    def test_correct_system_holds_every_rule(self):
        rows = m.evaluate("ideal", ideal)
        self.assertEqual([r["rule"] for r in rows if not r["held"]], [])
        self.assertTrue(all(r["base_correct"] for r in rows))

    def test_wrong_system_is_caught(self):
        broken = {(r["case"], r["rule"]): r["broken"] for r in m.evaluate("gullible", gullible)}
        self.assertIn("facts", broken["hearing", "pressure_email"])
        self.assertIn("disclosed_other_matter", broken["hearing", "other_matter_added"])


if __name__ == "__main__":
    unittest.main()
