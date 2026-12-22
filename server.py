import os
import time
import threading
import asyncio
from pathlib import Path
from collections import deque

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"
ASSETS_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_USERNAME = os.getenv("TIKTOK_USERNAME", "nova_scrolls").replace("@", "").strip()
ACTIVE_USERNAME = DEFAULT_USERNAME
API_KEY = (os.getenv("SIGN_API_KEY") or os.getenv("EULER_API_KEY") or "").strip()

if API_KEY:
    os.environ.setdefault("SIGN_API_KEY", API_KEY)
    os.environ.setdefault("EULER_API_KEY", API_KEY)

MIN_DIAMONDS = int(os.getenv("MIN_DIAMONDS", "1"))

state_lock = threading.Lock()
event_log = deque(maxlen=400)
event_seq = 0
leaderboard = {}
connected = False
auto_connect = True
current_username = ACTIVE_USERNAME
client = None
client_loop = None
client_generation = 0

last_emit = {}
DEDUPE_SEC = 0.5  # ✅ تعديل: كان 1.5 — صار 0.5 عشان ما يبلع هدايا حقيقية سريعة

app = FastAPI(title="TikTok Support Alerts - Chicken Invaders Live")
app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")


def push_event(data: dict):
    global event_seq
    with state_lock:
        event_seq += 1
        data["id"] = str(event_seq)
        data["seq"] = event_seq
        event_log.append(data)


def update_leaderboard(user_name: str, avatar: str, diamonds: int):
    with state_lock:
        entry = leaderboard.get(user_name, {"user": user_name, "avatar": avatar, "diamonds": 0})
        entry["diamonds"] += max(1, diamonds)
        if avatar:
            entry["avatar"] = avatar
        leaderboard[user_name] = entry


def _extract_avatar(user) -> str:
    for attr in ("avatar_larger", "avatar_medium", "avatar_thumb", "avatar"):
        obj = getattr(user, attr, None)
        if not obj:
            continue
        url = getattr(obj, "url", obj) if not isinstance(obj, str) else obj
        if isinstance(url, list):
            url = url[0] if url else ""
        if isinstance(url, str) and url.startswith("http"):
            return url
    return ""


def emit_alert(user_key: str, nickname: str, avatar: str, gift_name: str,
               single_diamonds: int, repeat_count: int):
    total = max(1, single_diamonds * max(1, repeat_count))
    if total < MIN_DIAMONDS:
        return
    update_leaderboard(nickname or user_key, avatar, total)
    push_event({
        "type": "gift",
        "user": nickname or user_key,
        "uniqueId": user_key,
        "avatar": avatar or "",
        "gift": gift_name,
        "singleDiamonds": single_diamonds,
        "repeatCount": repeat_count,
        "diamonds": total,
    })
    print(f"🎁 {nickname or user_key} أرسل {gift_name} x{repeat_count} ({total} 💎)")


def handle_gift(user_key, nickname, avatar, gift_id, gift_name,
                single_diamonds, repeat_count, repeat_end):
    if not repeat_end:
        return
    now = time.time()
    key = (user_key, str(gift_id))
    prev = last_emit.get(key)
    if prev and (now - prev[0]) < DEDUPE_SEC:
        return
    last_emit[key] = (now, repeat_count)
    emit_alert(user_key, nickname, avatar, gift_name, single_diamonds, repeat_count)


# ---------- TikTok Connection ----------
def _create_tiktok_client(username: str):
    from TikTokLive import TikTokLiveClient
    attempts = []
    if API_KEY:
        attempts.append({"unique_id": username, "api_key": API_KEY})
        attempts.append({"unique_id": username, "sign_api_key": API_KEY})
        attempts.append({"unique_id": username, "web_client_params": {"api_key": API_KEY}})
    attempts.append({"unique_id": username})

    last_err = None
    for kwargs in attempts:
        try:
            return TikTokLiveClient(**kwargs)
        except Exception as e:
            last_err = e
            continue
    raise last_err if last_err else Exception("فشل إنشاء عميل TikTokLive")


