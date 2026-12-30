# The test app for a real iPhone

Runs the trained 4B model on the phone itself, on 20 saved test screens. It answers two questions before anything bigger is built: how many seconds does a pick take, and does iOS let it keep running behind other apps? No board needed, and no internet once the model is on the phone.

It doesn't tap anything and doesn't look at your screen.

## Install it from a Windows PC

You need a free Apple ID. A separate one, only for this, keeps your main one out of it.

1. Install iTunes and iCloud from Apple's website, not from the Microsoft Store.
2. Install [Sideloadly](https://sideloadly.io).
3. Plug in the iPhone and tap Trust.
4. Download [PhonePicker.ipa](https://github.com/bishalOps/phone-picker/releases/download/model-1/PhonePicker.ipa), drag it onto Sideloadly, enter the Apple ID and click Start.
5. On the iPhone, turn on Settings > Privacy & Security > Developer Mode. It restarts.
6. Trust the Apple ID under Settings > General > VPN & Device Management.

7. Open the app and tap Download. The model is 2.7 GB, so use Wi-Fi.

It needs an iPhone 13 or newer.

A free Apple ID's apps stop after 7 days. Installing the same file again brings them back.

## How it's built

`cases.py` writes the questions, with the same words the model is asked everywhere else in this repository. `project.yml` is for [XcodeGen](https://github.com/yonaskolb/XcodeGen). GitHub's Mac builds it with llama.cpp (`.github/workflows/phone.yml`), and `try.sh` runs it in the simulator and compares its answers with the server that all our scores come from.

To keep running behind other apps it plays silence. The finished app would be kept awake by the board instead.
