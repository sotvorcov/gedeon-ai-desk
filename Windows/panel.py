import asyncio
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from language import LANG, tr

from bridge import BASE, private, store
from desk import parser, run

root = tk.Tk()
root.title("Gedeon Ai Desk")
root.configure(bg="#101c32")
root.geometry("800x680")
root.minsize(720, 550)
events = queue.Queue()
rows = []
busy = False
last_chat = None


def bar():
    b = tk.Frame(root, bg="#101c32")
    b.pack(fill="x", padx=20, pady=5)
    return b


def txt(b, t, sz=11, col="#eaf3ff"):
    v = tk.Label(b, text=t, font=("Segoe UI", sz), bg="#101c32", fg=col)
    v.pack(side="left", padx=(0, 8))
    return v


def btn(b, t, cmd):
    z = tk.Button(
        b,
        text=t,
        command=cmd,
        font=("Segoe UI", 10, "bold"),
        bg="#9af1df",
        fg="#11233b",
        relief="flat",
        padx=10,
        pady=5,
    )
    z.pack(side="left", padx=(0, 8))
    return z


def field(b, v, w):
    z = tk.Entry(b, width=w, font=("Segoe UI", 12), relief="flat")
    z.pack(side="left", padx=(0, 8), ipady=4)
    z.insert(0, v)
    return z


def launch(name):
    exe = Path(sys.executable).with_name("pythonw.exe")
    if name == "voice":
        ve = BASE / "voice-env" / "Scripts" / "pythonw.exe"
        if ve.exists():
            exe = ve
        elif not (BASE / "voice.ready").exists():
            return messagebox.showinfo(
                tr("Диктовка"), tr("Сначала запустите 03-Voice-Setup.cmd")
            )
    subprocess.Popen([str(exe), str(BASE / (name + ".py"))], cwd=BASE)


def start(*args):
    global busy
    if busy:
        return
    if not store.exists():
        return messagebox.showinfo(
            tr("Вход"), tr("Сначала нажмите «Вход» и подключите свой аккаунт.")
        )
    a = parser().parse_args(list(args))
    busy = True
    state.configure(text=tr("Идёт запрос…"))

    def task():
        try:
            events.put((a, asyncio.run(run(a)), None))
        except (Exception, SystemExit) as e:
            events.put(
                (a, None, str(e) if isinstance(e, SystemExit) else type(e).__name__)
            )

    threading.Thread(target=task, daemon=True).start()


def poll():
    global busy, rows, last_chat
    if not events.empty():
        a, data, error = events.get()
        busy = False
        if error:
            state.configure(
                text=tr("Ошибка • ") + error + tr("   Проверьте сеть, вход и источник.")
            )
        elif a.cmd in ("find", "read"):
            rows = data
            last_chat = getattr(a, "chat", None)
            view.delete(0, "end")
            body.delete("1.0", "end")
            for d in rows:
                t = (
                    d["title"] + "  /  " + str(d["id"])
                    if "title" in d
                    else str(d["id"])
                    + "   "
                    + d["date"][:10]
                    + "   "
                    + (d["file"] or "")
                    + "  "
                    + d["text"].replace("\n", " ")
                )
                view.insert("end", t[:165])
            state.configure(
                text=f"{tr('Найдено ')}{len(rows)}{tr('. Для выбора источника дважды нажмите на строку.')}"
                if a.cmd == "find"
                else f"{tr('Получено ')}{len(rows)}{tr('. Выберите строку для просмотра.')}"
            )
        elif a.cmd == "send":
            state.configure(
                text=tr("Проверено в «Избранном».")
                if data["verified"]
                else tr("Проверьте доставку в Telegram.")
            )
        elif a.cmd == "download":
            state.configure(text=f"{tr('Сохранено файлов • ')}{len(data)}")
        else:
            state.configure(text=tr("Подключение работает."))
    root.after(160, poll)


