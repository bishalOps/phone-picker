# Plan: a private voice remote for iPhone

**Goal:** say a short everyday request and the phone does it. The model runs on the iPhone, and nothing on the screen leaves it.

**Not a goal:** long or open-ended jobs. Cloud models do those better.

**Phone:** iPhone 18 Pro Max. **Extra hardware:** one Seeed XIAO ESP32S3 board (standard, not Sense) and a USB-C data cable.

## How it works

1. The iPhone reads its own screen into a list. The open-source Manina app (MIT) already does this.
2. A small Qwen model inside the app picks one item by name.
3. Plain code checks whether that tap needs your yes.
4. The board, acting as a mouse, makes the tap.

No Mac, no PC while it runs, no cloud, no Developer Mode services and no VPN. A borrowed computer is needed to set up the board and to install test builds.

Each phase has a gate. If a gate fails, stop or change course before spending more.

## Phase 1. Can a small model pick the right button?

This folder. GitHub runs it, so no computer is needed.

**First results, 26 December 2026** (taps right on the `sample` set, `fixed` view, no map or rules):

| Model | Answering by number | Answering by name |
| --- | --- | --- |
| Qwen3 0.6B | 12% | 40% |
| Qwen3.5 0.8B | 45% | 43% |
| Qwen3 1.7B | 43% | 64% |
| Qwen3.5 2B | 40% | 76% |

The two smallest are out: word matching with no AI gets 43%.

**Second run, 27 December 2026** (the `fresh` set, first version of the map and rules):

| Model | Alone | With map and rules | Whole commands |
| --- | --- | --- | --- |
| Word matching | 42% | 58% | 7 of 20 |
| Qwen3 1.7B | 63% | 74% | 10 of 20 |
| Qwen3.5 2B | 67% | 74% | 12 of 20 |
| Qwen3.5 4B | 81% | 81% | 15 of 20 |

**Third run, 27 December 2026** (the `third` set, code follows the map by itself):

| Model | Taps right | Whole commands |
| --- | --- | --- |
| Word matching | 35% | 1 of 20 |
| Qwen3.5 2B | 65% | 8 of 20 |
| Qwen3.5 4B | 79% | 11 of 20 |

The 4B gets 100% on `sample` and 86% on `fresh`, which the rules were tuned on. On requests it hasn't seen it lands near 80% each time, so the gate isn't met.

**Before training, 27 December 2026** (the `fourth` set, 87 taps, map and rules on). This is the score to beat:

| Model | Taps right | Whole commands |
| --- | --- | --- |
| Word matching | 20% | 5 of 43 |
| Qwen3.5 2B | 61% | 20 of 43 |
| Qwen3.5 4B | 71% | 24 of 43 |

**After training, 27 December 2026** (first round, Kaggle, two T4s, thinking off, no worked examples in the prompt). "Untrained" is the better of two runs, on GitHub and on Kaggle.

| `fourth`, 87 taps | Untrained | Trained |
| --- | --- | --- |
| Qwen3.5 2B, taps right | 61% | 77% |
| Qwen3.5 2B, whole commands | 20 of 43 | 26 of 43 |
| Qwen3.5 4B, taps right | 74% | 89% (77 of 87) |
| Qwen3.5 4B, whole commands | 26 of 43 | 33 of 43 |

- The bar is 90%, so the 4B misses it by two taps. The 2B is clearly behind.
- On the older sets, which were partly tuned on, the trained 4B gets 95% (`third`), 95% (`fresh`) and 98% (`sample`).
- The 4B only got through 0.7 of the examples before the three-hour cap (402 steps at 22.5 s). On apps kept out of training it was still improving at the end: 87%, 88%, 90%.
- What still goes wrong: saying DONE one tap early, taking the tab with the same name as the screen, and apps whose name says little (LittleLog, Fetchly). One miss is the map's: it reads "call off the order" as a phone call.
- The next round trains only the 4B, all the way through. A fifth set, written before that round is scored, has to confirm the result.

**Checked on a fifth set, 27 December 2026** (57 commands, 124 taps, written after training, nothing changed in between). The 89% didn't hold:

| `fifth`, map and rules on | Untrained | Trained |
| --- | --- | --- |
| Qwen3.5 2B, taps right | 52% | 75% |
| Qwen3.5 2B, whole commands | 23 of 57 | 30 of 57 |
| Qwen3.5 4B, taps right | 65% | 79% (98 of 124) |
| Qwen3.5 4B, whole commands | 24 of 57 | 33 of 57 |

