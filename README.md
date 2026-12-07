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

## Questions you can ask

Every section has several wordings that all call the same API.

| Section | Questions | API | Notes |
|---|---|---|---|
| Complaints | What complaint types are available? / What complaints can I raise? / Show available complaint categories. / What types of cleanliness issues can I report? / Which issues can I report? | `grievance_types`: `GET /api/ULB/GetGrievanceTypeListNew` | |
| Complaints | What is my complaint status? / Has my complaint been resolved? / Show my complaint status. / Is my complaint still pending? / What is the status of my latest complaint? | `grievance_status`: `GET /api/Grievance/checkGrievanceStatusByMobileNo` | Citizen-specific. Needs the logged-in citizen's mobile number. This page has no login, so the API is **not called**, and users cannot type a number in. |
| Garbage | Where are the garbage vehicles? / Where are the collection vehicles right now? / Show the current garbage vehicle locations. / Where is my garbage van? / Where is the nearest garbage van? / Which garbage vehicle is near me? / Is there a garbage vehicle near me? | `garbage_vehicles`: `GET /api/Citizen/Get/AllCurrentUser` | The API sends each vehicle's **live coordinates**. "Nearest" and "my van" questions ask the phone for its location and list vehicles nearest first with the distance (coordinates themselves are never shown). Vehicles are not assigned to houses, so "my van" shows the nearest ones with a note saying so. The exact field names are not in the API document yet (its captured response was empty), so `latitude`/`longitude`, `lat`/`lng`, `currentLat`/`currentLong` and similar are all accepted, as numbers or text. Answers are cached for only 10 seconds. |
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

The API used is always shown under the answer.

Without an API key every question shows "API returned HTTP 401" (except complaint status, which is not called); see *API access note* below. To try the chatbot without the key, set `USE_DUMMY_DATA=true` in `.env`: every API is then answered from the made-up files in `data/dummy_api/`, and answers show a "Dummy data" badge.

## Registering a complaint or a blood donor in the chat

The chat can now register a complaint (`POST /api/Grievance/submit`) and register a blood donor (`POST /api/SmartCitizen/BloodDonorRegistration`), step by step (`app/flows.py`):

- **Complaint:** "I want to register a complaint", or tap **Register a complaint: ...** under a reported problem. The issue (`ComplaintTypeId`) is filled in from the problem described, or chosen from buttons; then a landmark (or Skip); then a summary with **Submit with photo / Submit without photo / Cancel**. The reply gives the complaint number and expected resolution time from the API response.
- **Blood donor:** "I want to register as a blood donor". Blood group (buttons), last donation date (date picker or "Never donated"), a summary, then **Register**. Age comes from the profile's date of birth; donors must be 18 to 65 and 90 days past their last donation (`DONOR_*` in `app/flows.py`: confirm these with the health department).
- **Without the Grievance API key** (live list returns 401), the complaint buttons use the complaint types from the API document (`data/api_doc/grievance_types.json`: Door-to-Door Waste Collection, issues 101-105), with a note saying so.
- **Without login** the citizen can still choose the issue, describe it and see the summary; the final Submit replies that login is needed and sends nothing. Blood donor registration still needs login from the start (age and gender come from the profile).
- **Identity comes from the login profile**, never from the chat: name, mobile, address, house ID, zone. In dummy mode this is the made-up `DEMO_PROFILE` in `app/mock_data.py`. In live mode registration replies that login is needed, until the server can verify the app's login token (the API document has no endpoint for that yet).
- **Nothing is submitted without the summary being confirmed.** "cancel" stops at any step. The same Submit sent twice files once.
- **Live submission is off** unless `ALLOW_LIVE_SUBMIT=true`, because a real submit files a real complaint. In dummy mode nothing is sent, the complaint number is made up, and the reply shows exactly what would be sent (`request_preview`).

