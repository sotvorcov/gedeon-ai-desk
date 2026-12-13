"""Gedeon Ai Desk. Independent desktop client using the Telegram API."""

import argparse
import asyncio
import json
import re
from pathlib import Path

from language import tr
from telethon import errors, functions, types, utils
from telethon.tl.custom.file import File

from bridge import connect, private, seal


async def search_chats(c, query):
    result = await c(functions.contacts.SearchRequest(q=query, limit=40))
    owned = {utils.get_peer_id(x) for x in result.my_results}
    return [
        d
        for d in result.chats
        if utils.get_peer_id(d) in owned and getattr(d, "title", None)
    ]


def clean(s):
    name = re.sub('[\\x00-\\x1f<>:"/\\\\|?*]', "_", s).strip(". ")[:132]
    return name or "attachment.bin"


def plain(value):
    """Extract formatted text without opening links or executing actions."""
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    if isinstance(value, types.TextConcat):
        return "".join(plain(part) for part in value.texts)
    return plain(getattr(value, "text", None))


def article_text(article):
    lines = []
    for block in article.blocks:
        text = plain(getattr(block, "text", None))
        if text:
            lines.append(text)
        for button in getattr(block, "buttons", None) or []:
            url = getattr(getattr(button, "type", None), "url", "")
            lines.append((plain(button) + " " + (url or "")).strip())
    return "\n\n".join(lines)


def attachments(m):
    article = getattr(m, "rich_message", None)
    if article:
        documents = {d.id: d for d in article.documents or [] if isinstance(d, types.Document)}
        photos = {p.id: p for p in article.photos or [] if isinstance(p, types.Photo)}
        seen = set()
        for block in article.blocks:
            obj = None
            if isinstance(block, types.PageBlockDocument):
                obj = documents.get(block.document_id)
            elif isinstance(block, types.PageBlockPhoto):
                obj = photos.get(block.photo_id)
            if obj is not None and (type(obj), obj.id) not in seen:
                seen.add((type(obj), obj.id))
                yield obj, File(obj), isinstance(obj, types.Photo)
    elif m.file and (m.document or m.photo):
        yield m, m.file, bool(m.photo)


def filename(info):
    return info.name or "media" + (info.ext or ".bin")


def message(m):
    article = getattr(m, "rich_message", None)
    files = [info for _, info, _ in attachments(m)]
    text = article_text(article) if article else m.raw_text or ""
    if article and files:
        text += "\n\n" + "\n".join(filename(f) for f in files)
    return {
        "id": m.id,
        "date": m.date.isoformat(),
        "group": m.grouped_id,
        "text": text.strip() if article else text,
        "file": (f"📎 × {len(files)}" if article else filename(files[0])) if files else None,
        "size": sum(f.size or 0 for f in files) if files else None,
        "views": m.views,
        "replies": getattr(m.replies, "replies", None),
    }


def confirm(title, content):
    import tkinter as tk
    from tkinter import messagebox

    w = tk.Tk()
    w.withdraw()
    try:
        return messagebox.askyesno(
            tr("Gedeon Ai Desk — отправка"),
            f"{tr('Получатель: ')}{title}\n\n{content}{tr('\n\nОтправить от вашего имени?')}",
            default="no",
            parent=w,
        )
    finally:
        w.destroy()


async def peer(c, query):
    if query == "me":
        return "me"
    if query.startswith("@") and re.fullmatch("@[a-zA-Z0-9_]{4,32}", query):
        entity = await c.get_entity(query)
        if isinstance(entity, types.User):
            raise ValueError("only groups and channels")
        return entity
    if not query.startswith("-") or not query[1:].isdigit():
        raise ValueError("use me, @channel or negative chat id")
    cache = private / "dialogs.dat"
    if cache.exists():
        ids = json.loads(seal(cache.read_bytes(), False))
        if query in ids:
            peer_id, kind = utils.resolve_id(int(query))
            if kind is types.PeerChat:
                return await c.get_entity(types.InputPeerChat(peer_id))
            if kind is types.PeerChannel:
                return await c.get_entity(types.InputPeerChannel(peer_id, ids[query]))
    async for d in c.iter_dialogs(limit=200):
        if d.id == int(query) and (d.is_channel or d.is_group):
            return d.entity
    raise LookupError("dialog unavailable")


