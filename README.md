# Citizen App Help

## Run it

```powershell
cd D:\ChatBot\Citizen_Chat_Bot\chatbot
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/`. The page is a preview of the Citizen App on a phone: a home screen with service tiles, and the help chat behind the round button in the bottom-right corner. On a computer it is shown inside a phone frame; on a narrow screen (a phone, or the browser's device toolbar) it fills the screen. Tapping a service tile opens the chat and asks that service's question. In the chat, **Topics** lists every question the chatbot can answer; tap one to see its answer and the API that produced it, or type your own question.

Links can open the chat directly: `/#chat` opens it, `/#ask=Where%20is%20the%20nearest%20public%20toilet%3F` opens it and asks. The page itself is `app/static/index.html`; edits to it show on the next page reload without a restart.

The questions live in `app/questions.py` and are served at `GET /questions`. Each question maps to one existing API, and many questions share the same API. To add a question, add a line in `app/questions.py`; no API code changes are needed.

## Welcome buttons

The chat opens with three buttons: **App help**, **Waste sorting help** and **Play games** (`SECTIONS` in `app/questions.py`, served at `GET /sections?lang=`). The first two show example questions; the third shows the games (quiz, Bin Detective and two more, on trial). There is still **one chatbot** behind them: every question can be asked in every section.

The page sends the opened section with each question (`section`: `app` or `waste`, optional in `/chat`). It is only a hint for unclear questions: when two answers are close, the opened section's is preferred, and its choices come first in "Did you mean". Clear questions get the same answer everywhere.

"Which bin" with an item the chatbot does not know ("toilet cleaner bottle which bin") asks what the item is made of. It never falls into complaints or the toilet search because of a shared word.

## Questions you can ask

Every section has several wordings that all call the same API.

| Section | Questions | API | Notes |
|---|---|---|---|
| Complaints | What complaint types are available? / What complaints can I raise? / Show available complaint categories. / What types of cleanliness issues can I report? / Which issues can I report? | `grievance_types`: `GET /api/ULB/GetGrievanceTypeListNew` | |
| Complaints | What is my complaint status? / Has my complaint been resolved? / Show my complaint status. / Is my complaint still pending? / What is the status of my latest complaint? | `grievance_status`: `GET /api/Grievance/checkGrievanceStatusByMobileNo` | Citizen-specific. Needs the logged-in citizen's mobile number. This page has no login, so the API is **not called**, and users cannot type a number in. |
| Garbage | Where are the garbage vehicles? / Where are the collection vehicles right now? / Show the current garbage vehicle locations. / Where is my garbage van? / Where is the nearest garbage van? / Which garbage vehicle is near me? / Is there a garbage vehicle near me? | `garbage_vehicles`: `GET /api/Citizen/Get/AllCurrentUser` | The API sends each vehicle's **live coordinates**. "Nearest" and "my van" questions ask the phone for its location and list vehicles nearest first with the distance (coordinates themselves are never shown). Vehicles are not assigned to houses, so "my van" shows the nearest ones with a note saying so. The API has no timetable, so "When will the van come?", "kab aayegi", "কখন আসবে", "how far" get **how far the nearest van is now**, with a note that the exact time is not known (`TIMING` in `app/rag.py`; the page asks for the location for these too). The exact field names are not in the API document yet (its captured response was empty), so `latitude`/`longitude`, `lat`/`lng`, `currentLat`/`currentLong` and similar are all accepted, as numbers or text. Answers are cached for only 10 seconds. |
| Toilets | Where can I find public toilets? / Show available public toilet locations. / How can I find a public toilet? / Show public toilets near me. / Where is the nearest public toilet? / Are there any public toilets nearby? | `toilets`: `GET /api/SmartCitizen/GetToiletLocationDetails` | "Near me" questions ask the browser for location and sort toilets by real distance using the API's `latitude`/`longitude`. Without location, all toilets are listed with a note. |
| Blood Donors | Show registered blood donors. / Find blood donors. / Are there registered blood donors? / Show available blood donors. / Find a donor for a particular blood group. | `blood_donors`: `GET /api/SmartCitizen/GetBloodDonorDetails` | Grouped by the API's `bD_BGType`. A typed question with a group (e.g. "Find O+ donors") filters by it. Only name, blood group and district are shown, never contact details. |
| My City | Tell me about the city / Tell me about my city. / Show my city information. / What information is available about my city? / Give me details about my city. | `city_info`: `GET /api/KnowYourCity/GetCityInfo` | |
| How To Reach | How can I reach the city? / How can I reach important places? / How do I reach the municipal office? / Show me how to reach important city locations. / How can I reach this city facility? | `how_to_reach`: `GET /api/KnowYourCity/GetHowToReach` | The API only has city-level travel info (road, train, air). Place-specific questions show a note saying so. |
| Areas | Which districts are covered? | `district_list`: `GET /api/ULB/GetDistrictList` | |
| Areas | Which zones are there? | `zone_list`: `GET /api/ULB/GetZoneList` | |

Answers:
- **API error:** shown as is, e.g. "Unable to retrieve the information right now (API returned HTTP 401)."
- **No data:** "No information was found."
- **Data:** formatted from the actual API response.

The API used, the answer guide and the source are not shown to citizens. To see them under each answer while testing, open the page with `?debug=1`.

Without an API key every question shows "API returned HTTP 401" (except complaint status, which is not called); see *API access note* below.

## Registering a complaint, a blood donor, an idea or toilet feedback in the chat

The chat can now register a complaint (`POST /api/Grievance/submit`), register a blood donor (`POST /api/SmartCitizen/BloodDonorRegistration`), submit a My City – My Idea (`POST /api/SmartCitizen/MyCityMyIdea`) and give toilet feedback (`POST /api/SmartCitizen/ToiletFeedback`), step by step (`app/flows.py`):

- **Complaint:** "I want to register a complaint", or tap **Register a complaint: ...** under a reported problem. The issue (`ComplaintTypeId`) is filled in from the problem described, or chosen from buttons; then a landmark (or Skip); then a summary with **Submit with photo / Submit without photo / Cancel**. The reply gives the complaint number and expected resolution time from the API response.
- **Blood donor:** "I want to register as a blood donor". Blood group (buttons), last donation date (date picker or "Never donated"), a summary, then **Register**. Age comes from the profile's date of birth; donors must be 18 to 65 and 90 days past their last donation (`DONOR_*` in `app/flows.py`: confirm these with the health department).
- **My City – My Idea:** "I want to give my idea". Category (buttons: Citizen Feedback / Service related improvement / New innovation idea), a description, a summary, then **Submit**. Sent as JSON `Address, Category, EmailId, MobileNo, Name, Remark`, with name, mobile, email and address from the profile.
- **Toilet feedback:** "I want to give feedback on a toilet". The toilet (buttons from the live toilet list, `toilets` API), a rating (**Good / Average / Poor**), a summary, then **Submit**. Sent as JSON `Feedback, ToiletId, WalletId`.
- **These two APIs are in the API document** (sections 5 and 8, both "Successfully tested"); paths, headers and fields match it. The document's examples show `"Category": "Citizen Feedback"` and `"Feedback": "Good"` only: confirm with the backend team the texts for the other two categories and that "Average" and "Poor" are accepted.
- **Without the Grievance API key** (live list returns 401), the complaint buttons use the complaint types from the API document (`data/api_doc/grievance_types.json`: Door-to-Door Waste Collection, issues 101-105), with a note saying so.
- **Without login** the citizen can still choose the issue, describe it and see the summary; the final Submit replies that login is needed and sends nothing. Blood donor registration, ideas and toilet feedback need login from the start.
- **Identity comes from the login profile**, never from the chat: name, mobile, address, house ID, zone. Until then registration replies that login is needed, until the server can verify the app's login token (the API document has no endpoint for that yet).
- **Nothing is submitted without the summary being confirmed.** "cancel" stops at any step. The same Submit sent twice files once.
- **Live submission is off** unless `ALLOW_LIVE_SUBMIT=true`, because a real submit files a real complaint. While it is off, nothing is sent and the reply shows exactly what would be sent (`request_preview`, visible with `?debug=1`).

API changes for the app: `/chat` replies during a registration carry `state` (send it back unchanged with the next message) and `input` (`choice` buttons, `text` prompt, `date` picker, or the final `confirm` with `photo_option`). "Submit with photo" goes to `POST /chat/photo` as multipart (`message`, `state`, `photo`; JPEG only, as the Grievance API document gives `imageFile`; up to 601 KB). Servers behind a load balancer must share `CHAT_STATE_SECRET`.

Open questions for the backend team: how the chatbot server verifies the app's login token; where `walletId`, `DistrictId`, `Pincode`, `ZoneId` and `WardId` come from (not in `GetCitizenById`); whether the photo is required; what `BD_LastBD_Date` should be for someone who never donated.

## Waste IEC answers: "Where do I throw X?" (approved guidance)

Citizens can ask about any household item, in English, Bengali, Hindi, Hinglish or Benglish, and get the bin, **why**, **how** and the **source** (`app/iec.py`):

- **Several items in one message** ("where do I throw battery and banana peel", "ব্যাটারি আর কলার খোসা", "बैटरी और केले का छिलका") get one answer each, up to 5 (`iec.answer_many`, `answer_guide: "iec:items"`). A name that has "and" in it ("scalpels and blades", "tea and coffee waste") stays one item.
- **Follow-up questions** about the last item: an item answer carries `context` (the item id); the page sends it back with the next message only (`context` in `/chat`). "and a broken one?", "can I recycle it?", "আর ভাঙা কাচ হলে?", "और टूटा हुआ कांच?" are asked again with the item's name in place of "it"/"one" (`_follow_up` in `app/chat.py`). Only when the message alone was not understood, or says "it" without naming a thing: a clear new question is never changed.

```
where can i put my old shoes?      (also "purana juta kothay felbo", "পুরোনো জুতো কোথায় ফেলব", "पुराने जूते कहाँ फेंकें")
👟 Old shoes or chappals → 🔵 Blue bin (dry waste)
Why: Footwear made of rubber, leather, or synthetic material does not rot and goes in dry waste.
How: Keep it clean and dry and put it in the blue bin. Donate clothes or items that can still be used. ...
Tip: Donate shoes that can still be worn.
```

**Content source: `IEC/Waste_Segregation_Chatbot_Guidance_Revised.docx`**, the department's chatbot guidance. Every item reply is that document's "What the Chatbot Says" text (section 4), category texts come from sections 3 and 5, and item tips from the safe-handling table (section 5). Construction and demolition waste (bricks, rubble, tiles, cement, wash basins and commodes) goes in **no household bin**: the answer says to store it on the premises and book a separate municipal C&D pickup. Bengali and Hindi texts follow the English and still need a native-speaker check. The applied data lives only in the JSON files; to change an answer, edit the JSON.

- **Department item list:** `IEC/Categorywise Waste Content.docx` (1,096 lines, 970 different). Every line is named word for word under `department` of one item or category, and `tests/test_department_items.py` asks the chatbot about each one. For a new version, run `python -m tools.read_department_items`; that test then names the lines still to be placed. The list has no household bin colours (its bag colours are for hospitals), so bins follow the approved guidance. Where the two differ, the guidance is kept and the test's `KEPT` table says why; the department should confirm: tiles, sanitary ware and debris (C&D pickup, list says dry), large furniture (bulky pickup, list says dry), pads, diapers and condoms (wrapped, blue; list says biomedical), e-waste (red; list puts it under dry but separate).
- **Items:** 163 items in `data/iec/waste_items.json`, with names and spoken variants in all three languages. Small spelling mistakes are corrected ("batery"). Banned single-use plastic items (straws, plastic cutlery, earbuds…) say so (🚫), in the guidance's words.
- **Categories and bins:** `data/iec/waste_categories.json` holds 13 categories (used cooking oil, hospital waste, industrial chemicals and bulky items, which go in no household bin, and wet, garden, dry recyclable, dry other, sanitary, domestic hazardous, household medical, e-waste, construction debris). Each has its bin (`null` with a `where` text for construction waste, which has no household bin), what goes in it, how to prepare it, why, and its section of the guidance. **To change a bin colour, edit the category's `bin` only:** every answer and the quiz follow.
- **Also answers:** "What is wet waste?", "What goes in the blue bin?", "How do I segregate waste?".
- **Unknown items: ask, don't guess.** "Where do I throw my yoga mat?" → "What is it mainly made of?" with buttons, then the category's answer. The item name is written to `logs/iec_unknown_items.jsonl` (set `IEC_LOG_PATH`, or empty to switch off; long numbers are masked) so it can be added to the catalogue.
- **Existing answers are untouched:** an item question needs a catalogue item plus a "where does it go" word (or only the item). All 390 existing benchmark and topic questions are checked by a test, and the unknown-item question is asked only when the chatbot would otherwise not understand.
- **Android:** nothing new. Same `/chat`; the unknown-item question uses `state` and `input` buttons like registration.
Both files are marked `"status": "approved"`, so answers carry no "not yet approved" note. Still open in the guidance's section 8 (local inputs the document leaves blank): e-waste and battery drop-off centres, the C&D helpline or portal, and the red/yellow collection day. Add them to the category `how` texts once the department fills them in.

## Waste-sorting quiz (IEC)

A game in the chat (`app/quiz.py`): the bot shows a picture of an item, the citizen taps one of four dustbin pictures (green wet / blue dry / red hazardous / yellow biomedical), gets told whether it was right and why, and sees a badge and the items to remember after 10 questions. Questions 4 and 8 are the other way round: "Which of these goes in the blue bin?", with four items to pick from.

- **Start:** any message with "quiz" (`কুইজ`, `क्विज़`), or "game"/"play" together with a waste word ("waste sorting game"). Nothing else starts it, and it does not change how other questions are answered.
- **Game card (web page):** a right answer drops into the bin, a wrong one shakes and the right bin is marked; a progress bar, score and streak ("🔥 3 in a row!"). No animation when the device asks for reduced motion.
- **Pictures:** `app/static/quiz/bins/<bin>.webp` (384 × 384, bin centred; the full-size originals are in `IEC/bins_original/`) and `app/static/quiz/items/`, found by `app/pictures.py` in this order:
  1. the line of the department's list the item was asked under: "Old magazines" → `items/old_magazines.webp`
  2. the file named in the item's `"picture"` field in `data/iec/waste_items.json` (`"books": "books_and_notebooks"`)
  3. the file named after the item's id: `items/books.webp` or `.svg` (a photo is used before the `.svg`)

  Nothing found: the item's emoji. The quiz, the games and the item answers all use them; an item answer has an `image` field (shown above the answer in the web chat, the app may ignore it).
  **To add pictures:** put the full-size square pictures in `IEC/items_original/<group>/`, named after the line of the list or the item id (a number in front is ignored: `02_Old magazines.png`), and run `python tools/make_item_pictures.py`. It makes 256 × 256 WebP, quality 80, transparent background (about 15 KB each), and skips any name that is not a line or an item, so a picture is never shown for the wrong thing. No restart needed. Use only pictures we made or may use. Newer emoji show as an empty box on older phones, so those items should always have a picture.
  **City pictures:** a city info answer has an `images` field, `[{"src", "caption"}]`: the pictures the department's city info API sends (`cityImages`), one per section shown (all of a section's pictures when only one section is shown), only active ones and only `https` links on `*.ictsbmwb.com` (`app/rag.py` `_images`). The web chat shows one picture at a time across the full width, with the section name and "1 / 6" on it; swipe for the next (loaded only when swiped to). The app may ignore them. **Wrong pictures:** a department picture that does not show its section is listed in `data/rag/city_pictures_hidden.json` (by file name, with the reason) and never shown; now: the "Tourism" picture, which is the ICT SBM logo. Remove the entry once the department replaces it. Also for the department: three pictures are large PNGs (1.2–2.9 MB), slow on mobile data.
  **Plastic (2026-12-18):** 26 photos added (`IEC/items_original/plastic/`), for 7 items. Each of those items has its main photo in its `"picture"` field (plastic bottle → water bottles), so a name with no photo of its own ("Plastic combs") shows the item's main photo, never the old drawing; the replaced drawings were removed. `tests/test_pictures.py` checks that an item with photos never shows a drawing, and that no picture is shown for two different items.
  **Paper and cardboard (2026-12-18):** 23 photos added. Not used: the tissue-roll photo (it shows full rolls; the list means empty cardboard cores, which go in the blue bin); "Paper posters" has no photo yet and shows the office-paper one.