API changes for the app: `/chat` replies during a registration carry `state` (send it back unchanged with the next message) and `input` (`choice` buttons, `text` prompt, `date` picker, or the final `confirm` with `photo_option`). "Submit with photo" goes to `POST /chat/photo` as multipart (`message`, `state`, `photo`; JPEG/PNG/WebP/HEIC up to 5 MB). Servers behind a load balancer must share `CHAT_STATE_SECRET`.

Open questions for the backend team: how the chatbot server verifies the app's login token; where `walletId`, `DistrictId`, `Pincode`, `ZoneId` and `WardId` come from (not in `GetCitizenById`); whether the photo is required; what `BD_LastBD_Date` should be for someone who never donated.

## Waste IEC answers: "Where do I throw X?" (sample content)

Citizens can ask about any household item, in English, Bengali, Hindi, Hinglish or Benglish, and get the bin, **why**, **how** and the **source** (`app/iec.py`):

```
where can i put my old shoes?      (also "purana juta kothay felbo", "পুরোনো জুতো কোথায় ফেলব", "पुराने जूते कहाँ फेंकें")
👟 Old shoes or chappals → 🔵 Blue bin (dry waste)
Why: Shoes are made of rubber, leather, cloth or plastic, which do not rot like food.
How: Keep it dry and hand it over with dry waste. If the item can still be used, give it to someone who needs it instead.
Source: SWM Rules 2016, Rule 3(1)(19) · SBM-U 2.0 guidelines, section 6.1 (p. 45)
```

- **Items:** 110 household items in `data/iec/waste_items.json`, with names and spoken variants in all three languages. Small spelling mistakes are corrected ("batery"). Banned single-use plastic items (straws, plastic cutlery, earbuds…) say so, citing the Plastic Waste (Amendment) Rules 2021.
- **Categories and bins:** `data/iec/waste_categories.json` holds 9 categories (wet, garden, dry recyclable, dry other, sanitary, domestic hazardous, household medical, e-waste, construction debris). Each has its bin, what goes in it, how to prepare it, why, and exact references. **To change a bin colour, edit the category's `bin` only:** every answer and the quiz follow.
- **Also answers:** "What is wet waste?", "What goes in the blue bin?", "How do I segregate waste?".
- **Unknown items: ask, don't guess.** "Where do I throw my yoga mat?" → "What is it mainly made of?" with buttons, then the category's answer. The item name is written to `logs/iec_unknown_items.jsonl` (set `IEC_LOG_PATH`, or empty to switch off; long numbers are masked) so it can be added to the catalogue.
- **Existing answers are untouched:** an item question needs a catalogue item plus a "where does it go" word (or only the item). All 390 existing benchmark and topic questions are checked by a test, and the unknown-item question is asked only when the chatbot would otherwise not understand.
- **Android:** nothing new. Same `/chat`; the unknown-item question uses `state` and `input` buttons like registration.
- **Sources** (read from the official PDFs, kept outside the repository in `D:\IEC`): SWM Rules 2016, SBM-U 2.0 Operational Guidelines, OWM at Home guidebook (MoHUA/GIZ), NITI Aayog segregation guidelines, Plastic Waste (Amendment) Rules 2021.

⚠️ **Before citizens see it**, the department must review it:
1. **Bin colours.** The 4-bin scheme (green/blue/red/yellow) is the project's. The documents use something else: SWM Rule 15(h) says green (biodegradable), blue (recyclable), black (other). SBM-U 2.0 asks households for wet and dry, with hazardous and sanitary waste wrapped separately. Household medical items (syringes, soiled gauze) are domestic hazardous in SWM Rule 3(1)(17).
2. **Items marked `review`:** broken glass, ceramics, CFL and tube lights (SWM says hazardous, SBM-U says e-waste), syringes and dressings, paper cups, LED bulbs.
3. **Bengali and Hindi texts:** a native-speaker check.

Until both files are marked `"status": "approved"`, every answer carries `sample_content: true` and a "not yet approved" note.

## Waste-sorting quiz (IEC, sample content)

