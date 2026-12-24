"""Check one citation against its source. Uses one model request.

Usage: python -m evals.check_citation --offered R01
       python -m evals.check_citation DOCUMENT_ID "quotation" "claim" [actor]
"""
import sys
import tempfile
import time
from pathlib import Path

from lcf.config import DATA_ROOT, Settings, allowed
from lcf.investigation.evidence import Retriever
from lcf.investigation.state import isolated_store
from lcf.investigation.verifier import verify_claim
from lcf.library import Library, read_jsonl
from lcf.llm import LLMError, make_client
from lcf.story import load_actors, load_initial, make_actor


def main(given: list[str]) -> None:
    library = Library(DATA_ROOT)
    if len(given) == 2 and given[0] == "--offered":
        questions = {q["question_id"]: q
                     for q in read_jsonl(DATA_ROOT / "research/questions.jsonl")}
        offered = questions.get(given[1], {}).get("offered_passage")
        if not offered:
            sys.exit("That question offers no passage. Try R01.")
        document_id, actor_id = offered["document_id"], questions[given[1]]["actor_id"]
        quote = library.judgment(document_id)["text"][offered["start"]:offered["end"]]
        claim = "A no-dues certificate always ends any further payment claim."
    elif len(given) in (3, 4):
        document_id, quote, claim = given[:3]
        actor_id = given[3] if len(given) == 4 else "arjun"
    else:
        sys.exit(__doc__)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        store = isolated_store(folder)
        load_initial(store, DATA_ROOT)
        actor = make_actor(load_actors(DATA_ROOT)[actor_id])
        try:
            result = verify_claim(
                {"claim": claim, "kind": "court_holding", "document_id": document_id,
                 "quote": quote},
                retriever=Retriever(library, store, actor),
                client=make_client(Settings.from_env()), store=store, max_calls=3,
                deadline=time.time() + allowed(120))
        except LLMError as error:
            sys.exit(f"The model could not be asked: {error}")
        usage = store.usage()
        store.close()
    print(f"Claim:    {claim}")
    print(f"Source:   {document_id}")
    print(f"Quote:    {quote}")
    print(f"Result:   {result['status'].upper()}")
    print(f"Reason:   {result['reason']}")
    print(f"Checks passed: {', '.join(result['checks'])}")
    if result["contrary"]:
        print(f"Against:  {result['contrary']['title']}: \"{result['contrary']['quote']}\"")
    print(f"Model requests: {usage['model_calls']}")


if __name__ == "__main__":
    main(sys.argv[1:])
