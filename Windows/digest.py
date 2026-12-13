"""Read-only, bounded Telegram digest. No LLM, forwarding or account discovery."""
import asyncio
import html
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import webbrowser
from datetime import datetime, timedelta, timezone

from language import LANG
from bridge import connect, private, seal
from desk import peer, article_text
from telethon import errors, types

CONFIG = private / "digest.dat"
REPORT = private / "report.dat"
TASK = "Gedeon Ai Desk - Digest"
PY = Path(sys.executable).with_name("pythonw.exe")


def t(ru, en):
    return en if LANG == "en" else ru


def save(path, data):
    tmp = path.with_suffix("." + str(os.getpid()) + ".tmp")
    tmp.write_bytes(seal(json.dumps(data, ensure_ascii=False).encode()))
    tmp.replace(path)


def load(path):
    return json.loads(seal(path.read_bytes(), False))


def config(sources, keys="", comments=False, at="09:00"):
    items = list(dict.fromkeys(x.lower() for x in re.split(r"[\s,;]+", sources.strip()) if x))
    if not 1 <= len(items) <= 8 or any(not re.fullmatch(r"me|@[a-z0-9_]{4,32}|-\d{1,20}", x) for x in items):
        raise ValueError(t("Укажите 1–8 источников через запятую.", "Enter 1–8 sources separated by commas."))
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", at):
        raise ValueError(t("Время в формате ЧЧ:ММ", "Time must use HH:MM"))
    topics = [s.lower().strip() for s in keys.split(",") if s.strip()]
    return dict(sources=items, topics=topics[:20], comments=bool(comments), at=at)


