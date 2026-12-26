"""Machine-translate the app's UI strings into the 10 Indian languages with Sarvam Translate.

    uv run python -m scripts.translate_ui            # all languages
    uv run python -m scripts.translate_ui ta-IN kn-IN

Source: frontend/src/i18n/en.json. Output: frontend/src/i18n/<code>.json.
Placeholders like {customer} are swapped for {1}, {2} before translating (Sarvam translates
named placeholders, but keeps numbered ones), checked on the way back, and restored. A string
that fails the check is retried alone; if it still fails, the English stays.
Only strings that changed since the last run are sent again, so re-running is cheap.
"""
import hashlib
import json
import re
import sys
import time

import httpx

from app import config

I18N = config.ROOT / "frontend" / "src" / "i18n"
LANGS = ["hi-IN", "bn-IN", "gu-IN", "kn-IN", "ml-IN", "mr-IN", "od-IN", "pa-IN", "ta-IN", "te-IN"]
PH = re.compile(r"\{([a-z_]+)\}")
BATCH_CHARS = 900


def protect(s: str) -> tuple[str, list[str]]:
    names: list[str] = []
    def sub(m):
        if m.group(1) not in names:
            names.append(m.group(1))
        return "{%d}" % (names.index(m.group(1)) + 1)
    return PH.sub(sub, s), names


def restore(s: str, names: list[str]) -> str | None:
    found = set(int(x) for x in re.findall(r"\{(\d+)\}", s))
    if found != set(range(1, len(names) + 1)):
        return None
    return re.sub(r"\{(\d+)\}", lambda m: "{%s}" % names[int(m.group(1)) - 1], s)


def call(text: str, lang: str) -> str | None:
    for attempt in range(3):
        try:
            r = httpx.post("https://api.sarvam.ai/translate",
                           headers={"api-subscription-key": config.SARVAM_API_KEY},
                           json={"input": text, "source_language_code": "en-IN", "target_language_code": lang,
                                 "model": "sarvam-translate:v1"}, timeout=40)
            if r.status_code < 300:
                return r.json().get("translated_text")
            print(f"  {lang} HTTP {r.status_code}: {r.text[:160]}")
            if r.status_code in (400, 401, 403):
                return None
        except httpx.HTTPError as e:
            print(f"  {lang} error: {e}")
        time.sleep(2 * (attempt + 1))
    return None


def tidy(src: str, out: str) -> str:
    """Labels without a full stop in English get none in translation either (no stray '।' on buttons)."""
    out = out.strip()
    if not re.search(r"[.!?:…]$", src):
        out = re.sub(r"[।॥.]+$", "", out).rstrip()
    return out


def h(s: str) -> str:
    return hashlib.sha1(s.encode()).hexdigest()[:10]


def translate_lang(en: dict, lang: str) -> None:
    out_path = I18N / f"{lang}.json"
    old = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    old_src = old.get("_source", {})
    result = {k: v for k, v in old.items() if not k.startswith("_") and k in en and old_src.get(k) == h(en[k])}
    todo = [k for k in en if k not in result]
    print(f"{lang}: {len(todo)} to translate, {len(result)} kept")

    prepared = {k: protect(en[k]) for k in todo}
    batches, cur, size = [], [], 0
    for k in todo:
        line = prepared[k][0]
        if cur and size + len(line) + 1 > BATCH_CHARS:
            batches.append(cur); cur, size = [], 0
        cur.append(k); size += len(line) + 1
    if cur:
        batches.append(cur)

    failed = 0
    for keys in batches:
        got = call("\n".join(prepared[k][0] for k in keys), lang)
        lines = got.split("\n") if got else []
        if len(lines) != len(keys):
            lines = [None] * len(keys)
        for k, line in zip(keys, lines):
            text, names = prepared[k]
            fixed = restore(line.strip(), names) if line else None
            if fixed is None:                      # retry this one alone
                single = call(text, lang)
                fixed = restore(single.strip(), names) if single else None
            if fixed is None:
                failed += 1
                fixed = en[k]
            result[k] = fixed

    ordered = {"_meta": f"Machine-translated from en.json with Sarvam Translate ({lang}). Edit freely; "
                        "edited strings are kept until the English changes.",
               "_source": {k: h(en[k]) for k in en}}
    ordered.update({k: tidy(en[k], result[k]) for k in en})
    out_path.write_text(json.dumps(ordered, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{lang}: done ({failed} kept in English)")


def main():
    if not config.SARVAM_API_KEY:
        sys.exit("SARVAM_API_KEY is not set in .env")
    en = json.loads((I18N / "en.json").read_text(encoding="utf-8"))
    for lang in sys.argv[1:] or LANGS:
        translate_lang(en, lang)


if __name__ == "__main__":
    main()