def choose(event=None):
    if not view.curselection():
        return
    d = rows[view.curselection()[0]]
    body.delete("1.0", "end")
    if "title" in d:
        body.insert("1.0", d["title"] + "   " + str(d["id"]))
    else:
        body.insert("1.0", d["text"] or (d["file"] or tr("Без текста")))


def pick(event=None):
    if view.curselection() and (not last_chat):
        src.delete(0, "end")
        src.insert(0, str(rows[view.curselection()[0]]["id"]))
        query.delete(0, "end")
        read()


def read():
    q = query.get().strip()
    target = src.get().strip()
    if not re.fullmatch("me|@\\w{4,32}|-\\d+", target):
        return state.configure(text=tr("Источник — me, @имя или ID группы из поиска."))
    start("read", target, "--limit", "30", *(["--search=" + q] if q else []))


def find():
    q = query.get().strip()
    if not q or q.startswith("-"):
        return state.configure(
            text=tr("Напишите часть названия группы в поле «Поиск».")
        )
    start("find", q)


def download():
    ids = [str(rows[k]["id"]) for k in view.curselection() if rows[k].get("file")]
    if not last_chat or not 1 <= len(ids) <= 20:
        return state.configure(text=tr("Выберите от 1 до 20 вложений через Ctrl."))
    path = filedialog.askdirectory()
    if path:
        start("download", last_chat, *ids, "--out", path)


def send():
    files = filedialog.askopenfilenames(title=tr("Отправить файлы себе"))
    if not 1 <= len(files) <= 10:
        return
    if messagebox.askyesno(
        tr("Избранное"),
        tr("Отправить себе?\n") + "\n".join((Path(x).name for x in files)),
        default="no",
    ):
        start("send", "me", *[s for f in files for s in ("--file", f)])


def switch():
    if busy:
        return
    os.environ["GEDEON_LANG"] = "ru" if LANG == "en" else "en"
    (private / "language.txt").write_text(os.environ["GEDEON_LANG"], encoding="ascii")
    subprocess.Popen([sys.executable, str(BASE / "panel.py")], cwd=BASE)
    root.destroy()


b = bar()
btn(b, "RU / EN", switch)
txt(b, "Gedeon Ai Desk", 20)
txt(b, tr("НЕОФИЦИАЛЬНЫЙ КЛИЕНТ  /  TELEGRAM API"), 10, "#86e4d7")
b = bar()
btn(b, tr("Вход"), lambda: launch("bridge"))
btn(b, tr("Проверить"), lambda: start("status"))
btn(b, tr("Голос"), lambda: launch("voice"))
btn(b, "Digest" if LANG=="en" else "Сводка", lambda: launch("digest"))
btn(b, tr("Отправить файлы себе"), send)
b = bar()
txt(b, tr("Источник"))
src = field(b, "me", 19)
txt(b, tr("Поиск"))
query = field(b, "", 19)
btn(b, tr("Найти чат"), find)
btn(b, tr("Читать"), read)
state = txt(
    bar(),
    tr("me = Избранное. Для поиска группы введите часть названия в «Поиск»."),
    11,
    "#86e4d7",
)
view = tk.Listbox(
    root,
    selectmode="extended",
    exportselection=False,
    font=("Segoe UI", 11),
    height=10,
    bg="#f1f6fc",
    relief="flat",
)
view.pack(fill="both", expand=True, padx=20)
view.bind("<<ListboxSelect>>", choose)
view.bind("<Double-Button-1>", pick)
b = bar()
btn(b, tr("Скачать выбранное"), download)
txt(b, tr("Ctrl для нескольких строк. Файлы не запускаются."), 10)
body = tk.Text(
    root, wrap="word", font=("Segoe UI", 12), height=7, relief="flat", padx=10, pady=8
)
body.pack(fill="both", expand=True, padx=20, pady=(0, 16))
poll()
root.mainloop()
