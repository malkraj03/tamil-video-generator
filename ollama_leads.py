"""Choose a research question by index. Never accept model prose as evidence."""
import json
import logging
import os
import subprocess
from pathlib import Path

import requests


MODEL = "qwen3:8b"
DIGEST = "500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41"
ALTERNATIVES = {
    "Funny and unbelievable facts": "How does a water strider stand on water?",
    "Surprising historical incidents": "How was the Antikythera mechanism discovered?",
    "Inventions and their origins": "How did the first mechanical television scan an image?",
    "Everyday science and technology": "How does a vacuum flask slow heat transfer?",
    "India explained": "How do the Jantar Mantar sundials measure time?",
    "Tamil Nadu history and discoveries": "How were Chola bronzes cast using wax?",
    "Unusual places and traditions": "How do travertine terraces form at Pamukkale?",
    "Space and AI": "How does a solar sail accelerate a spacecraft?",
    "Everyday psychology": "How does the blind spot in each eye affect vision?",
    "Business and product inventions": "How does a QR code recover damaged data?",
    "Myths versus scientific facts": "What causes the phases of the Moon?",
}


def select(session, questions):
    session.trust_env = False
    api = "http://127.0.0.1:11434/api/"
    tags = session.get(api + "tags", timeout=5, allow_redirects=False)
    if tags.status_code != 200 or not any(
            m["name"] == MODEL and m["digest"] == DIGEST and m["details"]["format"] == "gguf"
            and not m.get("remote_host") and not m.get("remote_model") for m in tags.json()["models"]):
        raise ValueError("Unverified local model")
    # A/B prompting showed strong position bias. Score each idea in isolation.
    a, b = questions
    first, second = _score(session, api, a), _score(session, api, b)
    if first == second:
        return None
    reverse_second, reverse_first = _score(session, api, b), _score(session, api, a)
    if (first - second) * (reverse_first - reverse_second) <= 0:
        return None
    return 0 if first > second else 1


def _score(session, api, question):
    prompt = ("Plan a 45-second animated explainer with no stock footage. Name one possible visual "
              "demonstration in under ten words. Then rate each property from 0 to 3. motion: 0 static, "
              "1 abstract diagram, 2 visible change, 3 immediate real-time movement. familiar: 0 obscure, "
              "1 specialist, 2 recognizable, 3 everyday household experience. simplicity: 0 many systems, "
              "1 several concepts, 2 one mechanism, 3 one object. Question: " + question)
    metrics = ("motion", "familiar", "simplicity")
    properties = {"visual": {"type": "string"}, **{k: {"type": "integer", "enum": [0, 1, 2, 3]} for k in metrics}}
    body = dict(model=MODEL, prompt=prompt, stream=False, think=False, keep_alive="30s",
                options=dict(num_ctx=1024, num_predict=100, temperature=0, num_thread=2),
                format={"type": "object", "properties": properties, "required": list(properties)})
    response = session.post(api + "generate", json=body, timeout=(3, 120), allow_redirects=False)
    if response.status_code != 200:
        raise ValueError("Local ranking unavailable")
    data = response.json()
    card = json.loads(data["response"])
    if (data["model"] != MODEL or data["done"] is not True or data["done_reason"] != "stop"
            or not isinstance(card, dict) or card.keys() != properties.keys()
            or not isinstance(card["visual"], str) or not card["visual"].strip()
            or any(type(card[k]) is not int or not 0 <= card[k] <= 3 for k in metrics)):
        raise ValueError("Invalid visual ranking")
    return sum(card[k] for k in metrics)


def rank(questions):
    # Do not pass delivery credentials, state or user prompts to the inference process.
    try:
        result = subprocess.run(
            ["timeout", "-k", "10", "480", "bash", "scripts/ollama_rank.sh"],
            cwd=Path(__file__).resolve().parent, input=json.dumps(questions), text=True,
            capture_output=True, check=True, env={"PATH": os.environ["PATH"]})
        index = json.loads(result.stdout)
        if type(index) is int and 0 <= index < len(questions):
            return questions[index]
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    logging.warning("Ollama ranking unavailable; retaining the curated research questions")
    return None


if __name__ == "__main__":
    with requests.Session() as client:
        print(json.dumps(select(client, json.loads(input()))))
