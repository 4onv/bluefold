"""Six topics shared by papers and blog posts. Plain rules, so the same text always lands in the same place."""

import re

# In a title one word is enough. A summary mentions many things in passing, so it needs a phrase that is about the topic.
# Each one has to start with a word: "serving" is not in "preserving", and "eval" is not in "retrieval".
_RULES = {
    "agents": (
        "Agents",
        r"(sub|multi-?)?agents?\b|agentic|tool[- ](use|using|calling)|function calling|computer[- ]use|mcp\b|model context protocol|harness|coding assistants?|deep research",
        r"(llm|ai|coding|language|autonomous|web|tool-using|computer-use|software) agents?\b|agentic|multi-?agent|tool[- ](use|calling)|agent (harness|framework|loop|trajector)\w*",
    ),
    "pretraining": (
        "Pre-training",
        r"pre-?train\w*|scaling laws?|tokeni[sz]\w+|data (curation|mixtures?|filtering)|web corpus|corpora|foundation model|mixture[- ]of[- ]experts|moe\b|optimi[sz]ers?|muon|learning rate|architectures?|state[- ]space|ssms?\b|mamba|looped|open (language )?models?\b",
        r"pre-?training (data|corpus|run|cost|compute|stage)|continued pre-?training|(during|from|in|for|model) pre-?training|scaling laws?|training from scratch|data curation|trillion tokens",
    ),
    "posttraining": (
        "Post-training",
        r"post-?train\w*|fine-?tun\w*|lora\b|sft\b|rlhf\b|dpo\b|ppo\b|grpo\b|preference|reward|reinforcement learning|rl\b|distill\w*|(mis)?alignment|self-play|reasoning models?|instruction[- ]tun\w*",
        r"post-?training|fine-?tun(e|ed|ing)\b|(rlhf|dpo|grpo|ppo|sft)\b|preference (optimi[sz]ation|data|pairs)|reward (model|hacking|function)s?|reinforcement learning|on-policy distillation|knowledge distillation",
    ),
    "evaluation": (
        "Evaluation",
        r"evals?\b|evaluat\w+|benchmarks?|\w+-?bench\b|leaderboards?|red[- ]team\w*|hallucination\w*|judges?\b|contamination|assessment|measuring|time horizons?|reliability",
        r"(new|introduce|present|propose|a|the|comprehensive|first) ([\w-]+ ){0,4}benchmarks?\b|llm-as-a-judge|evaluation (framework|suite|harness|protocol)|evals\b|benchmark contamination",
    ),
    "inference": (
        "Inference",
        r"inference|serving|vllm\b|sglang\b|tensorrt|dynamo|speculative|decoding|drafters?|quanti[sz]\w+|kv[- ]?cach\w*|latency|throughput|faster|on-device|llama\.cpp|disaggregat\w+|long[- ]context attention",
        r"(llm|model|efficient|fast|faster|low-latency) (inference|serving)|inference (engine|speed|cost|latency|throughput|time speedup)s?|speculative decoding|kv[- ]?cache|quanti[sz]ation|tokens per second|time to first token",
    ),
    "infrastructure": (
        "Infrastructure",
        r"infrastructure|clusters?|gpus?\b|tpus?\b|accelerators?|kubernetes|distributed|data ?cent(er|re)s?|ray\b|compilers?|cuda\b|rocm\b|triton\b|kernels?|checkpoint\w*|networking|observability|sandbox\w*|(linux|python) wheels?|wheel variants?|fault[- ]toleran\w+",
        r"distributed training|gpu (cluster|utili[sz]ation|memory|kernel)s?|training infrastructure|large-scale training|data ?cent(er|re)s?|kubernetes|collective communication|fault[- ]toleran\w+",
    ),
}
_COMPILED = {key: (re.compile(rf"\b(?:{title})", re.I), re.compile(rf"\b(?:{text})", re.I)) for key, (_, title, text) in _RULES.items()}
NAMES = [dict(id=key, name=rule[0]) for key, rule in _RULES.items()]


def of(title, text="", usual=None):
    """The topics of one paper or post. `usual` is what its source mostly writes about, for when the words decide nothing."""
    enough = 1 if len(text) < 400 else 2  # an abstract also names what it only borrows
    found = [key for key, (short, long) in _COMPILED.items() if short.search(title) or len(long.findall(text)) >= enough]
    return found or ([usual] if usual else [])
