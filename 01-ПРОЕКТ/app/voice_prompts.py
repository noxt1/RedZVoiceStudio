"""Озвучка подсказок для записи голоса — с интонацией и подачей.

Зачем: при клонировании важно, чтобы референс содержал РАЗНЫЕ эмоции
(возмущение, радость, спокойствие). Если человек читает всё ровно,
XTTS клонирует «робота». Поэтому перед записью фразы приложение
проигрывает образец: как эта фраза должна звучать.

Использует заранее записанные образцы из voices/prompts. Это НЕ клон,
а эталон подачи. Piper удалён из продукта (см. CHANGELOG): живой синтез
подсказок не выполняется, проигрывается только готовый wav.

Эмоции (из PROMPTS_RU размечены по смыслу):
  * angry     — возмущение, резко, быстрее
  * friendly  — тепло, мягче, медленнее
  * neutral   — спокойно, обычный темп
  * energetic — энергично, чуть быстрее и громче
"""

from __future__ import annotations

import os
import re
import sys

# Слова-маркеры эмоций в русских подсказках
_ANGRY_WORDS = (
    "не фигня", "чёрт", "черт", "damn", "fuck", "бля", "ублюд", "сран",
    "не смейся", "замолчи", "отдай", "не двигайся", "руки вверх",
    "стреля", "сдаюсь", "убью", "нож", "оружие", "брось",
)
_FRIENDLY_WORDS = (
    "привет", "как дела", "спасибо", "друг", "люблю", "хорошо", "круто",
    "давай", "пойдём", "пойдем", "рад", "пожалуйста",
)
_ENERGETIC_WORDS = (
    "быстрее", "давай", "вперёд", "вперед", "погнали", "хватит", "хватит",
    "подъём", "подъем", "слушайте", "начинаем",
)


def detect_emotion(text: str) -> str:
    """Определить эмоцию фразы по ключевым словам.

    Возвращает: angry / friendly / energetic / neutral.
    """
    t = (text or "").lower()
    if not t:
        return "neutral"
    angry = sum(1 for w in _ANGRY_WORDS if w in t)
    friendly = sum(1 for w in _FRIENDLY_WORDS if w in t)
    energetic = sum(1 for w in _ENERGETIC_WORDS if w in t)
    best = max(angry, friendly, energetic)
    if best == 0:
        return "neutral"
    if best == angry:
        return "angry"
    if best == friendly:
        return "friendly"
    return "energetic"


def _norm(text: str) -> str:
    """Нормализация текста для сопоставления с готовым референсом."""
    t = " ".join((text or "").lower().split())
    for ch in ("¿", "¡", ",", ".", "!", "?"):
        t = t.replace(ch, "")
    return t.strip()


def bundled_for(text: str) -> str | None:
    """Путь к ГОТОВОМУ wav-образцу для этого текста (None, если нет).

    Готовые образцы лежат в voices/prompts — они уже записаны и едут
    вместе с программой, поэтому синтез не нужен.
    """
    try:
        import prompt_library as plib
    except Exception:
        return None
    try:
        items = plib.manifest()
    except Exception:
        return None
    key = _norm(text)
    if not key:
        return None
    for it in items:
        if _norm(it.get("es", "")) == key or _norm(it.get("ru", "")) == key:
            return plib.audio_path(it.get("index", 0))
    return None


def synthesize_prompt(text: str, emotion: str = "",
                      out_path: str | None = None) -> str | None:
    """Вернуть готовый образец интонации для фразы-подсказки.

    Piper удалён: если готового wav из voices/prompts нет, подсказка
    просто не звучит (None) — без скрытого синтеза и без падения.
    """
    if not text or not text.strip():
        return None
    return bundled_for(text)


def emotion_label(emotion: str) -> str:
    """Человекочитаемая подсказка: как произносить."""
    return {
        "angry": "возмущённо, резко",
        "friendly": "тепло, дружелюбно",
        "energetic": "энергично, живо",
        "neutral": "спокойно, обычно",
    }.get(emotion, "спокойно")


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    samples = [
        "Привет, меня зовут Кирилл. Сегодня спокойный день.",
        "Не фигня, брат, давай работать!",
        "Не двигайся, руки вверх, оружие брось!",
        "Как круто, всё отлично! У меня тут всё хорошо.",
    ]
    for s in samples:
        emo = detect_emotion(s)
        print(f"{emo:10} | {s}")