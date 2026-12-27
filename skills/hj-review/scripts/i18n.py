"""The fixed wording of the report in five languages. Everything else the tools print is read by the agent, which speaks the language of the user."""
from functools import lru_cache
import json
from pathlib import Path

LANGUAGES = ('en', 'ko', 'ja', 'zh-Hans', 'zh-Hant')
DEFAULT = 'en'


@lru_cache(maxsize=len(LANGUAGES))
def catalog(language):
    return json.loads((Path(__file__).parent / 'locales' / f'{language}.json').read_text(encoding='utf-8'))


def msg(language, key, **fields):
    return catalog(language)[key].format(**fields)
