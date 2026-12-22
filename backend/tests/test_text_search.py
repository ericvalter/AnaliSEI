import time

from sei_fixtures import document
from sqlalchemy import select
from test_sei import imported_inventory, remote  # noqa: F401
from test_workflow import area, pdf_bytes, processed

from app.database import Session
from app.models import SeiContent
from app.text_search import fold, parse, stem


def search(client, base, q, **params):
    result = client.get(base + "/text-search", params={"q": q, **params})
    assert result.status_code == 200, result.text
    return result.json()


def marked(snippet):
    return [snippet["text"][a:b] for a, b in snippet["marks"]]


def test_fold_keeps_positions_of_the_original_text():
    folded, origin = fold("Notificação ﬁnal")
    assert folded == "notificacao final"
    assert "Notificação ﬁnal"[origin[12] : origin[len(folded)]] == "ﬁnal"


def test_stem_groups_plural_gender_and_derivations():
    assert stem("notificacao") == stem("notificacoes") == "notific"
    assert stem("multas") == stem("multa") == "mult"
    assert stem("decisao") == stem("decisoes")
    assert stem("fiscalizar") == stem("fiscalizado") == stem("fiscalizacoes") == "fiscaliz"
    assert stem("2026") is None and stem("ato") is None


def test_parse_phrases_alternatives_and_exclusions():
    query = parse('"pedido de reconsideração" multa ou advertência -arquivado de')
    assert [[t.label for t in g] for g in query.groups] == [
        ["pedido de reconsideração", "multa"],
        ["advertência"],
    ]
    assert [t.label for t in query.excluded] == ["arquivado"]


def test_pdf_pages_are_found_with_variations_page_and_marks(client):
    base = area(client)
    processed(
        client,
        base,
        pdf_bytes(
            [
                "Capa do processo.",
                "A Notificação foi enviada. As notificações seguintes foram respondidas.",
                "Decisão final sobre a multa aplicada.",
            ]
        ),
    )
    found = search(client, base, "notificacao")
    assert found["total"] == 1
    hit = found["items"][0]
    assert hit["kind"] == "pdf" and hit["page"] == 2 and hit["pages"] == [2]
    assert hit["occurrences"] == 2
    assert marked(hit["snippets"][0]) == ["Notificação", "notificações"]
    assert search(client, base, "notificacao", variations="false")["items"][0]["occurrences"] == 1
    # Termos em páginas diferentes do mesmo documento contam juntos.
    assert search(client, base, "notificação multas")["total"] == 1
    assert search(client, base, "notificação -multa")["total"] == 0
    assert search(client, base, '"multa aplicada"')["total"] == 1
    assert search(client, base, '"aplicada multa"')["total"] == 0
    assert search(client, base, "inexistente ou decisões")["total"] == 1
    assert search(client, base, "notificação", origin="sei")["total"] == 0
    assert search(client, base, "%")["total"] == 0
    assert search(client, base, "de")["items"] == []


def test_sei_texts_read_or_saved_are_searched_and_coverage_is_explicit(client, remote):  # noqa: F811
    remote.document = document(content="Relatório de fiscalização da prestadora.")
    base, _, item = imported_inventory(client, remote)
    assert search(client, base, "fiscalização")["total"] == 0
    assert search(client, base, "fiscalização")["coverage"]["sei_without_text"] == 1
    text = client.post(base + f"/sei-items/{item['id']}/read").json()
    found = search(client, base, "fiscalizar relatorios")
    assert found["total"] == 1 and found["coverage"]["sei_without_text"] == 0
    hit = found["items"][0]
    assert hit["kind"] == "sei" and hit["content_id"] == text["id"]
    assert hit["process_number"] and not hit["saved"]
    assert marked(hit["snippets"][0]) == ["Relatório", "fiscalização"]
    assert "words" in hit and "fiscalização" in hit["words"]
    with Session() as db:
        db.scalar(select(SeiContent)).expires_at = time.time() - 1
        db.commit()
    # Cache vencido não é pesquisado; versão salva continua.
    assert search(client, base, "fiscalização")["total"] == 0
    with Session() as db:
        row = db.scalar(select(SeiContent))
        row.saved = 1
        db.commit()
    assert search(client, base, "fiscalização")["items"][0]["saved"]


def test_unknown_area_and_invalid_origin(client):
    assert client.get("/api/v1/analyses/x/text-search?q=a").status_code == 404
    base = area(client)
    assert client.get(base + "/text-search?q=a&origin=web").status_code == 422
