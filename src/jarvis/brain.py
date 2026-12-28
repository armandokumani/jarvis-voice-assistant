"""Feature 3: the local brain (Ollama + tools) with safety tiers, plus fast paths for Claude and the briefing."""

import json
import logging
import re
import threading
import time
from datetime import datetime
from typing import Callable

import ollama

from . import claude, router
from .config import CFG, LOGS, PERSONA
from .tools import CONFIRM, SAFE, TOOLS, load_all, select, vault

log = logging.getLogger("jarvis.brain")

YES = re.compile(r"^(confirm(ed)?|yes|yeah|yep|do it|go ahead|please do)\b", re.I)
NO = re.compile(r"^(no|nope|cancel|don'?t|never ?mind|stop)\b", re.I)
ASK_CLAUDE = re.compile(r"^(?:please\s+)?(?:ask|tell|get)\s+claude(?:\s+to)?[\s,:]+(.+)", re.I | re.S)
BRIEFING = re.compile(r"^(good morning|morning|brief me|(give me )?(my|the) (morning )?briefing)\b", re.I)
# Questions about a changing world. The small model answers these from stale memory (it said the latest
# iPhone is the 16), so Jarvis searches before the model answers.
CURRENT = re.compile(r"\b(latest|newest|current(ly)?|recent(ly)?|right now|these days|this (year|season|month)|"
                     r"last (match|game|final|season|election|world cup)|who (won|is (the|now)|are the|runs)|"
                     r"price of|how much (is|are|does) (a |an |the )?\w+ (cost|worth)|news|score|stock|"
                     r"release date|released|came out|president|prime minister|ceo of)\b", re.I)
PERSONAL = re.compile(r"\b(my|me|i|mine|jarvis'?s?)\b|\b(task|reminder|timer|email|mail|note|battery|volume)s?\b", re.I)
# Questions whose answer must come from a tool, never from the model's head.
DATA_GROUPS = {"math", "money", "system", "weather", "tasks", "dates", "mail", "files", "news", "dev"}
PROMISE = re.compile(r"^(let me|i'?ll|i will|i'?m (going to|checking|looking)|checking|one moment|allow me)\b", re.I)
NO_IDEA = re.compile(r"real[- ]time|up[- ]to[- ]date information|don'?t have (access|current|the latest)|"
                     r"(as of|since) my (last|knowledge|training)|knowledge cutoff|i recommend checking|"
                     r"latest public data|i (can'?t|cannot) (browse|confirm|verify)", re.I)
WAKE_PREFIX =re.compile(r"^\W*(hey|hi|okay|ok)?[\s,]*jarvis\W*", re.I)


def sirify(sentence: str) -> str:
    """ "Volume set to 30 percent." -> "Volume set to 30 percent, sir." for short tool results."""
    s = sentence.strip()
    if len(s.split()) <= 12 and s.endswith(".") and s.count(".") == 1 and "sir" not in s.lower():
        return s[:-1] + ", sir."
    return s


