import mimetypes
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import embed, i18n, limits, scope, test_login
from .api_client import close_client
from .chat import QUESTIONS, first_name, process_chat
from .questions import SECTIONS


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Load the meaning model (app/embed.py) in the background, so the first question is fast.
    threading.Thread(target=embed.warm_up, daemon=True).start()
    yield
    await close_client()  # close pooled connections to the API servers on shutdown


app = FastAPI(title="Citizen Chatbot", lifespan=lifespan)

# The front end: a mobile app preview with the help chat behind a button in the bottom corner.
PAGE_PATH = Path(__file__).resolve().parent / "static" / "index.html"

# Quiz pictures (bins and items): app/static/quiz/. Windows may not know the type of .svg and .webp files.
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("image/webp", ".webp")
app.mount("/static/quiz", StaticFiles(directory=PAGE_PATH.parent / "quiz"), name="quiz-pictures")

# Complaint photos: the size in the Grievance API document (its tested photo: "Approximately 601 KB").
# The document names no maximum. The page shrinks every photo to fit (shrinkPhoto in index.html).
MAX_PHOTO_BYTES = 601 * 1024
PHOTO_TOO_LARGE = "The photo is larger than 601 KB. Please choose a smaller photo."
# The Grievance API document gives imageFile as image/jpeg only (POST /api/Grievance/submit).
PHOTO_TYPES = {"image/jpeg", "image/jpg", "image/pjpeg"}
JPEG_START = b"\xff\xd8\xff"  # every JPEG file starts with these bytes
JPEG_ONLY = "The photo must be a JPEG image. Please take the photo with your camera, or choose a JPEG photo."


# Largest request accepted: a question is 500 characters, a photo plus the form around it.
MAX_BODY_BYTES = 64 * 1024
MAX_PHOTO_BODY_BYTES = MAX_PHOTO_BYTES + 256 * 1024


@app.middleware("http")
async def body_size(request: Request, call_next):
    """Refuses a huge request before it is read."""
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if not size.isdigit():
            return JSONResponse({"detail": "Content-Length is needed."}, status_code=411)
        photo = request.url.path == "/chat/photo"
        if int(size) > (MAX_PHOTO_BODY_BYTES if photo else MAX_BODY_BYTES):
            return JSONResponse({"detail": PHOTO_TOO_LARGE if photo else "The message is too long."},
                                status_code=413)
    return await call_next(request)


class ChatRequest(BaseModel):
    # A chat question, not a document: long input would only cost CPU on every word.
    message: str = Field(min_length=1, max_length=500)
    # Optional device location, sent only for "nearest toilet / van" questions.
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    # During a registration: the `state` from the previous reply, sent back unchanged.
    state: str | None = Field(default=None, max_length=4000)
    # The app's language: en, bn or hi. Without it, the reply follows the script typed in.
    lang: str | None = Field(default=None, pattern="^(en|bn|hi)$")
    # The help section the citizen opened (GET /sections): a hint for unclear questions only.
    section: str | None = Field(default=None, pattern="^(app|waste)$")
    # The `context` of the previous reply, sent back once: the item it was about, for "and a broken one?".
    context: str | None = Field(default=None, pattern="^[a-z0-9_]{1,60}$")


@app.get("/", response_class=HTMLResponse)
async def home():
    # Read on every request, so front-end edits show up without a restart.
    return PAGE_PATH.read_text(encoding="utf-8")


@app.get("/health")
async def health():
    """For the load balancer: answers while this server process can take requests."""
    return {"status": "ok"}


@app.get("/questions")
async def questions(lang: str = "en"):
    """Clickable questions. `question` is what to send; `label` and `topic_label` are
    what to show, in the app's language."""
    lang = lang if lang in i18n.LANGS else "en"
    return [{**q, "label": i18n.tr(q["question"], lang), "topic_label": i18n.tr(q["topic"], lang)} for q in QUESTIONS]


@app.get("/sections")
async def sections(lang: str = "en"):
    """The welcome buttons: App help, Waste sorting help, Play quiz. `message` (the quiz) is sent as it is;
    the others show `intro` and their `questions`, and send `id` as `section` with the next /chat messages."""
    lang = lang if lang in i18n.LANGS else "en"
    return [{"id": s["id"], "icon": s["icon"], "label": i18n.tr(s["label"], lang), "hint": i18n.tr(s["hint"], lang),
             "intro": i18n.tr(s.get("intro"), lang), "message": s.get("message"),
             "questions": [{"question": q, "label": i18n.tr(q, lang)} for q in s.get("questions", [])]}
            for s in SECTIONS]


class TestLoginRequest(BaseModel):
    citizen_id: str = Field(min_length=1, max_length=20)
    pin: str = Field(min_length=1, max_length=50)


def _mark(http: Request) -> None:
    """This computer or another device, and the test login token if the page sent one."""
    test_login.mark_request(http.client.host if http.client else None, http.headers.get("X-Test-Login"))


def _over_limit(http: Request, message: str, lang: str | None, photo: bool = False) -> JSONResponse | None:
    """The "please wait" reply when this person sends too much (app/limits.py), else None."""
    over = limits.check(http.headers.get("X-Device-Id"), http.client.host if http.client else None, photo)
    if not over:
        return None
    return JSONResponse(limits.reply(*over, lang, message), status_code=429, headers={"Retry-After": str(over[1])})


@app.get("/test-login")
async def test_login_status(http: Request):
    """Whether the page should offer the test login box, and who is logged in."""
    _mark(http)
    return {"enabled": test_login.ui_enabled(), "citizen_id": test_login.citizen_id() or None}


@app.post("/test-login")
async def test_login_start(request: TestLoginRequest, http: Request):
    """TESTING ONLY: log this browser in as a citizen (needs TEST_LOGIN_PIN). See app/test_login.py."""
    device = http.client.host if http.client else "unknown"
    status, body = await test_login.login(request.citizen_id, request.pin, device)
    return JSONResponse(body, status_code=status)


@app.get("/me")
async def me(http: Request):
    """The logged-in citizen's first name, so the chat can greet them by name (None if nobody)."""
    _mark(http)
    return {"first_name": await first_name()}


@app.post("/chat")
async def chat(request: ChatRequest, http: Request):
    _mark(http)
    over = _over_limit(http, request.message, request.lang)
    if over and not scope.safety_reply(request.message):  # someone in danger always gets the emergency number
        return over
    return await process_chat(request.message, request.latitude, request.longitude, request.state, lang=request.lang,
                              section=request.section, context=request.context)


@app.post("/chat/photo")
async def chat_with_photo(
    http: Request,
    message: str = Form(min_length=1, max_length=500),
    state: str = Form(max_length=4000),
    photo: UploadFile = File(),
    lang: str | None = Form(default=None, pattern="^(en|bn|hi)$"),
):
    """Like /chat, with a photo: used when the citizen taps "Submit with photo"."""
    _mark(http)
    if over := _over_limit(http, message, lang, photo=True):
        return over
    if (photo.content_type or "").lower() not in PHOTO_TYPES:
        raise HTTPException(status_code=415, detail=JPEG_ONLY)
    data = await photo.read(MAX_PHOTO_BYTES + 1)
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail=PHOTO_TOO_LARGE)
    if not data:
        raise HTTPException(status_code=400, detail="The photo is empty.")
    if not data.startswith(JPEG_START):  # the declared type alone is not trusted
        raise HTTPException(status_code=415, detail=JPEG_ONLY)
    return await process_chat(message, state=state, photo=(photo.filename or "photo.jpg", data, photo.content_type),
                              lang=lang)