- **Badges:** 🏆 Swachh Champion (9 or more of 10), ♻️ Bin Hero (5 or more), 🌱 Beginner.
- **Android:** it works unchanged with `/chat`, `state` and `input` buttons exactly like registration. An app that draws its own chat can build the same card from the reply's `quiz` object: `type` (`pick_bin`, `pick_item`, `finished`, `stopped`), `number`, `total`, `score`, `streak`, `item`, `bin`, `options` (send back `value`; `image` is a path on this server, or null: show `emoji`), `last` (the result of the previous answer), and at the end `badge` and `missed`. The final reply has `quiz_score: {score, total}` and a "Play again" suggestion.
- **Leaving:** "Stop quiz" ends it with the score so far. A real question typed during the quiz ("where is the nearest toilet?") ends the quiz and is answered as usual.
- **Content:** the same item list as the IEC answers (`data/iec/waste_items.json`); each item's bin comes from its category. Every item that has a household bin is in the quiz (151; only `condom` is marked `"quiz": false`). In English each is asked under its own name or one of its lines in the department's list ("Mango peels", "Apple cores"); that list has no Bengali or Hindi, so those show the item's name. A game has 3 green, 3 blue, 3 red and 1 yellow item.
- **Content:** the approved guidance (see above). Construction waste is not in the quiz, since it goes in no household bin.

### Bin Detective (on trial since 2026-12-16)

A second, separate game (`app/detective.py`, text in `data/iec/detective.json`, tests in `tests/test_detective.py`). The quiz above is not changed by it. Someone dumped a garbage bag somewhere; what is in it says whose it is. **Made simpler and different every game on 2026-12-18** (before, it was always the same lane and the same four people, with three kinds of puzzle and a chase).