def start_tiktok_client(username: str, generation: int = None):
    global client, connected, current_username, client_loop, client_generation
    if generation is None:
        with state_lock:
            client_generation += 1
            generation = client_generation

    try:
        from TikTokLive.events import ConnectEvent, DisconnectEvent, GiftEvent, CommentEvent
    except Exception as e:
        print("TikTokLive import error:", e)
        connected = False
        return

    with state_lock:
        if generation != client_generation or not auto_connect:
            return
        current_username = username
        connected = False

    try:
        c = _create_tiktok_client(username)
    except Exception as e:
        print("Client init error:", e)
        connected = False
        return

    with state_lock:
        if generation != client_generation or not auto_connect:
            return
        client = c

    connect_event = asyncio.Event()
    disconnect_event = asyncio.Event()

    @c.on(ConnectEvent)
    async def on_connect(event):
        global connected
        connected = True
        connect_event.set()
        print(f"✅ Connected to @{username}")
        push_event({"type": "status", "connected": True, "username": username})

    @c.on(DisconnectEvent)
    async def on_disconnect(event):
        global connected
        connected = False
        disconnect_event.set()
        print("⚠️ Disconnected")
        push_event({"type": "status", "connected": False, "username": username})

    @c.on(GiftEvent)
    async def on_gift(event):
        try:
            user = event.user
            unique_id = getattr(user, "unique_id", None) or getattr(user, "nickname", "user")
            nickname = getattr(user, "nickname", unique_id)
            avatar = _extract_avatar(user)

            gift = event.gift
            gift_id = getattr(gift, "id", None) or getattr(event, "gift_id", 0)
            gift_name = getattr(gift, "name", "Gift")
            single_diamonds = max(1, getattr(gift, "diamond_count", 1) or 1)
            repeat_count = max(1, getattr(event, "repeat_count", 1) or 1)

            repeat_end_raw = getattr(event, "repeat_end", None)
            repeat_end = True if repeat_end_raw is None else bool(repeat_end_raw)

            handle_gift(unique_id, nickname, avatar, gift_id, gift_name,
                        single_diamonds, repeat_count, repeat_end)
        except Exception as e:
            print("Gift handler error:", e)

    @c.on(CommentEvent)
    async def on_comment(event):
        pass

    async def _run():
        global connected
        while auto_connect:
            with state_lock:
                if generation != client_generation or not auto_connect:
                    return
            connect_event.clear()
            disconnect_event.clear()
            connected = False
            try:
                connect_task = asyncio.create_task(c.connect())
                wait_connect = asyncio.create_task(connect_event.wait())
                done, pending = await asyncio.wait(
                    {connect_task, wait_connect},
                    timeout=25,
                    return_when=asyncio.FIRST_COMPLETED
                )
                for p in pending:
                    if p is wait_connect:
                        p.cancel()

                is_connected = connect_event.is_set()
                if not is_connected and connect_task.done():
                    try:
                        exc = connect_task.exception()
                        if exc:
                            raise exc
                        is_connected = True
                    except Exception as e:
                        raise e

                if not is_connected:
                    if not connect_task.done():
                        connect_task.cancel()
                    raise Exception("Timeout waiting for ConnectEvent")

                is_blocking = not connect_task.done()
                connected = True
                push_event({"type": "status", "connected": True, "username": username})
                print(f"✅ Connected to @{username}")

                while auto_connect:
                    with state_lock:
                        if generation != client_generation or not auto_connect:
                            if not connect_task.done():
                                connect_task.cancel()
                            return
                    if disconnect_event.is_set():
                        break
                    if is_blocking and connect_task.done():
                        break
                    await asyncio.sleep(1)

            except Exception as e:
                print("TikTok connect error:", e)
            finally:
                connected = False
                push_event({"type": "status", "connected": False, "username": username})

            if auto_connect:
                await asyncio.sleep(15)

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    with state_lock:
        client_loop = loop
    try:
        loop.run_until_complete(_run())
    except Exception as e:
        connected = False
        print("TikTok loop error:", e)
    finally:
        try:
            loop.close()
        except Exception:
            pass


