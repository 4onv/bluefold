"""Writes the bundled sample: made-up support messages, each with the one team that should get it."""

import itertools
import json
import random
import sys
from pathlib import Path

TEAMS = {
    "BILLING": ["I was charged twice for {x}", "The invoice for {x} shows the wrong amount", "Please refund {x}", "My card was declined when I paid for {x}"],
    "SHIPPING": ["Where is the parcel with {x}", "The box with {x} arrived damaged", "Can you change the delivery address for {x}", "The courier never came with {x}"],
    "ACCOUNT": ["I cannot sign in to see {x}", "Please change the email on my profile, I ordered {x}", "I forgot my password and need {x}", "Delete my login, I no longer want {x}"],
    "PRODUCT": ["How do I clean {x}", "Which batteries does {x} need", "Is there a manual for {x}", "What size is {x}"],
    "SALES": ["Do you give a discount on fifty of {x}", "Can I get a quote for {x}", "When will {x} be back in stock", "Do you sell gift cards for {x}"],
}
THINGS = ["the desk lamp", "the blue kettle", "the travel mug", "the bike light", "the garden hose", "the wall clock", "the toaster", "the camping stove",
          "the headphones", "the yoga mat", "the coffee grinder", "the rain jacket", "the picture frame", "the office chair", "the bread knife"]

rows = [{"prompt": p.format(x=x) + ("?" if p.split()[0] in ("Where", "Can", "How", "Which", "Is", "What", "Do", "When") else "."), "response": team}
        for team, phrases in TEAMS.items() for p, x in itertools.product(phrases, THINGS)]
random.Random(7).shuffle(rows)
target = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent.parent / "bluefold/engine/samples")
for name, part in (("train", rows[:220]), ("practice", rows[220:260]), ("test", rows[260:300])):
    (target / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in part))