More than half of the 4B's misses are on the Home Screen: choosing an app from its name alone, when the name says little (Tidewise, Quillbox, Staykey). Three of them are the map's, which sent the request to the wrong app before the model was asked. So before training again:

- Give the model a short note on what each installed app is for, and practise with such notes.
- Let the map speak up only when it's sure.
- Practise more roundabout requests and more kinds of apps.
- Decide on a sixth set.

**Real apps only, 27 December 2026.** Two new sets, no invented names. `top`: 262 apps in 18 categories, one request each, on a Home Screen of about 30 real apps. Half of the categories come from the App Store's own charts, the rest from me. `real`: 71 tasks (162 taps) in 43 real apps. For nine of them I checked button names against help pages; the other screens are from what I know of the apps, not from a phone. Scores of the trained 4B, map and rules off:

| | No app notes | With app notes |
| --- | --- | --- |
| Opening the right app, `top` | 246 of 262 (94%) | 259 of 262 (99%) |
| Opening the right app, `real` | 41 of 49 (84%) | 48 of 49 (98%) |
| Taps inside the apps, `real` | 97 of 113 (86%) | 95 of 113 (84%) |
| All taps, `real` | 138 of 162 (85%) | 143 of 162 (88%) |
| Whole tasks, `real` | 50 of 71 | 56 of 71 |

- The same 4B before training, with app notes: `top` 213 of 262 (81%), `real` 112 of 162 (69%), 35 of 71 tasks. So the training is worth 18 to 19 points.
- I wrote the notes and the requests, so 99% is on the kind side. Real people will ask odder things.
- The notes (`picker/about.py`, about 430 apps) fix choosing the app. They aren't shown inside apps, so the difference there is noise: a tap or two between runs.
- Apps the training never had do as well inside (30 of 35) as the ones it had (65 of 78).
- The map hurts when it chooses the app: on `top` it stepped in 7 times and was wrong 7 times. Over all sets it was wrong 12 times out of 31. Since then it leaves the Home Screen to the model.
- Left to fix: taps inside apps. Too early DONE, tapping a label or heading instead of the control, and menus behind a "More" button.

**Second training, started 27 December 2026.** One 4B, 43,000 examples:

- 25,400 taps by real people in about 750 real apps, from Google's [AndroidControl](https://github.com/google-research/google-research/tree/master/android_control) (Apache 2.0). `train/android.py` turns its item lists into ours. Android's own Settings and system screens are left out, buttons get their iPhone names, no app gives more than 100 taps, and scrolls that only looked around are dropped.
- 17,600 iPhone examples from `world.txt`, now with real app names only and app notes on the Home Screens.
- The test on real screens: 80 whole recordings (307 taps) in 46 apps that Google set aside. A person's way isn't always the only right one, so this score runs low. Compare models with it, don't read it as a success rate.
- What the first 4B gets on it, trained only on my invented screens: 205 of 307 taps (67%), 26 of 80 recordings from start to end. Its most common mistake is saying DONE too early.
- The rule for keeping the new model: better on the set-aside apps, and no worse on the iPhone sets (`real`, `top`).

**Result, 28 December 2026: keep the new one.** Both models with app notes on, map and rules off:

| Set | First 4B | New 4B |
|---|---|---|
| Real recordings, apps set aside | 205 of 307 taps (67%), 26 of 80 recordings | 219 of 307 (71%), 31 of 80 |
| `real`, iPhone | 143 of 162 (88%), 56 of 71 tasks | 149 of 162 (92%), 60 of 71 |
| `top`, opening the right app | 259 of 262 (99%) | 257 of 262 (98%) |
| `fifth` | 96 of 124 (77%), 32 of 57 | 103 of 124 (83%), 39 of 57 |
| `fourth` | 76 of 87 (87%), 32 of 43 | 74 of 87 (85%), 31 of 43 |
| `third` | 40 of 43, 17 of 20 | 43 of 43, 20 of 20 |
| `fresh` | 39 of 43, 16 of 20 | 39 of 43, 16 of 20 |
| `sample` | 40 of 42, 18 of 20 | 40 of 42, 18 of 20 |

- Android recordings didn't hurt the iPhone sets. Over the seven iPhone sets it went from 693 to 705 of 763 taps. One or two taps either way is noise.
- Every risky tap it picked was held for a yes.
- It only saw 18,300 of the 43,000 examples (43%). The two-GPU start crashed in the first two minutes (both processes set up the same download at once), and the job went on with one GPU, as planned for that case. The rest runs in `phone-picker-more`, on both GPUs, from where this one stopped.

