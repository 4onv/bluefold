"""Load a model with the packages TRL uses, and answer with it."""

import gc
import sys


class Engine:
    def __init__(self, base, device, template, adapter=None, dtype=None):
        """On the device and in the precision it was trained with. It never moves to another device by itself."""
        import torch
        from transformers import AutoModelForCausalLM

        place = {"cpu": "cpu", "cuda": "cuda", "metal": "mps"}[device]
        if place == "mps" and not torch.backends.mps.is_available():
            sys.exit("The graphics chip of this Mac cannot be used.")
        if place == "cuda" and not torch.cuda.is_available():
            sys.exit("This run needs an NVIDIA card. PyTorch finds none on this computer.")
        self.torch = torch
        dtype = getattr(torch, dtype or ("bfloat16" if device == "cuda" else "float32"))
        model = AutoModelForCausalLM.from_pretrained(base["model"], revision=base["revision"], dtype=dtype)
        self.end = model.generation_config.eos_token_id
        if adapter:
            from peft import PeftModel

            model = PeftModel.from_pretrained(model, adapter)
        self.adapter, self.model = adapter, model.to(place).eval()

    def answer(self, ids, limit, end, base=False):
        """The new tokens, always the most likely ones. `base` leaves out what was trained."""
        if base and self.adapter:
            with self.model.disable_adapter():
                return self.answer(ids, limit, end)
        ids = self.torch.tensor([ids], device=self.model.device)
        with self.torch.inference_mode():
            made = self.model.generate(input_ids=ids, attention_mask=self.torch.ones_like(ids), max_new_tokens=limit,
                                       do_sample=False, eos_token_id=end, pad_token_id=end[0])
        return made[0, ids.shape[1] :].tolist()

    def answers(self, asked, limit, end, base=False):
        """The same for several questions at once. Shorter ones are filled up on the left, and the mask hides the filling.
        https://huggingface.co/docs/transformers/v5.27.0/en/llm_tutorial#padding-side"""
        if base and self.adapter:
            with self.model.disable_adapter():
                return self.answers(asked, limit, end)
        wide = max(map(len, asked))
        ids = self.torch.tensor([[end[0]] * (wide - len(x)) + x for x in asked], device=self.model.device)
        mask = self.torch.tensor([[0] * (wide - len(x)) + [1] * len(x) for x in asked], device=self.model.device)
        with self.torch.inference_mode():
            made = self.model.generate(input_ids=ids, attention_mask=mask, max_new_tokens=limit, do_sample=False, eos_token_id=end, pad_token_id=end[0])
        made = made[:, wide:].tolist()
        # An answer that ended earlier is filled up too. It stops at its first end token.
        return [x[: next((n for n, token in enumerate(x, 1) if token in end), len(x))] for x in made]

    def free(self):
        """Give memory back that nobody uses any more."""
        gc.collect()
        for place in (self.torch.cuda, self.torch.mps):
            if self.model.device.type in place.__name__:
                place.empty_cache()
