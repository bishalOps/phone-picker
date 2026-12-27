"""What runs on the GPU machine. `look` only reports what's there."""
import subprocess
import sys


def look() -> None:
    for cmd in ("nvidia-smi", "python --version", "nproc", "free -g", "df -h /kaggle/working /tmp",
                "pip list 2>/dev/null | grep -iE '^(torch|transformers|peft|accelerate|trl|gguf|tokenizers|numpy|triton) '",
                "curl -sSI https://huggingface.co/Qwen/Qwen3.5-2B/resolve/main/config.json | head -1",
                "curl -s https://huggingface.co/Qwen/Qwen3.5-2B/resolve/main/config.json | head -60",
                "curl -s https://api.github.com/repos/ggml-org/llama.cpp/releases/latest | grep browser_download_url | grep ubuntu"):
        print(f"\n$ {cmd}", flush=True)
        subprocess.run(cmd, shell=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["look"]:
        look()
    else:
        sys.exit(f"Unknown job: {sys.argv[1:]}")