**The rest of the examples, same day: not kept.** Both GPUs worked (11.9 seconds a step instead of 24), and it went through the 24,700 examples left over.

| Set | Kept 4B (`phone-picker-real`) | After the rest (`phone-picker-more`) |
|---|---|---|
| Real recordings, apps set aside | 219 of 307 taps (71%), 31 of 80 | 227 of 307 (74%), 29 of 80 |
| `real`, iPhone | 149 of 162, 60 of 71 | 148 of 162, 60 of 71 |
| `top`, opening the right app | 257 of 262 | 251 of 262 |
| `fifth` | 103 of 124, 39 of 57 | 100 of 124, 34 of 57 |
| `fourth` | 74 of 87, 31 of 43 | 73 of 87, 31 of 43 |
| `third`, `fresh`, `sample` | 122 of 128 | 121 of 128 |
| All seven iPhone sets | 705 of 763 (92%) | 693 of 763 (91%) |

- By the rule set before the run (better on the set-aside apps and no worse on iPhone), the earlier one stays.
- Half of what it lost is choosing the app. The recordings have no Home Screens, and it now leans to Apple's own apps (Phone, Calendar, Music) where another app was meant.
- If we train again: fewer recordings and more Home Screens in the mix.

**Real iPhone apps, 28 December 2026.** The kept 4B used an iPhone 17 Pro simulator by itself on GitHub's Macs, from the Home Screen on, with nobody correcting it. The apps are iOSWorld's (25 of 26 build) and Apple's own. I judged every task from the last screens and counted only those that really ended right.

| Test | Ended right |
|---|---|
| Short requests I wrote for these apps (`ios/short.json`) | 31 of 51 (61%) |
| iOSWorld's own one-app tasks, without the part that asks for an answer back (`ios/iosworld.json`) | 8 of 26 (31%) |

- Left out: seven short requests. Four ran after the phone had been switched to Spanish, two use buttons that do nothing in those apps, and QuickChat doesn't build. One iOSWorld task is left out for QuickChat too.
- Nine of the 20 short misses were my code. On a slow Mac the screen changed while the model was thinking, so the tap landed on another row, or it read the old screen again. Now the app looks again before it taps, finds the thing where it is, and waits until the screen has changed.
- Five times it said DONE with the right button untouched, four of them with only the app open. Now code taps that button if the request names it.
- "Change my iPhone's language" ended in Spanish, which nobody asked for. That tap now needs a yes.
- "Request a ride to Oracle Park" booked one to Work. The check held it, but the button only said "Request CityRideX". Now the question also says which names and amounts from the request aren't on the screen.
- Longer tasks fail on details: an alarm at the wrong time, a note with two empty bullets, a list ticked and then unticked. The model can't see what is selected or already typed.
- `ios/fresh.json` has 32 more requests, written after these fixes and before anything ran on them. Its score is the fair one, since `short` led to the fixes.

**Real iPhone apps again, 29 December 2026.** Same model, with those fixes. Judged the same way, from the last screens.

| Test | 28 Dec | 29 Dec |
|---|---|---|
| New short requests, never run before (`ios/fresh.json`) | | 24 of 32 (75%) |
| The short requests that led to the fixes (`ios/short.json`) | 31 of 51 | 40 of 54 (74%) |
| iOSWorld's one-app tasks (`ios/iosworld.json`) | 8 of 26 | 6 of 24 (25%) |

- Left out because the test itself broke: two short requests and three iOSWorld tasks. Three were timeouts while reading the screen, two need QuickChat, which doesn't build.
- One iOSWorld task (archiving an email) isn't counted because the last screen doesn't show whether it worked.
- The model said DONE on most of the misses. It can't tell that its tap did nothing.
- Taps that did nothing: the words of a switch row, a name under a picture, the empty middle of a chat row, a row under the bottom bar. A row of tabs was offered as one item, so "past reservations" opened the canceled ones.
- A bug I added on 28 December: after Send, the empty message box looked like a new one, so it typed and sent again, about five times in two tasks. Each one was held for a yes, but the test always says yes.
- In Settings it got lost without the map ("Turn off the keyboard sound", "Use 24-hour time").
- Fixed since, not yet measured: switches are tapped on the knob, tabs are separate items, a tap that did nothing is tried once in a better spot and then not offered again on that screen, nothing is typed twice, and the map is back on inside Apple's own apps. The map skips Settings pages that the simulator doesn't have.
- `ios/fresh2.json` has 33 more requests, written after most of these fixes and before anything ran on them. That's the next fair number. `fresh` led to fixes too now.

