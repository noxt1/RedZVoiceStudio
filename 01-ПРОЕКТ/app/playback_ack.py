"""ACK-РєРѕРЅС‚СЂР°РєС‚ РІРѕСЃРїСЂРѕРёР·РІРµРґРµРЅРёСЏ (Stage 3, M1).

Р•РґРёРЅСЃС‚РІРµРЅРЅС‹Р№ РёСЃС‚РѕС‡РЅРёРє ``played_ms``/``buffered_ms`` - ``SinkLedger``
(``app/playback_metrics.py``), РєРѕС‚РѕСЂС‹Р№ РЅР°РїРѕР»РЅСЏРµС‚СЃСЏ Р°СѓРґРёРѕ-РєРѕР»Р±СЌРєРѕРј СѓСЃС‚СЂРѕР№СЃС‚РІР°.
Р­С‚РѕС‚ РјРѕРґСѓР»СЊ РќР• СЃС‡РёС‚Р°РµС‚ СЃСЌРјРїР»С‹ Рё РЅРµ СЂРµС€Р°РµС‚, С‡С‚Рѕ РёРіСЂР°С‚СЊ: РѕРЅ С‚РѕР»СЊРєРѕ РїСЂРµРІСЂР°С‰Р°РµС‚
РїРѕРґС‚РІРµСЂР¶РґС‘РЅРЅС‹Рµ Р·Р°РїРёСЃРё ledger РІ Р°РґРґРёС‚РёРІРЅС‹Рµ ACK-СЃРѕР±С‹С‚РёСЏ РґР»СЏ РґРІРёР¶РєР°.

РўСЂРё СЃРѕР±С‹С‚РёСЏ (Рё С‚РѕР»СЊРєРѕ РѕРЅРё):

* ``registered`` - Р·Р°РїСЂРѕСЃ РёР·РІРµСЃС‚РµРЅ sink'Сѓ, РЅРѕ PCM РµС‰С‘ РЅРµ РІ Р°СѓРґРёРѕ-Р±СѓС„РµСЂРµ;
* ``buffered``   - PCM РїСЂРёРЅСЏС‚ sink'РѕРј Рё СѓС‡С‚С‘РЅ РІ РµРіРѕ Р±СѓС„РµСЂРµ, РЅРѕ РЅРµ СЃС‹РіСЂР°РЅ;
  ``frames`` - РўР•РљРЈР©РР™ РѕСЃС‚Р°С‚РѕРє Р±СѓС„РµСЂР° (gauge), Р° РЅРµ РЅР°РєРѕРїР»РµРЅРЅРѕРµ;
* ``consumed``   - device callback СЂРµР°Р»СЊРЅРѕ Р·Р°Р±СЂР°Р» РєР°РґСЂС‹; ``frames`` -
  РЅР°РєРѕРїР»РµРЅРЅРѕРµ С‡РёСЃР»Рѕ Р·Р°Р±СЂР°РЅРЅС‹С… РєР°РґСЂРѕРІ Р’ РџР Р•Р”Р•Р›РђРҐ СЌРїРѕС…Рё. Р”РёР°РїР°Р·РѕРЅ РєР°РґСЂРѕРІ
  РѕРґРЅРѕР·РЅР°С‡РµРЅ: ``(РїСЂРµРґС‹РґСѓС‰РµРµ Р·РЅР°С‡РµРЅРёРµ С‚РѕР№ Р¶Рµ СЌРїРѕС…Рё, frames]``.

РўРѕР»СЊРєРѕ ``consumed`` РјРѕР¶РµС‚ СѓРІРµР»РёС‡РёРІР°С‚СЊ ``played_ms``. Push/accepted/buffered
ACK РЅРёРєРѕРіРґР° РЅРµ РѕР·РЅР°С‡Р°СЋС‚ РІРѕСЃРїСЂРѕРёР·РІРµРґРµРЅРёРµ.

РџСЂР°РІРёР»Р° РїРѕСЂСЏРґРєР° Рё РёРґРµРјРїРѕС‚РµРЅС‚РЅРѕСЃС‚Рё:
  * ``seq`` - РЅРѕРјРµСЂ ACK, РјРѕРЅРѕС‚РѕРЅРЅС‹Р№ РЅР° (Р·Р°РїСѓСЃРє РѕС‚РїСЂР°РІРёС‚РµР»СЏ, sink), РЅРёРєРѕРіРґР°
    РЅРµ РїРµСЂРµРёСЃРїРѕР»СЊР·СѓРµС‚СЃСЏ; РїРѕ РЅРµРјСѓ РїРѕР»СѓС‡Р°С‚РµР»СЊ РѕС‚Р±СЂР°СЃС‹РІР°РµС‚ РґСѓР±Р»РёРєР°С‚С‹ Рё
    РѕРїРѕР·РґР°РІС€РёРµ СЃРѕР±С‹С‚РёСЏ;
  * ``epoch`` - СЌРїРѕС…Р° РІС‹С…РѕРґРЅРѕРіРѕ РїРѕС‚РѕРєР° sink: СЂР°СЃС‚С‘С‚ РїСЂРё РїРµСЂРµРѕС‚РєСЂС‹С‚РёРё/СЃРјРµРЅРµ
    С‡Р°СЃС‚РѕС‚С‹ РїРѕС‚РѕРєР°. РЎРѕР±С‹С‚РёРµ СЃС‚Р°СЂРѕР№ СЌРїРѕС…Рё РЅРµ РјРµРЅСЏРµС‚ СЃРѕСЃС‚РѕСЏРЅРёРµ РЅРѕРІРѕР№;
  * СЂР°Р·РЅС‹Рµ sink'Рё РЅРµ СЃРјРµС€РёРІР°СЋС‚СЃСЏ: Сѓ РєР°Р¶РґРѕРіРѕ СЃРІРѕР№ С‚СЂРµРєРµСЂ Рё СЃРІРѕСЏ РЅСѓРјРµСЂР°С†РёСЏ;
  * С‚РµСЂРјРёРЅР°Р»СЊРЅРѕРµ СЃРѕСЃС‚РѕСЏРЅРёРµ Р·Р°РїРёСЃРё В«Р·Р°РїРµС‡Р°С‚С‹РІР°РµС‚В» СЌРїРѕС…Сѓ Р·Р°РїСЂРѕСЃР°: РїРѕР·РґРЅРёРµ
    РЅР°Р±Р»СЋРґРµРЅРёСЏ РЅРµ РїРѕСЂРѕР¶РґР°СЋС‚ СЃРѕР±С‹С‚РёР№, РїРѕРєР° ledger РЅРµ РѕС‚РєСЂРѕРµС‚ РЅРѕРІС‹Р№
    Р¶РёР·РЅРµРЅРЅС‹Р№ С†РёРєР» С‚РѕРіРѕ Р¶Рµ request_id.

РџРѕС‚РµСЂСЏ ACK - СЌС‚Рѕ РЅРµ РїРѕС‚РµСЂСЏ Р°СѓРґРёРѕ: ledger РѕСЃС‚Р°С‘С‚СЃСЏ Р°РІС‚РѕСЂРёС‚РµС‚РЅС‹Рј, ACK Р»РёС€СЊ
С‚РµР»РµРјРµС‚СЂРёСЏ РґР»СЏ credit/metrics Р±СѓРґСѓС‰РµРіРѕ РїР»Р°РЅРёСЂРѕРІС‰РёРєР°.
"""

