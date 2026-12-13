import http.client
import io
import json
import queue
import sys
import threading
import tkinter as tk
import wave
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel
from language import LANG, tr

from bridge import private, seal

keyfile = private / "voice.dat"


def cloud(src):
    import av

    wav = io.BytesIO()
    with wave.open(wav, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        if isinstance(src, str):
            res = av.AudioResampler(format="s16", layout="mono", rate=16000)
            with av.open(src) as f:
                for frame in f.decode(audio=0):
                    for part in res.resample(frame):
                        w.writeframes(part.to_ndarray().tobytes())
                    if wav.tell() > 100000000:
                        raise ValueError("FileTooLong")
                for part in res.resample(None):
                    w.writeframes(part.to_ndarray().tobytes())
        else:
            w.writeframes((np.clip(src, -1, 1) * 32767).astype("<i2").tobytes())
    conn = http.client.HTTPSConnection("api.deepgram.com", timeout=120)
    try:
        key = seal(keyfile.read_bytes(), False).decode().strip()
        conn.request(
            "POST",
            f"/v1/listen?model=nova-3&language={LANG}&smart_format=true",
            body=wav.getvalue(),
            headers={"Content-Type": "audio/wav", "Authorization": "Token " + key},
        )
        res = conn.getresponse()
        if res.status != 200:
            raise RuntimeError("Deepgram HTTP " + str(res.status))
        return json.loads(res.read())["results"]["channels"][0]["alternatives"][0][
            "transcript"
        ]
    finally:
        conn.close()


model = None


def transcribe(src, setup=False):
    global model
    if model is None:
        model = WhisperModel(
            "small",
            device="cpu",
            compute_type="int8",
            cpu_threads=4,
            local_files_only=not setup,
        )
    if setup:
        return
    segments, _ = model.transcribe(
        src,
        language=LANG,
        beam_size=3,
        vad_filter=True,
        condition_on_previous_text=False,
    )
    return " ".join((s.text.strip() for s in segments)).strip()


if __name__ == "__main__" and len(sys.argv) > 1:
    if sys.argv[1] == "--setup":
        transcribe(None, True)
    else:
        print(transcribe(sys.argv[1]))
    sys.exit(0)
root = tk.Tk()
root.title(tr("Gedeon Ai Desk  /  Голос"))
root.geometry("710x595")
root.minsize(640, 500)
root.configure(bg="#0b172b")
queue1 = queue.Queue()
stream = None
timer = None
data = []


def label(t, size, color):
    x = tk.Label(root, text=t, font=("Segoe UI", size), bg="#0b172b", fg=color)
    x.pack(anchor="w", padx=22, pady=5)
    return x


label(tr("GEDEON AI    /    ГОЛОС   •   RU"), 10, "#7bf4dd")
label(tr("Голосовой черновик"), 21, "white")
state = label(tr("Распознавание на этом ПК. Запись до 5 минут."), 11, "#ccdef9")


def bar():
    b = tk.Frame(root, bg="#0b172b")
    b.pack(fill="x", padx=22, pady=8)
    return b


def btn(b, t, fn):
    z = tk.Button(
        b,
        text=t,
        command=fn,
        bg="#83e6d6",
        fg="#11233b",
        relief="flat",
        padx=14,
        pady=6,
        font=("Segoe UI", 11, "bold"),
    )
    z.pack(side="left", padx=(0, 12))
    return z


def process(src):
    remote = mode.get() == "cloud"
    if remote:
        if not keyfile.exists() and (not setkey()):
            return
        what = Path(src).name if isinstance(src, str) else tr("Запись с микрофона")
        if not messagebox.askyesno(
            "Deepgram Nova-3",
            what
            + tr(
                "\nОтправить звук в облако Deepgram для расшифровки? Возможны списания по тарифу. При отмене запись с микрофона не сохранится."
            ),
            default="no",
        ):
            state.configure(text=tr("Отправка отменена."))
            return
    rec.configure(state="disabled")
    file.configure(state="disabled")
    state.configure(
        text=tr("Распознаю через Deepgram…") if remote else tr("Распознаю локально…")
    )

    def job():
        try:
            queue1.put((True, cloud(src) if remote else transcribe(src)))
        except Exception as e:
            queue1.put(
                (
                    False,
                    str(e) if str(e).startswith("Deepgram HTTP") else type(e).__name__,
                )
            )

    threading.Thread(target=job, daemon=True).start()


def poll():
    if not queue1.empty():
        ok, txt = queue1.get()
        rec.configure(state="normal")
        file.configure(state="normal")
        if ok and txt:
            editor.insert("end", txt + "\n")
            state.configure(text=tr("Готово. Проверьте числа, имена и ссылки."))
            editor.see("end")
        elif ok:
            state.configure(text=tr("Речь не обнаружена. Проверьте источник звука."))
        else:
            state.configure(
                text=tr("Ошибка ") + txt + tr(". Проверьте файл и установку модели.")
            )
    root.after(150, poll)


def record():
    global stream, timer
    if stream is None:
        data.clear()
        try:
            stream = sd.InputStream(
                samplerate=16000,
                channels=1,
                dtype="float32",
                callback=lambda a, *args: data.append(a.copy()),
            )
            stream.start()
        except Exception as e:
            if stream is not None:
                stream.close()
            stream = None
            state.configure(
                text=tr("Микрофон недоступен. Проверьте устройство ввода Windows.")
            )
            return
        timer = root.after(300000, record)
        state.configure(text=tr("Идёт запись с микрофона…"))
        rec.configure(text=tr("Стоп и распознать"), bg="#ffb3a5")
        file.configure(state="disabled")
    else:
        root.after_cancel(timer)
        stream.stop()
        stream.close()
        stream = None
        rec.configure(text=tr("Запись"), bg="#83e6d6")
        file.configure(state="normal")
        if data:
            process(np.concatenate(data).flatten())
            data.clear()
        else:
            state.configure(text=tr("Нет звука."))


def choose():
    f = filedialog.askopenfilename(
        filetypes=[
            (tr("Аудио и видео"), "*.wav *.mp3 *.m4a *.ogg *.opus *.mp4 *.flac *.webm"),
            (tr("Все файлы"), "*.*"),
        ]
    )
    if f:
        process(f)


def setkey():
    v = simpledialog.askstring(
        "Deepgram",
        tr("API-ключ Deepgram. Хранится на этом ПК под защитой Windows."),
        show="•",
        parent=root,
    )
    if not v or not v.strip():
        return False
    keyfile.write_bytes(seal(v.strip().encode()))
    state.configure(text=tr("Ключ сохранён локально."))
    return True


def forget():
    if keyfile.exists() and messagebox.askyesno(
        "Deepgram", tr("Забыть сохранённый на ПК ключ?"), default="no"
    ):
        keyfile.unlink()
        state.configure(text=tr("Локальный ключ удалён."))


mode = tk.StringVar(value="local")
mb = bar()
for value, title in [
    ("local", tr("Whisper • на ПК")),
    ("cloud", tr("Deepgram • облако")),
]:
    tk.Radiobutton(
        mb,
        text=title,
        value=value,
        variable=mode,
        bg="#0b172b",
        fg="white",
        selectcolor="#152943",
        activebackground="#152943",
        activeforeground="white",
        font=("Segoe UI", 11),
        command=lambda: state.configure(
            text=tr("На ПК • Whisper small")
            if mode.get() == "local"
            else tr("Облако • Nova-3. Перед отправкой потребуется подтверждение.")
        ),
    ).pack(side="left", padx=4)
btn(mb, tr("Ключ"), setkey)
btn(mb, tr("Забыть"), forget)
b = bar()
rec = btn(b, tr("Запись"), record)
file = btn(b, tr("Открыть файл"), choose)
editor = tk.Text(
    root, wrap="word", font=("Segoe UI", 13), height=10, padx=10, pady=10, undo=True
)
editor.pack(fill="both", expand=True, padx=22, pady=6)


def copy():
    root.clipboard_clear()
    root.clipboard_append(editor.get("1.0", "end-1c"))
    state.configure(text=tr("Текст скопирован в буфер обмена."))


def save():
    f = filedialog.asksaveasfilename(
        defaultextension=".txt", filetypes=[(tr("Текст"), "*.txt")]
    )
    if f:
        Path(f).write_text(editor.get("1.0", "end-1c"), encoding="utf-8")


def close():
    if (
        editor.edit_modified()
        and editor.get("1.0", "end-1c").strip()
        and (
            not messagebox.askyesno(
                tr("Закрыть"),
                tr("Закрыть редактор? Текст не сохраняется автоматически."),
            )
        )
    ):
        return
    if stream is not None:
        stream.close()
    root.destroy()


b = bar()
btn(b, tr("Копировать"), copy)
btn(b, tr("Сохранить TXT"), save)
root.protocol("WM_DELETE_WINDOW", close)
poll()
root.mainloop()
