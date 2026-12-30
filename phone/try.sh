#!/bin/bash
# Runs the test app in the simulator with the real model, then asks the usual server the same questions.
set -euo pipefail
mkdir -p tried llama
tar xzf app/sim.tgz
arch=$([[ $(uname -m) == arm64 ]] && echo arm64 || echo x64)
curl -fsSL "https://github.com/ggml-org/llama.cpp/releases/download/$LLAMA/llama-$LLAMA-bin-macos-$arch.tar.gz" | tar xz -C llama
split=$(find llama -name llama-gguf-split | head -1); server=$(find llama -name llama-server | head -1)
"$split" --split --split-max-size 1900M model/picker-4b.gguf picker-4b > /dev/null; ls -la picker-4b-*.gguf      # a download can't be over 2 GB

id=$(xcrun simctl list devices available | grep -m1 "iPhone 17 Pro (" | grep -oE "[0-9A-F-]{36}")
app=io.github.bishalops.phonepicker
xcrun simctl boot "$id"; xcrun simctl bootstatus "$id" > /dev/null
xcrun simctl install "$id" PhonePicker.app
home=$(xcrun simctl get_app_container "$id" $app data)/Documents; mkdir -p "$home"
shot() { xcrun simctl io "$id" screenshot "tried/$1.png" > /dev/null 2>&1 || true; }
wait_for() {    # a word in the output, and how many minutes at most
  for _ in $(seq $(($2 * 6))); do grep -q "$1" tried/log.txt && return 0; sleep 10; done
  echo "gave up waiting for $1"; return 1
}

xcrun simctl launch "$id" $app; sleep 8; shot 1-empty; xcrun simctl terminate "$id" $app
mv picker-4b-*.gguf "$home/"        # where the download would put them
: > tried/log.txt
xcrun simctl launch --stdout="$PWD/tried/log.txt" --stderr="$PWD/tried/errors.txt" "$id" $app -auto speed -few 20
sleep 100; shot 2-speed
for _ in $(seq 240); do [[ $(python3 -c "import json;print(len(json.load(open('$home/results.json'))['speeds']))" 2>/dev/null || echo 0) == 2 ]] && break; sleep 10; done
sleep 3; shot 3-speed-done; cat "$home/results.json"; echo; xcrun simctl terminate "$id" $app

echo "--- behind another app"
xcrun simctl launch --stdout="$PWD/tried/log2.txt" --stderr="$PWD/tried/errors2.txt" "$id" $app -auto behind -minutes 4
sleep 60; shot 4-behind; xcrun simctl launch "$id" com.apple.Preferences; sleep 150; shot 5-other-app
xcrun simctl launch "$id" $app; sleep 100; shot 6-back
cat "$home/results.json"; echo; cat tried/log2.txt
cp "$home/results.json" tried/; xcrun simctl shutdown "$id"

echo "--- the usual server, same questions"
"$server" -m model/picker-4b.gguf --port 8080 -c 8192 -np 1 -ngl 0 --jinja --chat-template-kwargs '{"enable_thinking": false}' > server.log 2>&1 &
curl -fsS --retry 60 --retry-all-errors --retry-delay 2 http://127.0.0.1:8080/health; echo
python3 phone/compare.py tried/log.txt http://127.0.0.1:8080 | tee tried/compare.txt