from __future__ import annotations

import time
from collections import OrderedDict

REGISTERED = "registered"
BUFFERED = "buffered"
CONSUMED = "consumed"
ACK_KINDS = (REGISTERED, BUFFERED, CONSUMED)

# РџРѕР»СЏ СЃРѕР±С‹С‚РёСЏ, РЅРµ СЃС‡РёС‚Р°СЏ С‚СЂР°РЅСЃРїРѕСЂС‚РЅРѕРіРѕ РєРѕРЅРІРµСЂС‚Р° {"cmd": "ack"}.
ACK_FIELDS = ("request_id", "epoch", "sink_id", "seq", "kind", "frames",
              "sample_rate", "timestamp")
# F-1: РѕС‚РґРµР»СЊРЅС‹Рµ РјРµС‚РєРё РІСЂРµРјРµРЅРё. ``timestamp`` СЃРѕС…СЂР°РЅС‘РЅ РґР»СЏ СЃС‚Р°СЂС‹С… С‡РёС‚Р°С‚РµР»РµР№ Рё
# СЂР°РІРµРЅ ``ack_emit_ts``; ``event_ts`` - РІСЂРµРјСЏ С„Р°РєС‚Р° РІ ledger (РґСЂСѓРіРѕРµ СЃРѕР±С‹С‚РёРµ,
# РЅРёРєРѕРіРґР° РЅРµ РїРѕРґРјРµРЅСЏРµС‚СЃСЏ РІСЂРµРјРµРЅРµРј РѕС‚РїСЂР°РІРєРё). ``callback_ts``/``last_take_ts`` -
# РїРµСЂРІС‹Р№ Рё РїРѕСЃР»РµРґРЅРёР№ Р·Р°Р±РѕСЂ РєР°РґСЂРѕРІ СѓСЃС‚СЂРѕР№СЃС‚РІРѕРј (С‚Рѕ, С‡С‚Рѕ РїСЂРµРґР»РѕР¶РµРЅРѕ РІ M1 В§2.3).
ACK_TIMESTAMP_FIELDS = ("event_ts", "ack_emit_ts", "callback_ts",
                        "last_take_ts")
# ``ack_receive_ts`` СЃСѓС‰РµСЃС‚РІСѓРµС‚ С‚РѕР»СЊРєРѕ РЅР° РїСЂРёС‘РјРЅРёРєРµ (РґРІРёР¶РѕРє) Рё РїРѕ РїСЂРѕРІРѕРґСѓ
# РЅРµ РїРµСЂРµРґР°С‘С‚СЃСЏ: СЌС‚Рѕ РІСЂРµРјСЏ РїРѕР»СѓС‡РµРЅРёСЏ, Р° РЅРµ РѕС‚РїСЂР°РІРєРё.

ACTIVE = "active"

