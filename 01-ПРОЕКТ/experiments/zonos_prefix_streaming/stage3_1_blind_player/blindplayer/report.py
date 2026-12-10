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
    WINNER_LABELS_RU,
    Session,
)


def decode_rows(pack: Pack, session: Session) -> list[dict]:
    """Join the frozen blind session with the key (post-confirmation only)."""
    rows = []
    for number, pair_id in enumerate(session.pair_ids_in_order(), 1):
        mapping = session.pair_entry(pair_id)
        pack_pair = int(mapping["pack_pair"])
        entry = session.pair_scores(pair_id)
        mode_a = pack.mode_for(pack_pair, mapping["file_A"])
        mode_b = pack.mode_for(pack_pair, mapping["file_B"])
        winner = entry.get("winner")
        if winner == "A":
            preference = MODE_LABELS[mode_a]
        elif winner == "B":
            preference = MODE_LABELS[mode_b]
        elif winner == "tie":
            preference = "Ничья"
        elif winner == "both_unacceptable":
            preference = "Оба неприемлемы"
        else:
            preference = ""
        row = {
            "pair_id": pair_id,
            "session_pair_number": number,
            "pack_pair": pack_pair,
            "file_A": mapping["file_A"],
            "file_B": mapping["file_B"],
            "slot_A": mapping["slot_A"],
            "slot_B": mapping["slot_B"],
            "mode_A": MODE_LABELS[mode_a],
            "mode_B": MODE_LABELS[mode_b],
            "winner": winner or "",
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
    scores: dict[str, dict[str, list[int]]] = {
        mode: {criterion: [] for criterion in CRITERIA} for mode in MODE_LABELS.values()
    }
    for row in decoded:
        for variant in ("A", "B"):
            mode = row[f"mode_{variant}"]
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

    preferences = {"Prefix": 0, "Baseline": 0, "Ничья": 0, "Оба неприемлемы": 0}
    for row in decoded:
        pref = row["user_preference"]
        if pref in preferences:
            preferences[pref] += 1

    scores = _mode_scores(decoded)
    means = {
        mode: {c: _mean(values) for c, values in per_mode.items()}
        for mode, per_mode in scores.items()
    }

    defects = []
    for row in decoded:
        for variant in ("A", "B"):
            mode = row[f"mode_{variant}"]
            for criterion in CRITERIA:
                raw = row.get(f"{criterion}_{variant}")
                if raw not in ("", None) and int(raw) <= 2:
                    defects.append(
                        f"- Пара {row['session_pair_number']} (id `{row['pair_id']}`): "
                        f"вариант {variant} = {mode}, критерий "
                        f"«{CRITERIA_LABELS_RU[criterion]}» = {int(raw)}."
                    )
        if row["winner"] == "both_unacceptable":
            defects.append(
                f"- Пара {row['session_pair_number']} (id `{row['pair_id']}`): "
                "оба варианта признаны неприемлемыми."
            )

    comments = []
    for row in decoded:
        comment = (row.get("comment") or "").strip()
        if comment:
            comments.append(f"- Пара {row['session_pair_number']} (id `{row['pair_id']}`): «{comment}»")

    confidences = [row["confidence"] for row in decoded if row.get("confidence")]
    confidence_text = ", ".join(confidences) if confidences else "не указана"

    lines = [
        "# HUMAN_LISTENING_REPORT",
        "",
        "Отчёт о слепом человеческом прослушивании Stage 3.1 "
        "(Prefix Streaming против Baseline). Сформирован автоматически из "
        "оценок слушателя; агент не слышал записи и не добавлял собственных "
        "суждений.",
        "",
        f"- Пакет: `{pack.pack_id}`",
        f"- Манифест SHA-256: `{pack.manifest_sha256}`",
        f"- Сессия: `{session.session_id}`",
        f"- Дата отчёта: {generated_at}",
        f"- Прослушано пар: **{pairs_listened} из 12**",
        f"- Заполнено оценок: **{provided} из {total_fields}** "
        "(5 критериев × 2 варианта × 12 пар; пропуски не оценивались)",
        f"- Общих решений: **{sum(1 for r in decoded if r['winner'])} из 12**",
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
        "качества. Ничьи и «оба неприемлемы» не приравниваются к победе "
        "какого-либо варианта.",
        "",
        "## Средние оценки по критериям",
        "",
        "Учитываются только выставленные оценки; пропущенный критерий "
        "исключён из среднего и не считается хорошей оценкой.",
        "",
        "| Критерий | Prefix (оценок) | Baseline (оценок) |",
        "|---|---|---|",
    ]
    for criterion in CRITERIA:
        prefix_values = scores["Prefix"][criterion]
        baseline_values = scores["Baseline"][criterion]
        lines.append(
            f"| {CRITERIA_LABELS_RU[criterion]} | "
            f"{_fmt(means['Prefix'][criterion])} ({len(prefix_values)}) | "
            f"{_fmt(means['Baseline'][criterion])} ({len(baseline_values)}) |"
        )
    lines += [
        "",
        "## Явные дефекты, отмеченные слушателем",
        "",
    ]
    lines += defects or [
        "- Слушатель не отметил ни одной оценки 2 или ниже и не пометил пары "
        "как «оба неприемлемы». Отсутствие замеченных дефектов не доказывает "
        "их отсутствие."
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
        "- Оценки субъективны: один слушатель, 12 пар, один сеанс.",
        "- Предпочтение слушателя **не является объективной метрикой качества**.",
        "- 12 пар - **предварительная человеческая оценка**, а не окончательное "
        "статистическое доказательство: выборка мала, доверительные интервалы не "
        "строились.",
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
    rated = provided > 0
    if rated:
        conclusion = (
            f"По предпочтению слушателя: Prefix - {preferences['Prefix']} из 12, "
            f"Baseline - {preferences['Baseline']} из 12, ничья - "
            f"{preferences['Ничья']}, оба неприемлемы - "
            f"{preferences['Оба неприемлемы']}. "
        )
    else:
        conclusion = (
            "Ни один критерий не был оценён, поэтому о качестве нельзя сказать "
            "ничего; доступны только предпочтения: "
            f"Prefix - {preferences['Prefix']}, Baseline - {preferences['Baseline']}, "
            f"ничья - {preferences['Ничья']}, оба неприемлемы - "
            f"{preferences['Оба неприемлемы']}. "
        )
    conclusion += (
        "Это предварительная оценка одного слушателя на 12 парах, а не "
        "статистически окончательное доказательство; предпочтение не заменяет "
        "объективные метрики качества."
    )
    lines += [conclusion, "", "---", "",
              "_Отчёт сформирован утилитой Auraloom Blind Listening Player._", ""]
    return "\n".join(lines)