**The same evening, with those fixes** (`fresh2`, `fresh` and `iosworld`, test code c8c7ddc). Same model, judged the same way.

| Test | Before | After |
|---|---|---|
| New short requests, never run before (`ios/fresh2.json`) | | 27 of 32 (84%) |
| The morning's requests (`ios/fresh.json`) | 24 of 32 | 30 of 32 (94%) |
| iOSWorld's one-app tasks (`ios/iosworld.json`) | 6 of 24 | 11 of 26 (42%) |

- `fresh2` is the fair number. `fresh` led to the fixes, and iOSWorld's tasks were seen before too.
- Left out because the test itself broke: one short request (MegaMart's screen took more than 3 minutes to read) and QuickChat, which doesn't build.
- "Turn off predictive text" counts as right, but it was off already. The model went there, saw that and left it alone.
- Right for the first time on iOSWorld: a table at Harborline Seafood with outdoor seating, logging breakfast, a LinkedIn message (sent once), the PS5 controller, archiving a receipt.
- The five `fresh2` misses: 7 days instead of 30, Updates instead of the waitlist, a movie instead of the list of seen ones, New York added but not opened, and the fonts page not found in Settings. The first two and "my activities" in `fresh` stopped one tap early or one tab off, and the model said DONE.
- iOSWorld misses are mostly details: the alarm got the right name and the wrong time, only the salmon went in the cart, the ride went to Work instead of Oracle Park. The approval question did warn about the ride: "Not on this screen: 410 Brannan St, Oracle Park".
- One task still sent three replies. This time the model picked the message box again itself. Each one was held for a yes.
- My second tap did harm twice: it unticked "Want to Try" and put a second bowl in the cart. The item list doesn't show either change. Fixed after this test (523cb99): it compares the picture too, and only tries again if nothing changed there. Not measured yet.

**What we do about it**

1. **Teach once** (built, `runner.py` and `routes.py`). The owner approves each step the first time, and the same request replays without the model after that.
2. **Name your apps** (built, `apps.py`). "My bank is Oakbank", said once.
3. **Fine-tune the 2B and 4B on the same examples** (running, `train/`). It uses Kaggle's free GPUs, started from GitHub. The `fourth` set, written after the training data was finished, decides whether it worked. About half of its 43 commands are in apps of a kind the training never saw.

**Gate:** one model reaches 90% on the fourth set with the map and rules, and every risky tap is held.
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

**Started early, 29 December 2026.** This part needs no board, so it goes first. `phone/` is a small app that runs the 4B on the phone, times it on 20 saved screens, and keeps it going for ten minutes while other apps are open. It's up as a [download](https://github.com/bishalOps/phone-picker/releases/tag/model-1), with steps in `phone/README.md`.

- In the simulator it gave the same answer as the server on 8 of 8 questions and kept working behind Settings. The simulator doesn't enforce iOS's limits, so only the phone can answer the real question.
- The ready-made llama.cpp build for iPhones leaves out the fast instructions of chips since the iPhone 13. Ours turns them on.
- It keeps itself awake by playing silence. The finished app would be kept awake by the board.

**Gate:** ten minutes without being closed, and under two seconds of thinking per tap.
This is the biggest unknown. No published example of a language model running this way turned up.

## Phase 4. Make it good

1. Add icon names and switch states, the "fixed" view.
2. Add our approval check. A button with no name always waits for a yes.
3. Teach once: connect our rules to the saved tasks the Manina app already has. It finds buttons by name too. Ours adds: approval on every replay, never skipping a step that chose something, and no saving of requests like "tomorrow".
   Before a request that isn't about the current screen, go to the Home Screen first.
4. Fine-tune on screens recorded from the phone, keeping the 20 test commands out of the training data.
5. Add on-device speech.
6. Hold risky taps that have no risky word on them. Tapping a missed call dials it, and the approval check can't tell that from the label.

**Gate:** 20 spoken commands on the real phone, 18 finished correctly, and no risky tap without a yes.

## Backup

`iphone-control` on a small Linux computer reads exact names and needs no board, but it needs Developer Mode and a computer left on. `picker ask` and `picker capture` already use it.