async def run(a):
    c = connect()
    try:
        await asyncio.wait_for(c.connect(), 35)
        if not await c.is_user_authorized():
            raise SystemExit("LOGIN_REQUIRED")
        if a.cmd == "status":
            return {"connected": True, "client": "Gedeon Ai PC"}
        if a.cmd == "find":
            chats = await search_chats(c, a.query)
            cache = private / "dialogs.dat"
            ids = json.loads(seal(cache.read_bytes(), False)) if cache.exists() else {}
            ids.update(
                {
                    str(utils.get_peer_id(d)): getattr(d, "access_hash", 0) or 0
                    for d in chats
                }
            )
            cache.write_bytes(seal(json.dumps(ids).encode()))
            return [{"title": d.title, "id": utils.get_peer_id(d)} for d in chats]
        p = await peer(c, a.chat)
        if a.cmd == "read":
            options = {"limit": a.limit}
            if a.search:
                options["search"] = a.search
            if a.thread:
                options["reply_to"] = a.thread
            if a.before:
                options["offset_id"] = a.before
            rows = [message(m) async for m in c.iter_messages(p, **options)]
            if a.out:
                with Path(a.out).open("x", encoding="utf-8") as fp:
                    json.dump(rows, fp, ensure_ascii=False, indent=2)
                return {"count": len(rows)}
            return rows
        if a.cmd == "download":
            folder = Path(a.out).resolve()
            folder.mkdir(exist_ok=True, parents=True)
            out = []
            jobs = []
            for m in await c.get_messages(p, ids=list(dict.fromkeys(a.ids))):
                if not m:
                    continue
                for index, (media, info, photo) in enumerate(attachments(m), start=1):
                    if len(jobs) >= 20 or (info.size or 0) > 128 * 1024**2:
                        raise SystemExit(tr("До 20 файлов, каждый до 128 МБ."))
                    prefix = f"{m.id}_{index:02}_" if media is not m else f"{m.id}_"
                    dest = folder / (prefix + clean(filename(info)))
                    if dest.exists() or dest.with_name(dest.name + ".part").exists():
                        raise FileExistsError
                    jobs.append((media, info, photo, dest))
            for media, info, photo, dest in jobs:
                temp = dest.with_name(dest.name + ".part")
                f = temp.open("xb")
                try:
                    with f:
                        await c.download_media(media, file=f)
                    size = temp.stat().st_size
                    if not size or (not photo and info.size and size != info.size):
                        raise IOError("incomplete")
                    temp.rename(dest)
                except BaseException:
                    temp.unlink(missing_ok=True)
                    raise
                out.append({"file": dest.name, "bytes": dest.stat().st_size})
            return out
        if a.cmd == "send":
            body = (
                Path(a.text).read_text(encoding="utf-8-sig").strip() if a.text else ""
            )
            files = [Path(n).resolve(strict=True) for n in a.file]
            if (
                not (body or files)
                or len(files) > 10
                or len(body.encode("utf-16-le")) // 2 > (1024 if files else 4096)
            ):
                raise ValueError("size")
            if any(
                (
                    not f.is_file()
                    or f.name.lower() in ("user.dat", "dialogs.dat", "voice.dat", "digest.dat", "report.dat", "app-config.bin", ".env")
                    or f.suffix.lower() in (".session", ".key", ".pem")
                    for f in files
                )
            ):
                raise ValueError("file")
            if p != "me":
                title = f"{p.title}  ({a.chat}, ID {p.id})"
                if not confirm(title, body + "\n" + "\n".join((f.name for f in files))):
                    return {"cancelled": True}
            if files:
                r = await c.send_file(
                    p,
                    str(files[0]) if len(files) == 1 else [str(f) for f in files],
                    caption=body,
                    parse_mode=None,
                    force_document=not a.photo,
                )
            else:
                r = await c.send_message(p, body, parse_mode=None, link_preview=False)
            ids = [m.id for m in (r if isinstance(r, list) else [r])]
            check = await c.get_messages(p, ids=ids)
            return {
                "sent": ids,
                "verified": len(check) == len(ids)
                and all((m is not None for m in check)),
            }
    finally:
        await c.disconnect()


def parser():
    p = argparse.ArgumentParser(description="Gedeon Ai Desk • Telegram API")
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("status")
    s.add_parser("find").add_argument("query")
    r = s.add_parser("read")
    r.add_argument("chat")
    r.add_argument("--search")
    r.add_argument("--limit", type=int, default=10)
    r.add_argument("--before", type=int)
    r.add_argument("--thread", type=int)
    r.add_argument("--out")
    d = s.add_parser("download")
    d.add_argument("chat")
    d.add_argument("ids", type=int, nargs="+")
    d.add_argument("--out", required=True)
    t = s.add_parser("send")
    t.add_argument("chat")
    t.add_argument("--text")
    t.add_argument("--file", action="append", default=[])
    t.add_argument("--photo", action="store_true")
    return p


if __name__ == "__main__":
    a = parser().parse_args()
    if not 1 <= getattr(a, "limit", 1) <= 100 or len(getattr(a, "ids", [])) > 20:
        raise SystemExit("Range: 1..100 messages, max 20 files.")
    try:
        print(json.dumps(asyncio.run(run(a)), ensure_ascii=False, indent=2))
    except errors.FloodWaitError as e:
        raise SystemExit("Telegram: wait " + str(e.seconds) + " s")
    except Exception as e:
        raise SystemExit(type(e).__name__)
