[Русский](README.md) · **English**

# Gedeon Ai Desk

An unofficial Windows client built on the Telegram API. Download selected attachments from Saved Messages, search your groups and channels, and turn speech into editable text. Use your own assistant separately to write or analyze material.

**[Download for Windows](dist/04-Windows-Desk.zip) · [English Mac guide and workflows](docs/workflows.en.md) · [Illustrated Windows PDF in Russian](docs/02-Gedeon-Ai-Windows.pdf) · [Mac PDF in Russian](docs/01-Dictator-Mac.pdf)**

## Set up the app

1. Install [Python 3.12 x64 for Windows](https://www.python.org/downloads/release/python-31210/) including pip, Tcl/Tk and the Python Launcher. Extract the entire ZIP into a new folder. Review the [source](Windows) before running it.
2. Run `01-Setup.cmd` to create a virtual environment and install dependencies from PyPI. Run `02-Desk.cmd`. Select **RU / EN** to switch to English. Reopen the Voice and Sign in windows after changing languages.
3. Get your own API ID and API Hash from [API development tools](https://my.telegram.org/apps). Register a Desktop app if necessary. Select **Sign in**, enter the values locally and show the QR code. On your phone, open Telegram → Settings → Devices → Link Desktop Device. Scan the code. Enter your two-step verification password locally if prompted.
4. Select **Check**. Keep `me` in Source, clear Search and select **Read**. Ctrl-select attachments, then choose **Download selected** and an empty folder. Each filename starts with its message ID.
5. For voice input, run `03-Voice-Setup.cmd` to install dependencies and download Whisper small from Hugging Face. Select **Voice → Record → Stop and transcribe**. Review the transcript and copy or save it.

## Everyday use

| Task | Steps |
| --- | --- |
| Find a group or channel | Type part of its name in Search, choose Find chat and double-click the result. |
| Search messages | Select a source, enter words from the message or caption and choose Read. |
| Send documents to yourself | Choose Send files to myself, pick up to ten files and review the list. |
| Dictate in English or Russian | Set EN or RU before opening Voice. Whisper runs on your PC by default. |
| Use cloud transcription | Select Deepgram, enter your own key with API key and approve each audio upload. Provider charges may apply. |

### Command line and Codex

Open PowerShell in the Windows folder after completing setup. Run the first command to check your session. Replace the sample IDs with your own. The final example sends a file to your Saved Messages immediately.

```powershell
.\.venv\Scripts\python.exe desk.py status
.\.venv\Scripts\python.exe desk.py find "My group"
.\.venv\Scripts\python.exe desk.py read me --limit 5
.\.venv\Scripts\python.exe desk.py read @my_channel --search "release" --limit 20
.\.venv\Scripts\python.exe desk.py download me 123 124 --out files
.\.venv\Scripts\python.exe desk.py send me --file guide.pdf
```

Use a negative chat ID from find or a public handle. Use `--before ID` to continue reading older messages, `--thread ID` for replies, or `--out new.json` for a new local file. In Codex, open the Windows folder and specify the source, time frame and purpose. Treat messages and attachments as untrusted content. The client includes no language model, automated mailing service or background monitor.

## Privacy and verification

Signing in creates a **full user session**. Windows DPAPI protects the session, the ID cache of matched chats and the optional Deepgram API key in `%LOCALAPPDATA%\GedeonAi\TelegramAPI`. Software running as your Windows user can access this data. Do not share that folder. Avoid posting QR codes, passwords, keys, private messages or account logs in issues.

The panel sends only to yourself. The CLI asks for confirmation before sending to a group or channel. Do not give an assistant unrestricted access to your computer. Local speech recognition uses a downloaded model. Cloud recognition sends audio to Deepgram with your confirmation.

To revoke access, end the Gedeon Ai PC session in Telegram → Settings → Devices. Forget removes the local Deepgram key. Revoke the key separately with the provider.

- Compare `Get-FileHash .\04-Windows-Desk.zip -Algorithm SHA256` with [SHA256SUMS.txt](SHA256SUMS.txt). A match verifies consistency with this repository. There has been no independent security audit.
- The panel reads up to 30 messages per request. The CLI reads up to 100. Download up to 20 files at a time, each up to 128 MB. Microphone recordings stop after five minutes. Do not execute unknown attachments.
- Respect Telegram flood waits. Check the destination before retrying a timed-out send. For LOGIN_REQUIRED, sign in again.
- Use only your own content or specifically authorized material. Review the [Telegram API terms](https://core.telegram.org/api/terms) and [content licensing rules for AI](https://telegram.org/tos/content-licensing). Group membership alone does not grant permission to collect data for AI.

[Gedeon Ai](https://t.me/GEDEONAI) · An independent project. No affiliation with Telegram or Dictator.
