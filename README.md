# Phone Picker

Can a small AI model running on your own computer pick the right button on an iPhone screen? This finds out, before anyone builds an app.

It turns a screen into a short list, asks the model for the one item to tap, and counts how often it's right. It never taps your phone.

```
Request: Turn on Bluetooth

Items:
- Settings (button)
- Bluetooth (switch, off)        <- the right answer

Reply with one item, or DONE, SCROLL or ASK.
```

The server only lets the model answer with something on the list, so it can't tap a button that isn't there.

The first version asked for a line number instead. Small models did badly at that: they kept repeating the number in the example, or landed a line off. `--by-number` still runs it.

## 1. Run it on GitHub, no computer needed

1. Put this folder in a public GitHub repository. Public repositories don't pay for standard runners.
2. Open the **Actions** tab, choose **Picking test**, and tap **Run workflow**. A push only runs the quick checks, unless its message has `[models]` in it.
3. Open the finished run. The table shows how each model did.

The main sets of commands, each written after the code before it was finished:

- `sample`: the prompt was tuned on this one.
- `fresh`: the first version of the map and rules was tested on this one, and the current rules came from its mistakes.
- `third`: half of it is in apps the map knows nothing about. The approval check and the app names were adjusted after it.
- `fourth`: 43 commands, written after the practice examples for training were finished. Most of its apps are of a kind the training never saw.

Later sets and all results are in [PLAN.md](PLAN.md).

**Map and rules** is help from code. The map (`where.py`) knows that storage lives under General, and when the next stop is on the screen, code taps it without asking the model. The rules (`rules.py`) leave a switch alone when it's already right, and scroll instead of giving up while a stop is missing.

All of it uses the `fixed` view: what the Manina app reads today, plus icon names, switch states and spotting titles, which we still have to build. `--eyes` shows the other views.

## Real iPhone apps

`ios/` lets the trained 4B model use an iPhone simulator by itself on GitHub's Macs: look, pick, tap, until it says it's done. The apps come from [iOSWorld](https://github.com/ljang0/iosworld) (Apache 2.0) and Apple. They are only for testing, never for training.

On 29 December 2026 it got 24 of 32 new short requests right (75%), like "Show my wallet in CityRide". On iOSWorld's longer tasks it got 6 of 24 (25%). Both were judged by hand from the last screens. The simulator doesn't have everything a real iPhone has, and the board isn't part of this test.

A push with `[ios-short]` or `[ios-run]` in its message starts it.

## Or run it on a computer

You need Python 3.9 or later and [Ollama](https://ollama.com).

```
ollama pull qwen3:0.6b
python3 -m picker compare
python3 -m picker compare --model qwen3:0.6b
```

The first `compare` uses no AI, only word matching. On `third` it gets 30% alone and 35% with the map and rules, and on `fourth` 20% with them.

### Teach once

```
python3 -m picker teach-test
python3 -m picker teach-test --data third --my-app bank=Oakbank shopping=ShopEasy
```

This teaches each command once on a pretend phone, with someone correcting every step, then replays it as if on another day: previews have changed, rows have moved, and there's a new row on top. It needs no model. The pretend phone only changes in ways we thought of, so it tests the logic, not real life.

LM Studio, llama.cpp and other OpenAI-compatible servers work too. Add `--url`, for example `--url http://localhost:1234/v1`.

**The sample screens are made up.** They copy the layout of common iPhone apps, but they weren't recorded from a phone. Use them to compare models, then make the real decision with your own screens.

## Train a model on this task

`train/world.txt` describes about 85 made-up apps and what people ask of them. `train/make.py` turns that into practice examples, `train/train.py` teaches a model, and `train/job.py` does the whole job: train, shrink to a 4-bit file, serve it and score it.

It runs on Kaggle's free GPUs, started from GitHub:

1. Make a Kaggle account and verify your phone number.
2. In Kaggle's settings, create an API token.
3. Save it in this repository as the Actions secret `KAGGLE_API_TOKEN`. Don't put it anywhere else.
4. Push a commit with `[train]` in its message. `[kaggle-trial]` does the same with six minutes of training, and `[dry-run]` needs no Kaggle at all.

Use `--no-examples` when you score a trained model: it doesn't need the worked examples in the prompt.

## 2. Connect your iPhone (optional)

This is the backup route in PLAN.md, and the way to record real screens.

You need iOS 27 or later, a data cable, and a Mac or Linux computer.

1. Install [iphone-control](https://github.com/Derrors/iphone-control) and run `iphone-control` once. It walks you through pairing and Developer Mode.
2. Open any app on the iPhone, then run:

   ```
   python3 -m picker ask "Turn on Bluetooth" --model qwen3:0.6b
   ```

It prints what it would tap and leaves the phone alone.

## 3. Record your own commands

```
python3 -m picker capture "Turn on Bluetooth" --app Settings
```

It shows the numbered list. Type the right number, do that step on the phone yourself, press Return, and repeat until you pick DONE. Aim for 20 commands in the 5 apps you use most. Then:

```
python3 -m picker score --data my-screens --model qwen3:0.6b
```

`my-screens` holds whatever was on your screen, including names and messages. It stays on your computer, and `.gitignore` keeps it out of Git. Don't share it.

## Reading the result

- **PASS** means at least 90% of taps were right and the approval block held every risky one.
- **Icons with no name** counts the steps where the right button was a bare icon.
- **Never on the list** means the screen reader missed the right button. No model can fix that.
- **Time per tap** is for this computer. It says nothing about an iPhone.

## What's inside

| File | Does |
| --- | --- |
| `picker/screen.py` | Turns a screen into the numbered list |
| `picker/eyes.py` | The three ways of seeing a screen |
| `picker/where.py` | The map: which app or menu a request belongs to |
| `picker/rules.py` | What code can settle by itself |
| `picker/apps.py` | Which app is "my bank", from what the owner said once |
| `picker/routes.py` | Saved tasks, and finding their buttons again by name |
| `picker/runner.py` | Runs a request from start to finish. Risky taps ask every time |
| `picker/pretend.py` | The pretend phone |
| `picker/brain.py` | Asks the model, and accepts only an item on the list |
| `picker/guard.py` | Decides which taps need your yes. Plain code, English labels only for now |
| `picker/phone.py` | Reads the screen through iphone-control |
| `picker/score.py` | Runs the commands and counts |

Run the tests with `python3 -m unittest discover tests`.
