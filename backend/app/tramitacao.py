"""Resumo da tramitação a partir dos andamentos públicos do SEI.

O tempo em cada unidade é uma estimativa: uma passagem começa no primeiro andamento da
unidade enquanto ela não está com o processo aberto e termina no andamento de conclusão
naquela unidade. Sem conclusão registrada, a passagem segue em aberto até agora.
"""

import re
from datetime import datetime

from .sei_connector import norm

SENDER = re.compile(r"remetido pela unidade\s+([^\s,;]+)")
NOTE = (
    "Tempo estimado pelos andamentos públicos: a passagem começa no primeiro andamento da "
    "unidade e termina na conclusão do processo nela. Sem conclusão registrada, conta até agora."
)


def parse_at(value):
    return datetime.strptime(value, "%Y-%m-%dT%H:%M")


def days(start, end):
    return round((end - start).total_seconds() / 86400, 1)


def summarize(activities, now=None):
    now = now or datetime.now().replace(second=0, microsecond=0)
    # A página lista do mais recente para o mais antigo; a ordem estável preserva empates.
    ordered = sorted(
        (dict(a, index=i) for i, a in enumerate(reversed(activities))),
        key=lambda a: (a["at"], a["index"]),
    )
    flagged_open = {a["unit"] for a in activities if a.get("open")}
    passages, open_by_unit, flows = [], {}, {}
    previous_unit = None
    for activity in ordered:
        unit, at = activity["unit"], activity["at"]
        text = norm(activity["description"])
        passage = open_by_unit.get(unit)
        if passage is None:
            sender = SENDER.search(text)
            source = None
            if sender:
                found = sender[1].upper()
                source = next((a["unit"] for a in ordered if a["unit"].upper() == found), sender[1])
            elif previous_unit and previous_unit != unit:
                source = previous_unit
            passage = {"unit": unit, "start": at, "end": None, "from": source, "activities": 0}
            passages.append(passage)
            open_by_unit[unit] = passage
            if source and source != unit:
                key = (source, unit)
                flows[key] = flows.get(key, 0) + 1
        passage["activities"] += 1
        if "conclusao" in text and "processo" in text:
            passage["end"] = at
            del open_by_unit[unit]
        previous_unit = unit

    units = {}
    for activity in ordered:
        info = units.setdefault(
            activity["unit"],
            {
                "unit": activity["unit"],
                "unit_name": activity.get("unit_name", ""),
                "passages": 0,
                "activities": 0,
                "total_days": 0.0,
                "longest_days": 0.0,
                "first_at": activity["at"],
                "last_at": activity["at"],
                "open_now": False,
            },
        )
        info["activities"] += 1
        info["last_at"] = activity["at"]
        info["unit_name"] = info["unit_name"] or activity.get("unit_name", "")
    for passage in passages:
        if passage["end"] is None and flagged_open and passage["unit"] not in flagged_open:
            # A página indica que a unidade já não está com o processo: encerra no último andamento.
            passage["end"] = units[passage["unit"]]["last_at"]
        end = parse_at(passage["end"]) if passage["end"] else now
        duration = max(days(parse_at(passage["start"]), end), 0.0)
        passage["days"] = duration
        passage["open"] = passage["end"] is None
        info = units[passage["unit"]]
        info["passages"] += 1
        info["total_days"] = round(info["total_days"] + duration, 1)
        info["longest_days"] = max(info["longest_days"], duration)
        if passage["open"]:
            info["open_now"] = True
    return {
        "activities": [{k: v for k, v in a.items() if k != "index"} for a in ordered],
        "units": sorted(units.values(), key=lambda u: (-u["total_days"], u["unit"])),
        "passages": passages,
        "flows": [
            {"from": source, "to": target, "count": count}
            for (source, target), count in sorted(flows.items(), key=lambda f: -f[1])
        ],
        "start": ordered[0]["at"] if ordered else None,
        "end": ordered[-1]["at"] if ordered else None,
        "now": now.strftime("%Y-%m-%dT%H:%M"),
        "note": NOTE,
    }


def measure(activities, now=None):
    """Tempo total e remessas entre unidades, para comparar processos.

    O tempo vai do primeiro andamento até agora ou, quando nenhuma unidade está mais com o
    processo, até o último andamento.
    """
    now = now or datetime.now().replace(second=0, microsecond=0)
    summary = summarize(activities, now)
    ongoing = any(p["open"] for p in summary["passages"])
    end = now if ongoing else parse_at(summary["end"])
    return {
        "start": summary["start"],
        "end": summary["end"],
        "ongoing": ongoing,
        "days": max(days(parse_at(summary["start"]), end), 0.0),
        "movements": sum(flow["count"] for flow in summary["flows"]),
        "units": len(summary["units"]),
        "activities": len(activities),
    }
