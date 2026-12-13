import asyncio
import ctypes
import json
import logging
import os
import re
from pathlib import Path

from language import tr

BASE = Path(__file__).resolve().parent

from telethon import TelegramClient, errors
from telethon.sessions import StringSession

logging.disable(logging.CRITICAL)
private = Path(os.environ["LOCALAPPDATA"]) / "GedeonAi" / "TelegramAPI"
private.mkdir(parents=True, exist_ok=True)
store = private / "user.dat"


class Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def seal(data, encrypt=True):
    buf = ctypes.create_string_buffer(data)
    a = Blob(len(data), ctypes.addressof(buf))
    b = Blob()
    fn = (
        ctypes.windll.crypt32.CryptProtectData
        if encrypt
        else ctypes.windll.crypt32.CryptUnprotectData
    )
    if not fn(ctypes.byref(a), None, None, None, None, 1, ctypes.byref(b)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(b.data, b.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(b.data))


def save(i, h, session):
    (private / "dialogs.dat").unlink(missing_ok=True)
    tmp = store.with_suffix(".tmp")
    tmp.write_bytes(seal(json.dumps([i, h, session]).encode()))
    tmp.replace(store)


def client(i, h, session=""):
    return TelegramClient(
        StringSession(session),
        int(i),
        h,
        device_model="Gedeon Ai PC",
        system_version="Windows",
        app_version="1.0",
        connection_retries=1,
        request_retries=1,
        timeout=10,
        flood_sleep_threshold=0,
    )


def connect():
    if not store.exists():
        raise SystemExit("LOGIN_REQUIRED")
    return client(*json.loads(seal(store.read_bytes(), False)))


if __name__ == "__main__":
    import queue
    import threading
    import tkinter as tk
    import webbrowser

    import qrcode
    from PIL import ImageTk

    root = tk.Tk()
    root.title("Gedeon Ai Desk")
    root.configure(bg="#101828")
    root.geometry("540x650")
    root.resizable(False, False)

    def status(t):
        (private / "state.txt").write_text(t, encoding="utf8")

    def lab(t, size=11, fg="#E6F1FF", **kw):
        z = tk.Label(
            root,
            text=t,
            font=("Segoe UI", size),
            bg="#101828",
            fg=fg,
            justify="left",
            wraplength=458,
            **kw,
        )
        z.pack(anchor="w", padx=34, pady=4)
        return z

    root.after(200, lambda: root.attributes("-topmost", False))
    root.attributes("-topmost", True)
    tk.Frame(root, bg="#101828", height=17).pack()
    lab("GEDEON AI    /    TELEGRAM   +   WINDOWS", 10, "#74DCC7")
    lab(tr("Вход через Telegram API"), 21)
    box = tk.Frame(root, bg="#101828")
    box.pack(fill="both", padx=34)

    def desc(t):
        tk.Label(
            box,
            text=t,
            bg="#101828",
            fg="#CFD9EC",
            wraplength=460,
            font=("Segoe UI", 11),
            justify="left",
        ).pack(anchor="w", pady=6)

    def entry(hidden=False):
        x = tk.Entry(
            box,
            bg="#F2F6FB",
            fg="#122733",
            show="•" if hidden else "",
            font=("Segoe UI", 13),
            relief="flat",
        )
        x.pack(fill="x", ipady=6)
        x.bind(
            "<Control-KeyPress>",
            lambda e: (
                (x.event_generate("<<Paste>>"), "break")[1] if e.keycode == 86 else None
            ),
        )
        return x

    def button(t, cmd):
        tk.Button(
            box,
            text=t,
            command=cmd,
            font=("Segoe UI", 11, "bold"),
            bg="#74DCC7",
            fg="#102338",
            relief="flat",
            pady=6,
            padx=12,
        ).pack(anchor="w", pady=12)

    def clear():
        for w in box.winfo_children():
            w.destroy()

    events = queue.Queue()
    answers = queue.Queue()

    async def auth(i, h):
        c = client(i, h)
        try:
            await asyncio.wait_for(c.connect(), 30)
            for _ in range(24):
                try:
                    code = await asyncio.wait_for(c.qr_login(), 20)
                    events.put(("qr", code.url))
                    await code.wait()
                    break
                except asyncio.TimeoutError:
                    continue
                except errors.SessionPasswordNeededError:
                    for m in range(3):
                        events.put(("2fa", m))
                        while answers.empty():
                            await asyncio.sleep(0.2)
                        pwd = answers.get_nowait()
                        try:
                            await c.sign_in(password=pwd)
                            break
                        except errors.PasswordHashInvalidError:
                            if m == 2:
                                raise
                        finally:
                            del pwd
                    break
            if not await c.is_user_authorized():
                raise RuntimeError("timeout")
            save(i, h, c.session.save())
            events.put(("connected", None))
        finally:
            await c.disconnect()

    def worker(i, h):
        try:
            asyncio.run(auth(i, h))
        except Exception as e:
            events.put(("error", type(e).__name__))

    def form(reason=""):
        clear()
        status("waiting" if not reason else "error " + reason)
        if reason:
            desc(
                tr("Ошибка подключения — ") + reason + tr(". Проверьте сеть и данные.")
            )
        desc(
            tr(
                "1. Войдите в Telegram на сайте разработчиков. Откройте API development tools. Если нужна регистрация, выберите Desktop и задайте короткое имя латиницей."
            )
        )
        button(
            tr("Открыть my.telegram.org/apps"),
            lambda: webbrowser.open("https://my.telegram.org/apps"),
        )
        desc(tr("2. Вставьте свои данные приложения в эти поля."))
        desc("API ID")
        i = entry()
        desc("API Hash")
        h = entry(True)

        def start():
            a, b = (i.get().strip(), h.get().strip())
            if not re.fullmatch("[1-9][0-9]{2,9}", a) or not re.fullmatch(
                "[a-fA-F0-9]{32}", b
            ):
                return form(tr("Проверьте ID и Hash"))
            clear()
            status("connecting")
            desc(tr("Соединяюсь с Telegram…"))
            threading.Thread(target=worker, args=(int(a), b), daemon=True).start()

        button(tr("Получить QR для входа"), start)
        desc(
            tr(
                "Вы создаёте полноценный сеанс Telegram для этого ПК. Он хранится локально под защитой Windows DPAPI. Завершить его можно в Telegram → Настройки → Устройства. Не пересылайте ключи и QR."
            )
        )

    def poll():
        while not events.empty():
            k, v = events.get()
            clear()
            status(k)
            if k == "qr":
                desc(
                    tr(
                        "3. На телефоне откройте Telegram → Настройки → Устройства → Подключить устройство. Отсканируйте QR. Подтвердите вход для Gedeon Ai PC."
                    )
                )
                pic = ImageTk.PhotoImage(
                    qrcode.make(v, box_size=6, border=4).convert("RGB")
                )
                img = tk.Label(box, image=pic)
                img.image = pic
                img.pack(pady=8)
                desc(
                    tr(
                        "Код обновляется автоматически. Не отправляйте его другим людям."
                    )
                )
            elif k == "2fa":
                desc(
                    (tr("Неверный пароль. ") if v else "")
                    + tr(
                        "Включена двухэтапная аутентификация. Введите облачный пароль Telegram локально. Он не сохраняется."
                    )
                )
                pw = entry(True)

                def submit():
                    answers.put(pw.get())
                    clear()
                    desc(tr("Проверяю…"))

                button(tr("Подтвердить"), submit)
            elif k == "connected":
                desc(
                    tr(
                        "Готово. Сеанс Gedeon Ai PC подключён. Можно закрыть это окно и вернуться в чат."
                    )
                )
                button(tr("Закрыть"), root.destroy)
            elif k == "error":
                form(v)
        root.after(180, poll)

    if store.exists():
        desc(
            tr(
                "Сеанс уже сохранён на ПК. Нажмите «Проверить» в основном окне. Если сеанс отозван, подключитесь заново. Предыдущий файл заменится только после успешного входа."
            )
        )
        button(tr("Новый вход"), form)
        button(tr("Закрыть"), root.destroy)
    else:
        form()
    poll()
    root.mainloop()