# РџСЂРµРґРµР»С‹ СЂРµРµСЃС‚СЂР° РєСѓСЂСЃРѕСЂРѕРІ (F-2). РЎРѕРіР»Р°СЃРѕРІР°РЅС‹ СЃ SinkLedger: С‚Р°Рј С…СЂР°РЅРёС‚СЃСЏ РґРѕ
# MAX_TERMINAL_RECORDS = 256 С‚РµСЂРјРёРЅР°Р»СЊРЅС‹С… Р·Р°РїРёСЃРµР№ РЅР° sink, РїРѕСЌС‚РѕРјСѓ С‚СЂРµРєРµСЂ
# РѕР±СЏР·Р°РЅ РїРѕРјРЅРёС‚СЊ РЅРµ РјРµРЅСЊС€Рµ, РёРЅР°С‡Рµ РІС‹С‚РµСЃРЅРµРЅРЅР°СЏ, РЅРѕ Р¶РёРІР°СЏ РІ ledger Р·Р°РїРёСЃСЊ
# СЂРµРіРёСЃС‚СЂРёСЂСѓРµС‚СЃСЏ Р·Р°РЅРѕРІРѕ Р±РµСЃРєРѕРЅРµС‡РЅРѕ.
MAX_CURSORS = 256
# РџР°РјСЏС‚СЊ Рѕ Р·Р°РІРµСЂС€С‘РЅРЅС‹С… Р¶РёР·РЅРµРЅРЅС‹С… С†РёРєР»Р°С… РїРѕСЃР»Рµ РІС‹С‚РµСЃРЅРµРЅРёСЏ РєСѓСЂСЃРѕСЂР°: РЅРµ РґР°С‘С‚
# РїРѕРІС‚РѕСЂРЅРѕР№ СЂРµРіРёСЃС‚СЂР°С†РёРё. 4x РѕС‚ Р»РёРјРёС‚Р° ledger - Р·Р°РїР°СЃ РЅР° СЃРјРµРЅСѓ Р¶РёР·РЅРµРЅРЅС‹С… С†РёРєР»РѕРІ.
MAX_SEEN = 1024


def _as_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def validate_ack(msg) -> tuple[bool, str]:
    """РџСЂРѕРІРµСЂРёС‚СЊ С„РѕСЂРјСѓ ACK-СЃРѕРѕР±С‰РµРЅРёСЏ. Р’РѕР·РІСЂР°С‰Р°РµС‚ ``(ok, reason)``.

    РџСЂРѕРІРµСЂСЏСЋС‚СЃСЏ С‚РѕР»СЊРєРѕ С‚РёРїС‹ Рё РґРёР°РїР°Р·РѕРЅС‹: СЃРµРјР°РЅС‚РёРєР° (РїРѕСЂСЏРґРѕРє, СЌРїРѕС…Рё)
    РїСЂРѕРІРµСЂСЏРµС‚СЃСЏ РїРѕР»СѓС‡Р°С‚РµР»РµРј.
    """
    if not isinstance(msg, dict):
        return False, "not_a_dict"
    if msg.get("cmd") not in (None, "ack"):
        return False, "not_ack"
    request_id = msg.get("request_id")
    if not isinstance(request_id, str) or not request_id:
        return False, "request_id"
    sink_id = msg.get("sink_id")
    if not isinstance(sink_id, str) or not sink_id:
        return False, "sink_id"
    kind = msg.get("kind")
    if kind not in ACK_KINDS:
        return False, "kind"
    for field in ("epoch", "seq", "frames", "sample_rate"):
        value = msg.get(field)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            return False, field
    if _as_int(msg.get("epoch")) < 1 or _as_int(msg.get("seq")) < 1:
        return False, "counter"
    if kind == CONSUMED and _as_int(msg.get("frames")) <= 0:
        return False, "frames"
    ts = msg.get("timestamp")
    if (not isinstance(ts, (int, float)) or isinstance(ts, bool)
            or float(ts) < 0.0):
        return False, "timestamp"
    # F-1: новые метки необязательны (старый отправитель их не шлёт), но
    # если пришли - проверяются как числа.
    for field in ACK_TIMESTAMP_FIELDS:
        value = msg.get(field)
        if value is None:
            continue
        if (not isinstance(value, (int, float)) or isinstance(value, bool)
                or float(value) < 0.0):
            return False, field
    return True, ""


