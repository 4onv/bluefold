"""Models that can think before they answer: find the switch in a chat template, and set it.

The switch is a name the template looks at, `enable_thinking` or `thinking`. The template is put into the words of a real
question with the switch on and off; only if the two texts differ, the model has it. Looking for the word is not enough.
"""

import datetime
import json
import re

import jinja2
import jinja2.ext
from jinja2.sandbox import ImmutableSandboxedEnvironment

NAMES = ("enable_thinking", "thinking")
# https://github.com/ml-explore/mlx-lm/blob/v0.32.2/mlx_lm/tokenizer_utils.py (_infer_thinking). templates/answer.py has the same list.
MARKERS = (("<think>", "</think>"), ("<longcat_think>", "</longcat_think>"), ("<|think:start|>", "<|think:end|>"),
           ("<|channel>thought", "<channel|>"), ("<|open|>think<|sep|>", "<|close|>think<|sep|>"))
NOTE = "Thinking is switched off for this model, before and after training, so a better result means better than the same model without thinking"
KEPT = "Some training or practice answers contain thinking, so the model goes on thinking before it answers"


class Generation(jinja2.ext.Extension):
    """Transformers knows {% generation %} around what the model says. It changes nothing in the text."""

    tags = {"generation"}

    def parse(self, parser):
        next(parser.stream)
        return parser.parse_statements(["name:endgeneration"], drop_needle=True)


def environment(moment):
    """Set up like _cached_compile_jinja_template in
    https://github.com/huggingface/transformers/blob/v5.27.0/src/transformers/utils/chat_template_utils.py"""

    def raise_exception(message):
        raise jinja2.TemplateError(message)

    def tojson(x, ensure_ascii=False, indent=None, separators=None, sort_keys=False):
        return json.dumps(x, ensure_ascii=ensure_ascii, indent=indent, separators=separators, sort_keys=sort_keys)

    env = ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True, extensions=[Generation, jinja2.ext.loopcontrols])
    env.filters["tojson"] = tojson
    # The same moment every time. Otherwise a template that writes the time would seem to have a switch.
    env.globals.update(raise_exception=raise_exception, strftime_now=moment.strftime)
    return env


def renderer(tokens, moment=None):
    """A function that puts messages into a template's words. `tokens`: the model's own, such as bos_token, which templates use."""
    env = environment(moment or datetime.datetime.now())

    def render(template, messages, add_generation_prompt=True, **switch):
        return env.from_string(template).render(messages=messages, tools=None, documents=None, add_generation_prompt=add_generation_prompt, **tokens, **switch)

    return render


def settle(template, tokens, think):
    """(template, "on", "off" or None). None: this model has no switch, and its template stays as it is.

    The value is written into the template, because MLX-LM always passes the switch as true and TRL never passes it.
    """
    render, question = renderer(tokens), [{"role": "user", "content": "Where is my parcel?"}]
    try:
        texts = {name: [render(template, question, **{name: value}) for value in (True, False)] for name in NAMES}
        names = [name for name, (on, off) in texts.items() if on != off]  # a few templates listen to both
        if not names:
            return template, None
        want = texts[names[0]][not think]
        cases = ({}, *({name: value} for name in names for value in (True, False)))
        if think and render(template, question) == want:
            return template, "on"
        made = "".join(f"{{%- set {name} = {'true' if think else 'false'} %}}\n" for name in names) + template
        if all(render(made, question, **given) == want for given in cases):
            return made, "on" if think else "off"
    except Exception:  # noqa: BLE001 - a template can fail in any way, and then it is left alone
        pass
    return template, None


def contains(text):
    return any(mark in text for pair in MARKERS for mark in pair)


def after(text):
    """What comes after the thinking in a written answer."""
    return re.split("|".join(re.escape(end) for _, end in MARKERS), text)[-1]