def schedule(at=None):
    """Run only as the interactive user. Never store a Windows password."""
    env = dict(os.environ, GD_TIME=at or "", GD_PY=str(PY), GD_SCRIPT=str(Path(__file__).resolve()), GD_NAME=TASK)
    shell = Path(env["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    code = r"""
$ErrorActionPreference='Stop'
$existing=Get-ScheduledTask -TaskPath '\' -TaskName $env:GD_NAME -ErrorAction SilentlyContinue
if($existing -and $existing.Description -ne 'Gedeon Ai Desk local Telegram digest'){throw 'Task name conflict'}
if($env:GD_TIME){
  $a=New-ScheduledTaskAction -Execute $env:GD_PY -Argument ('"'+$env:GD_SCRIPT+'" --run')
  $tr=New-ScheduledTaskTrigger -Daily -At ([datetime]::ParseExact($env:GD_TIME,'HH:mm',$null))
  $pr=New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
  $s=New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -MultipleInstances IgnoreNew
  Register-ScheduledTask -TaskName $env:GD_NAME -Action $a -Trigger $tr -Settings $s -Principal $pr -Description 'Gedeon Ai Desk local Telegram digest' -Force | Out-Null
}elseif($existing){Unregister-ScheduledTask -InputObject $existing -Confirm:$false}
"""
    subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", code],
                   check=True, env=env, capture_output=True, timeout=30,
                   creationflags=subprocess.CREATE_NO_WINDOW)


def link(entity, mid, parent=None):
    if not isinstance(entity, types.Channel):
        return ""
    username = entity.username or next((u.username for u in entity.usernames or [] if u.active), None)
    root = username if username and re.fullmatch("[a-zA-Z0-9_]+", username) else "c/" + str(entity.id)
    suffix = f"{parent}?comment={mid}" if parent else str(mid)
    return f"https://t.me/{root}/{suffix}"


def body(m):
    a = getattr(m, "rich_message", None)
    return " ".join((article_text(a) if a else m.raw_text or "").split())


def classify(text, own, saved=False):
    if own or saved:
        if re.search(r"\b(пришлю|скину|отправлю|подготовлю|перезвоню|вернусь|обещал[аи]?|сделаю|уточню|i['’]ll|i will|i promised)\b", text, re.I):
            return "promise"
        if saved and re.search(r"\b(напомни|проверить|ответить|надо|todo|remind)\b", text, re.I):
            return "note"
    elif "?" in text or re.search(r"\b(подскажите|сколько стоит|пришлите|хочу купить|интересует|можно ли|price|quote|how much)\b", text, re.I):
        return "question"
    return None


def inspect(rows, entity, source, start, topics, parent=None):
    posts, actions = [], []
    replied = {m.reply_to_msg_id for m in rows if m.out and m.reply_to_msg_id}
    for m in rows:
        if m.date < start:
            continue
        text = body(m)
        if not text:
            continue
        item = dict(source=source, date=m.date.astimezone().strftime("%d.%m %H:%M"),
                    url=link(entity, m.id, parent), id=m.id, text=text[:240],
                    views=m.views, replies=getattr(m.replies, "replies", 0))
        if parent is None and getattr(entity, "broadcast", False):
            if not topics or any(k in text.lower() for k in topics):
                posts.append(item)
        else:
            kind = classify(text, m.out, source == "me")
            if kind and not (kind == "question" and m.id in replied):
                actions.append(dict(item, kind=kind))
    return posts, actions


async def collect(cfg):
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=1)
    report = dict(when=now.astimezone().strftime("%d.%m.%Y %H:%M %z"), sources=[], posts=[], actions=[], issues=[])
    c = connect()
    try:
        await c.connect()
        if not await c.is_user_authorized():
            raise RuntimeError("LOGIN_REQUIRED")
        for source in cfg["sources"]:
            try:
                entity = await peer(c, source)
                comments = cfg["comments"] and getattr(entity, "broadcast", False)
                rows = []
                oldest = now - timedelta(days=7) if comments else start
                async for m in c.iter_messages(entity, limit=100):
                    if m.date < oldest:
                        break
                    rows.append(m)
                posts, actions = inspect(rows, entity, source, start, cfg["topics"])
                report["posts"].extend(posts)
                report["actions"].extend(actions)
                entry = dict(name=source, count=sum(m.date>=start for m in rows), threads=0, comments=0)
                report["sources"].append(entry)
                if len(rows) == 100:
                    report["issues"].append(source + " • " + t("достигнут предел 100 сообщений", "100-message limit reached"))
                if comments:
                    threads = [m for m in rows if getattr(m.replies,"comments",False) and m.replies.replies]
                    for root in threads[:5]:
                        try:
                            replies = []
                            async for m in c.iter_messages(entity, reply_to=root.id, limit=40):
                                if m.date < start:
                                    break
                                replies.append(m)
                            entry["threads"] += 1
                            entry["comments"] += len(replies)
                            report["actions"].extend(inspect(replies, entity, source, start, [], root.id)[1])
                            if len(replies)==40:
                                report["issues"].append(f"{source} #{root.id} • 40/40")
                        except errors.FloodWaitError:
                            raise
                        except Exception as exc:
                            report["issues"].append(f"{source} #{root.id} • {type(exc).__name__}")
                    if len(threads)>5:
                        report["issues"].append(f"{source} • 5/{len(threads)} " + t("веток", "threads"))
            except errors.FloodWaitError as exc:
                report["issues"].append(f"FloodWait {exc.seconds} s")
                break
            except Exception as exc:
                report["issues"].append(source + " • " + type(exc).__name__)
    finally:
        await c.disconnect()
    report["posts"].sort(key=lambda p: (p["replies"] or 0, p["views"] or 0), reverse=True)
    return report


def render(r):
    yield r["when"] + "   /   " + t("последние 24 часа","last 24 hours"), "header", ""
    for s in r["sources"]:
        yield f"{s['name']}   •   {s['count']} " + t("сообщ.  /  ","messages  /  ") + str(s["comments"]) + t(" коммент."," comments"), "muted", ""
    for issue in r["issues"]:
        yield "⚠ " + issue, "warn", ""
    yield t("Проверьте вручную. Ответ мог быть в другом месте.", "Check manually. Replies may be elsewhere."), "muted", ""
    for group, title in [("promise", t("Мои обещания","My commitments")), ("question", t("Вопросы без моего прямого ответа","Questions without my direct reply")), ("note", t("Заметки","Notes")), ("post",t("Публикации по числу комментариев","Posts by comment count"))]:
        items = r["posts"] if group=="post" else [x for x in r["actions"] if x["kind"]==group]
        if not items and group=="note":
            continue
        yield f"{title}  ·  {len(items)}", "header", ""
        for x in items:
            meta = f"{x['date']}  {x['source']}  #{x['id']}"
            if group=="post":
                meta += f"  •  {x['views'] or 0} " + t("просм.","views") + f"  /  {x['replies']} " + t("комм.","replies")
            yield meta, "link" if x["url"] else "muted", x["url"]
            yield x["text"], "body", ""
    if r["posts"] or any(x["kind"]=="question" for x in r["actions"]):
        yield t("Идея для поста","Post idea"), "header", ""
        q=next((x for x in r["actions"] if x["kind"]=="question"),None)
        if q:
            yield t("Ответьте на вопрос из сообщения ","Answer the question in ")+f"{q['source']} #{q['id']}"+t(" на учебном примере, без личных данных."," using a fictional example without personal information."),"body",""
        else:
            yield t("Возьмите первую публикацию и покажите один приём из неё пошагово. В конце спросите, где читатели застряли.","Turn the top post into a short tutorial. Ask which step readers get stuck on."),"body",""


def run_now(cfg):
    r = asyncio.run(asyncio.wait_for(collect(cfg), 360))
    if not r["sources"]:
        raise RuntimeError(", ".join(r["issues"]) or "No sources")
    save(REPORT, r)
    return r

def main():
    import tkinter as tk
    from tkinter import messagebox, scrolledtext, ttk
    win = tk.Tk()
    win.title(t("Сводка • Gedeon Ai Desk","Digest • Gedeon Ai Desk"))
    win.geometry("810x690")
    win.minsize(630, 450)
    win.configure(bg="#101c32")
    data = load(CONFIG) if CONFIG.exists() else {}
    row = tk.Frame(win,bg="#101c32")
    row.pack(fill="x",padx=20,pady=12)
    row.columnconfigure(1,weight=1)

    def field(n,label,value):
        tk.Label(row,text=label,fg="#9af1df",bg="#101c32",font=("Segoe UI",11)).grid(row=n,column=0,sticky="w",padx=(0,12))
        e = ttk.Entry(row,font=("Segoe UI",12))
        e.insert(0,value)
        e.grid(row=n,column=1,sticky="ew",pady=4)
        return e

    src=field(0,t("Источники","Sources"),", ".join(data.get("sources", [])))
    keys=field(1,t("Слова в постах","Post keywords"),", ".join(data.get("topics", [])))
    clock=field(2,t("Время на ПК","PC time"),data.get("at","09:00"))
    comments=tk.BooleanVar(value=data.get("comments",False))
    tk.Checkbutton(row,text=t("Читать комментарии к пяти постам за неделю","Read comments on five posts from the last week"),variable=comments,bg="#101c32",fg="white",selectcolor="#244465",font=("Segoe UI",10)).grid(row=3,columnspan=2,sticky="w")
    buttons=ttk.Frame(win)
    buttons.pack(fill="x",padx=20)
    status=tk.StringVar(value=t("Через запятую укажите @каналы, ID групп или me. Пустой фильтр покажет все посты.","Separate @channels, group IDs or me with commas. Blank keywords match all posts."))
    tk.Label(win,textvariable=status,wraplength=730,fg="#9af1df",bg="#101c32",font=("Segoe UI",10)).pack(pady=8)
    box=scrolledtext.ScrolledText(win,font=("Segoe UI",11),wrap="word",relief="flat",padx=15,pady=8,bg="#f2f6ff")
    box.pack(fill="both",expand=True,padx=20,pady=(0,16))
    box.tag_configure("header",foreground="#101c32",font=("Segoe UI",14,"bold"),spacing1=12,spacing3=5)
    box.tag_configure("link",foreground="#145fcd",underline=1,spacing1=6)
    box.tag_configure("muted",foreground="#4a627d")
    box.tag_configure("warn",foreground="#a03d00")

    def draw(result):
        box.configure(state="normal")
        box.delete("1.0","end")
        for i,(text,style,url) in enumerate(render(result)):
            tag="url"+str(i)
            box.insert("end",text+"\n",(style,tag))
            if url:
                box.tag_bind(tag,"<Button-1>",lambda e,u=url:webbrowser.open(u))
        box.configure(state="disabled")

    q=queue.Queue()
    def task(cfg):
        try:q.put((run_now(cfg),None))
        except Exception as e:q.put((None,type(e).__name__+" "+str(e)[:100]))
    def poll():
        if q.empty():
            win.after(150,poll)
            return
        r,err=q.get()
        for b in buttons.winfo_children():b.configure(state="normal")
        if err:status.set(err)
        else:
            draw(r)
            status.set(t("Сохранено только на этом ПК. Для перехода нажмите синюю строку.","Saved only on this PC. Select a blue line to open Telegram."))
    def do(action):
        try:
            if action=="stop":
                schedule()
                status.set(t("Расписание отключено.","Daily task removed."))
                return
            cfg=config(src.get(),keys.get(),comments.get(),clock.get())
            if action=="on":
                if not messagebox.askyesno("Gedeon Ai Desk",t("Читать ежедневно в ","Read daily at ")+cfg["at"]+"?\n"+", ".join(cfg["sources"])+t("\nТолько при входе в Windows. Последняя сводка останется на ПК.","\nOnly when logged in to Windows. The latest report stays on this PC."),default="no"):return
                schedule(cfg["at"])
                save(CONFIG,cfg)
                status.set(t("Ежедневно в ","Daily at ")+cfg["at"])
                return
            if action=="clear":
                REPORT.unlink(missing_ok=True)
                box.configure(state="normal")
                box.delete("1.0","end")
                box.configure(state="disabled")
                status.set(t("Сводка удалена.","Report removed."))
                return
            status.set(t("Проверяю источники…","Reading sources…"))
            for b in buttons.winfo_children():b.configure(state="disabled")
            threading.Thread(target=task,args=(cfg,),daemon=True).start()
            win.after(150,poll)
        except Exception as exc:
            status.set(str(exc)[:105] if isinstance(exc,ValueError) else type(exc).__name__)
    for action,label in [("now",t("Собрать сейчас","Run once")),("on",t("Включить ежедневно","Schedule daily")),("stop",t("Отключить","Stop schedule")),("clear",t("Удалить отчёт","Clear report"))]:
        ttk.Button(buttons,text=label,command=lambda a=action:do(a)).pack(side="left",padx=4,ipady=6)
    if REPORT.exists():draw(load(REPORT))
    else:box.configure(state="disabled")
    win.mainloop()


if __name__=="__main__":
    if "--run" in sys.argv:
        run_now(load(CONFIG))
    else:
        main()