class _Cursor:
    """РЎРѕСЃС‚РѕСЏРЅРёРµ ACK РїРѕ РѕРґРЅРѕР№ РїР°СЂРµ (sink, request_id)."""

    __slots__ = ("request_id", "epoch", "acked_consumed", "acked_buffered",
                 "pending_registered", "pending_consumed", "pending_buffered",
                 "pending_consumed_ts", "pending_callback_ts",
                 "pending_last_take_ts", "pending_buffered_ts",
                 "baseline", "observed_total", "last_rate", "sealed",
                 "created_ts", "terminal")

    def __init__(self, request_id: str, epoch: int, baseline: int,
                 created_ts: float) -> None:
        self.request_id = request_id
        self.epoch = int(epoch)
        self.acked_consumed = 0
        self.acked_buffered = -1
        self.pending_registered = True
        self.pending_consumed = None
        self.pending_buffered = None
        self.pending_consumed_ts = None
        self.pending_callback_ts = None
        self.pending_last_take_ts = None
        self.pending_buffered_ts = None
        self.baseline = int(baseline)
        self.observed_total = int(baseline)
        self.last_rate = 0
        self.sealed = False
        self.created_ts = float(created_ts)
        self.terminal = False

    def begin(self, epoch: int) -> None:
        """РќРѕРІР°СЏ СЌРїРѕС…Р°/Р¶РёР·РЅРµРЅРЅС‹Р№ С†РёРєР»: РѕС‚СЃС‡С‘С‚ СЃ РїРѕСЃР»РµРґРЅРµРіРѕ РЅР°Р±Р»СЋРґС‘РЅРЅРѕРіРѕ.

        ``observed_total`` - РјР°РєСЃРёРјСѓРј consumed, РєРѕС‚РѕСЂС‹Р№ СѓР¶Рµ Р±С‹Р» РІРёРґРµРЅ РІ
        РїСЂРѕС€Р»РѕР№ СЌРїРѕС…Рµ: РІСЃС‘ СЃРІРµСЂС… РЅРµРіРѕ РѕС‚РЅРѕСЃРёС‚СЃСЏ Рє РЅРѕРІРѕР№. РўРµРєСѓС‰РёР№ СЃРЅРёРјРѕРє
        РјРѕР¶РµС‚ СѓР¶Рµ СЃРѕРґРµСЂР¶Р°С‚СЊ РЅРѕРІС‹Рµ РєР°РґСЂС‹, РїРѕСЌС‚РѕРјСѓ Р±СЂР°С‚СЊ РµРіРѕ С†РµР»РёРєРѕРј РЅРµР»СЊР·СЏ.
        """
        self.epoch = int(epoch)
        self.baseline = int(self.observed_total)
        self.acked_consumed = 0
        self.acked_buffered = -1
        self.pending_registered = True
        self.pending_consumed = None
        self.pending_buffered = None
        self.pending_consumed_ts = None
        self.pending_callback_ts = None
        self.pending_last_take_ts = None
        self.pending_buffered_ts = None
        self.sealed = False
        self.terminal = False

    def pending(self) -> int:
        return (int(bool(self.pending_registered))
                + int(self.pending_buffered is not None)
                + int(self.pending_consumed is not None))


