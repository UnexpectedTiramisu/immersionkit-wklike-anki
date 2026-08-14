from .base import MeaningFormat, unique
from .koreader import KOReaderMeaningFormatter
from .plaintext import PlainTextMeaningFormatter
from .yomitan import YomitanMeaningFormatter


FORMATTERS = (
    KOReaderMeaningFormatter(),
    YomitanMeaningFormatter(),
    PlainTextMeaningFormatter(),
)


def format_vocabulary_meaning(source="", tags=None, meaning=""):
    tags = tags or []
    for formatter in FORMATTERS:
        if formatter.can_format(source, tags, meaning or ""):
            result = formatter.format(source, tags, meaning or "")
            return MeaningFormat(
                html=result.html,
                lookup_candidates=unique(result.lookup_candidates),
            )

    return MeaningFormat()
