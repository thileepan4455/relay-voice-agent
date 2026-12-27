"""Local-only demo HTTP API. Start with uvicorn app:app --host 127.0.0.1."""

import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

import store
from scenarios import run_cases

STATIC = Path(__file__).with_name("static")


@asynccontextmanager
async def lifespan(app):
    store.setup()
    yield


app = FastAPI(title="Relay · Repair desk", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def local_requests(request: Request, call_next):
    # Prevent unrelated sites from resetting or changing the local simulation.
    origin = request.headers.get("origin")
    if request.method == "POST" and origin and origin.rstrip("/") != str(request.base_url).rstrip("/"):
        return JSONResponse({"detail": "Use the local dashboard."}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


class Turn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    visit_id: int = Field(ge=1, le=14)
    key: str = Field(pattern=r"^([0-9*#]|no_answer|message)$")
    text: str = Field(default="", max_length=700)

    @model_validator(mode="after")
    def valid_message(self):
        if self.key == "message" and not self.text:
            raise ValueError("Enter a customer reply.")
        if "\x00" in self.text:
            raise ValueError("Use ordinary text.")
        return self


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/state")
def state():
    return store.state()


@app.post("/api/reset")
def reset():
    store.reset()
    return store.state()


@app.post("/api/call")
def call(turn: Turn):
    with store.session() as db:
        try:
            event = store.process(db, turn.visit_id, turn.key, turn.text)
        except LookupError as exc:
            raise HTTPException(404, "Visit not found.") from exc
    return {"event": event, "state": store.state()}


@app.post("/api/tests")
def tests():
    return run_cases()


@app.get("/api/data")
def data():
    return store.data()


@app.get("/api/traces")
def traces():
    return {
        kind: json.loads((STATIC.parent / "docs" / f"trace-{kind}.json").read_text())
        for kind in ("success", "failure")
    }


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/api/speech/{response_id}")
def speech(response_id: int):
    """Read the agent's last saved line with a local macOS voice.

    Do not accept arbitrary caller text or invoke a shell. Other platforms
    use SpeechSynthesis in the browser.
    """
    import re
    import subprocess
    import sys
    import tempfile

    from fastapi.responses import Response
    from graph import PROMPT

    if sys.platform != "darwin":
        raise HTTPException(404, "Use an installed browser voice.")
    line = PROMPT if response_id == 0 else next(
        (event["reply"] for event in store.state()["events"] if event["id"] == response_id), None
    )
    if not line:
        raise HTTPException(404, "Missing response.")
    voice = "Lekha" if re.search("[ऀ-ॿ]", line) else "Samantha"
    with tempfile.TemporaryDirectory() as directory:
        dest = Path(directory, "response.wav")
        try:
            subprocess.run(
                ["/usr/bin/say", "-v", voice, "-r", "162", "-o", str(dest),
                 "--file-format=WAVE", "--data-format=LEI16@22050"],
                input=line, text=True, timeout=12, check=True, capture_output=True,
            )
            return Response(content=dest.read_bytes(), media_type="audio/wav")
        except (OSError, subprocess.SubprocessError):
            raise HTTPException(503, "Use an installed browser voice.")