- **Start:** "Play bin detective" under the "Play games" button, or a message with "detective" (`গোয়েন্দা`, `जासूस`).
- **A new case every game:** one of 10 places (lane, park, market, school gate, river ghat, station, bus stand, apartment stairs, Puja pandal, playground) and 3 of 14 people (sweet shop, painter, phone repairer, party host, fish seller, vegetable seller, tea stall, student, gardener, doctor, mechanic, juice seller, cook, office worker), with the culprit picked at random. About 3,600 different cases, before counting which things are in the bag.
- **Screens:** intro (the place and the 3 people, always shown with their job) → 4 things from the bag, each only "Which bin does it go in?" → "Whose things are these?" → result.
- **Clues:** right bin = the thing becomes a clue (its picture in the dots at the top); wrong bin = the clue is lost and the right bin is told. Every thing belongs to one person only, so all clues point to the culprit. The 4 things are picked from the culprit's things with as many different bins as possible.
- **End:** two tries to name the person; a wrong one gives their alibi. Up to 3 stars: caught, caught at the first try, all 4 clues found. The things sorted wrong are shown with their bin.
- **Reply:** `game` object for drawing it (`type`: intro, sort, accuse, finished, stopped), signed `state` as for the quiz. An app that ignores `game` can be played with `answer` and `input`.
- **Content:** bins and reasons come from the approved item list. Each person's things are listed in `data/iec/detective.json` (`items`, ids from `waste_items.json`); a thing may belong to one person only (a test checks it). The places, people and jokes are our own text and need the department's and a native speaker's check.
- **To remove it:** delete `app/detective.py`, `data/iec/detective.json`, `tests/test_detective.py`, `app/static/quiz/suspects/`, "Play bin detective" in `SECTIONS` (`app/questions.py`) and the `detective` lines in `app/chat.py`; the page's "Bin Detective" part is then unused.

### More games (on trial since 2026-12-16)

Two small games behind the "Play games" button (`app/arcade.py`, texts in `data/iec/arcade.json`, pictures in `app/static/quiz/games/`, tests in `tests/test_arcade.py`):

- **Imposter:** one thing in the bin does not belong; 5 rounds with 4 to 9 things, 16 seconds each, a wrong accusation costs 4 seconds.
- **What happens next:** 4 things, one per bin. Pick a bin and see the ending (right/wrong, three pictures, one sentence). Wrong: "Go back and try again"; right: "Next", with "Try another bin, just for fun" as a small link. Simplified on 2026-12-18. The endings are our own short stories and need the department's check.
- **Names:** both games show an item under its own name or one of its lines in the department's list ("Stale bread", "Mango peels"), at random, so the whole list comes up over many games; in Bengali and Hindi the item's own name (the list is English only).

**Stopping a game (all four games, 2026-12-18):** every screen has a "✕ Stop game" button at the top right, also on the start screen and while an answer is shown. Stopping shows Play again, the other games and the Main menu. The phone's own back button is the Android app's (the WebView), not the chat's.

**Removed on 2026-12-18:** Garbage Monster and Truck Rush, until the department approves them (code, texts, pictures and tests; they are in git history before that date if wanted back). Typing "Play garbage monster" or "Play truck rush" no longer starts a game.

They are played on the page: the server sends the deck once in the reply's `arcade` object and nothing is sent back. An app that does not draw `arcade` gets the text and a button for the quiz. Bins and reasons come from the approved item list.

### Planned: more for the quiz (not built yet)

Built on 16 December 2026: the game card, streaks, badges and "which of these goes in...". Still ideas, none needing a login, a database or an AI model. All text must be in English, Bengali and Hindi, and new text needs the department's approval.

1. **Mascot:** a friendly character (for example "Safai Didi" or a talking dustbin) that reacts to each answer.
2. **Festival rounds:** themed rounds for Durga Puja, Diwali and weddings, using the waste people have at that time. Each item needs a theme tag in `data/iec/waste_items.json`; items not in the list yet need their bin approved by the department first.
3. **Odd one out:** three items belong in the same bin and one does not.
4. **Clean or dirty?** The same item in two states, such as a clean and a greasy pizza box. The bins must be approved first.
5. **Sounds**, off by default, and bonus points for streaks.

### Planned: all ~970 items of the department's list in the games (to build after finalization, saved 2026-12-18)

**Now:** the department's list (`IEC/Categorywise Waste Content.docx`, 970 different lines) is grouped under 163 items in `data/iec/waste_items.json` (`department` of each item). Each item has its name, bin, "why" and "how" in three languages; every line under it shares them. The games use the lines only partly:

| Game | Names shown now |
|---|---|
| Quiz | Picks an item, then one of its names at random (its own name or one of its list lines). List lines only in English; in Bengali and Hindi always the item's name. An item with 2 lines comes up as often as one with 40, so many lines are rarely seen. |
| Imposter, What happens next | The item name or one of its list lines at random (`arcade._named`), English only for the lines. |
| Bin Detective | Each person's own things (`data/iec/detective.json`). |

**Planned:** every line of the list becomes a game card of its own, so players see a different thing almost every time.

1. **One card per list line**, with its own name ("Mango peels") and its item's bin and reason. The bins are already right for every line (`tests/test_department_items.py` checks all 970).
2. **Pick evenly from all lines**, still balanced over the bins (about 3 green, 3 blue, 3 red, 1 yellow in a quiz of 10), so every line gets its turn.
3. **In every game** except Bin Detective (a fixed story): quiz, Imposter, What happens next.
4. **Bengali and Hindi names for every line.** The list is in English only; without them Bengali and Hindi players see English. About 1,900 names to write, then check by native speakers before going live.
5. **Leave out unclear lines** that make confusing cards ("Tablets", "slides", "sample containers", hospital-only lines). They still answer "where do I throw X?" in the chat.
6. **Optional, in the chat too:** answer with the name asked ("Mango peels → 🟢 Green bin") instead of the item's group name ("Fruit peels and cores…"), with the item's reason below.

Before building: the department's final item list (a new version only needs `python -m tools.read_department_items` and the lines attached to items), and who reviews the Bengali and Hindi names.

## Waste FAQ from official documents (draft content)

Questions about composting and plastic rules are answered from `data/iec/faq_draft.json` (`app/faq.py`). No AI model is used: the answer is stored text, shown word for word with its source.

```
my compost smells bad
A bad smell means the compost is not getting enough air. Do not press the pile down, turn it often,
and keep the right mix of greens and browns.
📄 Source: Biodegradable Waste Management at Home - A Guidebook (MoHUA (SBM-U 2.0) with GIZ, September 2022), PDF page 56
```

- **Entries:** each has example questions (English, Hinglish, Bengali), a short English answer, and its sources: document, PDF page and the **exact quotes** the answer was drafted from. 31 entries so far: home composting (MoHUA/GIZ guidebook, 2022) and single-use plastic rules (Plastic Waste Management Amendment Rules, 2021).
- **Check the quotes:** `python tools/verify_faq_sources.py D:\IEC Datasets` confirms that every quote in both FAQ files is on its cited page (needs `pip install pypdf`; the chatbot itself does not). `tests/test_faq.py` runs the same check when the PDFs are on the computer.
- **When it answers:** a message naming one of the FAQ's `anchor_words` (compost, vermicompost, earthworm, maggot, leachate, micron, banned…) is matched against the FAQ **before** the rest of the chatbot. Any other message reaches the FAQ only if nothing else understood it, and then only through a word no other part of the chatbot uses. Complaints, the APIs and the waste item guide answer exactly as before (all earlier tests and the benchmark still pass).
- **Close matches:** when two entries score about the same, the citizen gets "Did you mean" buttons instead of a guess.
- **Second file, `data/iec/faq_iec_dataset.json`:** 92 records converted from `Datasets/IEC_Knowledge_Dataset.json` by `python tools/convert_iec_dataset.py` (rerun after the dataset changes). The dataset's Question, Answer and Citizen_Action are kept word for word; the converter adds other wordings (Hinglish, Bengali) and marks 27 records `audience: official` (IEC methods, international and city case studies), which the chatbot does not answer. These records have **page references, not quotes** (`verification: page_reference`) until they are checked against the PDFs. **SWM Rules 2026:** the 35 citizen answers that cite the rules now carry exact quotes from `Datasets/solid-waste-management-rules-2026.pdf` (`data/iec/swm26_quotes.json`, checked 2026-12-09; `verification: quoted`, or `partly_quoted` when the answer also cites a document without quotes). Rule numbers were corrected: definitions are Rule 3(1), not Rule 2.
- **Approved guidance first:** entries in `faq_iec_dataset.json` marked `"status": "approved"` carry the guidance's own FAQ answers (sections 5 to 7; set in `APPROVED` in `tools/convert_iec_dataset.py`, which overrides the dataset's text and Citizen_Action). On a strong match (score ≥ 0.7) they answer before complaints and the APIs ("Can I burn dry leaves?" is not a burning complaint). They replace the waste guide's own segregation or category answer only at ≥ 0.9 ("Why should I segregate?" yes, "How do I segregate?" no). An item answer always wins. Approved entries show no draft note; the others still do.
- **Better than a weak match:** when the chatbot's usual matcher picks a guide with low confidence and a FAQ entry fits clearly better (score ≥ 0.6 and 0.15 above the guide), the FAQ answers ("What is special care waste?" no longer shows van locations). A problem report that is not a question ("people throw garbage in the drain") always stays a complaint.
- **Adding entries:** edit the JSON; no code change or restart. Add a word to `anchor_words` only if no complaint, API or waste-item question uses it.

