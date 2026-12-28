# Jarvis

A free, fully local voice assistant for Windows. Say "hey jarvis" and talk to it.

Everything runs on the laptop: openWakeWord for the wake word, faster-whisper for speech-to-text, a local
Ollama model (`qwen3:4b-instruct`) as the brain, and Kokoro for the British voice. Notes, memory and tasks
live in an Obsidian vault as plain markdown. Hard questions can go to Claude Code (`claude -p`) on the
existing subscription. Jarvis never uses the paid API and refuses to run Claude if `ANTHROPIC_API_KEY` is set.

## Run it

Double-click the **Jarvis** shortcut on the desktop. The dashboard opens and Jarvis listens for "hey jarvis".
Closing the window only hides it (Jarvis keeps listening); double-click the tray icon to bring it back.
To stop Jarvis completely, right-click the tray icon and choose **Quit**. Launching it again while it runs
just shows the window.

After "hey jarvis" it stays in the conversation: keep talking without the wake word. It goes back to sleep
when you say "that's all", "goodbye" or "go to sleep", or after 30 s of silence (`follow_up_seconds`).

```powershell
uv sync
uv run jarvis                    # dashboard + tray icon + voice
uv run jarvis --hidden           # start in the tray only
uv run jarvis --text             # type instead of talk (add --speak to hear replies)
uv run jarvis --install-startup  # start at Windows login (--uninstall-startup to undo)
```

Ollama must be running with `qwen3:4b-instruct` pulled. The first start downloads the Whisper model; the
Kokoro files go in `models/` (see below).

Models (not in git):

```
models/kokoro-v1.0.onnx   https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0
models/voices-v1.0.bin    same release
```

## Things to say

| Say | What happens |
|---|---|
| "hey jarvis, open VS Code" / "open my downloads" / "open youtube" | Opens the app, folder or site |
| "volume to 30", "mute", "pause the music", "next song" | Volume and media keys |
| "how's my battery", "what's using my RAM" | System status |
| "lock the computer" | Asks first; say "confirm" |
| "remember that my thesis checkpoint is December 18" | Saved to `Jarvis/Memory.md`, known in every conversation |
| "note: idea for the VR project..." | Added to today's daily note |
| "add task submit VR report on Friday", "what's due this week", "mark VR report done" | `Tasks.md`, Obsidian Tasks format |
| "set a timer for 10 minutes", "remind me to call mum at 6pm" | Spoken + Windows notification, survives restarts |
| "what's the weather tomorrow" | Open-Meteo forecast |
| "good morning jarvis" | Briefing: date, weather, tasks, reminders |
| "search the web for ..." or any current-events question | DuckDuckGo, links saved to the daily note |
| "ask Claude what the newest commit in stegi-rentals does" | Claude Code, read-only, full answer in the daily note |

Ctrl+Alt+J is push-to-talk. Saying "hey jarvis" or pressing Ctrl+Alt+J while it talks cuts it off.
The tray icon shows the state (grey idle, blue listening, amber thinking, green speaking, red muted) and has
a "Mute microphone" switch.

## Safety

Every tool has a tier (`src/jarvis/tools/__init__.py`). Safe tools run at once, confirm tools (locking the PC,
closing an app) wait for a spoken "confirm". Saying "no", or asking for something else, drops the pending
action. There are no destructive tools (like deleting files) in v1. Every tool call is logged to
`logs/tools.jsonl`.

## Settings

`config.toml`: model, voice, wake sensitivity, hotkey, vault path, weather location, app and site names.

## Tests

```powershell
uv run pytest
```