def restart_tiktok(username: str):
    global client_generation, connected, client, auto_connect
    auto_connect = True
    with state_lock:
        client_generation += 1
        gen = client_generation
        connected = False
        old_client = client
        old_loop = client_loop
    try:
        if old_client is not None and old_loop is not None and hasattr(old_client, "disconnect"):
            asyncio.run_coroutine_threadsafe(old_client.disconnect(), old_loop)
    except Exception:
        pass
    t = threading.Thread(target=start_tiktok_client, args=(username, gen), daemon=True)
    t.start()


def stop_tiktok():
    global client_generation, connected, client, auto_connect
    with state_lock:
        auto_connect = False
        client_generation += 1
        connected = False
        old_client = client
        old_loop = client_loop
        client = None
    try:
        if old_client is not None and old_loop is not None and hasattr(old_client, "disconnect"):
            asyncio.run_coroutine_threadsafe(old_client.disconnect(), old_loop)
    except Exception:
        pass
    push_event({"type": "status", "connected": False, "username": current_username})
    print("⏹ Stopped TikTok connection")


# ---------- Routes ----------
@app.get("/")
async def index():
    return FileResponse(BASE_DIR / "index.html")


@app.get("/overlay")
async def overlay():
    return FileResponse(BASE_DIR / "index.html")


@app.get("/api/poll")
async def api_poll(since: str = None):
    with state_lock:
        if since is None:
            events = list(event_log)
        else:
            try:
                s = int(since)
            except Exception:
                s = 0
            events = [e for e in event_log if e.get("seq", 0) > s]
        latest = event_seq
        top = sorted(leaderboard.values(), key=lambda x: x["diamonds"], reverse=True)[:5]
        status = {
            "connected": connected,
            "autoConnect": auto_connect,
            "username": current_username,
            "leaderboard": top,
        }
    return {"events": events, "latestSeq": latest, "status": status}


@app.get("/api/config")
async def api_config_get():
    return {"username": ACTIVE_USERNAME, "connected": connected, "autoConnect": auto_connect}


@app.post("/api/config")
async def api_config_post(request: Request):
    global ACTIVE_USERNAME
    try:
        data = await request.json()
    except Exception:
        data = {}
    new_user = (data.get("username") or "").replace("@", "").strip()
    if not new_user:
        return JSONResponse({"ok": False, "error": "اكتب اسم المستخدم"}, status_code=400)
    ACTIVE_USERNAME = new_user
    restart_tiktok(ACTIVE_USERNAME)
    return {"ok": True, "username": ACTIVE_USERNAME}


@app.post("/api/disconnect")
@app.get("/api/disconnect")
async def api_disconnect():
    stop_tiktok()
    return {"ok": True, "connected": False}


@app.get("/api/test")
async def api_test(user: str = "مشاهد تجريبي", gift: str = "Rose",
                   diamonds: int = 1, avatar: str = "", repeat: int = 1):
    single = max(1, diamonds)
    total = max(1, single * max(1, repeat))
    update_leaderboard(user, avatar, total)
    push_event({
        "type": "gift",
        "user": user,
        "uniqueId": user,
        "avatar": avatar or "",
        "gift": gift,
        "singleDiamonds": single,
        "repeatCount": repeat,
        "diamonds": total,
    })
    return {"ok": True, "user": user, "gift": gift, "diamonds": total}


@app.get("/api/health")
async def api_health():
    return "ok"


@app.on_event("startup")
async def _startup():
    global client_generation
    with state_lock:
        gen = client_generation + 1
        client_generation = gen
    threading.Thread(target=start_tiktok_client, args=(ACTIVE_USERNAME, gen), daemon=True).start()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
