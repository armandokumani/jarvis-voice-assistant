"""Pick the tools relevant to a request, so the model chooses among a handful instead of fifty.

A 4B model gets much more precise with fewer options, and the prompt gets shorter (faster, and it fits
the 4096-token context). Groups are matched by keywords; the previous turn's groups stay available so
follow-ups like "read the second one" still work.
"""

import re

GROUPS: dict[str, tuple[str, list[str]]] = {
    "open": (r"\b(open|launch|start up|run|go to|bring up|close|quit|exit|kill)\b",
             ["open_app", "open_folder", "open_website", "close_app"]),
    "sound": (r"\b(volume|louder|quieter|softer|mute|unmute|sound|audio|speakers?)\b",
              ["set_volume", "change_volume", "mute"]),
    "media": (r"\b(music|songs?|track|play(ing)?|pause|resume|skip|next|previous|spotify|youtube|video|playlist|album)\b",
              ["media_control", "play_on_youtube", "search_spotify"]),
    "system": (r"\b(battery|charg(e|ing)|cpu|ram|memory usage|processes|using (the )?most|eating|slow|performance|"
               r"system status|plugged)\b|\bwhat'?s using\b", ["system_status", "top_processes"]),
    "screen": (r"\b(screenshot|screen ?shot|brightness|dim(mer)?|brighter|darker|desktop)\b",
               ["take_screenshot", "set_brightness", "change_brightness", "show_desktop"]),
    "clipboard": (r"\b(clipboard|copy|copied|paste)\b", ["read_clipboard", "copy_to_clipboard"]),
    "power": (r"\b(lock|sleep|shut ?down|restart|reboot|turn off the (pc|computer|laptop)|power off|cancel (the )?shutdown)\b",
              ["lock_pc", "sleep_pc", "restart_pc", "shutdown_pc", "cancel_shutdown"]),
    "files": (r"\b(files?|documents?|pdf|cv|resume|find my|where'?s my|where is my|downloads?|folder)\b",
              ["find_file", "open_found_file", "latest_download", "open_folder"]),
    "memory": (r"\b(remember|forget|recall|what do you know|notes?|noted|wrote|write down|jot|journal|log)\b",
               ["remember", "forget", "add_note", "read_daily_note", "search_notes"]),
    "tasks": (r"\b(tasks?|to-?dos?|due|deadlines?|assignments?|homework|mark .* (as )?(done|complete|finished))\b",
              ["add_task", "list_tasks", "complete_task"]),
    "time": (r"\b(timers?|alarms?|remind(er|ers)?|focus|pomodoro|study session|countdown)\b|\bin \d+ (minutes?|seconds?|hours?)\b|"
             r"\b\d+[- ](minute|second|hour)s?\b", ["set_timer", "set_reminder", "list_reminders", "cancel_reminder", "start_focus"]),
    "dates": (r"\b(days? (until|till|to|left)|how long until|what('?s| is) the date|what day|weekday|which day|date (is|of))\b",
              ["days_until", "date_info"]),
    "weather": (r"\b(weather|rain(ing|y)?|sunny|temperature|cold|hot|warm|forecast|umbrella|wind(y)?|snow(ing)?|degrees)\b",
                ["weather"]),
    "math": (r"\b(calculate|plus|minus|times|multiplied|divided|percent|square root|squared|cubed|sum of)\b|%|"
             r"\d\s*[-+*/x^]\s*\d|\bhow much is\b", ["calculate"]),
    "money": (r"\b(euros?|dollars?|pounds?|currency|convert|exchange rate|lek|yen|usd|eur|gbp|francs?)\b",
              ["convert_currency", "calculate"]),
    "news": (r"\b(news|headlines|happening in the world)\b", ["news_headlines"]),
    "dev": (r"\b(git|commits?|repos?|repository|repositories|projects?|pushed|unpushed|uncommitted)\b",
            ["git_status", "open_folder"]),
    "web": (r"\b(search|look up|google|find out|internet|online|web|wikipedia)\b", ["web_search", "google_search"]),
    "mail": (r"\b(e-?mails?|inbox|mail|gmail|messages? from)\b", ["check_email", "read_email"]),
    "briefing": (r"\b(briefing|good morning|my day|agenda)\b", ["morning_briefing"]),
}
COMPILED = {g: re.compile(rx, re.I) for g, (rx, _) in GROUPS.items()}
ALWAYS = ["web_search"]  # general knowledge questions can always search
DEFAULT = ["open_app", "remember", "add_note", "weather", "calculate", "list_tasks", "set_timer", "system_status"]


def groups_for(text: str) -> set[str]:
    return {g for g, rx in COMPILED.items() if rx.search(text)}


def select(text: str, previous: set[str] = frozenset()) -> tuple[list[str], set[str]]:
    """Tool names for this request, and the groups that matched (to carry into the next turn)."""
    matched = groups_for(text)
    names = list(ALWAYS)
    for g in sorted(matched | set(previous)):
        names += GROUPS[g][1]
    if not matched:
        names += DEFAULT
    return list(dict.fromkeys(names)), matched
