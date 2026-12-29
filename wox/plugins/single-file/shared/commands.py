from collections.abc import Iterable


# Wox shows whatever a plugin returns, so the plugin filters by the typed text.
def match_commands(commands: Iterable[str], search: str) -> list[str]:
    search = search.strip().lower()
    matches = [c for c in commands if c.lower().startswith(search)]
    exact = [c for c in matches if c.lower() == search]
    return exact or matches