A game in the chat (`app/quiz.py`): the bot shows an item ("🍌 Banana peel"), the citizen taps a bin (🟢 Green wet / 🔵 Blue dry / 🔴 Red hazardous / 🟡 Yellow biomedical), gets told whether it was right and why, and sees a score after 10 items.

- **Start:** any message with "quiz" (`কুইজ`, `क्विज़`), or "game"/"play" together with a waste word ("waste sorting game"). Nothing else starts it, and it does not change how other questions are answered.
- **Android:** nothing new. It uses `/chat`, `state` and `input` buttons exactly like registration. The final reply has `quiz_score: {score, total}` and a "Play again" suggestion.
- **Leaving:** "Stop quiz" ends it with the score so far. A real question typed during the quiz ("where is the nearest toilet?") ends the quiz and is answered as usual.
- **Content:** the same item list as the IEC answers (`data/iec/waste_items.json`); each item's bin comes from its category. Items marked `"quiz": false` are left out.
- **⚠️ Sample content, not approved.** Written from the SWM Rules 2016, the Bio-Medical Waste Rules 2016 and Swachh Bharat guidance. Every quiz reply carries `sample_content: true` and a note saying so, until the file's `status` is set to `approved`. Items marked `review` differ between rules or cities (syringes, expired medicines, bandages): check them first. The department must also confirm the local bin colours.

## Test login (testing only)

Until the app's login exists, the chatbot can act as a real citizen (`app/test_login.py`). The profile is loaded live with `GetCitizenById` and used for "my info", complaint status (with the profile's mobile number) and both registrations. Two ways, both off unless set in `.env`:

- **Login box, any device:** set `TEST_LOGIN_PIN`. A person icon appears in the chat header; enter a citizen ID and the PIN. The server checks the PIN, checks the citizen exists, and returns a signed token (8 hours) that the page sends with every message (`X-Test-Login` header). A yellow bar shows who is logged in, with **Log out**. Tokens the server did not sign are ignored, 5 wrong PINs lock that device out for 10 minutes, and changing the PIN logs everyone out. Set `CHAT_STATE_SECRET` so logins survive a server restart.
- **This computer only:** `TEST_CITIZEN_ID` makes every request from `127.0.0.1` act as that citizen, without logging in.

`TEST_WALLET_ID` supplies the walletId that donor registration needs, and `TEST_DISTRICT_ID` the district (default 1). Real submits still need `ALLOW_LIVE_SUBMIT=true`, and a submit creates a real record under that citizen's name. **Leave `TEST_LOGIN_PIN` and `TEST_CITIZEN_ID` empty in production.**

## Languages and voice input

**English, Bengali and Hindi.** The chat header has a language picker; inside the Android app, open the chat with `?embed=1&lang=bn` (or `hi`/`en`) to match the app's own language setting. `/chat` and `/chat/photo` take `lang`; without it, a question typed in Bengali or Hindi script is answered in that language.

- Questions are understood in Bengali and Hindi script as well as English and Hinglish (`synonyms.json` has the words; `app/rag.py` strips common Bengali endings).
- Replies, buttons and the Topics list are translated from `data/i18n/bn.json` and `data/i18n/hi.json`, keyed by the exact English text. A text without a translation is shown in English. `tests/test_i18n.py` fails if an answer template is untranslated or a `{placeholder}` is lost. **The translations were written for this project: have a native speaker review them before going live.**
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
- **Submit features from the API document** (register as a blood donor, request blood from a donor, My City – My Idea, toilet feedback). These POST APIs need the app's login and walletId, so the chatbot does not call them: it tells the citizen where in the Citizen App to do it. Submitting a complaint is handled the same way through the complaint answers.
- **Garbage collection history of my house** ("When was my house last scanned?", "Show my garbage collection history"). There is **no API for this in the API document**, so `collection_history` in `app/api_registry.py` is a placeholder with no URL. With `USE_DUMMY_DATA=true` it answers from the made-up `data/dummy_api/collection_history.json` (marked "Placeholder data"); in live mode it says the feature is not available yet and calls nothing. When the backend team provides the real endpoint, set its `path` and check the response field names against the dummy file.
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
| collection history | When was my garbage collected? | Placeholder: dummy data only; not documented, no live API |
| VBD | What is VBD? / VBD status | Not available: not documented |

