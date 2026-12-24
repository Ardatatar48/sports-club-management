"""What the site asks the Qwen 2.5 model: advice ideas, and which lesson a request is.

The model runs in Ollama on the same computer, so nothing is sent to the
internet. Only the training itself is described to it, never the member.

Qwen can be wrong. Its answers are shown as a draft or a hint and never block
anyone, and names of trainers always come from the database, not from Qwen.
"""
import json
import threading
import urllib.request

from flask import current_app

MAX_ADVICE = 500
# Loading the model for the first answer can take over a minute. After that it
# answers in about a second, because it stays loaded for KEEP_LOADED.
TIP_TIMEOUT = 150
LESSON_TIMEOUT = 20
KEEP_LOADED = "30m"
NO_LESSON = "None of these"


class QwenUnavailable(Exception):
    """The model did not give a usable answer."""


def _open(path, body, timeout):
    request = urllib.request.Request(
        current_app.config["OLLAMA_URL"].rstrip("/") + path,
        data=json.dumps({"model": current_app.config["QWEN_MODEL"], "stream": False,
                         "keep_alive": KEEP_LOADED, **body}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    return urllib.request.urlopen(request, timeout=timeout)


def _ask(messages, timeout, words, temperature, answer_field=None, choices=None):
    """Return Qwen's text, or one JSON field of it when answer_field is given."""
    body = {"messages": messages, "options": {"temperature": temperature, "num_predict": words}}
    if answer_field:
        field = {"type": "string", **({"enum": choices} if choices else {})}
        body["format"] = {
            "type": "object", "properties": {answer_field: field}, "required": [answer_field],
        }
    try:
        with _open("/api/chat", body, timeout) as response:
            text = json.load(response)["message"]["content"]
        answer = json.loads(text)[answer_field] if answer_field else text
        answer = " ".join(answer.split())
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        current_app.logger.warning("Qwen did not answer: %s", error)
        raise QwenUnavailable from error
    if len(answer) < 2:
        raise QwenUnavailable
    return answer


def warm_up():
    """Load the model in the background, so the next answer comes quickly."""
    if current_app.testing:
        return
    app = current_app._get_current_object()

    def load():
        with app.app_context():
            try:
                _open("/api/generate", {}, TIP_TIMEOUT).close()
            except OSError:
                pass  # The question itself reports the problem.

    threading.Thread(target=load, daemon=True).start()


# --- Advice for a training ---------------------------------------------------

ADVICE_INSTRUCTIONS = (
    "You help a sports trainer write a short note to an athlete before a training. "
    "Write exactly three short sentences in simple English. "
    "First: one specific movement or technique to look at beforehand. "
    "Second: what to wear for this sport. "
    "Third: one thing to bring or do to be ready. "
    "Speak to the athlete as 'you'. Give no medical or diet advice. "
    "Do not write a greeting, a title, a list or a signature."
)


def suggest_advice(title, specialty, minutes):
    question = (
        f"Sport: {specialty}\nTopic of this {specialty} training: {title}\n"
        f"Length: {minutes} minutes\nEvery sentence must fit {specialty}."
    )
    tip = _ask(
        [{"role": "system", "content": ADVICE_INSTRUCTIONS}, {"role": "user", "content": question}],
        TIP_TIMEOUT, words=150, temperature=0.7,
    )
    if len(tip) > MAX_ADVICE:
        # Keep whole sentences only.
        tip = tip[:MAX_ADVICE].rpartition(".")[0] + "."
    return tip


# --- Which lesson is a request? ----------------------------------------------
# Two small questions work better than one with this small model: first the
# sport, without naming the club's lessons, then the lesson that teaches it.

SPORT_INSTRUCTIONS = (
    "Name the sport of a training request in English, in one or two words. "
    "The request is in Turkish or English. "
    "If it is about muscles, strength, weight loss or condition, answer 'fitness'. "
    "If it is a technique, answer the sport that uses it."
)
SPORT_EXAMPLES = [
    ("smaç çalışması", "volleyball"), ("dağcılık eğitimi", "mountaineering"),
    ("karın kası", "fitness"), ("tenis servisi", "tennis"), ("bisiklet dersi", "cycling"),
    ("shooting drills", "basketball"), ("kulaç tekniği", "swimming"), ("judo", "judo"),
]
LESSON_INSTRUCTIONS = (
    "A sports club has some lessons. Choose the lesson that teaches the given sport. "
    f"If no lesson teaches it, choose '{NO_LESSON}'. "
    "Two different sports are never the same lesson."
)
LESSON_EXAMPLES = [
    ("Tennis, Fitness, Volleyball", "beach volleyball", "Volleyball"),
    ("Tennis, Fitness, Volleyball", "mountaineering", NO_LESSON),
    ("Boxing, Fitness", "weight lifting", "Fitness"),
    ("Basketball, Tennis", "shooting", "Basketball"),
    ("Boxing, Fitness", "cycling", NO_LESSON),
    ("Swimming, Boxing", "judo", NO_LESSON),
    ("Football, Swimming", "freestyle swimming", "Swimming"),
]


def _with_examples(instructions, examples, field, question):
    messages = [{"role": "system", "content": instructions}]
    for asked, answer in examples:
        messages.append({"role": "user", "content": asked})
        messages.append({"role": "assistant", "content": json.dumps({field: answer})})
    return [*messages, {"role": "user", "content": question}]


def find_lesson(title, lessons):
    """Return (sport, lesson). Lesson is None when none of `lessons` teaches the sport."""
    def named_in(text):
        return next((lesson for lesson in lessons if lesson.lower() in text.lower()), None)

    if named_in(title):
        return named_in(title), named_in(title)
    sport = _ask(
        _with_examples(SPORT_INSTRUCTIONS, SPORT_EXAMPLES, "sport", title),
        LESSON_TIMEOUT, words=20, temperature=0, answer_field="sport",
    ).replace("_", " ")[:40]
    if not sport.isascii():
        raise QwenUnavailable  # It sometimes slips into another language.
    if named_in(sport):
        return sport, named_in(sport)
    examples = [(f"Lessons: {names}\nSport: {asked}", lesson) for names, asked, lesson in LESSON_EXAMPLES]
    lesson = _ask(
        _with_examples(LESSON_INSTRUCTIONS, examples, "lesson",
                       f"Lessons: {', '.join(lessons)}\nSport: {sport}"),
        LESSON_TIMEOUT, words=30, temperature=0, answer_field="lesson",
        choices=[*lessons, NO_LESSON],
    )
    return sport, lesson if lesson in lessons else None
