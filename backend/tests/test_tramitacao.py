from datetime import datetime

from sei_fixtures import NUMBER, PROCESS_URL, listing
from test_sei import collect, process, remote  # noqa: F401
from test_workflow import area

from app.sei_connector import parse_inventory
from app.tramitacao import measure, summarize

# Mais recente primeiro, como na página pública. Ida e volta: GABIN -> CGTIC -> GABIN.
HISTORY = [
    ("10/03/2026 09:00", "GABIN", "Gabinete", "Processo recebido na unidade", True),
    ("09/03/2026 17:00", "GABIN", "Gabinete", "Processo remetido pela unidade CGTIC", True),
    ("09/03/2026 16:00", "CGTIC", "Coordenação de TI", "Conclusão do processo na unidade", False),
    ("02/03/2026 10:00", "CGTIC", "Coordenação de TI", "Processo recebido na unidade", False),
    (
        "01/03/2026 12:00",
        "CGTIC",
        "Coordenação de TI",
        "Processo remetido pela unidade GABIN",
        False,
    ),
    ("01/03/2026 11:00", "GABIN", "Gabinete", "Conclusão do processo na unidade", False),
    ("20/02/2026 08:30", "GABIN", "Gabinete", "Processo público gerado", False),
]


def test_activities_are_read_from_the_listing_page():
    data = parse_inventory(listing(history=HISTORY), NUMBER, PROCESS_URL)
    first = data["activities"][0]
    assert first == {
        "at": "2026-03-10T09:00",
        "unit": "GABIN",
        "unit_name": "Gabinete",
        "description": "Processo recebido na unidade",
        "open": True,
    }
    assert len(data["activities"]) == 7
    assert parse_inventory(listing(), NUMBER, PROCESS_URL)["activities"] is None


def test_summary_counts_passages_time_and_flows():
    activities = parse_inventory(listing(history=HISTORY), NUMBER, PROCESS_URL)["activities"]
    result = summarize(activities, now=datetime(2026, 3, 20, 9, 0))
    units = {u["unit"]: u for u in result["units"]}
    assert units["GABIN"]["passages"] == 2 and units["CGTIC"]["passages"] == 1
    assert units["GABIN"]["open_now"] and not units["CGTIC"]["open_now"]
    # 20/02 08:30 -> 01/03 11:00 (9,1 dias) + 09/03 17:00 -> agora 20/03 09:00 (10,7 dias)
    assert units["GABIN"]["total_days"] == 19.8 and units["GABIN"]["longest_days"] == 10.7
    assert units["CGTIC"]["total_days"] == 8.2
    assert {(f["from"], f["to"], f["count"]) for f in result["flows"]} == {
        ("GABIN", "CGTIC", 1),
        ("CGTIC", "GABIN", 1),
    }
    assert result["activities"][0]["at"] == "2026-02-20T08:30"
    assert result["start"] == "2026-02-20T08:30" and result["end"] == "2026-03-10T09:00"


def test_page_marking_closes_passage_without_conclusion():
    activities = [
        {
            "at": "2026-01-05T10:00",
            "unit": "B",
            "description": "Processo recebido na unidade",
            "open": True,
        },
        {"at": "2026-01-02T10:00", "unit": "A", "description": "Documento assinado", "open": False},
        {"at": "2026-01-01T10:00", "unit": "A", "description": "Processo gerado", "open": False},
    ]
    result = summarize(activities, now=datetime(2026, 1, 10, 10, 0))
    units = {u["unit"]: u for u in result["units"]}
    assert units["A"]["total_days"] == 1.0 and not units["A"]["open_now"]
    assert units["B"]["total_days"] == 5.0 and units["B"]["open_now"]
    assert result["flows"] == [{"from": "A", "to": "B", "count": 1}]


def test_tramitacao_endpoint_reports_each_state(client, remote):  # noqa: F811
    base = area(client)
    pid = process(client, base)
    assert client.get(base + f"/processes/{pid}/tramitacao").json()["status"] == "not_collected"
    collect(client, base, pid)
    assert client.get(base + f"/processes/{pid}/tramitacao").json()["status"] == "unavailable"
    remote.listing = listing(history=HISTORY)
    collect(client, base, pid)
    data = client.get(base + f"/processes/{pid}/tramitacao").json()
    assert data["status"] == "ok" and data["process_number"] == NUMBER
    assert len(data["activities"]) == 7 and len(data["passages"]) == 3


def test_measure_counts_until_now_only_while_some_unit_has_the_process():
    activities = parse_inventory(listing(history=HISTORY), NUMBER, PROCESS_URL)["activities"]
    now = datetime(2026, 3, 20, 8, 30)
    ongoing = measure(activities, now=now)
    assert ongoing["ongoing"] and ongoing["days"] == 28.0
    assert (ongoing["movements"], ongoing["units"], ongoing["activities"]) == (2, 2, 7)
    closing = {
        "at": "2026-03-12T08:30",
        "unit": "GABIN",
        "description": "Conclusão do processo na unidade",
        "open": False,
    }
    closed = measure([closing] + [a | {"open": False} for a in activities], now=now)
    assert not closed["ongoing"] and closed["days"] == 20.0


def test_comparison_lists_only_processes_with_activities(client, remote):  # noqa: F811
    base = area(client)
    pid = process(client, base)
    assert client.get(base + "/tramitacao").json() == []
    collect(client, base, pid)  # a página não exibe andamentos
    assert client.get(base + "/tramitacao").json() == []
    remote.listing = listing(history=HISTORY)
    collect(client, base, pid)
    [row] = client.get(base + "/tramitacao").json()
    assert row["process_id"] == pid and row["movements"] == 2 and row["ongoing"]
    assert client.get(area(client, "Outra") + "/tramitacao").json() == []
