"""Lucern Pocket — On-Demand Isolated LAN Mobile Review Server.

Security properties (Q12):
- Default OFF: zero LAN listener until explicitly started from desktop UI;
- Ephemeral random port with 30-minute idle TTL auto-shutdown;
- One-time 256-bit pairing token in QR URL: redeemed once into a single-device
  ``HttpOnly; SameSite=Strict`` session cookie, immediately invalidating the QR;
- Physical route isolation: the companion socket only mounts ``/p/<token>``,
  ``/pocket``, ``/pocket/api/scratchpad`` — zero access to
  ``/api/settings``, API keys, or host files.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import html
from http import cookies
import io
import ipaddress
import json
import logging
from pathlib import Path
import math
import secrets
import socket
import time
from typing import Any
import urllib.parse
import uuid

logger = logging.getLogger(__name__)

POCKET_IDLE_TTL_SECONDS = 1800.0
MAX_SCRATCHPAD_BYTES = 10 * 1024 * 1024

def _classify_lan_ip(ip_str: str) -> tuple[int, bool, str]:
    """Rank LAN IPv4 addresses so physical Wi-Fi/Ethernet beat VPN/TUN/WSL adapters."""
    try:
        addr = ipaddress.IPv4Address(ip_str)
    except ValueError:
        return (99, True, "Unknown")
    if addr.is_loopback:
        return (90, True, "Loopback")
    # RFC 2544 virtual TUN Fake-IP range (198.18.0.0/15)
    if ip_str.startswith(("198.18.", "198.19.")):
        return (80, True, "Proxy TUN (Virtual)")
    # Link-local APIPA
    if addr.is_link_local:
        return (85, True, "Link-Local")
    # Tailscale / CGNAT (100.64.0.0/10)
    if addr in ipaddress.IPv4Network("100.64.0.0/10"):
        return (60, True, "VPN / CGNAT")
    # Typical home/campus Wi-Fi & Ethernet
    if ip_str.startswith("192.168."):
        if ip_str.startswith(("192.168.56.", "192.168.122.", "192.168.137.")):
            return (55, True, "Virtual Adapter")
        return (10, False, "LAN / Wi-Fi")
    if ip_str.startswith("10."):
        return (15, False, "LAN / Enterprise")
    # 172.16.0.0/12 (often WSL2 / Hyper-V / Docker on Windows, occasionally campus LAN)
    if addr in ipaddress.IPv4Network("172.16.0.0/12"):
        return (40, True, "Private 172.x (WSL/Docker or Campus)")
    return (70, True, "Other Interface")


def list_lan_candidates() -> list[dict[str, Any]]:
    """Return ranked candidate LAN IPv4 addresses for the NIC switcher."""
    found: set[str] = set()
    primary = ""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        primary = sock.getsockname()[0]
        if primary and not primary.startswith("127."):
            found.add(primary)
    except OSError:
        primary = ""
    finally:
        sock.close()

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip_val = str(info[4][0])
            if ip_val and not ip_val.startswith("127."):
                found.add(ip_val)
    except OSError:
        pass

    ranked: list[tuple[int, int, str, bool, str]] = []
    for ip_val in found:
        pri, is_virt, label = _classify_lan_ip(ip_val)
        is_primary_tiebreak = 0 if ip_val == primary else 1
        ranked.append((pri, is_primary_tiebreak, ip_val, is_virt, label))
    ranked.sort()

    if not ranked:
        return [{"ip": "127.0.0.1", "label": "Loopback", "recommended": True, "is_virtual": True}]

    return [
        {
            "ip": ip_val,
            "label": label,
            "recommended": idx == 0,
            "is_virtual": is_virt,
        }
        for idx, (_, _, ip_val, is_virt, label) in enumerate(ranked)
    ]


def detect_lan_ip() -> str:
    """Detect best physical private LAN IPv4 address without transmitting any packet."""
    candidates = list_lan_candidates()
    return str(candidates[0]["ip"]) if candidates else "127.0.0.1"


def generate_qr_svg(data: str) -> str:
    """Render a crisp inline SVG QR code using ``qrcode`` when available."""
    try:
        import qrcode
        import qrcode.image.svg

        qr = qrcode.QRCode(border=2, box_size=8)
        qr.add_data(data)
        qr.make(fit=True)
        img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
        buf = io.BytesIO()
        img.save(buf)
        svg = buf.getvalue().decode("utf-8")
        return svg
    except Exception:
        safe = html.escape(data)
        return (
            "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 60'>"
            f"<rect width='200' height='60' rx='8' fill='#f5f3ee'/>"
            f"<text x='10' y='34' font-size='9' fill='#1f2328'>{safe}</text></svg>"
        )


def _mobile_companion_html(zh: bool = True) -> str:
    from importlib.resources import files

    page = files(__package__).joinpath("pocket_capture.j2").read_text(encoding="utf-8")
    return page.replace("{{lang}}", "zh" if zh else "en")


@dataclass
class ScratchpadShot:
    shot_id: str
    filename: str
    data_url: str
    created_at: float


@dataclass
class PocketSessionState:
    session_id: str
    db_path: Path
    workspace_id: str
    owner_id: str
    language: str
    host: str
    port: int
    pair_token: str | None
    timezone: str = "UTC"
    partner_id: str = "linyu"
    cookie_secret: str | None = None
    paired_device: bool = False
    started_at: float = field(default_factory=time.time)
    last_activity_at: float = field(default_factory=time.time)
    server: asyncio.AbstractServer | None = None
    watchdog_task: asyncio.Task[None] | None = None
    scratchpad_queue: list[ScratchpadShot] = field(default_factory=list)

    @property
    def expires_at(self) -> float:
        return self.last_activity_at + POCKET_IDLE_TTL_SECONDS


_ACTIVE_POCKET: PocketSessionState | None = None
_POCKET_LOCK = asyncio.Lock()


class PocketSessionConflict(ValueError):
    """Another workspace or account has an active Pocket session."""


async def _write_http_response(
    writer: asyncio.StreamWriter,
    status_code: int,
    reason: str,
    body: bytes,
    *,
    content_type: str = "application/json; charset=utf-8",
    extra_headers: list[tuple[str, str]] | None = None,
) -> None:
    hdrs = [
        f"HTTP/1.1 {status_code} {reason}",
        f"Content-Type: {content_type}",
        f"Content-Length: {len(body)}",
        "Cache-Control: no-store",
        "X-Content-Type-Options: nosniff",
        "Connection: close",
    ]
    for k, v in extra_headers or []:
        hdrs.append(f"{k}: {v}")
    writer.write(("\r\n".join(hdrs) + "\r\n\r\n").encode("latin-1") + body)
    await writer.drain()


async def _read_capture_body(reader: asyncio.StreamReader, headers: dict[str, str]) -> bytes:
    """Read one bounded body after pairing, with a single unambiguous framing."""
    length = headers.get("content-length")
    transfer = headers.get("transfer-encoding")
    if transfer is None:
        if not length or not length.isascii() or not length.isdecimal() or len(length) > 12:
            raise ValueError("Invalid content length")
        size = int(length)
        if size > MAX_SCRATCHPAD_BYTES:
            raise OverflowError("Capture exceeds the upload limit")
        return await reader.readexactly(size)
    if transfer.lower() != "chunked" or length is not None:
        raise ValueError("Invalid transfer encoding")
    body = bytearray()
    while True:
        line = await reader.readuntil(b"\r\n")
        spec = line[:-2].partition(b";")[0]
        if (
            len(line) > 256
            or not spec
            or len(spec) > 12
            or any(c not in b"0123456789abcdefABCDEF" for c in spec)
        ):
            raise ValueError("Invalid chunk length")
        size = int(spec, 16)
        if size == 0:
            if await reader.readexactly(2) != b"\r\n":
                raise ValueError("Unexpected chunk trailer")
            return bytes(body)
        if len(body) + size > MAX_SCRATCHPAD_BYTES:
            raise OverflowError("Capture exceeds the upload limit")
        body.extend(await reader.readexactly(size))
        if await reader.readexactly(2) != b"\r\n":
            raise ValueError("Invalid chunk delimiter")


def _load_pocket_due_items(db_path: Path, timezone: str, limit: int = 30) -> list[dict[str, Any]]:
    from .storage import PracticeStore, initialize_practice
    from .sync_identity import entry_sync_key

    capped = max(1, min(int(limit), 30))
    store = PracticeStore(db_path)
    due_ids = store.queue(timezone, limit=capped)
    if not due_ids:
        return []
    placeholders = ",".join("?" for _ in due_ids)
    with store.connect() as conn:
        initialize_practice(conn)
        rows_by_id = {
            int(r["id"]): dict(r)
            for r in conn.execute(
                f"""
                SELECT n.id, n.origin_ref, n.question_id, n.question, n.difficulty,
                       COALESCE(r.due_at, n.created_at) AS due_at
                FROM notebook_entries n
                LEFT JOIN practice_review_state r ON r.entry_id = n.id
                WHERE n.id IN ({placeholders})
                """,  # nosec B608
                due_ids,
            ).fetchall()
        }
    items: list[dict[str, Any]] = []
    for eid in due_ids[:capped]:
        row = rows_by_id.get(int(eid))
        if not row:
            continue
        items.append(
            {
                "entry_id": int(row["id"]),
                "sync_key": entry_sync_key(row),
                "question": str(row.get("question") or ""),
                "difficulty": str(row.get("difficulty") or ""),
                "due_at": float(row["due_at"]) if row.get("due_at") is not None else None,
            }
        )
    return items


def _replay_pocket_revlog(db_path: Path, event: dict[str, Any]) -> tuple[int, list[str]]:
    from deeptutor.services.deterministic_sync import DeterministicSyncStore
    from .storage import PracticeStore, initialize_practice

    pstore = PracticeStore(db_path)
    with pstore.connect() as conn:
        initialize_practice(conn)
        conn.commit()
    sync_store = DeterministicSyncStore(db_path=db_path, blobs_dir=db_path.parent / "sync_blobs")
    return sync_store.replay_fsrs_revlog_idempotent([event], session_db_path=db_path)


async def _handle_pocket_client(
    state: PocketSessionState,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    try:
        header_bytes = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=10.0)
    except Exception:
        writer.close()
        return

    try:
        header_text = header_bytes.decode("latin-1")
        lines = header_text.split("\r\n")
        req_parts = lines[0].split(" ")
        if len(req_parts) < 2:
            await _write_http_response(writer, 400, "Bad Request", b'{"detail":"bad_request"}')
            return
        method = req_parts[0].upper()
        raw_target = req_parts[1]
        parsed_url = urllib.parse.urlsplit(raw_target)
        path = parsed_url.path

        headers: dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                key = k.strip().lower()
                if key in headers and key in {"content-length", "transfer-encoding"}:
                    await _write_http_response(
                        writer, 400, "Bad Request", b'{"detail":"invalid_body"}'
                    )
                    return
                headers[key] = v.strip()

        # 1. One-time pairing endpoint: /p/<pair_token>
        if method == "GET" and path.startswith("/p/"):
            supplied = path[len("/p/") :].strip()
            if state.pair_token and secrets.compare_digest(supplied, state.pair_token):
                state.last_activity_at = time.time()
                state.pair_token = None
                state.cookie_secret = secrets.token_urlsafe(32)
                state.paired_device = True
                cookie_hdr = f"tarn_pocket_sid={state.cookie_secret}; HttpOnly; Path=/; SameSite=Strict"
                await _write_http_response(
                    writer,
                    302,
                    "Found",
                    b"",
                    content_type="text/plain; charset=utf-8",
                    extra_headers=[("Set-Cookie", cookie_hdr), ("Location", "/pocket")],
                )
                return
            await _write_http_response(
                writer,
                403,
                "Forbidden",
                b'{"detail":"Pairing link expired or already redeemed. Generate a new QR code on desktop."}',
            )
            return

        # Strict cookie check for all /pocket routes (only authenticated requests extend idle TTL!)
        jar = cookies.SimpleCookie()
        if "cookie" in headers:
            jar.load(headers["cookie"])
        sid_morsel = jar.get("tarn_pocket_sid")
        sid_val = sid_morsel.value if sid_morsel else ""
        if not state.cookie_secret or not sid_val or not secrets.compare_digest(sid_val, state.cookie_secret):
            await _write_http_response(writer, 401, "Unauthorized", b'{"detail":"unauthorized_pocket_session"}')
            return
        state.last_activity_at = time.time()

        # 2. Mobile single-hand companion UI
        if method == "GET" and path == "/pocket":
            page = await asyncio.to_thread(
                _mobile_companion_html, zh=state.language.lower().startswith("zh")
            )
            page_bytes = page.encode("utf-8")
            await _write_http_response(
                writer,
                200,
                "OK",
                page_bytes,
                content_type="text/html; charset=utf-8",
            )
            return

        # 3. Wireless handwritten scratchpad upload
        if method == "POST" and path == "/pocket/api/scratchpad":
            try:
                body = await asyncio.wait_for(_read_capture_body(reader, headers), timeout=20)
            except OverflowError:
                await _write_http_response(
                    writer, 413, "Payload Too Large", b'{"detail":"payload_too_large"}'
                )
                return
            except (
                ValueError,
                TimeoutError,
                asyncio.IncompleteReadError,
                asyncio.LimitOverrunError,
            ):
                await _write_http_response(writer, 400, "Bad Request", b'{"detail":"invalid_body"}')
                return
            try:
                payload = json.loads(body)
                if not isinstance(payload, dict):
                    raise ValueError("A capture must be an object")
            except (UnicodeError, ValueError):
                await _write_http_response(
                    writer, 422, "Unprocessable Content", b'{"detail":"invalid_capture"}'
                )
                return
            data_url = str(payload.get("data_url") or "").strip()
            filename = str(payload.get("filename") or "pocket-scratchpad.jpg").strip()[:80]
            if not data_url.startswith("data:image/"):
                await _write_http_response(writer, 422, "Unprocessable Entity", b'{"detail":"invalid_image_data_url"}')
                return
            shot = ScratchpadShot(
                shot_id=uuid.uuid4().hex[:16],
                filename=filename,
                data_url=data_url,
                created_at=time.time(),
            )
            state.scratchpad_queue.append(shot)
            if len(state.scratchpad_queue) > 10:
                state.scratchpad_queue = state.scratchpad_queue[-10:]
            await _write_http_response(
                writer,
                200,
                "OK",
                json.dumps({"ok": True, "shot_id": shot.shot_id}).encode("utf-8"),
            )
            return

        # 4. Due cards feed for Pocket LAN companion (max 30 items)
        if method == "GET" and path == "/pocket/api/due":
            items = await asyncio.to_thread(
                _load_pocket_due_items, state.db_path, state.timezone, 30
            )
            await _write_http_response(
                writer,
                200,
                "OK",
                json.dumps({"items": items, "count": len(items)}, ensure_ascii=False).encode("utf-8"),
            )
            return

        # 5. Idempotent L1 flashcard revlog ingestion for Pocket LAN companion
        if method == "POST" and path == "/pocket/api/revlog":
            try:
                body = await asyncio.wait_for(_read_capture_body(reader, headers), timeout=20)
            except OverflowError:
                await _write_http_response(
                    writer, 413, "Payload Too Large", b'{"detail":"payload_too_large"}'
                )
                return
            except (
                ValueError,
                TimeoutError,
                asyncio.IncompleteReadError,
                asyncio.LimitOverrunError,
            ):
                await _write_http_response(writer, 400, "Bad Request", b'{"detail":"invalid_body"}')
                return
            try:
                payload = json.loads(body)
                if not isinstance(payload, dict):
                    raise ValueError("Revlog payload must be a JSON object")
            except (UnicodeError, ValueError):
                await _write_http_response(
                    writer, 422, "Unprocessable Content", b'{"detail":"invalid_revlog_payload"}'
                )
                return

            rating = str(payload.get("rating") or "").strip().lower()
            request_id = str(payload.get("request_id") or "").strip()
            sync_key = str(payload.get("sync_key") or "").strip()
            raw_entry_id = payload.get("entry_id")
            parsed_entry_id: int | None = None
            if raw_entry_id is not None and raw_entry_id != "":
                try:
                    parsed_entry_id = int(raw_entry_id)
                except (TypeError, ValueError):
                    parsed_entry_id = -1
            if (
                rating not in {"again", "hard", "good", "easy"}
                or not request_id
                or len(request_id) > 120
                or (not sync_key and (parsed_entry_id is None or parsed_entry_id <= 0))
            ):
                await _write_http_response(
                    writer, 422, "Unprocessable Content", b'{"detail":"invalid_revlog_fields"}'
                )
                return

            try:
                reviewed_at = float(payload.get("reviewed_at") or time.time())
                if not math.isfinite(reviewed_at) or reviewed_at <= 0:
                    reviewed_at = time.time()
            except (TypeError, ValueError):
                reviewed_at = time.time()

            # Server-side trust firewall: always overwrite L1 self-report flags regardless of client payload
            outcome_obj = {
                "self_report": True,
                "trust_tier": "L1_flashcard",
                "grading_tier": "self_report",
                "review_source": "pocket_lan",
                "source": "pocket_lan",
            }
            event: dict[str, Any] = {
                "request_id": request_id,
                "rating": rating,
                "reviewed_at": reviewed_at,
                "answer": "",
                "outcome_json": json.dumps(outcome_obj, ensure_ascii=False, separators=(",", ":")),
                "is_cram": 0,
            }
            if sync_key:
                event["sync_key"] = sync_key
            if parsed_entry_id is not None and parsed_entry_id > 0:
                event["entry_id"] = parsed_entry_id

            applied, acked_ids = await asyncio.to_thread(_replay_pocket_revlog, state.db_path, event)
            await _write_http_response(
                writer,
                200,
                "OK",
                json.dumps(
                    {"ok": True, "applied": applied, "acked_ids": acked_ids},
                    ensure_ascii=False,
                ).encode("utf-8"),
            )
            return

        # Strictly block everything else (no /api/settings, no filesystem)
        await _write_http_response(writer, 404, "Not Found", b'{"detail":"not_found"}')
    except Exception as exc:  # noqa: BLE001
        logger.debug("Lucern Pocket request error: %s", exc)
        try:
            await _write_http_response(writer, 500, "Internal Server Error", b'{"detail":"pocket_error"}')
        except Exception as write_exc:
            logger.debug("Lucern Pocket error-response write skipped: %s", write_exc)
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception as close_exc:
            logger.debug("Lucern Pocket socket close skipped: %s", close_exc)


async def _idle_watchdog(state: PocketSessionState) -> None:
    try:
        while True:
            await asyncio.sleep(15.0)
            if time.time() >= state.expires_at:
                async with _POCKET_LOCK:
                    if _ACTIVE_POCKET is not state:
                        return
                    if time.time() >= state.expires_at:
                        await _stop_unlocked()
                        return
    except asyncio.CancelledError:
        return


def _serialize_status(state: PocketSessionState | None, *, include_qr: bool = False) -> dict[str, Any]:
    candidates = list_lan_candidates()
    if state is None or state.server is None:
        return {
            "running": False,
            "paired": False,
            "pair_url": None,
            "qr_svg": None,
            "lan_ip": None,
            "available_ips": candidates,
            "port": None,
            "expires_at": None,
            "pending_scratchpads": 0,
        }
    pair_url = (
        f"http://{state.host}:{state.port}/p/{state.pair_token}"
        if state.pair_token
        else None
    )
    return {
        "running": True,
        "paired": state.paired_device,
        "pair_url": pair_url,
        "qr_svg": generate_qr_svg(pair_url) if (include_qr and pair_url) else None,
        "lan_ip": state.host,
        "available_ips": candidates,
        "port": state.port,
        "expires_at": state.expires_at,
        "pending_scratchpads": len(state.scratchpad_queue),
    }


async def start_pocket_session(
    db_path: Path,
    *,
    workspace_id: str = "",
    owner_id: str = "local",
    language: str = "zh",
    timezone: str = "UTC",
    partner_id: str = "linyu",
    bind_host: str = "0.0.0.0",
    preferred_ip: str = "",
    force_takeover: bool = False,
) -> dict[str, Any]:
    """Start (or rotate) the isolated on-demand Lucern Pocket LAN listener."""
    global _ACTIVE_POCKET
    db_path = db_path.resolve()
    async with _POCKET_LOCK:
        if _ACTIVE_POCKET is not None:
            if not _pocket_for_db(db_path) and not force_takeover:
                raise PocketSessionConflict("Stop Pocket in the workspace where it was started.")
            await _stop_unlocked()

        clean_pref = (preferred_ip or "").strip()
        candidates = list_lan_candidates()
        valid_ips = {c["ip"] for c in candidates}
        if bind_host == "127.0.0.1":
            lan_ip = "127.0.0.1"
        elif clean_pref and clean_pref in valid_ips:
            lan_ip = clean_pref
        else:
            lan_ip = str(candidates[0]["ip"]) if candidates else detect_lan_ip()
        pair_token = secrets.token_urlsafe(32)
        state = PocketSessionState(
            session_id=uuid.uuid4().hex[:16],
            db_path=db_path,
            workspace_id=workspace_id,
            owner_id=owner_id,
            language=language,
            timezone=(timezone or "UTC").strip()[:64] or "UTC",
            partner_id=(partner_id or "linyu").strip()[:64] or "linyu",
            host=lan_ip,
            port=0,
            pair_token=pair_token,
        )
        server = await asyncio.start_server(
            lambda r, w: _handle_pocket_client(state, r, w),
            host=bind_host,
            port=0,
        )
        sockets = server.sockets or []
        state.port = int(sockets[0].getsockname()[1]) if sockets else 0
        state.server = server
        state.watchdog_task = asyncio.create_task(_idle_watchdog(state))
        _ACTIVE_POCKET = state
        return _serialize_status(state, include_qr=True)


async def _stop_unlocked() -> None:
    global _ACTIVE_POCKET
    current = _ACTIVE_POCKET
    _ACTIVE_POCKET = None
    if current is None:
        return
    if current.watchdog_task is not None and current.watchdog_task is not asyncio.current_task():
        current.watchdog_task.cancel()
    if current.server is not None:
        current.server.close()
        try:
            await current.server.wait_closed()
        except Exception as exc:
            logger.debug("Lucern Pocket server wait_closed warning: %s", exc)


def _pocket_for_db(db_path: Path) -> PocketSessionState | None:
    state = _ACTIVE_POCKET
    return state if state is not None and state.db_path == db_path.resolve() else None


async def stop_pocket_session(db_path: Path) -> dict[str, Any]:
    async with _POCKET_LOCK:
        if _pocket_for_db(db_path) is not None:
            await _stop_unlocked()
        return _serialize_status(None)


def get_pocket_status(db_path: Path, *, include_qr: bool = True) -> dict[str, Any]:
    return _serialize_status(_pocket_for_db(db_path), include_qr=include_qr)


def pop_pocket_scratchpads(db_path: Path) -> list[dict[str, Any]]:
    state = _pocket_for_db(db_path)
    if state is None or not state.scratchpad_queue:
        return []
    items = [
        {
            "shot_id": s.shot_id,
            "filename": s.filename,
            "data_url": s.data_url,
            "created_at": s.created_at,
        }
        for s in state.scratchpad_queue
    ]
    state.scratchpad_queue.clear()
    return items
