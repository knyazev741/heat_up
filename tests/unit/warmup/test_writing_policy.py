"""Short natural comments for channel posts."""

from __future__ import annotations

from writing_policy import validate_writer_text


def test_short_comment_words_are_accepted() -> None:
    for text in ("огонь", "супер", "прикольно", "да", "огонь!", "  супер  "):
        assert validate_writer_text(text, language="ru", goal="comment_on_post") is not None


def test_long_or_sentence_comment_is_rejected() -> None:
    for text in (
        "Какая душевная распаковка! Приятно видеть такие искренние эмоции.",
        "Поздравляю программу с четырёхлетием!",
        "вот это да",
        "огонь 🔥",
        "огонь?",
        "https://t.me/example",
    ):
        assert validate_writer_text(text, language="ru", goal="comment_on_post") is None


def test_long_text_still_allowed_for_other_goals() -> None:
    text = "Короткий осмысленный ответ на вопрос пользователя."
    assert validate_writer_text(text, language="ru", goal="answer_question") == text