def clean_reply(text: str, max_sentences: int = 3) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    text = re.sub(r"[*_#`]+", "", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    # The model sometimes rambles; spoken replies are kept short no matter what.
    sentences = re.split(r"(?<=[.!?])\s+", text)
    return " ".join(sentences[:max_sentences])


class Brain:
    def __init__(self):
        load_all()
        self.cfg = CFG["brain"]
        self.history: list[list] = []  # one list of messages per exchange
        self.last = 0.0
        self.pending: tuple[str, dict] | None = None  # (tool name, args) waiting for "confirm"
        self.groups: set[str] = set()  # tool groups of the previous turn, kept for follow-ups
        self.last_reply = ""  # for "say that again"
        self.turn_calls: list[dict] = []  # tools used for the current request, shown on the dashboard
        self.tool_log = open(LOGS / "tools.jsonl", "a", encoding="utf-8")

    def warm_up(self):
        """Load the model into VRAM so the first real request is fast."""
        self._ollama(ollama.generate, model=self.cfg["model"], prompt="", keep_alive=self.cfg["keep_alive"])

    def _ollama(self, fn, **kw):
        # num_gpu=99 keeps every layer on the GPU; Ollama's own estimate left a third on the CPU (3.5x slower).
        # If the GPU is busy (a game, say) and the model doesn't fit, fall back to Ollama's own split.
        options = kw.pop("options", {})
        try:
            return fn(**kw, options={**options, "num_gpu": 99})
        except ollama.ResponseError:
            log.warning("model doesn't fit on the GPU, letting Ollama split it")
            return fn(**kw, options=options)

    def system_prompt(self) -> str:
        """Identical between requests, so Ollama can reuse its cached prompt (persona + tool list)."""
        return f"{PERSONA}\nHome: {CFG['weather']['place']}."

    def context(self) -> str:
        """The parts that change: time and remembered facts. Sent just before the user's message."""
        now = datetime.now()
        memory = vault.memory_text().strip() or "(nothing yet)"
        return (f"Current date and time: {now:%A %d %B %Y}, {now.hour % 12 or 12}:{now:%M} {now:%p}.\n"
                f"Things you remember about him:\n{memory}")

    def run_tool(self, name: str, args: dict) -> str:
        t = TOOLS.get(name)
        if t is None:
            return f"There is no tool called {name}."
        try:
            result = str(t.fn(**args))
        except Exception as e:
            log.exception("tool %s failed", name)
            result = f"The tool failed: {e}"
        self.log_tool(name, args, result)
        return result

    def log_tool(self, name: str, args: dict, result: str):
        self.turn_calls.append({"tool": name, "args": args})
        self.tool_log.write(json.dumps({"t": datetime.now().isoformat(timespec="seconds"), "tool": name,
                                        "args": args, "result": result[:500]}) + "\n")
        self.tool_log.flush()

    def handle(self, text: str, say: Callable[[str], None] = lambda s: None) -> str:
        """Answer one utterance. `say` speaks interim messages (like "Asking Claude") before the final reply."""
        self.turn_calls = []
        reply = self._handle(text, say)
        self.last_reply = reply
        return reply

    def _handle(self, text: str, say: Callable[[str], None]) -> str:
        text = WAKE_PREFIX.sub("", text).strip()
        if not text:
            return "Yes, sir?"
        if time.time() - self.last > self.cfg["history_reset_minutes"] * 60:
            self.history.clear()
            self.groups = set()
        self.last = time.time()

        if self.pending:
            name, args = self.pending
            self.pending = None
            if YES.match(text):
                return clean_reply(self.run_tool(name, args)) or "Done, sir."
            if NO.match(text):
                return "Very well, I won't."
            # Anything else drops the pending action and is handled as a new request.

        if m := ASK_CLAUDE.match(text):
            # Claude can take minutes, so it answers in the background and Jarvis stays usable meanwhile.
            request = m.group(1).strip()

            def relay():
                answer = claude.ask_claude(request)
                self.log_tool("ask_claude", {"request": request}, answer)
                say(answer)

            threading.Thread(target=relay, daemon=True, name="claude").start()
            return "Asking Claude, sir. I'll tell you when it answers."

        routed = router.route(text, self.last_reply)
        if isinstance(routed, str):
            return routed
        if routed:
            name, args = routed
            return sirify(self.run_tool(name, args))

        if BRIEFING.match(text):
            facts = self.run_tool("morning_briefing", {})
            return self.chat(f"Give me my morning briefing in up to five short spoken sentences, from these facts:\n{facts}",
                             tools=False)

        return self.chat(text)

    def searched_for(self, text: str, msgs: list):
        """Search the web for `text` and add it to `msgs` as if the model had called web_search itself.
        The model weighs its own tool results far more than background notes, so it stops answering from memory."""
        results = self.run_tool("web_search", {"query": text})
        msgs.append({"role": "assistant", "content": "",
                     "tool_calls": [{"function": {"name": "web_search", "arguments": {"query": text}}}]})
        msgs.append({"role": "tool", "content": results, "tool_name": "web_search"})

    def chat(self, text: str, tools: bool = True) -> str:
        # History keeps tool calls and results, so the model keeps seeing that answers come from tools.
        history = [m for turn in self.history for m in turn]
        msgs = [{"role": "system", "content": self.system_prompt()}, *history,
                {"role": "system", "content": self.context()}, {"role": "user", "content": text}]
        start = len(msgs) - 1  # history keeps the exchange from the user's message on, without the context
        fns = None
        if tools:
            names, self.groups = select.select(text, self.groups)
            fns = [TOOLS[n].fn for n in names if n in TOOLS]
        # Only when no specific tool fits: "what's the news" has its own tool, "who won the final" doesn't.
        searched = (tools and bool(CURRENT.search(text)) and not PERSONAL.search(text)
                    and select.groups_for(text) <= {"web"})
        if searched:
            self.searched_for(text, msgs)
        reply, nudged = "", False
        for _ in range(4):  # at most 4 rounds of tool calls per request
            resp = self._ollama(ollama.chat, model=self.cfg["model"], messages=msgs, tools=fns,
                                keep_alive=self.cfg["keep_alive"], options={"temperature": 0.3})
            msg = resp.message
            calls = msg.tool_calls or []
            if not calls:
                reply = msg.content or ""
                guessed = bool(select.groups_for(text) & DATA_GROUPS)
                if tools and not nudged and len(msgs) == start + 1 and (PROMISE.search(reply) or guessed):
                    # "Let me check that, sir." with no tool call: it announced the action instead of doing it.
                    # Or it answered a maths/weather/battery question from its head: those must come from a tool.
                    nudged = True
                    msgs += [{"role": "assistant", "content": reply},
                             {"role": "system", "content": "You haven't done it yet. Call the right tool now."}]
                    continue
                break
            msgs.append(msg)
            spoken = []  # results of "direct" tools, which are already a sentence Jarvis can say
            for call in calls:
                name, args = call.function.name, dict(call.function.arguments or {})
                tool = TOOLS.get(name)
                if tool and tool.tier == CONFIRM:
                    self.pending = (name, args)
                    action = tool.describe(args) if tool.describe else name.replace("_", " ")
                    reply = f"Shall I {action}, sir? Say confirm."
                    break
                if tool and tool.tier != SAFE:
                    result = "That action is blocked."
                else:
                    result = self.run_tool(name, args)
                log.info("tool %s(%s) -> %s", name, args, result[:200])
                msgs.append({"role": "tool", "content": result, "tool_name": name})
                if tool and tool.direct:
                    spoken.append(result)
            if self.pending:
                break
            if len(spoken) == len(calls):
                # Every tool already answered in plain speech, so skip a second model call (about 1.5 s).
                reply = " ".join(sirify(r) for r in spoken)
                break
        else:
            reply = reply or "I'm going in circles, sir. Could you rephrase that?"

        if tools and not searched and len(msgs) == start + 1 and NO_IDEA.search(reply) and not PERSONAL.search(text):
            # The small model often says "I don't have real-time data" instead of searching. Search for it.
            self.searched_for(text, msgs)
            resp = self._ollama(ollama.chat, model=self.cfg["model"], messages=msgs,
                                keep_alive=self.cfg["keep_alive"], options={"temperature": 0.3})
            reply = resp.message.content or reply

        reply = clean_reply(reply, 3 if tools else 5) or "Done, sir."  # the briefing may run longer
        if tools:
            self.history.append(msgs[start:] + [{"role": "assistant", "content": reply}])
            self.history = self.history[-self.cfg["history_turns"]:]
        return reply
