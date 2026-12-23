"""Start n8n and load the workflows. Run from the project folder: python n8n/setup.py

Needs Docker Desktop running and LCF_API_TOKEN in .env. Safe to run again.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from lcf.config import load_env

COMPOSE = ["docker", "compose", "-f", str(HERE / "docker-compose.yml")]
WEBHOOK = "http://127.0.0.1:5678/webhook/lcf-events"


def docker(*args, quiet=True, check=True):
    done = subprocess.run([*COMPOSE, *args], capture_output=quiet, text=True, encoding="utf-8",
                          errors="replace")
    if check and done.returncode:
        sys.exit(f"Docker failed on: {' '.join(args)}\n{done.stderr or done.stdout}")
    return done


def wait_for_n8n() -> None:
    for _ in range(90):
        try:
            with urllib.request.urlopen("http://127.0.0.1:5678/healthz/readiness", timeout=2):
                return
        except OSError:
            time.sleep(2)
    sys.exit("n8n did not start. See: docker logs lcf-n8n")


def main() -> None:
    load_env()
    token = os.environ.get("LCF_API_TOKEN", "")
    if len(token) < 16:
        sys.exit("Add LCF_API_TOKEN (at least 16 characters) to .env first.")
    print("Starting n8n (the first time downloads it) ...", flush=True)
    docker("up", "-d", quiet=False)
    wait_for_n8n()

    print("Saving the API token as an n8n credential ...", flush=True)
    credential = [{"id": "lcfApiToken00001", "name": "LCF API token", "type": "httpHeaderAuth",
                   "data": {"name": "X-API-Token", "value": token}}]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "credential.json"
        path.write_text(json.dumps(credential), encoding="utf-8")
        docker("cp", str(path), "n8n:/tmp/credential.json")
    docker("exec", "-u", "root", "n8n", "chmod", "644", "/tmp/credential.json")
    imported = docker("exec", "n8n", "n8n", "import:credentials", "--input=/tmp/credential.json",
                      check=False)
    docker("exec", "-u", "root", "n8n", "rm", "-f", "/tmp/credential.json")
    if imported.returncode:
        sys.exit(f"Could not save the credential:\n{imported.stderr or imported.stdout}")

    print("Importing and publishing the workflows ...", flush=True)
    docker("exec", "n8n", "n8n", "import:workflow", "--separate", "--input=/workflows")
    for path in sorted((HERE / "workflows").glob("*.json")):
        ident = json.loads(path.read_text(encoding="utf-8"))["id"]
        docker("exec", "n8n", "n8n", "publish:workflow", f"--id={ident}")
    docker("restart", "n8n")
    wait_for_n8n()

    env = HERE.parent / ".env"
    if not os.environ.get("LCF_N8N_WEBHOOK"):
        with env.open("a", encoding="utf-8") as handle:
            handle.write(f"\nLCF_N8N_WEBHOOK={WEBHOOK}\n")
        print("Added LCF_N8N_WEBHOOK to .env. Restart the API so it sends events.")

    reach = docker("exec", "n8n", "wget", "-qO-", "-T", "5",
                   "http://host.docker.internal:8000/health", check=False)
    print("n8n can reach the API." if '"ok"' in reach.stdout else
          "n8n cannot reach the API. Start it in another window, then run this again.")
    print("Done. Open http://127.0.0.1:5678 to see the workflows.")


if __name__ == "__main__":
    main()
