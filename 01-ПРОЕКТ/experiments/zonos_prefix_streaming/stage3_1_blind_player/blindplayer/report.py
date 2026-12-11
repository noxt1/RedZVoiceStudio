"""Decoding and the final human listening report.

Only called from :meth:`Session.reveal` after the listener explicitly
confirmed the reveal. The report is generated from the listener's own ratings;
it never invents results and never treats a skipped criterion as a positive
score.
"""

from __future__ import annotations

import statistics

from .pack import Pack
from .session import (
    CRITERIA,
    CRITERIA_LABELS_RU,
    MODE_LABELS,
    PAIR_INVALID_LABELS_RU,
    Session,
)

FIXED_PREFERENCE_LABELS = {
    "tie": "Ничья",
    "cannot": "Не могу оценить",
    "both_unacceptable": "Оба неприемлемы",
}


def mode_label(mode: str) -> str:
    """Display label for a source mode; unknown modes stay visible as-is."""
    return MODE_LABELS.get(mode, mode)


def _flag(value: bool) -> str:
    return "true" if value else "false"


def decode_rows(pack: Pack, session: Session) -> list[dict]:
    """Join the frozen blind session with the key (post-confirmation only)."""
    rows = []
    for number, pair_id in enumerate(session.pair_ids_in_order(), 1):
        mapping = session.pair_entry(pair_id)
        pack_pair = int(mapping["pack_pair"])
        pack_pair_obj = pack.pair_by_id(pack_pair)
        entry = session.pair_scores(pair_id)
        mode_a = pack.mode_for(pack_pair, mapping["file_A"])
        mode_b = pack.mode_for(pack_pair, mapping["file_B"])
        winner = entry.get("winner")
        if winner == "A":
            preference = mode_label(mode_a)
        elif winner == "B":
            preference = mode_label(mode_b)
        else:
            preference = FIXED_PREFERENCE_LABELS.get(winner, "")
        row = {
            "pair_number": number,
            "pair_id": pair_id,
            "pack_pair": pack_pair,
            "phrase_id": pack_pair_obj.phrase_id,
            "text": pack_pair_obj.text,
            "file_A": mapping["file_A"],
            "file_B": mapping["file_B"],
            "slot_A": mapping["slot_A"],
            "slot_B": mapping["slot_B"],
            "mode_A": mode_a,
            "mode_B": mode_b,
            "mode_A_label": mode_label(mode_a),
            "mode_B_label": mode_label(mode_b),
            "pair_valid": _flag(entry.get("pair_valid", True)),
            "pair_invalid_reason": entry.get("pair_invalid_reason") or "",
            "winner": winner or "",
            "is_tie": _flag(winner == "tie"),
            "is_cannot": _flag(winner == "cannot"),
            "user_preference": preference,
            "confidence": entry.get("confidence") or "",
            "comment": entry.get("comment") or "",
            "completed_at": entry.get("completed_at") or "",
        }
        for variant in ("A", "B"):
            for criterion in CRITERIA:
                value = entry[variant].get(criterion)
                row[f"{criterion}_{variant}"] = "" if value is None else int(value)
        rows.append(row)
    return rows


def _mean(values: list[int]) -> float | None:
    return round(statistics.fmean(values), 2) if values else None


def _fmt(value: float | None) -> str:
    return "нет оценок" if value is None else f"{value:.2f}"


def _mode_scores(decoded: list[dict]) -> dict[str, dict[str, list[int]]]:
    modes = sorted(
        {row["mode_A_label"] for row in decoded}
        | {row["mode_B_label"] for row in decoded}
    )
    scores: dict[str, dict[str, list[int]]] = {
        mode: {criterion: [] for criterion in CRITERIA} for mode in modes
    }
    for row in decoded:
        for variant in ("A", "B"):
            mode = row[f"mode_{variant}_label"]
            for criterion in CRITERIA:
                raw = row.get(f"{criterion}_{variant}")
                if raw not in ("", None):
                    scores[mode][criterion].append(int(raw))
    return scores