class AckTracker:
    """РћРґРёРЅ Р»РѕРіРёС‡РµСЃРєРёР№ sink: ledger-Р·Р°РїРёСЃРё -> СѓРїРѕСЂСЏРґРѕС‡РµРЅРЅС‹Рµ ACK-СЃРѕР±С‹С‚РёСЏ.

    РџРѕС‚РѕРєРѕР±РµР·РѕРїР°СЃРЅРѕСЃС‚СЊ РЅРµ РЅСѓР¶РЅР°: Рё ``observe``, Рё ``flush`` РІС‹Р·С‹РІР°СЋС‚СЃСЏ РёР·
    GUI-РїРѕС‚РѕРєР° (``LiveEngine._poll``), РЅРёРєРѕРіРґР° РёР· Р°СѓРґРёРѕ-РєРѕР»Р±СЌРєР°. РџР°РјСЏС‚СЊ
    РѕРіСЂР°РЅРёС‡РµРЅР° С‡РёСЃР»РѕРј РєСѓСЂСЃРѕСЂРѕРІ Рё РѕРґРЅРёРј РѕС‚Р»РѕР¶РµРЅРЅС‹Рј СЃРѕР±С‹С‚РёРµРј РЅР° РєСѓСЂСЃРѕСЂ.
    """

    def __init__(self, sink_id: str, clock=time.monotonic,
                 max_cursors: int = MAX_CURSORS,
                 max_seen: int = MAX_SEEN) -> None:
        self.sink_id = str(sink_id)
        self._clock = clock
        self._max_cursors = max(1, int(max_cursors))
        self._max_seen = max(1, int(max_seen))
        self._rate = 0
        # Р­РїРѕС…Р° sink'Р°: РѕР±С‰Р°СЏ РґР»СЏ РІСЃРµС… Р·Р°РїСЂРѕСЃРѕРІ РЅР° СЌС‚РѕРј С„РёР·РёС‡РµСЃРєРѕРј РїРѕС‚РѕРєРµ.
        # РќРёРєРѕРіРґР° РЅРµ РїРµСЂРµРёСЃРїРѕР»СЊР·СѓРµС‚СЃСЏ Рё РЅРµ СЃР±СЂР°СЃС‹РІР°РµС‚СЃСЏ.
        self._epoch = 1
        # РќРѕРјРµСЂ ACK: РѕР±С‰РёР№ РЅР° (Р·Р°РїСѓСЃРє РѕС‚РїСЂР°РІРёС‚РµР»СЏ, sink), РЅРёРєРѕРіРґР° РЅРµ
        # СЃР±СЂР°СЃС‹РІР°РµС‚СЃСЏ - РЅРё РїСЂРё reopen, РЅРё РїСЂРё СЂРµСЃС‚Р°СЂС‚Рµ РґРІРёР¶РєР°.
        self._seq = 0
        self._cursors: "OrderedDict[str, _Cursor]" = OrderedDict()
        # РџР°РјСЏС‚СЊ Рѕ РІС‹С‚РµСЃРЅРµРЅРЅС‹С… Р·Р°РІРµСЂС€С‘РЅРЅС‹С… Р¶РёР·РЅРµРЅРЅС‹С… С†РёРєР»Р°С…:
        # request_id -> (created_ts, observed_total). РќРµ РґР°С‘С‚ СЂРµРіРёСЃС‚СЂРёСЂРѕРІР°С‚СЊ
        # Р·Р°РЅРѕРІРѕ Р·Р°РїРёСЃСЊ, РєРѕС‚РѕСЂР°СЏ РµС‰С‘ Р»РµР¶РёС‚ РІ SinkLedger.
        self._seen: "OrderedDict[str, tuple[float, int]]" = OrderedDict()
        self._rr = 0
        self.dropped = 0
        self.overflow = 0
        self.deferred = 0
        self.re_registered = 0
        self.released = 0
        self.violations = 0

    # ---------- СЃР»СѓР¶РµР±РЅРѕРµ ----------
    @property
    def epoch(self) -> int:
        return self._epoch

    @property
    def seq(self) -> int:
        return self._seq

    def _event(self, cursor: _Cursor, kind: str, frames: int,
               sample_rate: int, event_ts=None, callback_ts=None,
               last_take_ts=None) -> dict:
        emit_ts = float(self._clock())
        self._seq += 1
        event = {
            "cmd": "ack",
            "request_id": cursor.request_id,
            "epoch": int(cursor.epoch),
            "sink_id": self.sink_id,
            "seq": int(self._seq),
            "kind": kind,
            "frames": int(frames),
            "sample_rate": int(sample_rate),
            # РЎРѕРІРјРµСЃС‚РёРјРѕСЃС‚СЊ: СЃС‚Р°СЂС‹Рµ С‡РёС‚Р°С‚РµР»Рё Р·РЅР°СЋС‚ С‚РѕР»СЊРєРѕ ``timestamp``.
            # Р­С‚Рѕ Р’Р Р•РњРЇ РћРўРџР РђР’РљР, Р° РЅРµ РІСЂРµРјСЏ РІРѕСЃРїСЂРѕРёР·РІРµРґРµРЅРёСЏ (F-1).
            "timestamp": round(emit_ts, 6),
            "ack_emit_ts": round(emit_ts, 6),
        }
        # Р’СЂРµРјРµРЅР° С„Р°РєС‚РѕРІ Р±РµСЂСѓС‚СЃСЏ РёР· ledger Рё РЅРёРєРѕРіРґР° РЅРµ РїРѕРґРјРµРЅСЏСЋС‚СЃСЏ РІСЂРµРјРµРЅРµРј
        # РѕС‚РїСЂР°РІРєРё; РµСЃР»Рё С„Р°РєС‚ РЅРµРёР·РІРµСЃС‚РµРЅ, РїРѕР»Рµ РїСЂРѕСЃС‚Рѕ РѕС‚СЃСѓС‚СЃС‚РІСѓРµС‚.
        if event_ts is not None:
            event["event_ts"] = round(float(event_ts), 6)
        if callback_ts is not None:
            event["callback_ts"] = round(float(callback_ts), 6)
        if last_take_ts is not None:
            event["last_take_ts"] = round(float(last_take_ts), 6)
        return event

    def _remember(self, cursor: _Cursor) -> None:
        """Р—Р°РїРѕРјРЅРёС‚СЊ Р·Р°РІРµСЂС€С‘РЅРЅС‹Р№ С†РёРєР» РїРµСЂРµРґ РІС‹С‚РµСЃРЅРµРЅРёРµРј (F-2)."""
        self._seen[cursor.request_id] = (cursor.created_ts,
                                         int(cursor.observed_total))
        self._seen.move_to_end(cursor.request_id)
        while len(self._seen) > self._max_seen:
            self._seen.popitem(last=False)

    def _make_room(self) -> bool:
        """Р•СЃС‚СЊ Р»Рё РјРµСЃС‚Рѕ РґР»СЏ РЅРѕРІРѕРіРѕ РєСѓСЂСЃРѕСЂР° (F-2).

        РџСЂР°РІРёР»Р° Р¶РёР·РЅРµРЅРЅРѕРіРѕ С†РёРєР»Р°:
          * Р°РєС‚РёРІРЅС‹Р№ РєСѓСЂСЃРѕСЂ РќРРљРћР“Р”Рђ РЅРµ РІС‹С‚РµСЃРЅСЏРµС‚СЃСЏ;
          * РїСЂРё РїСЂРµРґРµР»Рµ РІС‹С‚РµСЃРЅСЏРµС‚СЃСЏ СЃР°РјС‹Р№ СЃС‚Р°СЂС‹Р№ Р·Р°РІРµСЂС€С‘РЅРЅС‹Р№ (sealed) Рё
            Р·Р°РїРѕРјРёРЅР°РµС‚СЃСЏ РІ ``_seen``, С‡С‚РѕР±С‹ РЅРµ СЂРµРіРёСЃС‚СЂРёСЂРѕРІР°С‚СЊСЃСЏ Р·Р°РЅРѕРІРѕ;
          * РµСЃР»Рё РІСЃРµ РєСѓСЂСЃРѕСЂС‹ Р°РєС‚РёРІРЅС‹ - СЏРІРЅС‹Р№ РѕС‚РєР°Р· (``overflow``), Р° РЅРµ
            Р±РµСЃРєРѕРЅРµС‡РЅР°СЏ РїРµСЂРµСЂРµРіРёСЃС‚СЂР°С†РёСЏ Рё РЅРµ СЂРѕСЃС‚ РїР°РјСЏС‚Рё.
        """
        if len(self._cursors) < self._max_cursors:
            return True
        for key, cur in list(self._cursors.items()):
            # Вытеснять можно только завершённый И уже отправленный курсор:
            # иначе его pending-события (registered/consumed) потерялись бы.
            if cur.sealed and cur.pending() == 0:
                self._cursors.pop(key)
                self._remember(cur)
                self.released += 1
                return True
        if any(cur.sealed for cur in self._cursors.values()):
            # Завершённые ждут отправки: повторим на следующем опросе.
            self.deferred += 1
            return False
        self.overflow += 1
        return False

    # ---------- РІС…РѕРґ ----------
    def note_sink_rate(self, sample_rate: int) -> None:
        """Р—Р°С„РёРєСЃРёСЂРѕРІР°С‚СЊ С‡Р°СЃС‚РѕС‚Сѓ/РїРµСЂРµРѕС‚РєСЂС‹С‚РёРµ РІС‹С…РѕРґРЅРѕРіРѕ РїРѕС‚РѕРєР° sink'Р°.

        РЎРјРµРЅР° С‡Р°СЃС‚РѕС‚С‹ РѕР·РЅР°С‡Р°РµС‚ РЅРѕРІС‹Р№ РїРѕС‚РѕРє: СЌРїРѕС…Р° СЂР°СЃС‚С‘С‚. РљСѓСЂСЃРѕСЂС‹ РїРѕР»СѓС‡Р°С‚
        РЅРѕРІСѓСЋ СЌРїРѕС…Сѓ РїСЂРё СЃР»РµРґСѓСЋС‰РµРј РЅР°Р±Р»СЋРґРµРЅРёРё Р·Р°РїРёСЃРё.
        """
        rate = _as_int(sample_rate)
        if rate <= 0:
            return
        if self._rate == 0:
            # РџРµСЂРІР°СЏ РёР·РІРµСЃС‚РЅР°СЏ С‡Р°СЃС‚РѕС‚Р° - РЅРµ РїРµСЂРµРѕС‚РєСЂС‹С‚РёРµ.
            self._rate = rate
            return
        if rate == self._rate:
            return
        self._rate = rate
        self._epoch += 1

    def observe(self, record: dict) -> None:
        """Р Р°Р·РѕР±СЂР°С‚СЊ РѕРґРёРЅ СЃРЅРёРјРѕРє Р·Р°РїРёСЃРё ledger Рё РѕС‚Р»РѕР¶РёС‚СЊ СЃРѕР±С‹С‚РёСЏ.

        ``record`` - СЃР»РѕРІР°СЂСЊ ``_Request.as_dict`` (Р±РµР· PCM Рё С‚РµРєСЃС‚РѕРІ).
        """
        if not isinstance(record, dict):
            return
        request_id = str(record.get("request_id") or "")
        if not request_id:
            return
        record_rate = _as_int(record.get("sample_rate"))
        consumed = max(0, _as_int(record.get("total_samples_consumed")))
        buffered = max(0, _as_int(record.get("buffered_samples")))
        state = str(record.get("terminal_state") or ACTIVE)
        created = float(record.get("created_ts") or 0.0)

        started = record.get("playback_started_ts")
        last_take = record.get("last_consumed_ts")
        updated = record.get("last_update_ts") or created

        cur = self._cursors.get(request_id)
        if cur is None:
            seen = self._seen.get(request_id)
            baseline = 0
            new_lifecycle = False
            if seen is not None:
                seen_created, seen_total = seen
                if created < seen_created:
                    # created_ts СѓС€С‘Р» РЅР°Р·Р°Рґ (СЃР±СЂРѕСЃ С‡Р°СЃРѕРІ/С‡СѓР¶РѕР№ РїСЂРѕС†РµСЃСЃ):
                    # СЃС‚Р°СЂРѕР№ Р·Р°РїРёСЃРё РЅРµ РґРѕРІРµСЂСЏРµРј, РЅР°С‡РёРЅР°РµРј Р·Р°РЅРѕРІРѕ.
                    self._seen.pop(request_id, None)
                elif (created == seen_created and state != ACTIVE
                        and consumed <= seen_total):
                    # РўР° Р¶Рµ С‚РµСЂРјРёРЅР°Р»СЊРЅР°СЏ Р·Р°РїРёСЃСЊ, СѓР¶Рµ РѕС‚РґР°РЅРЅР°СЏ Рё РІС‹С‚РµСЃРЅРµРЅРЅР°СЏ:
                    # РїРѕРІС‚РѕСЂРЅРѕР№ СЂРµРіРёСЃС‚СЂР°С†РёРё РќР•Рў (РёРЅР°С‡Рµ - РІРµС‡РЅС‹Р№ churn F-2).
                    return
                else:
                    # РџСЂРѕРґРѕР»Р¶РµРЅРёРµ РёР»Рё РЅРѕРІС‹Р№ Р¶РёР·РЅРµРЅРЅС‹Р№ С†РёРєР» РїРѕРґ С‚РµРј Р¶Рµ id:
                    # СЃС‡С‘С‚С‡РёРєРё ledger РЅР°РєРѕРїРёС‚РµР»СЊРЅС‹Рµ, РѕС‚СЃС‡С‘С‚ РѕС‚ РїРѕСЃР»РµРґРЅРµРіРѕ
                    # РЅР°Р±Р»СЋРґС‘РЅРЅРѕРіРѕ; registered-Р±Р°СЂСЊРµСЂ РёР·РІРµСЃС‚РёС‚ РїРѕР»СѓС‡Р°С‚РµР»СЏ.
                    baseline = seen_total
                    new_lifecycle = created > seen_created
                    self._seen.pop(request_id, None)
                    if new_lifecycle:
                        self.re_registered += 1
            if not self._make_room():
                # Р РµРµСЃС‚СЂ РїРѕР»РѕРЅ Р°РєС‚РёРІРЅС‹РјРё РєСѓСЂСЃРѕСЂР°РјРё: СЏРІРЅС‹Р№ РѕС‚РєР°Р·, Р·Р°РїРёСЃСЊ
                # Р±СѓРґРµС‚ РїРѕРІС‚РѕСЂРµРЅР° РЅР° СЃР»РµРґСѓСЋС‰РµРј РѕРїСЂРѕСЃРµ Р±РµР· СЂРѕСЃС‚Р° РїР°РјСЏС‚Рё.
                return
            cur = _Cursor(request_id, self._epoch, baseline, created)
            self._cursors[request_id] = cur
        elif cur.epoch != self._epoch:
            # Sink РїРµСЂРµРѕС‚РєСЂС‹Р»СЃСЏ: СЃС‚Р°СЂС‹Рµ Р·РЅР°С‡РµРЅРёСЏ Р±РѕР»СЊС€Рµ РЅРµ РїСЂРѕРґРѕР»Р¶Р°РµРј.
            cur.begin(self._epoch)
        else:
            # РќРѕРІС‹Р№ Р¶РёР·РЅРµРЅРЅС‹Р№ С†РёРєР» РїРѕРґ С‚РµРј Р¶Рµ request_id: ledger
            # РїРµСЂРµРёСЃРїРѕР»СЊР·СѓРµС‚ seq. РЎС‡С‘С‚С‡РёРєРё Р·Р°РїРёСЃРё РЅР°РєРѕРїРёС‚РµР»СЊРЅС‹Рµ, РїРѕСЌС‚РѕРјСѓ
            # РЅРѕРІР°СЏ СЌРїРѕС…Р° РѕС‚СЃС‡РёС‚С‹РІР°РµС‚СЃСЏ РѕС‚ РїРѕСЃР»РµРґРЅРµРіРѕ РЅР°Р±Р»СЋРґС‘РЅРЅРѕРіРѕ.
            if (created != cur.created_ts
                    or (cur.terminal and state == ACTIVE)):
                cur.created_ts = created
                cur.begin(self._epoch)
        if cur.sealed:
            return
        if consumed < cur.baseline:
            # ledger РЅРµ РјРѕР¶РµС‚ СѓРјРµРЅСЊС€Р°С‚СЊ РїРѕС‚СЂРµР±Р»С‘РЅРЅРѕРµ; РЅРµ РіР°РґР°РµРј.
            self.violations += 1
            cur.baseline = consumed
        cur.observed_total = max(cur.observed_total, consumed)
        if record_rate > 0:
            cur.last_rate = record_rate
        seen = consumed - cur.baseline
        if seen < cur.acked_consumed:
            self.violations += 1
        elif seen > cur.acked_consumed:
            cur.pending_consumed = seen
            # F-1: РІСЂРµРјСЏ Р¤РђРљРўРђ (РїРѕСЃР»РµРґРЅРёР№ Р·Р°Р±РѕСЂ РєР°РґСЂРѕРІ) РѕС‚РґРµР»СЊРЅРѕ РѕС‚ РІСЂРµРјРµРЅРё
            # РѕС‚РїСЂР°РІРєРё; РїРµСЂРІС‹Р№ Р·Р°Р±РѕСЂ - РѕС‚РґРµР»СЊРЅС‹Рј РїРѕР»РµРј.
            cur.pending_consumed_ts = last_take or updated
            cur.pending_callback_ts = started
            cur.pending_last_take_ts = last_take
        if buffered == cur.acked_buffered:
            cur.pending_buffered = None
        elif buffered > 0 or cur.acked_buffered > 0:
            # РЈРјРµРЅСЊС€РµРЅРёРµ РґРѕ РЅСѓР»СЏ РІР°Р¶РЅРѕ (cancel/discard), Р° В«РЅРѕР»СЊ СЃ СЃР°РјРѕРіРѕ
            # РЅР°С‡Р°Р»Р°В» РЅРµ СЃРѕР±С‹С‚РёРµ.
            cur.pending_buffered = buffered
            cur.pending_buffered_ts = updated
        else:
            cur.pending_buffered = None
        if state != ACTIVE and buffered <= 0:
            cur.terminal = True
            cur.sealed = True

    # ---------- РІС‹С…РѕРґ ----------
    def pending(self) -> int:
        """РЎРєРѕР»СЊРєРѕ СЃРѕР±С‹С‚РёР№ Р¶РґС‘С‚ РѕС‚РїСЂР°РІРєРё (РґР»СЏ РїСЂРѕРІРµСЂРєРё РіСЂР°РЅРёС†С‹ РїР°РјСЏС‚Рё)."""
        return sum(cur.pending() for cur in self._cursors.values())

    def flush(self, limit: int = 4) -> list[dict]:
        """Р—Р°Р±СЂР°С‚СЊ РґРѕ ``limit`` СЃРѕР±С‹С‚РёР№ РІ РїРѕСЂСЏРґРєРµ seq; РѕСЃС‚Р°С‚РѕРє РѕСЃС‚Р°С‘С‚СЃСЏ.

        РЎРѕР±С‹С‚РёРµ РѕРґРЅРѕРіРѕ РєСѓСЂСЃРѕСЂР°: registered (РµСЃР»Рё РµС‰С‘ РЅРµ СѓС…РѕРґРёР»), Р·Р°С‚РµРј
        С‚РµРєСѓС‰РёР№ buffered-gauge, Р·Р°С‚РµРј РЅР°РєРѕРїР»РµРЅРЅС‹Р№ consumed. Р—РЅР°С‡РµРЅРёСЏ
        РєСѓРјСѓР»СЏС‚РёРІРЅС‹Рµ/gauge, РїРѕСЌС‚РѕРјСѓ РїРѕРІС‚РѕСЂРЅР°СЏ РѕС‚РїСЂР°РІРєР° РЅРµ СѓРґРІР°РёРІР°РµС‚ СЃС‡С‘С‚.
        """
        out: list[dict] = []
        keys = list(self._cursors)
        if not keys:
            return out
        index = self._rr % len(keys)
        scanned = 0
        while len(out) < limit and scanned < len(keys) * 3:
            key = keys[index % len(keys)]
            index += 1
            scanned += 1
            cur = self._cursors.get(key)
            if cur is None:
                continue
            rate = self._rate or cur.last_rate or 0
            if cur.pending_registered:
                out.append(self._event(cur, REGISTERED, 0, rate,
                                       event_ts=cur.created_ts))
                cur.pending_registered = False
                if len(out) >= limit:
                    break
            if cur.pending_buffered is not None:
                out.append(self._event(cur, BUFFERED, cur.pending_buffered,
                                       rate,
                                       event_ts=cur.pending_buffered_ts))
                cur.acked_buffered = cur.pending_buffered
                cur.pending_buffered = None
                cur.pending_buffered_ts = None
                if len(out) >= limit:
                    break
            if cur.pending_consumed is not None:
                out.append(self._event(
                    cur, CONSUMED, cur.pending_consumed, rate,
                    event_ts=cur.pending_consumed_ts,
                    callback_ts=cur.pending_callback_ts,
                    last_take_ts=cur.pending_last_take_ts))
                cur.acked_consumed = cur.pending_consumed
                cur.pending_consumed = None
                cur.pending_consumed_ts = None
                cur.pending_callback_ts = None
                cur.pending_last_take_ts = None
                if len(out) >= limit:
                    break
        self._rr = index
        return out

    def reset_engine(self) -> None:
        """Р”РІРёР¶РѕРє Р·Р°РјРµРЅС‘РЅ: СЃС‚Р°СЂС‹Рµ ACK РЅРµ РїРµСЂРµСЃРµРєР°СЋС‚ РіСЂР°РЅРёС†Сѓ РїСЂРѕС†РµСЃСЃР°.

        РќСѓРјРµСЂР°С†РёСЏ seq Рё СЌРїРѕС…Р° РЅРµ СЃР±СЂР°СЃС‹РІР°СЋС‚СЃСЏ (РЅРµ РїРµСЂРµРёСЃРїРѕР»СЊР·СѓСЋС‚СЃСЏ РЅРёРєРѕРіРґР°);
        РѕС‡РёС‰Р°СЋС‚СЃСЏ С‚РѕР»СЊРєРѕ РѕС‚Р»РѕР¶РµРЅРЅС‹Рµ СЃРѕР±С‹С‚РёСЏ Рё РєСѓСЂСЃРѕСЂС‹.
        """
        self._cursors.clear()
        self._seen.clear()
        self._rr = 0


