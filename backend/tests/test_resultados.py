import pytest
from sei_fixtures import DOC_URL, document, listing
from sqlalchemy import select, update
from test_sei import collect, process, remote  # noqa: F401
from test_workflow import area, pdf_bytes, processed

from app import assuntos, atores, resultados
from app.database import Session
from app.models import SavedResult, Source

SIGNED = (
    "</p><p>Assunto: Compartilhamento de postes em Manaus</p><p>Documento assinado eletronicamente "
    "por Joana Prado, Gerente, em 17/12/2026, às 10:00.</p><p>"
)


@pytest.fixture
def runs(monkeypatch):
    """Quantas vezes cada análise foi feita e cada texto foi lido."""
    count = {"assuntos": 0, "atores": 0, "textos": 0}

    def counted(module, name, key):
        original = getattr(module, name)

        def wrapper(*args):
            count[key] += 1
            return original(*args)

        monkeypatch.setattr(module, name, wrapper)

    counted(assuntos, "analyse", "assuntos")
    counted(atores, "identify_now", "atores")
    counted(assuntos, "read", "textos")
    counted(atores, "extract", "textos")

    def since():
        result = dict(count)
        count.update(dict.fromkeys(count, 0))
        return result

    return since


def views(client, base, process_id):
    urls = ("/assuntos", "/atores/processos", f"/atores?process_id={process_id}")
    return [client.get(base + url).json() for url in urls]


NOTHING = {"assuntos": 0, "atores": 0, "textos": 0}


def test_results_are_saved_and_only_new_texts_are_read(client, remote, runs):  # noqa: F811
    remote.listing = listing([("12345678", "Informe 5", DOC_URL, "")])
    remote.document = document(content=SIGNED)
    base = area(client)
    process_id = process(client, base)
    collect(client, base, process_id)
    item = client.get(base + "/sei-items").json()["items"][0]
    client.post(base + f"/sei-items/{item['id']}/read")
    first = views(client, base, process_id)
    assert runs() == {"assuntos": 1, "atores": 1, "textos": 2}
    assert first[0][0]["main"]["text"] == "Compartilhamento de postes em Manaus"
    assert "Joana Prado" in [a["name"] for a in first[1][0]["actors"]]
    assert views(client, base, process_id) == first
    assert runs() == NOTHING

    # Uma consulta nova refaz o processo, sem reler o texto que não mudou.
    collect(client, base, process_id)
    assert views(client, base, process_id)[0][0]["main"]["text"] == first[0][0]["main"]["text"]
    assert runs() == {"assuntos": 1, "atores": 1, "textos": 0}


def test_change_in_one_process_keeps_the_other_saved(client, remote, runs):  # noqa: F811
    base = area(client)
    process_id = process(client, base)
    client.post(
        base + "/processes", json={"number": "53500.000009/2026-01", "installation": "Outro"}
    )
    collect(client, base, process_id)
    client.get(base + "/assuntos")
    assert runs()["assuntos"] == 2
    collect(client, base, process_id)
    client.get(base + "/assuntos")
    assert runs()["assuntos"] == 1


def test_reviews_and_new_rules_are_not_hidden_by_the_saved_result(
    client,
    remote,  # noqa: F811
    runs,
    monkeypatch,
):
    remote.listing = listing([("12345678", "Informe 5", DOC_URL, "")])
    remote.document = document(content=SIGNED)
    base = area(client)
    process_id = process(client, base)
    collect(client, base, process_id)
    item = client.get(base + "/sei-items").json()["items"][0]
    client.post(base + f"/sei-items/{item['id']}/read")
    _, _, detail = views(client, base, process_id)
    runs()
    keys = next(a["keys"] for a in detail["actors"] if a["name"] == "Joana Prado")
    body = {"keys": keys, "status": "corrected", "name": "Joana P. Prado"}
    review = client.put(base + "/atores/revisao", json=body).json()
    names = [a["name"] for a in views(client, base, process_id)[1][0]["actors"]]
    assert "Joana P. Prado" in names and "Joana Prado" not in names
    assert runs() == {"assuntos": 0, "atores": 1, "textos": 0}
    client.delete(base + f"/atores/revisao/{review['id']}")
    names = [a["name"] for a in views(client, base, process_id)[1][0]["actors"]]
    assert "Joana Prado" in names
    runs()
    monkeypatch.setattr(atores, "RULES", "nova")
    views(client, base, process_id)
    assert runs() == {"assuntos": 0, "atores": 1, "textos": 1}


def test_pdf_reading_assignment_and_deletion_refresh_the_result(client, runs):
    base = area(client)
    process_id = client.post(
        base + "/processes", json={"number": "53500.000009/2026-01", "installation": "Outro"}
    ).json()["id"]
    source = processed(client, base, pdf_bytes(["Assunto: Renovacao da outorga de radio"]))
    rows = client.get(base + "/assuntos").json()
    assert [bool(r["main"]) for r in rows] == [False, True]
    with Session() as db:
        db.execute(update(Source).values(process_id=process_id, revision=Source.revision + 1))
        db.commit()
    rows = client.get(base + "/assuntos").json()
    assert len(rows) == 1 and rows[0]["main"]
    runs()
    client.get(base + "/assuntos")
    assert runs() == NOTHING
    client.delete(base + f"/sources/{source['source_id']}")
    assert client.get(base + "/assuntos").json()[0]["main"] is None
    with Session() as db:
        assert resultados.UNLINKED not in db.scalars(select(SavedResult.scope)).all()


def test_failure_to_save_still_answers(client, runs, monkeypatch):
    base = area(client)
    client.post(
        base + "/processes", json={"number": "53500.000009/2026-01", "installation": "Outro"}
    )

    def broken():
        raise resultados.SQLAlchemyError("disco cheio")

    monkeypatch.setattr(resultados, "Session", broken)
    assert client.get(base + "/assuntos").status_code == 200
    assert client.get(base + "/assuntos").status_code == 200
    assert runs()["assuntos"] == 2