⚠️ **Not approved (except the `approved` entries above).** Every other FAQ answer carries `sample_content: true` and a "not yet approved" note until the department reviews it and the file's `status` becomes `approved`. Bengali and Hindi answers are in `data/i18n/faq_bn.json` and `faq_hi.json`, keyed by the exact English text (**machine-drafted on 16 December 2026: a native speaker must review them**). If an English text is edited, its translation no longer applies and the bot shows English with an "English only for now" note until a new one is added. The plastic entries must be checked against later amendments. Segregation and bin answers wait for the **Solid Waste Management Rules 2026**, which replaced the 2016 rules on 1 April 2026.

## AI check for unclear waste questions (the AI picks, our answer is shown)

`app/ai_check.py`. When the chatbot is unsure about a **waste** question, the AI gets the question and a numbered list of
*our waste* questions, and replies with a number, `OFF` (not about waste) or `NONE`. The citizen sees our stored answer,
word for word; text written by the AI is ignored.

- **Waste segregation only.** Nothing about the app is sent: complaints, registrations, vehicles, toilets, blood donors,
  profile, payments, city information, or a problem being reported. The bot answers those itself.
- **No access to our API.** The AI is offered waste answers only, which come from files. No reply it can give starts a
  registration or an API call (`tests/test_ai_check.py`).
- **Only unclear questions.** Clear questions, waste items, greetings, the quiz and emergencies never go to it.
- **Cost.** About 760 tokens in and 2 out per question. The same question is asked once (kept in memory until a
  restart); `LLM_DAILY_LIMIT` (2000 a day per server process, 0 = none) caps the rest, and `LLM_DAILY_LIMIT_PER_PERSON` (10) caps one person.
- **If it fails** (timeout, rate limit, limit reached, strange reply) the citizen gets the answer as without AI.
- **Private.** Only the typed waste question leaves our server. A message with a phone number, an ID, an e-mail address, or words such as "my name" or "my address" is not sent at all. The profile is never sent.
- **On/off without a restart:** set `LLM_ENABLED=false` (or `true`) in `.env` and save; it counts from the next question. Everything else keeps working from our own data. The other `LLM_` settings need a restart. Picks are logged in `logs/llm_answers.jsonl`
  (`"event": "check"`): often-picked wordings can be added to our own questions, and then cost nothing.

## LLM fallback: answers written by the AI (off, `LLM_WRITE_ANSWERS=false`)

The last step before "Did you mean" (`app/llm.py`). Questions are answered in this order:

1. A registration or quiz in progress continues.
2. QA engine (`answer_guides.json`): API answers, complaints, small talk.
3. RAG: waste FAQ and waste items.
4. Matching by meaning (local e5 model).
5. **LLM fallback**, only when steps 1–4 found nothing (`not_understood` or `out_of_scope`).
6. "Did you mean" / ask back, exactly as before.

**Switching it on:** in `.env` set `LLM_ENABLED=true`, `LLM_WRITE_ANSWERS=true`, `LLM_PROVIDER` (`anthropic`, `openai` or `azure`), `LLM_API_KEY` and `LLM_MODEL`, then restart. For `anthropic`, also run `pip install -r requirements-llm.txt`. With any of these blank the LLM is never called, and every answer is the same as without it (`tests/test_llm.py` checks this).

Rules it follows:
- **Grounded only.** The model gets the question plus up to 6 of our documents closest to it (waste FAQ entries, waste items, waste categories with their bin), and up to 3 passages from the waste PDFs (see *Waste PDFs as background* below). It must answer from them or reply `NO_ANSWER`. With no document close to the question (cricket, "asdfgh"), the model is not called at all.
- **Waste management only.** Problem reports, complaints, registrations and live API data never reach it.
- **Checked before it is shown.** The reply is thrown away, and the citizen gets today's "Did you mean", if it: says `NO_ANSWER`, cites no document or one that was not sent, names a bin colour outside green/blue/red/yellow, names a bin the documents it used do not give, mentions documents, rules or sources, is too long, or is not readable. Timeouts, errors and refusals fall back in the same way.
- **Private.** Long numbers (phone, Aadhaar) and e-mail addresses are masked before sending; the login profile is never sent.
- **Same question, same answer.** `LLM_TEMPERATURE=0` for openai/azure. Current Claude models do not accept a temperature, so for anthropic `LLM_EFFORT=low` is used instead. Answers are also cached in memory.
- **Marked and logged.** Replies have `answer_guide: "llm_fallback"`, `sample_content: true` and a "written automatically, not yet approved" note. Every answer and rejection goes to `logs/llm_answers.jsonl` (`LLM_LOG_PATH`), so staff can turn good answers into FAQ entries. The documents used are in `source` and `llm_context`, shown only with `?debug=1`.

### Waste PDFs as background (document passages)

The PDFs in `IEC/` and `Datasets/` are cut into short passages, each with its PDF page, in `data/rag/doc_passages.json` (`app/docs.py` searches them). They are used **only by the LLM fallback**, so with the LLM off nothing changes for citizens. With it on, questions the FAQ does not cover ("what is legacy waste", "what is a material recovery facility") can be answered from the official documents.

