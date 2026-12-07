import json
import os

# En Vercel solo /tmp tiene permisos de escritura; en local usa ./data
if os.environ.get("VERCEL"):
    DATA_DIR = "/tmp/data"
else:
    DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

os.makedirs(DATA_DIR, exist_ok=True)

WATCHING_FILE = os.path.join(DATA_DIR, "watching.json")
TAGS_FILE = os.path.join(DATA_DIR, "tags.json")


def _load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def all_anime():
    data = _load_json(WATCHING_FILE, {})
    return list(data.values())


def get(slug):
    data = _load_json(WATCHING_FILE, {})
    return data.get(slug)


def update(slug, title, episode, total_episodes=0, is_completed=True):
    data = _load_json(WATCHING_FILE, {})
    prev = data.get(slug, {})
    data[slug] = {
        "slug": slug,
        "title": title or prev.get("title", slug),
        "episode": episode,
        "total_episodes": max(total_episodes, prev.get("total_episodes", 0)),
        "is_completed": is_completed,
        "tags": prev.get("tags", []),
    }
    _save_json(WATCHING_FILE, data)


def sync_anime_status(slug, total_episodes, is_completed):
    data = _load_json(WATCHING_FILE, {})
    if slug in data:
        data[slug]["total_episodes"] = total_episodes
        data[slug]["is_completed"] = is_completed
        _save_json(WATCHING_FILE, data)


def remove(slug):
    data = _load_json(WATCHING_FILE, {})
    if slug in data:
        del data[slug]
        _save_json(WATCHING_FILE, data)


def get_global_tags():
    return _load_json(TAGS_FILE, [])


def create_global_tag(name):
    tags = get_global_tags()
    formatted = name.strip().title()
    if formatted and formatted not in tags:
        tags.append(formatted)
        _save_json(TAGS_FILE, tags)


def delete_global_tag(name):
    tags = [t for t in get_global_tags() if t != name]
    _save_json(TAGS_FILE, tags)
    data = _load_json(WATCHING_FILE, {})
    for slug in data:
        if "tags" in data[slug] and name in data[slug]["tags"]:
            data[slug]["tags"] = [t for t in data[slug]["tags"] if t != name]
    _save_json(WATCHING_FILE, data)


def set_anime_tags(slug, tags):
    data = _load_json(WATCHING_FILE, {})
    if slug in data:
        data[slug]["tags"] = tags
        _save_json(WATCHING_FILE, data)