class AckHub:
    """РўСЂРµРєРµСЂС‹ РІСЃРµС… sink'РѕРІ РѕРґРЅРѕРіРѕ GUI-РїСЂРѕС†РµСЃСЃР°."""

    def __init__(self, clock=time.monotonic, max_sinks: int = 8,
                 max_cursors: int = MAX_CURSORS) -> None:
        self._clock = clock
        self._max_sinks = max(1, int(max_sinks))
        self._max_cursors = max(1, int(max_cursors))
        self._sinks: "OrderedDict[str, AckTracker]" = OrderedDict()
        self.dropped = 0

    def tracker(self, sink_id: str) -> AckTracker:
        sink = str(sink_id)
        tracker = self._sinks.get(sink)
        if tracker is None:
            tracker = AckTracker(sink, self._clock, self._max_cursors)
            self._sinks[sink] = tracker
            while len(self._sinks) > self._max_sinks:
                self._sinks.popitem(last=False)
                self.dropped += 1
        return tracker

    def note_snapshot(self, sink_id: str, snapshot: dict) -> None:
        """Р Р°Р·РѕР±СЂР°С‚СЊ СЃРЅРёРјРѕРє ``SinkLedger.snapshot`` (РІС‹Р·С‹РІР°С‚СЊ РёР· GUI-РїРѕС‚РѕРєР°)."""
        if not isinstance(snapshot, dict):
            return
        tracker = self.tracker(sink_id)
        tracker.note_sink_rate(_as_int(snapshot.get("sample_rate")))
        for record in snapshot.get("requests") or []:
            tracker.observe(record)

    def flush(self, limit: int = 4) -> list[dict]:
        out: list[dict] = []
        for tracker in list(self._sinks.values()):
            if len(out) >= limit:
                break
            out.extend(tracker.flush(limit - len(out)))
        return out

    def pending(self) -> int:
        return sum(t.pending() for t in self._sinks.values())

    def reset_engine(self) -> None:
        for tracker in self._sinks.values():
            tracker.reset_engine()
