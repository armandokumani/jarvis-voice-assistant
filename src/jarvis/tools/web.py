"""Feature 7: DuckDuckGo web search (free, no key). Source links go to the daily note."""

from ddgs import DDGS

from . import tool, vault


@tool()
def web_search(query: str) -> str:
    """Search the web for current facts, news, or anything you don't know. Answer from the results.

    Args:
        query: A short search query.
    """
    try:
        results = DDGS().text(query, max_results=5)
    except Exception as e:  # ddgs raises its own exception types for rate limits and timeouts
        return f"The search failed: {e}"
    if not results:
        return "The search found nothing."
    vault.daily_note(f"- Searched \"{query}\": " + ", ".join(f"[{r['title']}]({r['href']})" for r in results[:3]))
    return "\n".join(f"{r['title']}: {r['body']}" for r in results)