**Rebuilding** (after adding, removing or replacing a PDF): `python -m tools.build_doc_index`, then restart. The builder:
- keeps only English pages (the Hindi half of the gazette is left out) and drops running headers, contents pages, references, number tables, and Hindi typed in old fonts that extracts as nonsense;
- reads a file that is in both folders once;
- **leaves out** two documents whose facts could be wrong here: the *SWM Rules 2016* (`IEC/20240710555191345.pdf`, replaced by the 2026 Rules) and the *Nagpur SWM report* (Nagpur's fees and figures). To change this, edit `DOCUMENTS` in `tools/build_doc_index.py`. A new PDF is used automatically, with its file name as its title.

Currently: 912 passages from 7 documents.

**Search:** keyword (BM25) and, when the meaning model is loaded, meaning (e5), merged. A passage must share enough of the question's topic words, or be close in meaning *and* share a topic word. When nothing in the FAQ or waste items recognised the question, a passage is used only if both searches found it ("who is the prime minister" finds a passage naming him by keywords, but is not close in meaning, so the model is not asked). The passage vectors are made once at server start (about 2 minutes on a CPU) and kept in `models/cache/`. Until then, keyword search alone is used.

**Safety:** passages go to the model marked as *national guidance, not specific to this city*, without the document's name. The model is told never to give a fee, fine, schedule, phone number or place from them as the city's own. A passage carries no bin, so an answer naming a bin only a passage gave is thrown away (the PDFs also describe other cities' 2- and 3-bin schemes). With `?debug=1` the `source` shows each passage's document and PDF page, for checking.

**Limits:** the PDFs are in English, and a passage must share a word with the question, so a question asked in Bengali or Hindi finds no passages (the LLM still gets the FAQ entries and items, which have translations). A question typed in English gets an answer in the chat language.

## Test login (testing only)

Until the app's login exists, the chatbot can act as a real citizen (`app/test_login.py`). The profile is loaded live with `GetCitizenById` and used for "my info", complaint status (with the profile's mobile number) and both registrations. Two ways, both off unless set in `.env`:

- **Login box, any device:** set `TEST_LOGIN_PIN`. A person icon appears in the chat header; enter a citizen ID and the PIN. The server checks the PIN, checks the citizen exists, and returns a signed token (8 hours) that the page sends with every message (`X-Test-Login` header). A yellow bar shows who is logged in, with **Log out**. Tokens the server did not sign are ignored, 5 wrong PINs lock that device out for 10 minutes, and changing the PIN logs everyone out. Set `CHAT_STATE_SECRET` so logins survive a server restart.
- **This computer only:** `TEST_CITIZEN_ID` makes every request from `127.0.0.1` act as that citizen, without logging in.

`TEST_WALLET_ID` supplies the walletId that donor registration needs, and `TEST_DISTRICT_ID` the district (default 1). Real submits still need `ALLOW_LIVE_SUBMIT=true`, and a submit creates a real record under that citizen's name. **Leave `TEST_LOGIN_PIN` and `TEST_CITIZEN_ID` empty in production.**

## Languages and voice input

**English, Bengali and Hindi.** The chat header has a language picker in the browser preview. Inside the Android app the chat follows the **app's own language setting**, and the picker is hidden:

- **Opening the chat:** `/?embed=1&lang=bn` (or `hi`/`en`). Android locale forms are accepted too (`bn-IN`, `hi_IN`, `BN`). Any other language falls back to English.
- **App language changed while the chat is open:** the app calls `webView.evaluateJavascript("window.setChatLanguage('bn')", null)`. Titles, buttons, Topics and the next replies switch at once; messages already in the chat stay as they were. It returns `false` for a language the chat does not have.

`/chat` and `/chat/photo` take `lang`; without it, a question typed in Bengali or Hindi script is answered in that language.

- Questions are understood in Bengali and Hindi script as well as English and Hinglish (`synonyms.json` has the words; `app/rag.py` strips common Bengali endings).
- Replies, buttons and the Topics list are translated from `data/i18n/bn.json` and `data/i18n/hi.json`, keyed by the exact English text. A text without a translation is shown in English. `tests/test_i18n.py` fails if an answer template is untranslated or a `{placeholder}` is lost. **The translations were written for this project: have a native speaker review them before going live.**
- Letters that keyboards type two ways (Bengali "য়"/"ড়", Hindi "फ़"/"ज़": one character, or letter + dot) are made the same before matching (`app/chat.py`, Unicode NFC; `app/iec.py` also ignores the dot). Item names match with or without Bengali/Hindi endings: "প্লাস্টিক বোতল" finds "প্লাস্টিকের বোতল".
- Zone names, city-info section titles and garbage-van statuses are English-only in the APIs: `data/i18n/bn.json` and `hi.json` have them (`TRANSLATED_FIELDS` in `app/i18n.py`). A name that is not there stays as the API sends it.
- Names the API already sends in Bengali (`categoryNameMr`, `issueNameMr`, `districtNameMar`) are used in Bengali replies. Data the API sends only in English (toilet names, city info) stays English.
- Buttons send their English `value` and show `labels` in the citizen's language; chips send `suggestions` and show `suggestion_labels`.

**Voice input.** The mic in the text box turns speech into text in the box (in the chosen language: en-IN, bn-IN, hi-IN), to check before sending. In Chrome it uses the browser's speech recognition, which needs `https` or `localhost` (Chrome sends the audio to Google). Android WebView has no speech recognition, so inside the app the page calls `window.AndroidChat.startVoice(locale)`; the app runs Android's `SpeechRecognizer` and calls back `window.onVoiceResult(text)` (or `window.onVoiceError()`).

**Complaint photo: camera or gallery.** At the summary step there are two buttons: **Camera** (opens the camera) and **Gallery** (picks an existing photo). In the Android app's WebView, `onShowFileChooser` should open the camera when `fileChooserParams.isCaptureEnabled` is true, and the gallery otherwise.

## How the chatbot understands questions

The answer layer is in `app/rag.py`. Its knowledge is in two files in `data/rag/`. Editing them changes the chatbot's behaviour without a code change or a restart.

- `answer_guides.json`: each guide has example questions, the API it uses and how its answer reads. A typed question goes to the guide with the closest example. Synonyms, plurals, small spelling mistakes and run-together words ("whereismyvan", "howtoreach") are handled, and the same question always gets the same answer (no AI model is used). A guide can also have `notes_when`, a caveat shown only when the question says "near me" (`near_me`) or "my" (`personal`); `garbage_vehicles` uses it to explain that vehicles are not assigned to citizens.
- `synonyms.json`: other words citizens use for the same thing (English, Hinglish, Bengali). Misspellings do not need to be listed: a word one letter off ("toilit") or one that sounds the same with the vowels wrong ("gravince" → grievance) is corrected automatically. `test_every_known_word_survives_common_typos` checks that every word you add stays typo-tolerant.

Besides the API answers, the chatbot also handles:
- **Problem reports** such as "garbage not collected" or "the drain is blocked". The answer names the matching complaint issue and category from `grievance_types`, then lists all categories.
- **Things the app can't do yet** (login, payments, notifications, personal details, bookings). These get a direct reply and no API is called.
- **Requesting blood from a donor.** This POST API needs the app's login and walletId, so the chatbot does not call it: it tells the citizen where in the Citizen App to do it. Complaints, blood donor registration, ideas and toilet feedback are done in the chat (see above).
- **Garbage collection history of my house** ("When was my house last scanned?", "Show my garbage collection history"). There is **no API for this in the API document**, so `collection_history` in `app/api_registry.py` is a placeholder with no URL. It says the feature is not available yet and calls nothing. When the backend team provides the real endpoint, set its `path` and check the response field names against the answer templates in `data/rag/answer_guides.json`.
- **Greetings, thanks and "help"**, answered from `small_talk` in `answer_guides.json`.
- **Anything else** gets "Sorry, I didn't understand", with the closest questions suggested.

How it avoids wrong answers:
- **Trusted words only.** A match must rest on a word the chatbot is sure of. Words in `_weak_words` (`synonyms.json`) such as "time", "open" or "send" never match on their own, so "what time is it" is not answered as garbage collection time. A short word fixed by guessing ("rain" → train) also cannot match alone.
- **Off-topic questions.** A question naming a subject in `_off_topic_words` (weather, cricket, movies, shopping, politics...) and none of the app subjects in `_core_words` (garbage, toilet, complaint...) gets: "I'm the Citizen App help assistant, so I can only answer questions about this app and its services..." with suggested questions. So do meaningless messages ("asdfgh"). A typo of an app word ("toilt") gets "Did you mean..." instead.
- **Never-a-typo words.** `_not_typos` lists ordinary words that look like a typo of a known word but are not ("every" is not "never", "story" is not "stray").
- **Phrases.** A synonym with a space is a phrase: "not resolved" means pending, so "complaint not resolved" shows pending complaints.
- **Word endings.** "visited", "sweeping" and "raising" are understood as visit, sweep and raise.
- **"/" in issue names means "or"**: "Collector did not visit lane/house" fits a question about either.

**Accuracy benchmark.** `tests/benchmark_cases.py` holds about 290 realistic questions (typos, joined words, Hinglish, Bengali, off-topic) with the answer each should get. `tests/test_benchmark.py` fails if accuracy drops below 95%; run `python -m tests.test_benchmark` for a report of every wrong answer.

When a citizen's wording is misunderstood, add it as an example (or add a synonym), then add the question to `tests/benchmark_cases.py`.

### Off-topic questions and emergencies

A question must be *about* what it matches, not only share a word with it (`app/scope.py`):

- **Real words are never typos.** `data/words/english.txt` (79,000 English words, from Hunspell/SCOWL, licence next
  to it) stops "police" being read as "place". Rebuild it with `tools/build_english_words.py`.
- **Words we do not use count against a match.** "Can I throw my *wife* in the drain" is not "can I throw garbage in
  the drain". Nothing is listed by hand: a new FAQ entry or waste item makes its own words known.
- **An action alone is not a topic.** "Can I *sell* my house" does not reach the answer on selling dry waste
  (`ACTIONS` in `app/faq.py`); a guide needs one of its `needs` words (`data/rag/answer_guides.json`).
- Nothing of ours named: the citizen is told directly what the chatbot is for. One of our topics named, but the
  question not understood: "Did you mean".
- **Emergencies first:** self-harm, violence, or a person in danger gets 112 (and Tele-MANAS 14416 for self-harm),
  before any other answer. The wording still needs the department's approval.

Add off-topic questions that slip through to `tests/test_scope.py`. Bengali, Hindi and Hinglish have no full word
list, so there the hand-made `_off_topic_words` in `data/rag/synonyms.json` still matters.

## Additional read-only APIs (API layer only)

These come from the supplied *West Bengal Citizen App API Integration Documentation*. They are in `app/api_registry.py` and callable with `call_api(name, params)`. They are **not wired into the chat yet**: `/chat` does not route questions to them.

### district_list
- **Endpoint:** `https://wbgrievanceapi.ictsbmwb.com/api/ULB/GetDistrictList`
- **Method:** GET
- **Required parameters:** none
- **Required headers:** none documented
- **Expected response:** `{ code, status, message, districtList: [ { disid, districtName, districtNameMar } ] }`
- **Possible questions:** Which districts are covered? / Is Kolkata in the list? / Show all districts.

### ulb_list
- **Endpoint:** `https://wbgrievanceapi.ictsbmwb.com/api/ULB/GetULBList`
- **Method:** GET
- **Required parameters:** `disid` (integer, query): district ID from `district_list`
- **Required headers:** none documented
- **Expected response:** `{ code, status, message, ulbList: [ { appid, ulbName, ulbNameMar } ] }`
- **Possible questions:** Which municipalities are in Kolkata district? / Show ULBs in my district.

### zone_list
- **Endpoint:** `https://wbgrievanceapi.ictsbmwb.com/api/ULB/GetZoneList`
- **Method:** GET
- **Required parameters:** `appid` (integer, query), set to `1`
- **Required headers:** none documented
- **Expected response:** records with `zoneId`, `zoneName`. **Requires confirmation:** the document shows these fields only as a table, not the JSON wrapper.
- **Possible questions:** Which zones are there? / Show the zone list.

### citizen_details
- **Endpoint:** `https://wbrewardapi.ictsbmwb.com/api/Account/GetCitizenById`
- **Method:** GET
- **Required parameters:** `Id` (integer): the citizen's ID, sent as a **header** named `Id`. The document shows it in the query string, but the live server ignores it there ("Please provide a valid citizen Id"; checked 2026-12-04)
- **Required headers:** `AppId: 1`, taken from the document's integration note for Reward API GET endpoints
- **Expected response:** `{ code, status, message, citizen: { name, mobile, email, dob, gender, houseId, address, wardName, zoneName, areaName, ulbName } }`
- **Possible questions:** What is my House ID? / What is my registered address? / Which ULB am I under? / Show my citizen details.
- **Note:** this returns personal data. The caller must supply the logged-in citizen's own `Id`; never take it from free text.

### Checked and not added

| Requested API | Result |
|---|---|
| Notifications | Not in the API document |
| SWM user charges / payment | Not in the API document |
| House-wise garbage collection / history | Not in the API document |
| VBD information / status | Not in the API document |
| My City My Idea | Documented only as `POST SmartCitizen/MyCityMyIdea` (submit an idea). This is a write action, so it is excluded. |
| Blood donor registration, blood request, toilet feedback, grievance submit | Write actions, so excluded |

### Test status

"Mock-tested" means `tests/test_api_client.py` checks the URL, method, headers, parameters, the document's sample response, an empty response, and HTTP, network and non-JSON errors against a mocked HTTP layer. **No API in this project has been tested against the live server.** Every live request, including made-up paths, returns `401 API Key is missing` (checked 2026-11-26).

| API | Citizen Questions | Status |
|---|---|---|
| citizen_details | What is my House ID? | Mock-tested; **not tested live** (401, API key needed) |
| district_list | Which districts are covered? | Mock-tested; **not tested live** (401, API key needed) |
| ulb_list | Which municipalities are in my district? | Mock-tested; **not tested live** (401, API key needed) |
| zone_list | Which zones are there? | Mock-tested; **not tested live** (401, API key needed; JSON shape unconfirmed) |
| notifications | Show my notifications | Not available: not documented |
| SWM charges | What is my pending charge? | Not available: not documented |
| collection history | When was my garbage collected? | Placeholder: not documented, no live API yet |
| VBD | What is VBD? / VBD status | Not available: not documented |

Run the tests:

```powershell
cd D:\ChatBot\Citizen_Chat_Bot\chatbot
python -m pip install -r requirements.txt
python -m pytest tests -q
```

The tests never call the live API and never submit anything. API answers come from fixed sample responses in `tests/fixtures/api/` (made-up names and numbers, used only by the tests), and submitting goes to a stand-in that records what would be sent (`tests/fake_api.py`). The chatbot itself always uses the live API.

## API access note

Every request sends an API key header (`app/api_client.py`). The two hosts read it differently (checked live on 2026-12-04):

| Host | Header | Key setting in `.env` | Live status |
|---|---|---|---|
| Reward API (`wbrewardapi`) | `XApiKey` | `CITIZEN_API_KEY` (or `REWARD_API_KEY`) | **Works**: toilets, blood donors, city info, how to reach, garbage vehicles (empty list: no vehicle out) |
| Grievance API (`wbgrievanceapi`) | `X-Api-Key` | `GRIEVANCE_API_KEY` (its own key) | **Works** (2026-12-04): complaint types (7 categories), districts, ULBs, zones, complaint status |

**Parameters the live servers read from headers, not the query string the document shows:** `Id` (GetCitizenById), `mobileNo` (checkGrievanceStatusByMobileNo), `disid` (GetULBList) and `AppId` (GetZoneList). These are listed as `header_params` / `headers` in `app/api_registry.py`. The live complaint status response uses `data` with `complaintNo`, `complaintDate`, `complaintType`, `complaintTypeMar` (Bengali), `status` (Pending / Resolved / Rejected) and `remarks`; `app/rag.py` maps them to the answer's fields. Rejected complaints count as closed, not pending.

The header names can be overridden with `REWARD_API_KEY_HEADER` / `GRIEVANCE_API_KEY_HEADER`. The test citizen ID in the Postman collection (5) returns "Please provide a valid citizen Id", and its user fields (mobile, name, walletId) are empty, so there is no live test profile yet.

## Question routing: advice, problem report or app information

Fixed on 2026-12-09. Advice questions about cleanliness were sent to the complaint lists, and a question that is in the FAQ word for word was answered as out of scope.

| Citizen asks | Answer |
|---|---|
| "How are large gatherings kept clean?" / "during large gatherings how do i maintain cleanliness" | FAQ `iec_049` |
| "how can i improve the cleanliness in my area?" / "how do i keep my area clean" | "Did you mean" with the closest FAQ questions (no FAQ entry answers "my area" on its own) |
| "garbage not collected" / "how do i complain about the dirty road" | Complaints, as before |

How it works ([app/faq.py](app/faq.py) `is_advice`, `advice`; [app/chat.py](app/chat.py)):

1. **Advice or problem.** "How can I / how do I / how to / tips / improve / maintain / kaise" is advice, unless the message also describes a problem or asks to complain ("not", "dirty", "overflowing", "burning", "blocked", "complain", "report"…). App-information questions keep their own guides.
2. **Advice goes to the waste FAQ before the complaint lists** (`report_problem`, `cleanliness_issues`, `complaint_types`). The FAQ answers outright only when the question names the key word of the matched entry; otherwise it asks back with up to three FAQ questions on the same topic. "How do I keep my area clean" is offered the children's entry, not answered with it.
3. **The FAQ is searched before "I can only answer…"** unless the message is off-topic ("best movie this year" is not "the best way to reduce waste").

Also changed: "cleanliness" now matches "clean" in the FAQ, and `iec_049` (large gatherings) is answered to citizens, with extra wordings (`tools/convert_iec_dataset.py`).

Tests: `tests/test_faq.py` (advice and problem cases), `tests/eval_questions.py`, `tests/benchmark_cases.py`.

Also fixed on 2026-12-09: "garbage not collected from my street" was matched to "Street not cleaned" instead of "Waste not collected". Typo correction turned "cleaned" into "cleared", a synonym of "collected", so the issue read as "street not collected" and "street" decided. "cleaned" is now in the `dirty` synonym group (`data/rag/synonyms.json`), and `tests/test_rag.py` checks with the issue names in `data/api_doc/grievance_types.json`.

**Still open:**

- A general "how do I keep my area clean" answer needs approved document text; until then the chatbot asks back.
- Bengali advice wordings ("আমার এলাকা কীভাবে পরিষ্কার রাখব") find no FAQ entry: the dataset entries have English and Hinglish wordings only.

## Everyday wording for waste items

Fixed on 2026-12-10. "bacha hua khana kis bin m dale" (leftover food) was answered as **twigs**: "dale" (put) was shortened to "dal", which was a name for twigs. On a set of 58 everyday questions (Hinglish, Benglish, SMS spelling) 20 were right before the fix and 58 after; on 30 new questions not used while fixing, 29 (the 30th, "left over rice", gets the leftover food answer, the same bin).

How the item matcher ([app/iec.py](app/iec.py) `find_item`) now reads everyday wording:

- **Put/throw/give words never name an item** ("dale", "dalu", "fenke", "de", "debo"…).
- **Words that describe the item are ignored**, like "old" and "used" already were: "ka/ke", "hua/hui", "bacha/bachi" (leftover), "kharab", "tuta" (broken), "raat/rater", and "ki" inside a name ("chai ki patti" = "chai patti").
- **Everyday spellings and word forms** are in [data/iec/word_forms.json](data/iec/word_forms.json): "chilke" → "chilka", "kele" → "kela", "botal" → "bottle", "dawaiyan" → "dawai", "thro" → "throw". Add a line there when the learning log shows a missed spelling; no code change or restart.
- **Names that are everyday words were removed:** "dal" (lentils in Hindi) from twigs, now "ped ki dal" / "gacher dal"; "har" (every) from bones. "dal", "khana", "khabar", "leftover", "nashta" now name leftover food.

Tests: `test_everyday_wording_is_understood` and `test_everyday_words_are_not_mistaken_for_items` in `tests/test_iec.py`.

## Future: e-waste and recycling drop points (waiting for data)

Decided 2026-12-09: not built now; the department has no list yet. To be done when the list is available.

The chatbot says which bin an item goes in ("Old mobile phone → red bin"), and its e-waste answer mentions an "e-waste collection centre", but it cannot say **where** one is. "Where is the nearest e-waste collection centre" currently gets the garbage vehicle answer, the closest guide it has.

Needed: a list or an API of e-waste, recycling and hazardous-waste drop points (name, address, ward/district, timings, latitude/longitude). Addresses are never made up: without the list the chatbot cannot answer this.

When the list arrives: add it as a data file or API, a guide for "nearest e-waste / recycling centre" (nearest first, like toilets), and a link from the e-waste and hazardous item answers.

## To do next: real login (saved 2026-12-16)

The citizen logs in **once, in the app**. The chat must know who they are without a second login. Today only the test login exists (`app/test_login.py`).

1. The citizen logs in to the app, and the app's server gives the phone a **login token**.
2. The citizen taps the chat button; the app opens the chat page and hands over the token.
3. The chat page sends the token with every message.
4. Our server checks the token and reads the citizen ID from it, for every message, so many citizens can chat at the same time and each sees only their own data.
5. Profile, "my complaints" and submitting use that ID. Waste questions, the quiz and app help work without login.

Never accept a plain citizen ID from the phone: anyone could change the number and see another person's details.

**Ask the app / backend team:**

1. Does the app get a token after login? Which type (for example JWT)?
2. How can our server check it: an API, or a key?
3. Does the token contain the citizen ID?
4. Can the app pass the token to the chat page when it opens?
5. How long does it last, and what happens on logout?

**Also left before going live:** empty `TEST_CITIZEN_ID` and `TEST_LOGIN_PIN` on the live server; HTTPS and a fixed `CHAT_STATE_SECRET`; block attack traffic at the firewall or load balancer; one real test complaint with a photo, with the department's OK, then `ALLOW_LIVE_SUBMIT=true`.

## To decide: which games to keep (saved 2026-12-16)

Four games are on trial, all under the **Play games** button (Garbage Monster and Truck Rush were removed on 2026-12-18). To do: play them all, then decide which to **keep** and which to **remove**. Suggestion: keep 2 or 3, so the menu stays simple.

| Game | Keep or remove? | Change (too easy, hard, fast, slow)? |
|---|---|---|
| 🎮 Quiz | to decide | |
| 🕵️ Bin Detective | to decide | |
| 👹 Garbage Monster | **removed** 2026-12-18 | not approved by the department |
| 🚛 Truck Rush | **removed** 2026-12-18 | not approved by the department |
| 🎭 Imposter | to decide | |
| ⏪ What happens next | to decide | |

After the decision: remove the others (code, texts, pictures, tests), try the kept ones on a real Android phone, and have the department and a native Bengali and Hindi speaker read the new jokes and stories. How each game works: "Waste-sorting quiz (IEC)" below.

## Test entries in the live data (hidden)

The live APIs still hold entries from app testing: zones "Test Zone", "abc", "T1"; blood donors "Hshshs", "Sample Donor", "Android Dev"; a toilet named after a tester. They are hidden from citizens (`app/test_data.py`, lists in `data/api_test_data.json`, editable without a code change):

- a name listed under `hide` for that API, or with a word such as "test", "sample", "demo", "abc";
- blood donors only: a name or address typed at random (a word of 3+ letters with no vowel, a letter 3 times in a row, "Bb Hc"), or an e-mail with `example.com` or the developers' domain. Places are not checked for random typing: they use acronyms ("Bengal SBM", "KMC").

Checked on the live data 2026-12-18: zones 34 → 23 (the districts), toilets 3 → 2, blood donors 85 → 16. The 16 left look like real names but are app testers too (addresses in Nagpur, Sweden). Decided 2026-12-18: left as they are; they are example data on the test server, and the live server's data will be clean. The one live garbage vehicle (WB40AB1236) is in Nagpur, about 977 km from Kolkata. `HIDE_TEST_DATA=false` switches hiding off; the tests run with it off (`tests/conftest.py`) except `tests/test_followups.py`.

## Limit requests per person

`app/limits.py`. **Questions answered from our own data are not limited** (decided 2026-12-16): they cost nothing. Only AI questions and photos are. Over the AI limit the chatbot still answers, without the AI. Over any other limit the citizen gets a normal chat reply in their language ("You are sending messages very fast. Please wait 20 seconds and try again."), and the registration or quiz they were in stays open. The server sends it as HTTP 429 with `answer`, `detail`, `answer_guide: "rate_limited"` and `retry_after` (seconds). Someone in danger still gets the emergency number.

| Setting (`.env`, 0 = no limit) | Default | Counts |
|---|---|---|
| `RATE_LIMIT_PER_MINUTE` | 0 (off) | messages of one person |
| `RATE_LIMIT_PER_DAY` | 0 (off) | messages of one person, until midnight in India |
| `RATE_LIMIT_PHOTOS_PER_HOUR` | 10 | photos of one person |
| `RATE_LIMIT_IP_PER_MINUTE` | 0 (off) | everyone behind one internet address together |
| `LLM_DAILY_LIMIT_PER_PERSON` | 10 | questions of one person that go to the AI |

- **One person** is the random id the chat page keeps on the phone (`X-Device-Id` header, 16-64 letters and digits). Any other client must send one too; without it the internet address is counted as one person. Many phones in India share one address, so the address alone is not used.
- Requests over 64 KB (`/chat`) or about 850 KB (`/chat/photo`) are refused before they are read.
- **Behind a reverse proxy** the server must be told the citizen's real address, or everybody counts as one address: the proxy sends `X-Forwarded-For`, and uvicorn runs with `--forwarded-allow-ips <proxy address>`.
- The counts are in the memory of one server process. With several workers or servers each counts by itself, so the real limit is higher.
- **Attacks:** with the message limits off, nothing in the app stops a program that sends thousands of messages a second. Block that on the proxy, load balancer or firewall.

**Photo size:** at most 601 KB, the size in the Grievance API document (it describes its tested photo and names no maximum). The chat page shrinks every photo to fit. Any other client must do the same, or gets HTTP 413.

## What is left out of the government documents

Not answered to citizens (kept in the files with `audience: "official"`): national programmes (Swachh Bharat Mission, Swachh Survekshan), volunteering campaigns, and the records for IEC teams and municipalities. Stories about other cities (Bhopal, Panaji, the Kumbh) are cut out of the answers: `TRIMMED` and `OFFICIAL` in `tools/convert_iec_dataset.py`.

## Before going live: known risks (not fixed yet)

Found in a code review on 3 Dec 2026. Each one matters once the server is public and `ALLOW_LIVE_SUBMIT=true`.

**1. Duplicate submits across servers (medium). Decided 2026-12-09: not needed, will not be fixed.** "The same Submit sent twice files once" is remembered only in the memory of one server process (`_submitted` in `app/flows.py`). Two quick taps that reach different servers or workers, or that arrive before the first submit has finished, can file the same complaint twice.
*Fix:* keep submitted conversation ids in a shared store such as Redis, and claim the id before calling the API. Or ask the backend team whether `POST /api/Grievance/submit` rejects duplicates itself.

**2. `CHAT_STATE_SECRET` can be read before `.env` is loaded (low).** `app/flows.py` reads the secret when it is first imported. `app/chat.py` imports `flows` before it calls `load_dotenv()`. Starting through `app.main` works only because `api_client` happens to load `.env` first. Any other entry point would quietly use a random secret, and registrations would then break across servers.
*Fix:* call `load_dotenv()` in `flows.py`, or read the secret when it is used. In production, set it as a real environment variable, not only in `.env`.

**3. No rate limit (medium). Fixed 2026-12-16:** see "Limit requests per person" above.

**4. The photo type is trusted from the browser (low). Fixed 2026-12-09:** only JPEG is accepted (the API document gives `imageFile` as image/jpeg), and the file's first bytes must be a JPEG's; the page converts every photo to JPEG before uploading (`tests/test_photo.py`). Original finding: `/chat/photo` checks the content type the client declares, not the file itself. A live submit would forward whatever was uploaded to the Grievance API.
*Fix:* check the file's first bytes (its "magic number") to confirm it really is a JPEG, PNG, WebP or HEIC image before accepting it.

**5. Development run settings (low).** `--reload` and `--host 0.0.0.0` are for development and LAN testing only. In production, run without `--reload`, with `--workers N`, behind a reverse proxy with HTTPS. Note that several workers make item 1 more likely.

Already fixed in the same review: the final Submit/Register step accepted partial text (for example, "I do not want to register" counted as Register), and words like "band" or "stop" in a landmark cancelled the complaint. Tests for both are in `tests/test_flows.py`.

## Planned (not built yet): FAQ and waste-management IEC

Design agreed on 2026-12-01, to be built later. Nothing in this section exists in the code yet.

### Constraints decided

- **No LLM** (cloud or local). Answers stay deterministic.
- **Never invent facts.** Every answer comes from an API or from text the department approved. Otherwise the chatbot says it does not know and suggests questions.
- **Scale: state-wide.** Cost and speed per question matter, so the design is in-memory lookups, with no per-question model cost.
- New topics: **rules / FAQ / how-to** (e.g. "How do I pay property tax?") and **waste-management IEC** (e.g. "I have a plastic bottle, where do I throw it?").

### 1. FAQ / how-to answers

```
Citizen question
   ├─ Normalise: spelling, synonyms, Bengali endings      (existing, app/rag.py)
   ├─ Search both, take the best score:
   │     a) API guides  data/rag/answer_guides.json  → call API → template   (existing)
   │     b) FAQ         data/rag/faq.json (new)       → stored answer, shown word for word
   └─ Low or unclear score → "I don't have that information" + 3 suggested questions
```

- `faq.json` holds **curated question–answer pairs, not raw PDFs**. Without an LLM a PDF cannot be summarised, and raw paragraphs read badly. Each entry has: several example questions, an approved answer in en/bn/hi, the source (department or link), and a "last reviewed" date.
- Use the same TF-IDF matcher, synonyms and spelling correction as the guides, so there is one matching path and one set of tests.
- Stricter "don't know" rule: answer only when the best match clearly beats the second-best; otherwise show "did you mean…" buttons.
- **Log the questions it fails to answer** (question, best score, language; no personal data). Review weekly and add synonyms or FAQ entries.
- Optional later: a small local multilingual **embedding** model (e.g. `multilingual-e5-small`, ~120 MB, CPU) to match paraphrases without synonym entries. It does not generate text, so it cannot invent answers. Add it only if the failed-question log shows many wording misses.

### 2. Waste-management IEC

Citizens will name thousands of items in three languages ("chips packet", "old charger", "sanitary pad", "প্লাস্টিকের বোতল"), so one FAQ pair per question cannot cover it. Instead, the answer is built from **which item** and **what the citizen wants to know**:

```
"mere paas plastic ki bottle hai, kahan phekun?"
   ├─ Item   → "plastic bottle"         (item catalogue, any language/spelling)
   ├─ Intent → "where to dispose"        (existing matcher)
   ▼
 plastic bottle → category: dry_recyclable
   ▼
 Approved "dry waste" text:
 "Plastic bottle is DRY WASTE → BLUE bin. Empty and rinse it, crush it, keep it dry.
  Hand it to the garbage van / a scrap dealer / the recycling centre."
 [Where is the nearest garbage van?]   ← links to the existing garbage_vehicles API
```

Data files (written by the department; new items need no code change):

| File | Contents |
|---|---|
| `data/rag/waste_items.json` | Item catalogue: each item → category, with names in English, Bengali, Hindi, Hinglish and common misspellings. E.g. plastic bottle / PET bottle / Bisleri bottle → `dry_recyclable`; banana peel → `wet`; battery, CFL → `hazardous`; phone, charger → `e_waste`; diaper, sanitary pad → `sanitary`. Tricky items get their own entry ("greasy pizza box" → wet, "clean pizza box" → dry). Start with ~300–500 common items. |
| `data/rag/waste_categories.json` | One approved text per category (~8): bin colour, how to prepare the item, where it goes (van, recycling centre, e-waste point), what not to do, legal basis (SWM Rules 2016, plastic ban). The department reviews only these few texts. |
| `data/rag/faq.json` | General IEC topics: why segregate, home composting, single-use plastic ban, fines for littering, collection timings. |

Question types (answer templates):

| Citizen asks | Answer built from |
|---|---|
| Where do I throw *X*? / Which bin for *X*? | item → category → bin + where |
| Is *X* recyclable? / Is *X* wet or dry? | item → category |
| What goes in the blue/green bin? | category → example items from the catalogue |
| How do I dispose of *X* safely? | category → preparation steps |
| Where is the nearest e-waste / recycling point? | needs a location API or list (open question below) |

**Unknown item: ask, don't guess.** Use a guided question with buttons (the step-by-step flow mechanism in `app/flows.py`): "I don't know that item yet. What is it mainly made of? [Food / plants] [Plastic / paper / metal / glass] [Electronic / battery] [Medicine / chemical] [Used diaper / pad]". The choice maps to a category, so the citizen still gets a correct answer, and the unknown item name is logged so it can be added to the catalogue.

### Needed from the department before building

1. Bin colours used locally (e.g. green = wet, blue = dry; is there a third bin for hazardous / sanitary?). This varies between cities.
2. Where each category goes: recycling centres, e-waste drop points, hazardous-waste collection. Is there an API or a list with locations?
3. Approved IEC material (pamphlets, Swachh Bharat content) for the category texts and FAQ answers.
4. FAQ / how-to content for rules and services (property tax, trade licence, etc.).

### Build order

1. `faq.json` format + matcher support + stricter "don't know" rule + failed-question log + tests.
2. Waste item catalogue, category rules and templates, with clearly marked sample content until the real content arrives.
3. Guided fallback for unknown items.
4. Embedding model only if the logs show it is needed.

## Learning new wordings by asking back

When the chatbot is not sure what a question means, it asks the citizen to choose ("Did you mean: ...", plus **None of these**). Each choice is saved in `logs/learning.jsonl` (set `LEARN_LOG_PATH`; empty turns it off). Long numbers such as phone numbers are masked, and no location is kept.

Staff review the choices:

```
python -m tools.review_learning                 # wordings citizens chose, most chosen first
python -m tools.review_learning --approve 1 3   # teach wordings 1 and 3
```

An approved wording goes to `data/learned/approved_wordings.json`, and from then on the chatbot answers it directly. It learns **wordings only, never answers**. "None of these" questions are listed separately; they need new approved content. Nothing is learned without staff approval, so wrong or deliberate choices cannot change the chatbot. A wording that citizens matched to different answers is not offered for approval.

### Learning without a database (plan for several servers)

No database is needed: the log is a text file on each server (`logs/learning.jsonl`) and the approved wordings are a JSON file in the project (`data/learned/approved_wordings.json`). With more than one server:

1. **Collect** each server's `logs/learning.jsonl` weekly (copy script or shared folder).
2. **Review** them together on one machine (to do: let `tools/review_learning` read several log files at once).
3. **Approve**, commit `approved_wordings.json`, and deploy it to every server with the normal code update.

Keep `logs/` out of git (citizen text); rotate the logs monthly and delete them after the retention period.

### Training the meaning model later (not now)

Fine-tuning `multilingual-e5-small` with a few epochs on (citizen wording → stored question) pairs is possible, but not yet worth it: there are only a few hundred pairs (too few, it would overfit) and most current misses are keyword or routing problems, not meaning.

- **Data, in this order:** wordings written by testers and field staff (a sheet per topic, in Bengali, Hindi, Hinglish and English); past complaint text and chosen category from the Citizen App (only with the department's permission, personal data removed); approved wordings from the learning log after launch. AI-written paraphrases only if approved, reviewed by a person, and never in the held-out test set.
- **When:** at about 2,000+ approved real pairs.
- **How:** train on a separate machine, never on a live server. 1–3 epochs, stop when the practice set (`tools/eval_matching`) stops improving, then compare on the held-out set (`--test`). Switch only if clearly better, as a new pinned version in `data/embed_model.json` in a reviewed commit, installed on every server with `tools.download_model --from`.
- **Cost:** one-off, about 10–30 minutes on CPU (estimate). Running cost stays the same (about 1 GB RAM, about 50 ms per question), with no cost per question. The real cost is staff review time.

## Matching by meaning (embeddings)

Keyword matching misses questions that use different words ("i want to give blood", "must i pay for garbage collection"). A small multilingual model, [intfloat/multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) (MIT licence), compares questions by meaning. It runs on this server: no API key, no cost per question, and questions never leave the server.

**Keyword matching stays in charge** ([app/embed.py](app/embed.py) `decide`):

- Keywords unsure, meaning clearly sure: answer by meaning.
- Keywords and meaning disagree: replace the keyword answer only when meaning is clearly better, otherwise ask back ("Did you mean ...") with both answers as chips.
- A complaint is never replaced, only asked about.
- Off-topic questions score low and are ignored.

Answers given by meaning carry `"matched_by": "meaning"`. Chips chosen after asking back are logged for staff review (see "Learning new wordings by asking back").

**Setup (once per server):**

```
pip install -r requirements-embed.txt
python -m tools.download_model                 # from Hugging Face: about 470 MB into models/ (not in git)
python -m tools.download_model --from <dir>    # or from your own copy, with no internet
python -m tools.download_model --check         # check the installed files
```

**Safety:**

- **Free:** MIT licence, no API key, no cost per question.
- **No internet at runtime:** the Hugging Face libraries run in offline mode with telemetry off, and the model is read only from `models/`. Citizen questions never leave the server. A test blocks the network and checks that loading and answering still work.
- **Pinned version:** only the version in [data/embed_model.json](data/embed_model.json) is used, and only if every file matches its SHA-256 there. A missing or changed file means the model is not used: the chatbot falls back to keyword matching and logs the reason.
- **Cannot run code:** only the `safetensors` format (numbers only) is loaded, never with remote code. The vector cache is also loaded as plain numbers only.
- **Production:** download once, keep the folder on your own storage, and install every server with `--from`. Servers then never contact Hugging Face.
- **Changing the model:** download the new version, re-run `tools/eval_matching`, then update `data/embed_model.json` in a reviewed commit.

Without the model, or with `EMBED_ENABLED=false`, the chatbot uses keyword matching alone. Each server needs about 1 GB more RAM. The first start builds the stored-question vectors (about a minute) and caches them in `models/cache/`. After that, a question takes about 50 ms on CPU.

**Measuring.** [tests/eval_questions.py](tests/eval_questions.py) has questions worded differently from the stored examples: DEV for tuning, TEST held out.

```
python -m tools.eval_matching --test --keyword-only   # keyword matching alone
python -m tools.eval_matching --test                  # with matching by meaning
```

| Held-out TEST (65 questions) | Correct | Asked back | Wrong |
|---|---|---|---|
| Keyword only | 51 (78%) | 5 (8%) | 9 (14%) |
| Keyword + meaning | 51 (78%) | 9 (14%) | **5 (8%)** |

When it asks back, the right answer was among the choices 7 times out of 9. The thresholds in `app/embed.py` were tuned for this model on DEV. Re-measure after changing the model or adding many stored questions.
