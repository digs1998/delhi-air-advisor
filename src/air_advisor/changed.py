"""Is there anything new to publish? Standard library only, so CI can run it
directly: python3 changed.py NEW_FILE PUBLISHED_URL  (prints true or false)."""
import json
import sys
import urllib.request


def readings(data):
    return {s["id"]: s["latest"] for s in data["stations"]}


def changed(new, published):
    """True when any station appeared, disappeared or reported something new."""
    return published is None or readings(new) != readings(published)


def main(new_file, url):
    with open(new_file, encoding="utf-8") as file:
        new = json.load(file)
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            published = json.load(response)
        result = changed(new, published)
    except Exception:  # nothing published yet, or unreadable: publish
        result = True
    print("true" if result else "false")


if __name__ == "__main__":
    main(*sys.argv[1:])