def build_report(
    pack: Pack, session: Session, decoded: list[dict], generated_at: str
) -> str:
    """Markdown report built only from recorded ratings and preferences."""
    pairs_listened = len(decoded)
    provided = session.provided_ratings()
    total_fields = pairs_listened * 2 * len(CRITERIA)

    scores = _mode_scores(decoded)
    modes = list(scores)
    preference_labels = modes + list(FIXED_PREFERENCE_LABELS.values())
    preferences = {label: 0 for label in preference_labels}
    for row in decoded:
        pref = row["user_preference"]
        if pref in preferences:
            preferences[pref] += 1

    means = {
        mode: {c: _mean(values) for c, values in per_mode.items()}
        for mode, per_mode in scores.items()
    }

    defects = []
    invalid_pairs = []
    for row in decoded:
        for variant in ("A", "B"):
            mode = row[f"mode_{variant}_label"]
            for criterion in CRITERIA:
                raw = row.get(f"{criterion}_{variant}")
                if raw not in ("", None) and int(raw) <= 2:
                    defects.append(
                        f"- Пара {row['pair_number']} (id `{row['pair_id']}`): "
                        f"вариант {variant} = {mode}, критерий "
                        f"«{CRITERIA_LABELS_RU[criterion]}» = {int(raw)}."
                    )
        if row["winner"] == "both_unacceptable":
            defects.append(
                f"- Пара {row['pair_number']} (id `{row['pair_id']}`): "
                "оба варианта признаны неприемлемыми."
            )
        if row["winner"] == "cannot":
            defects.append(
                f"- Пара {row['pair_number']} (id `{row['pair_id']}`): "
                "слушатель не смог оценить пару."
            )
        if row["pair_valid"] != "true":
            reason = PAIR_INVALID_LABELS_RU.get(
                row["pair_invalid_reason"], row["pair_invalid_reason"] or "без причины"
            )
            invalid_pairs.append(
                f"- Пара {row['pair_number']} (id `{row['pair_id']}`): "
                f"пара недействительна - {reason}."
            )

    comments = []
    for row in decoded:
        comment = (row.get("comment") or "").strip()
        if comment:
            comments.append(
                f"- Пара {row['pair_number']} (id `{row['pair_id']}`): «{comment}»"
            )

    confidences = [row["confidence"] for row in decoded if row.get("confidence")]
    confidence_text = ", ".join(confidences) if confidences else "не указана"

    lines = [
        "# HUMAN_LISTENING_REPORT",
        "",
        "Отчёт о слепом человеческом прослушивании (сравнение вариантов TTS). "
        "Сформирован автоматически из оценок слушателя; агент не слышал записи "
        "и не добавлял собственных суждений.",
        "",
        f"- Пакет: `{pack.pack_id}`",
        f"- Манифест SHA-256: `{pack.manifest_sha256}`",
        f"- Сессия: `{session.session_id}`",
        f"- Дата отчёта: {generated_at}",
        f"- Прослушано пар: **{pairs_listened}**",
        f"- Заполнено оценок: **{provided} из {total_fields}** "
        f"({len(CRITERIA)} критериев × 2 варианта × {pairs_listened} пар; "
        "пропуски не оценивались)",
        f"- Общих решений: **{sum(1 for r in decoded if r['winner'])} из {pairs_listened}**",
        f"- Уверенность слушателя: {confidence_text}",
        "",
        "## Предпочтения слушателя",
        "",
        "| Итог | Пар |",
        "|---|---|",
    ]
    lines += [f"| {label} | {count} |" for label, count in preferences.items()]
    lines += [
        "",
        "Это субъективное предпочтение слушателя, а не объективная метрика "
        "качества. Ничьи, «не могу оценить» и «оба неприемлемы» не "
        "приравниваются к победе какого-либо варианта.",
        "",
        "## Средние оценки по критериям",
        "",
        "Учитываются только выставленные оценки; пропущенный критерий "
        "исключён из среднего и не считается хорошей оценкой.",
        "",
        "| Критерий | "
        + " | ".join(f"{mode} (оценок)" for mode in modes)
        + " |",
        "|---|" + "---|" * len(modes),
    ]
    for criterion in CRITERIA:
        cells = [
            f"{_fmt(means[mode][criterion])} ({len(scores[mode][criterion])})"
            for mode in modes
        ]
        lines.append(f"| {CRITERIA_LABELS_RU[criterion]} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "## Недействительные пары",
        "",
    ]
    lines += invalid_pairs or ["- Недействительных пар не отмечено."]
    lines += [
        "",
        "## Явные дефекты, отмеченные слушателем",
        "",
    ]
    lines += defects or [
        "- Слушатель не отметил ни одной оценки 2 или ниже, не пометил пары "
        "как «оба неприемлемы» или «не могу оценить». Отсутствие замеченных "
        "дефектов не доказывает их отсутствие."
    ]
    lines += [
        "",
        "## Комментарии слушателя",
        "",
    ]
    lines += comments or ["- Комментариев нет."]
    lines += [
        "",
        "## Ограничения",
        "",
        "- Оценки субъективны: один слушатель, один сеанс.",
        "- Предпочтение слушателя **не является объективной метрикой качества**.",
        f"- {pairs_listened} пар - **предварительная человеческая оценка**, "
        "а не окончательное статистическое доказательство: выборка мала, "
        "доверительные интервалы не строились.",
        "- **Отсутствие замеченных артефактов не доказывает отсутствие дефектов**: "
        "слух устаёт, часть дефектов могла остаться незамеченной.",
        "- Пропущенные критерии не считались положительными: они исключены из "
        "средних (в скобках указано число оценок).",
        "- Порядок пар и назначение A/B были случайными и зафиксированы в сессии; "
        "повторное открытие не перемешивает их заново.",
        "- Плеер не выполнял технический анализ аудио: это результаты "
        "человеческого восприятия, а не измерение SNR/артефактов.",
        "",
        "## Вывод",
        "",
    ]
    preference_text = ", ".join(f"{label} - {count}" for label, count in preferences.items())
    rated = provided > 0
    if rated:
        conclusion = f"По предпочтению слушателя: {preference_text}. "
    else:
        conclusion = (
            "Ни один критерий не был оценён, поэтому о качестве нельзя сказать "
            f"ничего; доступны только предпочтения: {preference_text}. "
        )
    conclusion += (
        "Это предварительная оценка одного слушателя, а не статистически "
        "окончательное доказательство; предпочтение не заменяет объективные "
        "метрики качества."
    )
    lines += [
        conclusion,
        "",
        "---",
        "",
        "_Отчёт сформирован утилитой Auraloom Blind Listening Player._",
        "",
    ]
    return "\n".join(lines)
