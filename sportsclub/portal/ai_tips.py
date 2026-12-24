"""Advice ideas for trainers, written by the Qwen 2.5 model.

The model runs in Ollama on the same computer, so nothing is sent to the
internet. Only the training itself is described to it, never the member.
"""
import json
import urllib.request

from flask import current_app

MAX_ADVICE = 500
# Loading the model for the first tip can take over a minute. Later tips take
# about a second, because it then stays loaded for KEEP_LOADED.
TIMEOUT_SECONDS = 150
KEEP_LOADED = "30m"

INSTRUCTIONS = (
    "You help a sports trainer write a short note to an athlete before a training. "
    "Write exactly three short sentences in simple English. "
    "First: one specific movement or technique to look at beforehand. "
    "Second: what to wear for this sport. "
    "Third: one thing to bring or do to be ready. "
    "Speak to the athlete as 'you'. Give no medical or diet advice. "
    "Do not write a greeting, a title, a list or a signature."
)


class TipUnavailable(Exception):
    """The model did not give an answer."""


def suggest_advice(title, specialty, minutes):
    question = (
        f"Sport: {specialty}\nTopic of this {specialty} training: {title}\n"
        f"Length: {minutes} minutes\nEvery sentence must fit {specialty}."
    )
    body = {
        "model": current_app.config["QWEN_MODEL"],
        "stream": False,
        "keep_alive": KEEP_LOADED,
        "options": {"temperature": 0.7, "num_predict": 150},
        "messages": [
            {"role": "system", "content": INSTRUCTIONS},
            {"role": "user", "content": question},
        ],
    }
    request = urllib.request.Request(
        current_app.config["OLLAMA_URL"].rstrip("/") + "/api/chat",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            tip = " ".join(json.load(response)["message"]["content"].split())
    except (OSError, ValueError, KeyError, TypeError) as error:
        current_app.logger.warning("Qwen did not answer: %s", error)
        raise TipUnavailable from error
    if len(tip) > MAX_ADVICE:
        # Keep whole sentences only.
        tip = tip[:MAX_ADVICE].rpartition(".")[0] + "."
    if len(tip) < 2:
        raise TipUnavailable
    return tip
