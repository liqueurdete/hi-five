import json
import os

from fastapi import Request

LOCALES = {}
_I18N_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "i18n")
for code in ("en", "ms"):
    with open(os.path.join(_I18N_DIR, f"{code}.json"), encoding="utf-8") as f:
        LOCALES[code] = json.load(f)
LANG_COOKIE = "lang"


def lang_for(request: Request) -> str:
    return request.cookies.get(LANG_COOKIE, "en")


def translator(request: Request):
    lang = lang_for(request)
    table = LOCALES.get(lang, LOCALES["en"])

    def t(key: str, **kwargs) -> str:
        text = table.get(key) or LOCALES["en"].get(key, key)
        if kwargs:
            text = text.format(**kwargs)
        return text
    return t
