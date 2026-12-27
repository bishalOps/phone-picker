"""A small map of the iPhone: which app or menu a request belongs to.

A 2B model knows how to read a list, but not that storage lives under General. Code looks that up
and tells the model, so the model only has to spot it on the screen. This covers iOS Settings and
Apple's own apps, in English. A request the map doesn't know simply gets no hint.
"""
from __future__ import annotations

import re

S = "Settings"
# (words that give the topic away, path). The entry with the most matching words wins, then the
# earlier one. "a+b" needs both words. A word matches its simple endings: alarm, alarms.
PLACES: list[tuple[str, tuple[str, ...]]] = [
    # Settings, in the order iOS lists it
    ("airplane mode, flight mode", (S, "Airplane Mode")),
    ("wi-fi, wifi, wireless network", (S, "Wi-Fi")),
    ("bluetooth, pair", (S, "Bluetooth")),
    ("cellular, mobile data, roaming, data usage, esim", (S, "Cellular")),
    ("hotspot, tethering", (S, "Personal Hotspot")),
    ("battery, low power, power mode, charging", (S, "Battery")),
    ("storage, space+left, space+phone, free+space", (S, "General", "iPhone Storage")),
    ("software update, update+phone, update+ios, ios version", (S, "General", "Software Update")),
    ("airdrop", (S, "General", "AirDrop")),
    ("date+time, time zone, 24-hour", (S, "General", "Date & Time")),
    ("autocorrect, auto-correction, keyboard, predictive", (S, "General", "Keyboard")),
    ("language, region", (S, "General", "Language & Region")),
    ("vpn", (S, "General", "VPN & Device Management")),
    ("reset, erase+phone", (S, "General", "Transfer or Reset iPhone")),
    ("serial number, model+number, about+phone", (S, "General", "About")),
    ("voiceover, zoom, assistivetouch, reduce motion, live captions, accessibility", (S, "Accessibility")),
    ("action button", (S, "Action Button")),
    ("control center", (S, "Control Center")),
    ("dark mode, light mode, dark appearance", (S, "Display & Brightness", "Dark")),
    ("text+bigger, text+smaller, text size, font, bigger+letters", (S, "Display & Brightness", "Text Size")),
    ("bold text", (S, "Display & Brightness", "Bold Text")),
    ("brightness, brighter, dimmer, true tone", (S, "Display & Brightness")),
    ("night shift, blue light", (S, "Display & Brightness", "Night Shift")),
    ("auto-lock, auto lock, screen+longer, screen+awake, screen timeout", (S, "Display & Brightness", "Auto-Lock")),
    ("home screen, app library", (S, "Home Screen & App Library")),
    ("siri", (S, "Siri")),
    ("standby", (S, "StandBy")),
    ("wallpaper, background+picture", (S, "Wallpaper")),
    ("notification, badge, alerts", (S, "Notifications")),
    ("ringtone, haptic, vibration, sound, text tone", (S, "Sounds & Haptics")),
    ("do not disturb, focus, sleep focus, work focus", (S, "Focus", "Do Not Disturb")),
    ("screen time, app limit, downtime", (S, "Screen Time")),
    ("face id, passcode, fingerprint", (S, "Face ID & Passcode")),
    ("sos, crash detection", (S, "Emergency SOS")),
    ("location, tracking", (S, "Privacy & Security", "Location Services")),
    ("privacy, permission, microphone access, camera access", (S, "Privacy & Security")),
    ("apple pay, default card", (S, "Wallet & Apple Pay")),
    ("icloud, backup", (S, "iCloud")),
    # Apple's apps
    ("alarm, wake me", ("Clock", "Alarms")),
    ("stopwatch", ("Clock", "Stopwatch")),
    ("timer", ("Clock", "Timers")),
    ("time in, world clock", ("Clock", "World Clock")),
    ("playlist", ("Music", "Library", "Playlists")),
    ("song, music, album, artist", ("Music",)),
    ("chat, text to, message, imessage", ("Messages",)),
    ("note, shopping list, grocery list", ("Notes",)),
    ("remind, reminder, to-do, todo", ("Reminders",)),
    ("calendar, event, appointment, meeting", ("Calendar",)),
    ("photo, picture, screenshot, album+photo, selfie", ("Photos",)),
    ("take+photo, take+picture, take+video, take+selfie, record+video, camera", ("Camera",)),
    ("call, voicemail, phone number", ("Phone",)),
    ("missed call, recent call, call history", ("Phone", "Recents")),
    ("email, mail, inbox", ("Mail",)),
    ("direction, navigate, traffic, map", ("Maps",)),
    ("weather, rain, forecast, temperature", ("Weather",)),
    ("website, web page, browser, search the web, browse", ("Safari",)),
    ("calculate, plus, times, divided", ("Calculator",)),
    ("step count, sleep data, heart rate", ("Health",)),
    ("boarding pass, ticket", ("Wallet",)),
]


def _has(word: str, text: str) -> bool:
    return re.search(rf"\b{re.escape(word)}(?:s|es|ed|ing)?\b", text) is not None


def _score(words: str, text: str) -> int:
    best = 0
    for phrase in words.split(", "):
        parts = phrase.split("+")
        if all(_has(p, text) for p in parts):
            best = max(best, sum(len(p.split()) for p in parts))
    return best


def where(goal: str) -> tuple[str, ...]:
    """The path to the place a request belongs, or nothing when the map doesn't know."""
    text = goal.lower()
    best, top = (), 0
    for words, path in PLACES:
        n = _score(words, text)
        if n > top:
            best, top = path, n
    return best
