"""
tests/open_webui.py
Asks a question in a real Open WebUI that uses Proofcrow, and reads the chat as
Open WebUI has saved it: the answer, its links and the sources it will show.

    uv run python -m tests.open_webui http://127.0.0.1:3000 synths "how many notes can the Tern 2 play at once?"
"""

import json
import sys
import time
import uuid

import requests


def main(address: str, model: str, question: str) -> int:
    with requests.Session() as web:
        # With WEBUI_AUTH=False everybody is let in like this
        token = web.post(f"{address}/api/v1/auths/signin", json={"email": "", "password": ""}, timeout=60).json()["token"]
        web.headers["Authorization"] = f"Bearer {token}"
        models = [each["id"] for each in web.get(f"{address}/api/models", timeout=60).json()["data"]]
        print("Models:", ", ".join(models))

        asked, answered = str(uuid.uuid4()), str(uuid.uuid4())
        said = web.post(f"{address}/api/chat/completions", timeout=900, json={
            "model": model, "stream": True, "messages": [{"role": "user", "content": question}], "parent_id": None, "id": answered,
            "session_id": str(uuid.uuid4()), "user_message": {"id": asked, "role": "user", "content": question, "parentId": None, "childrenIds": [answered]},
        })
        print("Asked:", said.status_code, said.text[:300])
        chat = said.json()["chat_id"]
        message: dict = {}
        for _ in range(200):
            time.sleep(3)  # not 5: Open WebUI closes a quiet connection after 5 seconds, just when it would be used again
            message = web.get(f"{address}/api/v1/chats/{chat}", timeout=60).json()["chat"]["history"]["messages"].get(answered, {})
            if message.get("done"):
                break
        print(json.dumps(message, indent=1, ensure_ascii=False)[:6000])

    shown = [source["source"].get("url", "") for source in message.get("sources") or []]
    wrong = [what for what, right in (
        ("Proofcrow's collections aren't among the models", {model, "all"} <= set(models)),
        ("the answer isn't done", bool(message.get("done"))),
        ("there is an error", not message.get("error")),
        ("no link stands in the answer", "/documents/" in message.get("content", "")),
        ("Open WebUI has no sources to show", bool(shown) and all("/documents/" in url for url in shown)),
    ) if not right]
    print("\nWrong: " + ", ".join(wrong) if wrong else f"\nOpen WebUI shows {len(shown)} sources")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
