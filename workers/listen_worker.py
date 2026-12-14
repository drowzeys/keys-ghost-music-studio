"""The listening model: describe an uploaded recording (genre, mood, instruments, vocals, energy, sections).

Runs one model in its own process (bf16 on the GPU), captions each file given, and prints/writes JSON with the text,
timings and memory. Used both by the model bake-off (tests/listen/bench.py) and by the app (gms/listen.py).

    listen_worker.py <model> <out.json> <audio> [<audio> ...]

<model> is one of the MODELS keys; weights come from $GMS_LISTEN_MODELS/<folder>.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(os.environ.get("GMS_LISTEN_MODELS", str(Path.home() / "models" / "gms-models" / "listen")))
SR = 16000
MAX_S = float(os.environ.get("GMS_LISTEN_MAX_S", 240))  # longest stretch of a recording the model hears

# the same question for the models that take one; the ACE captioner has its own fixed prompt
ASK = ("Describe this music in detail for a music producer: the genre and style, the mood and energy, every instrument "
       "you hear, the vocals (male or female, sung or rapped, or instrumental), the tempo in BPM and the key, and the "
       "song's structure section by section with rough times.")

MODELS = {
    "acestep-captioner": {"folder": "acestep-captioner", "prompt": "*Task* Describe this audio in detail"},
    "moss-music": {"folder": "MOSS-Music-8B-Instruct", "prompt": ASK},
    "music-flamingo": {"folder": "music-flamingo-hf", "prompt": ASK},
}


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gms import machine  # noqa: E402  (stdlib only: /proc/meminfo on Linux, vm_stat on macOS)


def mem_available_gib() -> float:
    return machine.available_gib()


def gpu_device() -> str:
    """CUDA on Linux, Metal (MPS) on a Mac with Apple silicon; GMS_DEVICE overrides."""
    import torch
    return os.environ.get("GMS_DEVICE") or ("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")


DEV = None


class Floor(threading.Thread):
    """The lowest MemAvailable seen while the model runs (the box's unified memory, which is what the guard watches)."""

    def __init__(self):
        super().__init__(daemon=True)
        self.low = mem_available_gib()
        self.on = True

    def run(self):
        while self.on:
            self.low = min(self.low, mem_available_gib())
            time.sleep(0.25)


def load_audio(path: str, max_s: float = MAX_S) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-t", str(max_s), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


class Model:
    def __init__(self, name: str):
        import torch
        self.torch = torch
        self.name = name
        self.spec = MODELS[name]
        path = str(ROOT / self.spec["folder"])
        dt = torch.bfloat16  # straight onto the GPU (device_map): a CPU copy first doubled the memory and failed at 20 GB free
        if name == "acestep-captioner":
            from transformers import Qwen2_5OmniForConditionalGeneration, Qwen2_5OmniProcessor
            self.model = Qwen2_5OmniForConditionalGeneration.from_pretrained(path, dtype=dt, enable_audio_output=False, device_map=DEV).eval()
            if hasattr(self.model, "disable_talker"):
                self.model.disable_talker()
            self.proc = Qwen2_5OmniProcessor.from_pretrained(path)
        elif name == "music-flamingo":
            from transformers import AudioFlamingo3ForConditionalGeneration, AutoProcessor
            self.model = AudioFlamingo3ForConditionalGeneration.from_pretrained(path, dtype=dt, device_map=DEV).eval()
            self.proc = AutoProcessor.from_pretrained(path)
        elif name == "moss-music":
            from transformers import AutoModel, AutoProcessor
            from transformers.dynamic_module_utils import get_class_from_dynamic_module
            from transformers import AutoConfig, PretrainedConfig
            import transformers.models.whisper.modeling_whisper as W
            orig = W.WhisperEncoderLayer.forward

            def layer_forward(self, hidden_states, attention_mask, layer_head_mask=None, output_attentions=False, **kw):
                out = orig(self, hidden_states, attention_mask, **kw)  # 5.x returns the tensor; MOSS's encoder takes [0]
                return out if isinstance(out, tuple) else (out,)

            W.WhisperEncoderLayer.forward = layer_forward
            cls = get_class_from_dynamic_module("modeling_moss_music.MossMusicModel", path)
            cfg = AutoConfig.from_pretrained(path, trust_remote_code=True)
            if isinstance(cfg.audio_config, dict):  # written for transformers 4.57: under 5.x the encoder's config stays a dict
                cfg.audio_config = PretrainedConfig(**cfg.audio_config)
            self.model = cls.from_pretrained(path, config=cfg, dtype=dt, trust_remote_code=True, device_map=DEV).eval()
            self.proc = AutoProcessor.from_pretrained(path, trust_remote_code=True)
        else:
            raise SystemExit(f"unknown model {name}")

    def describe(self, wav: np.ndarray, max_new: int = 700) -> str:
        torch = self.torch
        prompt = self.spec["prompt"]
        if self.name == "acestep-captioner":
            conv = [{"role": "system", "content": [{"type": "text", "text": "You are Qwen, a virtual human developed by the Qwen Team, Alibaba Group, capable of perceiving auditory and visual inputs, as well as generating text and speech."}]},
                    {"role": "user", "content": [{"type": "audio", "audio": "x"}, {"type": "text", "text": prompt}]}]
            text = self.proc.apply_chat_template(conv, add_generation_prompt=True, tokenize=False)
            inputs = self.proc(text=text, audio=[wav], sampling_rate=SR, return_tensors="pt", padding=True)
            inputs = {k: (v.to(DEV, dtype=torch.bfloat16) if v.is_floating_point() else v.to(DEV)) for k, v in inputs.items()}
            with torch.inference_mode():
                # the thinker is the text half of Omni; with the talker left out, the wrapper's generate() still reaches for it
                out = self.model.thinker.generate(**inputs, max_new_tokens=max_new, do_sample=False)
            ids = out[0] if not isinstance(out, tuple) else out[0][0]
            return self.proc.batch_decode(ids[None, inputs["input_ids"].shape[1]:], skip_special_tokens=True)[0].strip()
        if self.name == "music-flamingo":
            conv = [{"role": "user", "content": [{"type": "text", "text": prompt}, {"type": "audio", "audio": wav}]}]
            batch = self.proc.apply_chat_template(conv, tokenize=True, add_generation_prompt=True, return_dict=True, sampling_rate=SR)
            batch = {k: (v.to(DEV, dtype=torch.bfloat16) if v.is_floating_point() else v.to(DEV)) for k, v in batch.items()}
            with torch.inference_mode():
                out = self.model.generate(**batch, max_new_tokens=max_new, do_sample=False)
            return self.proc.batch_decode(out[:, batch["input_ids"].shape[1]:], skip_special_tokens=True)[0].strip()
        # moss-music
        inputs = dict(self.proc(text=prompt, audios=[wav], return_tensors="pt"))
        inputs["audio_input_mask"] = inputs["input_ids"] == self.proc.audio_token_id  # the processor leaves this to its own app
        inputs = {k: (v.to(DEV, dtype=torch.bfloat16) if hasattr(v, "is_floating_point") and v.is_floating_point() else
                      (v.to(DEV) if hasattr(v, "to") else v)) for k, v in inputs.items()}
        # a plain greedy loop: its prepare_inputs_for_generation (written for transformers 4.57) feeds the audio again on
        # every step under 5.x; here the audio goes in once and the rest runs from the KV cache
        from transformers import DynamicCache
        eos = {self.model.generation_config.eos_token_id} if isinstance(self.model.generation_config.eos_token_id, int) else set(self.model.generation_config.eos_token_id or [])
        eos |= {151645, 151643}
        cache = DynamicCache()
        got = []
        with torch.inference_mode():
            out = self.model(**inputs, past_key_values=cache, use_cache=True)
            for _ in range(max_new):
                nxt = int(out.logits[0, -1].argmax())
                if nxt in eos:
                    break
                got.append(nxt)
                out = self.model(input_ids=torch.tensor([[nxt]], device=DEV), past_key_values=out.past_key_values, use_cache=True)
        return self.proc.tokenizer.decode(got, skip_special_tokens=True).strip()


def main():
    global DEV
    DEV = gpu_device()
    name, out_path, files = sys.argv[1], Path(sys.argv[2]), sys.argv[3:]
    floor = Floor(); floor.start()
    before = mem_available_gib()
    t0 = time.time()
    m = Model(name)
    load_s = time.time() - t0
    torch = m.torch
    results = []
    for f in files:
        wav = load_audio(f)
        t1 = time.time()
        try:
            text = m.describe(wav)
            err = None
        except Exception as e:  # noqa: BLE001
            import traceback
            text, err = "", f"{type(e).__name__}: {e} | " + traceback.format_exc()[-1500:]
        results.append({"file": f, "seconds": round(time.time() - t1, 2), "audio_s": round(len(wav) / SR, 1), "text": text, "error": err})
        print(json.dumps(results[-1])[:400], flush=True)
    floor.on = False
    report = {"model": name, "load_s": round(load_s, 1), "gpu_peak_gib": round((torch.cuda.max_memory_allocated() if DEV == "cuda" else
                                                                  torch.mps.driver_allocated_memory() if DEV == "mps" else 0) / 2**30, 2),
              "memavailable_before_gib": round(before, 1), "memavailable_low_gib": round(floor.low, 1),
              "memavailable_drop_gib": round(before - floor.low, 1), "results": results}
    out_path.write_text(json.dumps(report, indent=1))
    print("wrote", out_path)


if __name__ == "__main__":
    main()
