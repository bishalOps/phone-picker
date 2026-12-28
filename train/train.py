"""Teaches one model on the practice examples, then writes it out whole.

    python3 train/train.py --model Qwen/Qwen3.5-2B --data train/data --out /tmp/tuned-2b

LoRA: the model itself stays as it is and a small add-on learns. At the end the two are merged.
Plain PyTorch, so it runs on a T4 (half precision) and, for a trial, on a CPU. With two cards, start
it with torchrun: each card takes half of every step and they share what they learned.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import time
from datetime import timedelta
from pathlib import Path

import torch
import torch.distributed as dist
from peft import LoraConfig, PeftModel, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer


RANK, WORLD = int(os.environ.get("RANK", 0)), int(os.environ.get("WORLD_SIZE", 1))


def say(*words) -> None:
    if RANK == 0:
        print(time.strftime("%H:%M:%S"), *words, flush=True)


def together(values: list[float], device: str) -> list[float]:
    """The sum over all cards."""
    if WORLD == 1:
        return values
    x = torch.tensor(values, dtype=torch.float64 if device == "cpu" else torch.float32, device=device)
    dist.all_reduce(x)
    return x.tolist()


def share_gradients(learn: list) -> None:
    if WORLD == 1:
        return
    for x in learn:
        if x.grad is None:
            x.grad = torch.zeros_like(x)
    flat = torch.cat([x.grad.flatten() for x in learn])
    dist.all_reduce(flat)
    flat /= WORLD
    at = 0
    for x in learn:
        x.grad.copy_(flat[at:at + x.numel()].view_as(x))
        at += x.numel()


def load(file: Path) -> list[dict]:
    return [json.loads(x) for x in file.read_text(encoding="utf-8").splitlines()]


def to_tokens(tok, row: dict) -> tuple[list[int], list[int]]:
    """The prompt just as the server builds it with thinking off, and the answer."""
    messages = [{"role": "system", "content": row["system"]}, {"role": "user", "content": row["user"]}]
    text = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)
    return tok(text, add_special_tokens=False)["input_ids"], tok(row["answer"] + "<|im_end|>", add_special_tokens=False)["input_ids"]


def batches(items: list, size: int, rng: random.Random) -> list[list]:
    """Examples of about the same length together, in random order."""
    order = sorted(range(len(items)), key=lambda i: len(items[i][0]) + rng.random() * 40)
    out = [[items[i] for i in order[a:a + size]] for a in range(0, len(order), size)]
    rng.shuffle(out)
    return out


def collate(batch: list, pad: int, device: str) -> dict:
    width = max(len(p) + len(a) for p, a in batch)
    ids, labels, mask = [], [], []
    for p, a in batch:
        gap = width - len(p) - len(a)
        ids.append(p + a + [pad] * gap)
        labels.append([-100] * len(p) + a + [-100] * gap)      # only the answer is learned
        mask.append([1] * (len(p) + len(a)) + [0] * gap)
    return {k: torch.tensor(v, device=device) for k, v in (("input_ids", ids), ("labels", labels), ("attention_mask", mask))}


def answer_loss(model, batch: dict) -> torch.Tensor:
    """Loss on the answer only. Scoring every word of the prompt would need far more memory."""
    labels = batch["labels"]
    first = int((labels != -100).float().argmax(1).min())
    keep = labels.shape[1] - first + 1
    logits = model(input_ids=batch["input_ids"], attention_mask=batch["attention_mask"], logits_to_keep=keep, use_cache=False).logits
    return torch.nn.functional.cross_entropy(logits[:, :-1].float().flatten(0, 1), labels[:, -keep + 1:].flatten(), ignore_index=-100)


def learn_from(model, items: list, group: float, pad: int, device: str, scaler) -> float | None:
    """One batch forward and back. Too big for the card: do it in two halves. None when the loss is no number."""
    try:
        loss = answer_loss(model, collate(items, pad, device))
        if not torch.isfinite(loss):
            return None
        scaler.scale(loss / group).backward()
        return loss.item()
    except torch.OutOfMemoryError:
        if len(items) == 1:
            raise
    torch.cuda.empty_cache()
    middle = len(items) // 2
    parts = [learn_from(model, half, group * 2, pad, device, scaler) for half in (items[:middle], items[middle:])]
    return None if None in parts else sum(parts) / 2


@torch.no_grad()
def right_share(model, items: list, size: int, pad: int, device: str) -> float:
    """How often every word of the answer is the model's own first choice."""
    model.eval()
    good, total, items = 0, len(items), items[RANK::WORLD]
    for a in range(0, len(items), size):
        batch = collate(items[a:a + size], pad, device)
        labels = batch["labels"]
        first = int((labels != -100).float().argmax(1).min())
        keep = labels.shape[1] - first + 1
        logits = model(input_ids=batch["input_ids"], attention_mask=batch["attention_mask"], logits_to_keep=keep, use_cache=False).logits
        want = labels[:, -keep + 1:]
        good += int(((logits[:, :-1].argmax(-1) == want) | (want == -100)).all(1).sum())
    model.train()
    return together([good], device)[0] / total


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--data", default=str(Path(__file__).resolve().parent / "data"))
    p.add_argument("--out", required=True)
    p.add_argument("--epochs", type=float, default=2)
    p.add_argument("--hours", type=float, default=3, help="shorten the training to fit in this time")
    p.add_argument("--batch", type=int, default=8)
    p.add_argument("--group", type=int, default=2, help="batches per step")
    p.add_argument("--lr", type=float, default=1e-4)
    p.add_argument("--rank", type=int, default=16)
    p.add_argument("--steps", type=int, default=0, help="stop after this many steps, for a trial")
    p.add_argument("--half", action="store_true", help="16-bit floats even on a CPU, to try what a T4 does")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--adapter", help="go on from what an earlier training learned")
    p.add_argument("--skip", type=int, default=0, help="examples the earlier training already saw, one card, same data")
    o = p.parse_args()

    torch.manual_seed(o.seed)
    rng = random.Random(o.seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if WORLD > 1:
        if device == "cuda":
            torch.cuda.set_device(int(os.environ["LOCAL_RANK"]))
        dist.init_process_group("nccl" if device == "cuda" else "gloo", timeout=timedelta(hours=1))
    # A T4 only does 16-bit floats the old way. The model runs in those, while the add-on learns in 32.
    base = torch.float32 if device == "cpu" else torch.bfloat16 if torch.cuda.is_bf16_supported(including_emulation=False) else torch.float16
    if o.half:
        base = torch.float16

    tok = AutoTokenizer.from_pretrained(o.model)
    pad = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
    data = Path(o.data)
    train = [to_tokens(tok, r) for r in load(data / "train.jsonl")]
    held = [to_tokens(tok, r) for r in load(data / "held.jsonl")]
    if o.steps:
        held = held[:16]
    say(f"{len(train)} examples, {sum(len(a) + len(b) for a, b in train) / len(train):.0f} tokens each, {max(len(a) + len(b) for a, b in train)} at most")

    model = AutoModelForCausalLM.from_pretrained(o.model, dtype=base).to(device)
    say(f"{type(model).__name__}, {sum(x.numel() for x in model.parameters()) / 1e9:.2f}B, {base} on {device}")
    # Every linear layer of the text model, whatever kind of attention it belongs to.
    parts = sorted({n.rsplit(".", 1)[-1] for n, m in model.named_modules() if isinstance(m, torch.nn.Linear) and "layers." in n and "visual" not in n})
    say("Learning in:", ", ".join(parts))
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    if o.adapter:
        model = PeftModel.from_pretrained(model, o.adapter, is_trainable=True)
        say("Going on from", o.adapter)
    else:
        model = get_peft_model(model, LoraConfig(r=o.rank, lora_alpha=o.rank * 2, lora_dropout=0.05, target_modules=parts, task_type="CAUSAL_LM"))
    learn = [x for x in model.parameters() if x.requires_grad]
    for x in learn:
        x.data = x.data.float()
        if WORLD > 1:
            dist.broadcast(x.data, 0)       # every card starts from the same numbers
    model.print_trainable_parameters()
    # The first switch to each mode downloads faster code and checks its signature. Two processes doing
    # that at once trip over each other's files, so the first card goes first.
    if WORLD > 1 and RANK:
        dist.barrier()
    model.eval()
    model.train()
    if WORLD > 1 and not RANK:
        dist.barrier()

    optim = torch.optim.AdamW(learn, lr=o.lr, weight_decay=0.01)
    scaler = torch.amp.GradScaler(device, enabled=base == torch.float16, init_scale=1024)
    size, group = o.batch, o.group
    per_epoch = math.ceil(len(train) / size / group / WORLD)
    planned = o.steps or int(per_epoch * o.epochs) - o.skip // (size * group * WORLD)
    say(f"Before: {right_share(model, held, size, pad, device):.0%} right on apps kept out of training")

    start, step, total, recent, bad = time.time(), 0, planned, [], 0
    # Both cards' shares are cut from one batch, so they read about as much and neither waits for the other.
    def deal(items: list) -> list:
        return [part for b in batches(items, size * WORLD, rng) if (part := b[RANK::WORLD])]

    queue: list = []
    if o.skip:                  # the same shuffle as last time, minus what was taken from its end
        first = batches(train, size, rng)
        queue = deal([x for b in first[:len(first) - o.skip // size] for x in b])
        say(f"{len(queue) * size * WORLD} examples it hasn't seen yet come first")
    while step < total:
        rate = o.lr * min(1, (step + 1) / 20) * max(0.05, 0.5 * (1 + math.cos(math.pi * step / total)))
        for g in optim.param_groups:
            g["lr"] = rate
        for _ in range(group):
            if not queue:
                queue = deal(train)
            loss = learn_from(model, queue.pop(), group, pad, device, scaler)
            if loss is None:
                bad += 1
                if bad > 20:
                    raise SystemExit("The numbers blew up more than 20 times. Stopping.")
                continue
            recent.append(loss)
        share_gradients(learn)
        scaler.unscale_(optim)
        torch.nn.utils.clip_grad_norm_(learn, 1.0)
        scaler.step(optim)
        scaler.update()
        optim.zero_grad(set_to_none=True)
        step += 1
        took = time.time() - start
        if step == 30 and not o.steps:
            pace = together([took / step], device)[0] / WORLD
            fits = int(o.hours * 3600 / pace)
            total = max(40, min(planned, fits))
            say(f"{took / step:.1f} s a step, so {total} steps ({total / per_epoch:.1f} times through) in about {total * took / step / 60:.0f} min")
        if step % 25 == 0 or step == total:
            memory = f", {torch.cuda.max_memory_allocated() / 2**30:.1f} GB" if device == "cuda" else ""
            say(f"step {step}/{total}  loss {sum(recent[-50:]) / max(1, len(recent[-50:])):.4f}  {took / step:.1f} s a step{memory}" + (f"  {bad} skipped" if bad else ""))
        if step in (total // 3, 2 * total // 3) and step > 5:
            say(f"  {right_share(model, held, size, pad, device):.0%} right on apps kept out of training")
    after = right_share(model, held, size, pad, device)
    say(f"After: {after:.0%} right on apps kept out of training")

    if RANK:
        dist.barrier()
        return
    out = Path(o.out)
    model.save_pretrained(out / "adapter")
    model = model.merge_and_unload()
    model.save_pretrained(out, safe_serialization=True)
    tok.save_pretrained(out)
    (out / "how.json").write_text(json.dumps({"model": o.model, "examples": len(train), "steps": total, "minutes": round((time.time() - start) / 60), "held_right": after}))
    say(f"Saved to {out}")
    if WORLD > 1:
        dist.barrier()


if __name__ == "__main__":
    main()
