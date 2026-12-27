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
2. Open the **Actions** tab, choose **Picking test**, and tap **Run workflow**.
3. Open the finished run. The table shows how each model did.

Each model runs four times: on two sets of 20 commands, with and without help from code.

- `sample` is the set the prompt was tuned on. `fresh` was written afterwards, on new screens, and is the fair one.
- **Map and rules** is that help. The map (`where.py`) tells the model that storage lives under General. The rules (`rules.py`) leave a switch alone when it's already right.

All of it uses the `fixed` view: what the Manina app reads today, plus icon names and switch states, which we still have to build. `--eyes` shows the other views.

## Or run it on a computer

You need Python 3.9 or later and [Ollama](https://ollama.com).

```
ollama pull qwen3:0.6b
python3 -m picker compare
python3 -m picker compare --model qwen3:0.6b
```

The first `compare` uses no AI, only word matching. It gets 42% to 43% alone and 50% to 58% with the map and rules. A model has to beat that clearly to be worth using.

LM Studio, llama.cpp and other OpenAI-compatible servers work too. Add `--url`, for example `--url http://localhost:1234/v1`.

**The sample screens are made up.** They copy the layout of common iPhone apps, but they weren't recorded from a phone. Use them to compare models, then make the real decision with your own screens.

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
| `picker/rules.py` | Two sure things about switches |
| `picker/brain.py` | Asks the model, and accepts only an item on the list |
| `picker/guard.py` | Decides which taps need your yes. Plain code, English labels only for now |
| `picker/phone.py` | Reads the screen through iphone-control |
| `picker/score.py` | Runs the commands and counts |

Run the tests with `python3 -m unittest discover tests`.