Run the tests:

```powershell
cd D:\ChatBot\Citizen_Chat_Bot\chatbot
python -m pip install -r requirements.txt
python -m pytest tests -q
```

## API access note

Every request sends an API key header (`app/api_client.py`). The two hosts read it differently (checked live on 2026-12-04):

| Host | Header | Key setting in `.env` | Live status |
|---|---|---|---|
| Reward API (`wbrewardapi`) | `XApiKey` | `CITIZEN_API_KEY` (or `REWARD_API_KEY`) | **Works**: toilets, blood donors, city info, how to reach, garbage vehicles (empty list: no vehicle out) |
| Grievance API (`wbgrievanceapi`) | `X-Api-Key` | `GRIEVANCE_API_KEY` (its own key) | **Works** (2026-12-04): complaint types (7 categories), districts, ULBs, zones, complaint status |

**Parameters the live servers read from headers, not the query string the document shows:** `Id` (GetCitizenById), `mobileNo` (checkGrievanceStatusByMobileNo), `disid` (GetULBList) and `AppId` (GetZoneList). These are listed as `header_params` / `headers` in `app/api_registry.py`. The live complaint status response uses `data` with `complaintNo`, `complaintDate`, `complaintType`, `complaintTypeMar` (Bengali), `status` (Pending / Resolved / Rejected) and `remarks`; `app/rag.py` maps them to the answer's fields. Rejected complaints count as closed, not pending.

The header names can be overridden with `REWARD_API_KEY_HEADER` / `GRIEVANCE_API_KEY_HEADER`. The test citizen ID in the Postman collection (5) returns "Please provide a valid citizen Id", and its user fields (mobile, name, walletId) are empty, so there is no live test profile yet.

## Before going live: known risks (not fixed yet)

Found in a code review on 3 Dec 2026. None of these affect dummy mode. Each one matters once the server is public and `ALLOW_LIVE_SUBMIT=true`.

**1. Duplicate submits across servers (medium).** "The same Submit sent twice files once" is remembered only in the memory of one server process (`_submitted` in `app/flows.py`). Two quick taps that reach different servers or workers, or that arrive before the first submit has finished, can file the same complaint twice.
*Fix:* keep submitted conversation ids in a shared store such as Redis, and claim the id before calling the API. Or ask the backend team whether `POST /api/Grievance/submit` rejects duplicates itself.

**2. `CHAT_STATE_SECRET` can be read before `.env` is loaded (low).** `app/flows.py` reads the secret when it is first imported. `app/chat.py` imports `flows` before it calls `load_dotenv()`. Starting through `app.main` works only because `api_client` happens to load `.env` first. Any other entry point would quietly use a random secret, and registrations would then break across servers.
*Fix:* call `load_dotenv()` in `flows.py`, or read the secret when it is used. In production, set it as a real environment variable, not only in `.env`.

**3. No rate limit (medium).** `/chat` and `/chat/photo` accept unlimited requests, including 5 MB photo uploads, from anyone who can reach the server.
*Fix:* add a per-IP limit in the app (for example, the `slowapi` library) or on the reverse proxy or load balancer. Also cap the request body size there.

**4. The photo type is trusted from the browser (low).** `/chat/photo` checks the content type the client declares, not the file itself. A live submit would forward whatever was uploaded to the Grievance API.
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
2. Waste item catalogue, category rules and templates, with clearly marked placeholder data in dummy mode until the real content arrives.
3. Guided fallback for unknown items.
4. Embedding model only if the logs show it is needed.
