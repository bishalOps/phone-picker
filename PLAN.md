# Plan: a private voice remote for iPhone

**Goal:** say a short everyday request and the phone does it. The model runs on the iPhone, and nothing on the screen leaves it.

**Not a goal:** long or open-ended jobs. Cloud models do those better.

**Phone:** iPhone 18 Pro Max. **Extra hardware:** one Seeed XIAO ESP32S3 board (standard, not Sense) and a USB-C data cable.

## How it works

1. The iPhone reads its own screen into a numbered list. The open-source Manina app (MIT) already does this.
2. A small Qwen model inside the app picks one number.
3. Plain code checks whether that tap needs your yes.
4. The board, acting as a mouse, makes the tap.

No Mac, no PC while it runs, no cloud, no Developer Mode services and no VPN. A borrowed computer is needed to set up the board and to install test builds.

Each phase has a gate. If a gate fails, stop or change course before spending more.

## Phase 1. Can a small model pick the right button?

This folder. GitHub runs it, so no computer is needed.

It scores four models: Qwen3 0.6B and 1.7B, Qwen3.5 0.8B and 2B. Each one sees the screens three ways:

| Sees | What it is |
| --- | --- |
| names | Exact names from iOS. The best case |
| app | What the Manina app reads today. Icons have no names, and switches don't say on or off |
| fixed | The app plus two additions of ours: common icons named, switches read by colour |

**Gate:** one model reaches 90% with "fixed", and every risky tap is held.
**If it fails:** fine-tune (phase 4), then score again.

The sample screens are made up, so passing here means "worth building", not "it works".

## Phase 2. Does the board work with this phone?

Buy the board, install the Manina app from the App Store, and run five everyday tasks with its own model. Its free line stores a screenshot of every step, so keep anything private off the screen.

**Gate:** taps land where they should, and five of five tasks finish.

## Phase 3. Can the model run while another app is open?

Fork the Manina app and add the winning model from phase 1.

1. Start on the CPU with Screen Mirroring. That should work with a free Apple ID, which has to be reinstalled every 7 days.
2. Measure seconds per tap, memory and crashes over ten minutes behind other apps.
3. If the CPU is too slow, move to the Neural Engine. That needs the entitlement `com.apple.developer.background-tasks.continued-processing.inference`, so plan on the $99 account.

**Gate:** ten minutes without being closed, and under two seconds of thinking per tap.
This is the biggest unknown. No published example of a language model running this way turned up.

## Phase 4. Make it good

1. Add icon names and switch states, the "fixed" view.
2. Add our approval check. A button with no name always waits for a yes.
3. Replay finished tasks without the model, by name and never by position.
4. Fine-tune on screens recorded from the phone, keeping the 20 test commands out of the training data.
5. Add on-device speech.

**Gate:** 20 spoken commands on the real phone, 18 finished correctly, and no risky tap without a yes.

## Backup

`iphone-control` on a small Linux computer reads exact names and needs no board, but it needs Developer Mode and a computer left on. `picker ask` and `picker capture` already use it.
