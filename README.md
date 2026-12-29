# Jarvis

A free, fully local voice assistant for Windows. Say "hey jarvis" and talk to it.

Everything runs on the laptop: openWakeWord for the wake word, faster-whisper for speech-to-text, a local
Ollama model (`qwen3:4b-instruct`) as the brain, and Kokoro for the British voice. Notes, memory and tasks
live in an Obsidian vault as plain markdown. Hard questions can go to Claude Code (`claude -p`) on the
existing subscription. Jarvis never uses the paid API and refuses to run Claude if `ANTHROPIC_API_KEY` is set.

![Jarvis dashboard: diagnostics, voice core, today's agenda and recent actions](docs/dashboard.png)

*The dashboard, shown with sample data.*

## Status: work in progress

Jarvis is a personal project that I use every day and keep building. It is not finished: the v1 below works
(117 tests and a 70-command precision eval pass), and there is a lot more I want to add.

Planned next:

- **Search my notes**: summarize and search the whole Obsidian vault with local embeddings
  (`nomic-embed-text` + sqlite-vec), and an automatic end-of-day log.
- **Developer helper**: run scripts and tests by voice and read back pass or fail; watch a long run and
  say when it ends.
- **Study mode**: quizzes from my notes and short explanations of a concept.
- **Smarter routing**: the local model hands hard requests to Claude by itself, without being told to "ask Claude".
- **Screen awareness**: "what's on my screen" with a small local vision model, and a floating overlay with
  the transcript and the current action.
- **Greek**: understand and answer in Greek as well as English.
- **Easier setup**: an installer, so it runs on another Windows laptop without the manual steps below.

## Run it

Double-click the **Jarvis** shortcut on the desktop. The dashboard opens and Jarvis listens for "hey jarvis".
Closing the window only hides it: Jarvis keeps listening in the tray, and saying "hey jarvis" (or clapping
twice, or Ctrl+Alt+J) brings the window back to the front. Double-clicking the tray icon does too.
To stop Jarvis completely, right-click the tray icon and choose **Quit**. Launching it again while it runs
just shows the window.

Other ways to call it: "Jarvis", "wake up Jarvis", "good evening Jarvis", "Jarvis, open Chrome" (answered
straight away), or just "good evening" / "I'm home". "Jarvis" in the middle of a sentence doesn't wake it.
Turn this off with `wake_phrases = false`.

**Clap twice** to wake it the other way: the dashboard comes up, Jarvis greets you and starts listening.
To also open your workspace on a double clap, list apps or sites under `[clap] open` in `config.toml`
(for example `["spotify", "vs code", "youtube"]`).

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

More commands (the full list, with phrases you can click, is on the dashboard's **Commands** page):

| Say | What happens |
|---|---|
| "what's 15 percent of 240", "convert 100 euros to dollars" | Exact maths and today's exchange rate |
| "how many days until January 15", "what's the date" | Date arithmetic |
| "what's the news", "any tech news" | BBC headlines |
| "take a screenshot", "brightness to 60", "show the desktop" | Screen |
| "what's on my clipboard", "copy that" | Clipboard |
| "find my CV", "open the second one", "where's my latest download" | Files (programs are only shown, never run) |
| "play lofi on YouTube", "search Spotify for Daft Punk" | Media |
| "start a focus session" | 25-minute Pomodoro with a break reminder |
| "what did I note today", "search my notes for thesis" | Obsidian notes |
| "do any of my projects have uncommitted changes" | Read-only git status of the projects folder |
| "put the computer to sleep", "shut down the PC" | Asks first; say "confirm" |
| "say that again", "what can you do" | Conversation helpers |

## Precision

Common short commands (volume, mute, media, timers, time, date, screenshot) are matched exactly by
`src/jarvis/router.py` and never reach the model. For everything else, `src/jarvis/tools/select.py`
gives the model only the tools that fit the request (about 5 instead of 51), which keeps a 4B model
accurate and the prompt short. `evals/commands.py` checks 70 spoken commands against the exact tool and
arguments they should produce; results are in `evals/RESULTS.md` (currently 70/70).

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

## Credits

Dashboard fonts: Rajdhani and Share Tech Mono, both under the SIL Open Font License (`src/jarvis/ui/fonts/OFL-*.txt`).
