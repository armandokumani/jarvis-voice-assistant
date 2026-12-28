# Jarvis: Build Spec
Status: in-assembly (v1 built 2026-12-28, waiting on live voice checks)
Product type: python (Windows desktop daemon)
Ship artifact: `uv run jarvis` script + tray app that auto-starts with Windows

## Goal
Say "hey jarvis" anywhere on the laptop and talk to a JARVIS-style assistant that answers in a British voice, controls the PC, remembers things in an Obsidian vault, tracks tasks and reminders, and gives a morning briefing. Everything runs locally on the HP Victus (i5-12500H, 16 GB RAM, RTX 3050 4 GB) and costs nothing.

## v1 Features
| # | Feature | Acceptance gate | Est. |
|---|---------|-----------------|------|
| 1 | **Ears**: "hey jarvis" wake word (openWakeWord), end-of-speech detection (Silero VAD), transcription (faster-whisper `base.en`, CPU int8; `small.en` was 4x slower for the same accuracy) | Saying "hey jarvis, what time is it" prints the transcript `what time is it` within 1.5 s of stopping speaking; 10 minutes of background YouTube audio causes 0 false wakes | M |
| 2 | **Mouth**: Kokoro TTS with a British male voice, streamed sentence by sentence; saying "hey jarvis" or pressing Ctrl+Alt+J while it talks cuts it off | First audio plays within 1 s of the reply text being ready; speaking the wake word during a long reply stops playback within 0.5 s | M |
| 3 | **Brain**: Ollama `qwen3:4b-instruct` tool-calling loop with the JARVIS persona (`persona.txt`, synced with the `jarvis-persona` skill) and a safety layer: tools are tagged safe / confirm / blocked. Safe (reads, notes, tasks, timers, volume, opening things) runs at once, confirm (lock PC, close an app) waits for a spoken "confirm", blocked is refused | "hey jarvis, what time is it" answers in at most 2 sentences with no markdown; a confirm-tier tool call without "confirm" is not executed (unit test); every tool call is logged to `logs/` | M |
| 4 | **PC control**: open apps, folders and websites; volume up/down/mute; media play/pause/next; battery, CPU, RAM and top processes; lock the PC | Each of these spoken commands does the action: "open VS Code", "open my downloads", "volume to 30", "pause the music", "how's my battery", "what's using my RAM" | M |
| 5 | **Obsidian memory**: vault at `C:\Users\kuman\Documents\JarvisVault`; "remember that..." to `Jarvis/Memory.md` (loaded into every prompt); "note: ..." to today's `Daily/YYYY-MM-DD.md`; tasks with due dates in `Tasks.md` (Obsidian checkbox format) | After "remember that my thesis checkpoint is December 18", a new session asked "when is my thesis checkpoint" answers correctly; "add task submit VR report on Friday" adds `- [ ] submit VR report 📅 2027-01-01` to `Tasks.md`; "what's due this week" reads it back | M |
| 6 | **Daily life**: timers, alarms and reminders (spoken + Windows toast, saved to disk so they survive a restart); weather from Open-Meteo; morning briefing (date, weather, tasks due, reminders) | "set a timer for 1 minute" speaks and toasts at 60 s ±2 s; a reminder set before a restart still fires after it; "good morning jarvis" gives the briefing in under 20 s of speech | M |
| 7 | **Web search**: DuckDuckGo search, Jarvis summarizes the top results in 1 or 2 spoken sentences | "who won the last Champions League final" gets a spoken answer and the source links are written to the daily note | S |
| 8 | **Tray app**: system tray icon (idle / listening / thinking / speaking), mute-mic toggle, Ctrl+Alt+J push-to-talk, quit; auto-starts at Windows login | After a reboot the tray icon appears without doing anything; Ctrl+Alt+J starts listening without the wake word; "mute mic" in the tray stops all wake detection | M |
| 9 | **Claude handoff (hybrid brain)**: "ask Claude ..." routes the request to `claude -p` (Claude Code headless, existing subscription, never the paid API); Jarvis says "Asking Claude, sir" right away and stays usable while Claude works (read-only tools), then speaks Claude's 2-sentence summary; full answer goes to the daily note | "hey jarvis, ask Claude what the newest commit in stegi-rentals does" speaks a correct summary; with `ANTHROPIC_API_KEY` set in the environment the handoff refuses to run (so it can never bill per use); with no internet it says Claude is unreachable instead of hanging | S |

## Assumptions & defaults chosen
- **Free means zero new costs**: only local models and keyless APIs (Open-Meteo, DuckDuckGo). No Claude API, no ElevenLabs, no Picovoice key.
- **Hybrid brain**: the local SLM handles everything by default. Claude is used only through `claude -p` on the existing Claude Code subscription (no extra fee, no pay-per-use API). It shares usage limits with normal Claude Code use. In v1 it's triggered only by saying "ask Claude".
- **Models**: `qwen3:4b-instruct` on the GPU for the brain (already installed, best tool calling of the installed models, about 2.5 GB VRAM, kept loaded). Whisper and Kokoro run on the CPU so the 4 GB of VRAM stays free for the LLM.
- **Voice**: Kokoro `bm_george` (British male). Piper `en_GB-alan` is the fallback if Kokoro is too slow on CPU.
- **Vault**: a new vault at `Documents\JarvisVault`. Obsidian is installed separately (`winget install Obsidian.Obsidian`), and Jarvis edits the markdown files directly, so no plugin is needed.
- **Weather location**: Athens, configurable in `config.toml`.
- **Week starts Monday** for "this week"; dates are in the Obsidian Tasks emoji format (`📅 YYYY-MM-DD`).
- **Stack**: Python 3.12 + uv, sounddevice, openwakeword, faster-whisper, kokoro-onnx, ollama, pycaw, psutil, ddgs, httpx, pystray, keyboard, winotify.
- **Repo**: local git only, author Armando Kumani, no Claude co-author trailer (in case it ends up in the portfolio). Not pushed anywhere unless asked.

## Non-goals (v1)
- Greek language, phone access, any cloud service, Gmail or Google Calendar.
- Deleting files or anything else in the destructive tier.
- A full GUI window (the tray icon and toasts only).

## Later
- **v2, notes and dev**: search and summarize the whole vault (local embeddings with `nomic-embed-text` + sqlite-vec); automatic end-of-day log; file finder by description; git status across `projects\`; run scripts and tests by voice and read back pass or fail; watch a long run and announce when it ends.
- **v2, study**: quiz from vault notes, explain a concept, Pomodoro sessions.
- **v2, router**: the SLM hands hard requests to Claude on its own, without being told to "ask Claude".
- **v3**: screen awareness ("what's on my screen", using gemma3:4b vision); floating overlay showing the transcript and current action; a destructive tier gated behind typed confirmation.

## Constraints
- English only. Free and fully local, single user.
- Must fit 4 GB VRAM and 16 GB RAM while other apps (VS Code, Chrome) run.
- No em dashes in docs, README or commit messages.
- Latency target: under 3 s from end of speech to first spoken word for simple commands.
