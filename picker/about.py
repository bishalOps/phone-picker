"""What each app is for, in a few words.

A model has to choose an app from its name, and many names say nothing ("Libby", "Bonvoy"). The
notes ship with the app and cover the common ones. For any other app, the phone looks the name up in
the App Store once and saves the answer with `learn`. The owner never has to write a list.
"""
from __future__ import annotations

import json
from pathlib import Path

_NOTES = """
App Store: get and update apps | Books: e-books and audiobooks | Calculator: maths | Calendar: events and appointments | Camera: take photos and videos
Clock: alarms, timers, world time | Compass: directions and level | Contacts: people's numbers and addresses | FaceTime: video calls | Files: documents and downloads
Find My: locate people and devices | Fitness: workouts and activity | Freeform: drawing board | Health: health records, sleep, steps | Home: smart home devices
Journal: diary | Magnifier: enlarge small print | Mail: email | Maps: directions and places | Measure: measure objects | Messages: text messages | Music: songs and playlists
News: news stories | Notes: written notes | Passwords: saved logins and Wi-Fi passwords | Phone: calls and voicemail | Photos: photo library | Podcasts: podcasts
Reminders: to-do lists | Safari: web browser | Settings: how the iPhone itself works | Shortcuts: automations | Stocks: share prices | Tips: help using iPhone
Translate: translate languages | TV: films and shows | Voice Memos: record sound | Wallet: cards, passes and tickets | Watch: set up Apple Watch | Weather: forecast
WhatsApp: messages and calls | Telegram: messages | Signal: private messages | Messenger: Facebook messages | Discord: group chat | Slack: work chat | Microsoft Teams: work chat and meetings
Zoom: video meetings | Google Meet: video meetings | Webex: video meetings | GroupMe: group chat | Viber: messages and calls | WeChat: messages and payments | Marco Polo: video messages
Instagram: photos, stories, reels | Facebook: friends and groups | TikTok: short videos | Snapchat: photo messages | X: short posts | Threads: short posts | Bluesky: short posts
Reddit: forums | Pinterest: idea boards | LinkedIn: jobs and professional network | Nextdoor: neighborhood news | BeReal: daily photo | Tumblr: blogs | Quora: questions and answers
YouTube: videos | Netflix: films and shows | Hulu: films and shows | Disney+: films and shows | Max: films and shows | Prime Video: films and shows | Peacock: films and shows | Paramount+: films and shows
Twitch: live streams | Tubi: free films | Roku: TV remote and streaming | Plex: your own media | Fandango: cinema tickets | IMDb: about films and actors | Letterboxd: film diary
Spotify: music and podcasts | YouTube Music: music | Pandora: radio | SoundCloud: music | Audible: audiobooks | Shazam: names the song that's playing | Overcast: podcasts | Pocket Casts: podcasts
Kindle: e-books | Libby: library e-books and audiobooks | Goodreads: book reviews | Hoopla: library films and books | GuitarTuna: instrument tuner | Ultimate Guitar: chords and tabs
Gmail: email | Outlook: email and calendar | Yahoo Mail: email | Proton Mail: private email | Google Calendar: events | Google Drive: files | Dropbox: files | OneDrive: files | Box: files
Google Docs: write documents | Google Sheets: spreadsheets | Google Photos: photo library | Google: web search | Chrome: web browser | Firefox: web browser | Brave: web browser | DuckDuckGo: private browser
Google Translate: translate languages | ChatGPT: AI assistant | Claude: AI assistant | Gemini: AI assistant | Perplexity: AI search | Copilot: AI assistant
Notion: notes and projects | Evernote: notes | OneNote: notes | Google Keep: quick notes | Todoist: to-do lists | TickTick: to-do lists | Things: to-do lists | Trello: project boards | Asana: team tasks
Docusign: sign documents | Adobe Acrobat: PDF files | Adobe Scan: scan paper | Genius Scan: scan paper | Otter: meeting notes | 1Password: passwords | Bitwarden: passwords | LastPass: passwords | Authenticator: login codes | Duo Mobile: login approval
Google Maps: directions and places | Waze: driving directions and traffic | Citymapper: public transport | Transit: buses and trains | Moovit: buses and trains | Uber: rides | Lyft: rides | Lime: electric scooters and bikes | Bird: electric scooters | Turo: rent cars from people | Zipcar: rent cars by the hour | Getaround: rent cars from people
ParkMobile: pay for parking | SpotHero: book parking | PayByPhone: pay for parking | ChargePoint: electric car charging | PlugShare: find car chargers | Electrify America: electric car charging | GasBuddy: gas prices | Tesla: control your Tesla | FordPass: control your Ford | Carvana: buy and sell cars
Airbnb: homes to stay in | Vrbo: holiday homes | Booking.com: hotels | Expedia: trips, hotels, flights | Hotels.com: hotels | Bonvoy: Marriott hotels | Hilton Honors: Hilton hotels | Hopper: cheap flights | TripAdvisor: travel reviews | Delta: flights | United: flights | American: flights | Southwest: flights | JetBlue: flights | Flighty: flight tracker | Flightradar24: live map of planes | Amtrak: trains
DoorDash: food delivery | Uber Eats: food delivery | Grubhub: food delivery | Instacart: grocery delivery | Too Good To Go: surplus food at low prices | Starbucks: order coffee | Dunkin': order coffee | McDonald's: order food | Chipotle: order food | Domino's: order pizza | OpenTable: restaurant bookings | Resy: restaurant bookings | Yelp: local business reviews | HelloFresh: meal kits
Amazon: shopping | eBay: auctions and shopping | Etsy: handmade goods | Target: store shopping | Walmart: store shopping | Costco: store membership | IKEA: furniture | Best Buy: electronics | Temu: low-cost shopping | SHEIN: clothes | OfferUp: buy and sell used items | Poshmark: buy and sell used clothes | Mercari: buy and sell used items | StockX: sneakers | Home Depot: home improvement | Sephora: make-up
Chase: bank | Wells Fargo: bank | Bank of America: bank | Capital One: bank | Citi: bank | Discover: credit card | Amex: credit card | SoFi: bank and loans | Venmo: pay friends | Cash App: pay friends | PayPal: payments | Zelle: send money | Splitwise: share bills with friends | Remitly: send money abroad | Wise: send money abroad | Robinhood: buy and sell shares | Fidelity: investments and retirement | Schwab: investments | Coinbase: cryptocurrency | Acorns: small investments | Credit Karma: credit score | Rocket Money: budgets and subscriptions | YNAB: budget | TurboTax: tax return | GoFundMe: raise money
Strava: track runs and rides | Nike Run Club: running | AllTrails: hiking trails | Peloton: workout classes | MyFitnessPal: food and calories | Fitbit: activity tracker | Garmin Connect: activity tracker | Strong: weightlifting log | ClassPass: book fitness classes | Planet Fitness: gym | Headspace: meditation | Calm: sleep and meditation | Noom: weight program | Flo: period tracker | Medisafe: medicine reminders | MyChart: doctors and test results | Zocdoc: find a doctor | GoodRx: medicine prices | CVS: pharmacy | Walgreens: pharmacy | Teladoc: online doctor
Huckleberry: baby sleep and feeding log | BabyCenter: pregnancy and baby advice | Life360: where family members are | ClassDojo: school messages for parents | Canvas: school courses | Google Classroom: school assignments | Quizlet: flashcards | Duolingo: learn languages | Babbel: learn languages | Khan Academy: lessons | Photomath: solve maths problems | Brilliant: maths and science lessons
Merlin: identify birds | iNaturalist: identify plants and animals | PictureThis: identify plants | Planta: plant care | SkyView: identify stars and planets | Star Walk: identify stars and planets | Seek: identify plants and animals | Surfline: surf forecast | Windy: wind and weather maps | AccuWeather: forecast | RadarScope: storm radar
Taskrabbit: hire help for jobs at home | Thumbtack: hire local professionals | Angi: hire local professionals | Booksy: book haircuts and beauty | StyleSeat: book haircuts and beauty | Rover: pet sitters and walkers | Chewy: pet supplies | Care.com: babysitters and carers | Zillow: homes for sale and rent | Redfin: homes for sale | Realtor.com: homes for sale | Apartments.com: homes for rent
Ring: doorbell camera | Nest: cameras and thermostat | Arlo: security cameras | Hue: lights | Google Home: smart home devices | SmartThings: smart home devices | Kasa: smart plugs and lights | Ecobee: thermostat | iRobot: robot vacuum | Sonos: speakers | Alexa: Amazon speakers and smart home
ESPN: sports scores | NBA: basketball | NFL: American football | MLB: baseball | theScore: sports scores | Ticketmaster: event tickets | StubHub: event tickets | SeatGeek: event tickets | Eventbrite: local events | Meetup: local groups | Partiful: party invitations
Canva: design posters, cards, videos | CapCut: edit videos | Lightroom: edit photos | Photoshop: edit photos | VSCO: photo filters | Snapseed: edit photos | Picsart: edit photos | Shutterfly: print photos | GoPro: action camera
Ancestry: family tree | 23andMe: DNA results | FamilySearch: family tree | Indeed: job search | Glassdoor: job search | Workday: work hours and pay | ADP: pay slips | USPS: post and parcels | UPS: parcels | FedEx: parcels | Shop: track orders | Geocaching: treasure hunt outdoors | Hamro Patro: Nepali calendar
Tinder: dating | Hinge: dating | Bumble: dating | Roblox: games | Minecraft: game | Pokémon GO: game | Candy Crush: game | Wordle: word game | NYT Games: word games | Chess.com: chess | Xbox: games | PlayStation: games | Steam: games
Xfinity: internet and phone bill | Verizon: phone plan and bill | AT&T: phone plan and bill | T-Mobile: phone plan and bill | Speedtest: internet speed | NordVPN: private connection
Kalshi: trade on sports and events | Polymarket: trade on sports and elections | Klarna: pay in instalments | OnePay: bank | Chime: bank | EveryDollar: budget | Progressive: insurance | Dave: cash advances
7 Brew: order coffee | Dutch Bros: order coffee | Taco Bell: order food | Chick-fil-A: order food | Wingstop: order chicken wings | Little Caesars: order pizza | Wendy's: order food | Panda Express: order Chinese food | Pizza Hut: order pizza | Subway: order sandwiches | ReciMe: recipes and meal plans
Waymo: driverless rides | Fly Delta: flights | Priority Pass: airport lounges | Google Earth: 3D globe | CLEAR: airport security | My Disney: Disney World visits
Oura: sleep and health ring | Aetna Health: health insurance | Kaiser: health care | Cal AI: calorie counter by photo | Sweatcoin: rewards for walking | Yuka: scan food and cosmetics
TextNow: second phone number | Locket: photos on friends' Home Screens | HP: printer and scanner | Word: write documents | AMC Theatres: cinema tickets | Regal: cinema tickets
T-Life: T-Mobile account | My Verizon: phone plan and bill | Spectrum: internet bill | Starlink: satellite internet | eufy: robot vacuum and cameras | LG ThinQ: LG appliances | Govee: LED lights | Blink: security cameras | myQ: garage door | Toyota: control your Toyota
Cleanup: free up photo storage | Apple Support: help and repairs from Apple | Edge: web browser | Bambu Handy: 3D printer | Proton VPN: private connection | Sound Connect: Sony headphones
Lowe's: home improvement | Nike: shoes and sportswear | Vinted: buy and sell used clothes | Fetch: rewards for receipts | Amazon Music: music | SiriusXM: radio channels | Smule: sing karaoke | CARFAX: car history and service | SunPass: toll account
Facetune: retouch selfies | Aura: digital photo frame | Canvas Student: school courses | Kahoot!: quiz games | Remind: messages with teachers | ABCmouse: learning games for young kids
Yahoo Sports: scores and fantasy leagues | DraftKings: sports betting | CNN: news | NYTimes: newspaper | SmartNews: news | NewsBreak: local news | Teams: work chat and meetings | Uber Driver: earn money driving | Bible: Bible verses | Wikipedia: encyclopedia
"""

NOTES: dict[str, str] = {name.strip(): note.strip()
                         for entry in _NOTES.replace("\n", " | ").split(" | ") if ":" in entry
                         for name, note in [entry.split(": ", 1)]}


def notes_for(apps: list[str], mine: dict[str, str] | None = None) -> dict[str, str]:
    """The notes for the apps on this screen. The owner's own notes win."""
    known = NOTES | (mine or {})
    return {a: known[a] for a in apps if a in known}


def learn(file: Path, app: str, note: str) -> dict[str, str]:
    """Saves a note for an app that isn't in the list: looked up once, or said by the owner."""
    mine = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    mine[app] = " ".join(note.split())[:80]
    file.write_text(json.dumps(mine, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return mine
