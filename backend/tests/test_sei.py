import hashlib
import time
from urllib.parse import parse_qs

import httpx
import pytest
from sei_fixtures import (
    DOC_URL,
    NUMBER,
    PROCESS_URL,
    FakeAnatel,
    document,
    listing,
    results_page,
)
from sqlalchemy import select
from test_workflow import area

from app import config, sei_connector, sei_service
from app.database import Session
from app.models import SeiCollection, SeiContent, SeiItem
from app.sei_connector import AnatelClient, SeiError, parse_inventory, parse_text, safe_url
from app.sei_service import collect_inventory, pending_collection_ids


@pytest.fixture
def remote(monkeypatch):
    remote = FakeAnatel()
    monkeypatch.setattr(sei_connector, "client_factory", remote.factory)
    return remote


def process(client, base, installation="Anatel"):
    result = client.post(base + "/processes", json={"installation": installation, "number": NUMBER})
    assert result.status_code == 201
    return result.json()["id"]


def collect(client, base, process_id, source_url=PROCESS_URL):
    result = client.post(
        base + "/sei-collections", json={"process_ids": [process_id], "source_url": source_url}
    )
    assert result.status_code == 202, result.text
    collection_id = result.json()["items"][0]["id"]
    collect_inventory(collection_id)
    return collection_id


def imported_inventory(client, remote):
    base = area(client)
    pid = process(client, base)
    collect(client, base, pid)
    item = client.get(base + "/sei-items").json()["items"][0]
    return base, pid, item


def test_inventory_preserves_restricted_items_and_related_processes():
    data = parse_inventory(listing(), NUMBER, PROCESS_URL)
    assert data["complete"] and data["expected"] == 3
    assert len(data["items"]) == 3
    public, restricted, related = data["items"]
    assert public["url"] == DOC_URL
    assert public["document_date"] == "17/12/2026"
    assert restricted["access"] == "restricted" and not restricted["url"]
    assert "Informação Pessoal" in restricted["restriction"]
    assert related["kind"] == "process"


def test_inventory_count_mismatch_is_partial_and_wrong_process_rejected():
    assert not parse_inventory(listing(expected=20), NUMBER, PROCESS_URL)["complete"]
    with pytest.raises(SeiError, match="outro processo"):
        parse_inventory(listing(number="53500.000002/2026-65"), NUMBER, PROCESS_URL)
    with pytest.raises(SeiError):
        parse_inventory("<html>mudou o formato</html>", NUMBER, PROCESS_URL)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "https://sei.anatel.gov.br.evil.test/",
        "https://sei.anatel.gov.br@evil.test/",
        "https://sei.anatel.gov.br:444/sei/modulos/pesquisa/md_pesq_processo_exibir.php",
        "file:///etc/passwd",
        "https://sei.anatel.gov.br/sei/controlador.php",
        "http://[",
    ],
)
def test_only_fixed_public_anatel_routes_are_allowed(url):
    with pytest.raises(SeiError):
        safe_url(url)


def test_number_query_follows_observed_form_and_ajax_without_fetching_documents(remote):
    with AnatelClient() as client:
        data = client.inventory(NUMBER)
    assert len(data["items"]) == 3
    assert len(remote.calls) == 4
    assert not any("documento_consulta" in r.url.path for r in remote.calls)
    form = parse_qs(remote.calls[2].content.decode())
    assert "53500000001202610" in form["partialfields"][0]
    assert form["chkSinProcessos"] == ["P"]


def test_captcha_stops_before_submitting_or_trying_an_alternate_route(remote):
    remote.challenge = True
    with AnatelClient() as client, pytest.raises(SeiError) as exc:
        client.inventory(NUMBER)
    assert exc.value.code == "interaction_required"
    assert len(remote.calls) == 1 and remote.calls[0].method == "GET"


def test_redirect_outside_public_route_is_not_followed(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(302, headers={"location": "https://invalid.example/stolen"})

    monkeypatch.setattr(
        sei_connector,
        "client_factory",
        lambda **kw: httpx.Client(transport=httpx.MockTransport(handler), trust_env=False, **kw),
    )
    with AnatelClient() as client, pytest.raises(SeiError):
        client.inventory(NUMBER, PROCESS_URL)
    assert len(calls) == 1


def test_html_reader_preserves_tables_and_removes_active_content():
    result = parse_text(document(), "12345678")
    assert "<table>" in result["html"] and 'colspan="2"' in result["html"]
    assert "Pesquisa de preços" in result["text"]
    for forbidden in (
        "<script",
        "<iframe",
        "<img",
        "<form",
        "onclick",
        "style=",
        "invalid.example",
        "window.stolen",
    ):
        assert forbidden not in result["html"]
    with pytest.raises(SeiError):
        parse_text(document(number="99999999"), "12345678")


def test_inventory_is_metadata_only_and_updates_without_duplicates(client, remote):
    base, pid, item = imported_inventory(client, remote)
    assert client.get(base + "/sources").json() == []
    assert list((config.DATA_DIR / "originals").iterdir()) == []
    assert not any("documento_consulta" in r.url.path for r in remote.calls)
    first_ids = {i["id"] for i in client.get(base + "/sei-items").json()["items"]}
    second = collect(client, base, pid, source_url="")
    current = client.get(base + "/sei-items").json()
    assert current["total"] == 3
    assert first_ids == {i["id"] for i in current["items"]}
    assert all(i["change"] == "unchanged" for i in current["items"])
    state = client.get(base + f"/sei-collections/{second}").json()
    assert state["status"] == "completed" and len(state["snapshot"]) == 3
    assert state["new_count"] == state["changed_count"] == 0
    remote.listing = listing(entries=[("12345678", "Informe 5 atualizado", DOC_URL, "")])
    third = collect(client, base, pid)
    assert client.get(base + "/sei-items").json()["total"] == 1
    assert client.get(base + "/sei-items?include_missing=true").json()["total"] == 3
    assert client.get(base + f"/sei-collections/{third}").json()["changed_count"] == 1
    assert client.get(base + "/sei-items?q=atualizado").json()["total"] == 1
    assert client.get(base + "/sei-items?q=%25").json()["total"] == 0


def test_failed_and_partial_refreshes_keep_existing_inventory(client, remote):
    base, pid, _ = imported_inventory(client, remote)
    remote.fail = True
    failed = collect(client, base, pid)
    assert client.get(base + f"/sei-collections/{failed}").json()["status"] == "failed"
    assert client.get(base + "/sei-items").json()["total"] == 3
    remote.fail = False
    remote.listing = listing(entries=[("12345678", "Informe 5", DOC_URL, "")], expected=3)
    partial = collect(client, base, pid)
    assert client.get(base + f"/sei-collections/{partial}").json()["status"] == "partial"
    assert client.get(base + "/sei-items").json()["total"] == 3


def test_duplicate_pending_query_and_stale_lease_are_recovered(client, remote):
    base = area(client)
    pid = process(client, base)
    body = {"process_ids": [pid], "source_url": PROCESS_URL}
    first = client.post(base + "/sei-collections", json=body).json()["items"][0]["id"]
    assert client.post(base + "/sei-collections", json=body).json()["items"][0]["id"] == first
    with Session() as db:
        row = db.get(SeiCollection, first)
        row.status, row.lease_until = "running", time.time() - 1
        db.commit()
    assert first in pending_collection_ids()
    assert collect_inventory(first) is True
    assert collect_inventory(first) is None


def test_scope_installation_and_supplied_links_are_validated(client, remote):
    a, b = area(client, "A"), area(client, "B")
    pid = process(client, a)
    assert client.post(b + "/sei-collections", json={"process_ids": [pid]}).status_code == 404
    assert (
        client.post(
            a + "/sei-collections", json={"process_ids": [pid], "source_url": "http://127.0.0.1"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            a + "/sei-collections", json={"process_ids": [pid], "source_url": DOC_URL}
        ).status_code
        == 422
    )
    other = process(client, a, installation="Outro órgão")
    assert client.post(a + "/sei-collections", json={"process_ids": [other]}).status_code == 422
    coll = collect(client, a, pid)
    assert client.get(b + f"/sei-collections/{coll}").status_code == 404
    item = client.get(a + "/sei-items").json()["items"][0]
    assert client.post(b + f"/sei-items/{item['id']}/read").status_code == 404


def test_text_is_cached_compressed_and_saved_version_survives_cleanup(client, remote):
    base, _, item = imported_inventory(client, remote)
    prefix = base + f"/sei-items/{item['id']}"
    first = client.post(prefix + "/read")
    assert first.status_code == 200, first.text
    text = first.json()
    assert text["sha256"] == hashlib.sha256(remote.document.encode()).hexdigest()
    assert not text["saved"]
    assert client.post(prefix + "/read").json()["id"] == text["id"]
    assert sum("documento_consulta" in r.url.path for r in remote.calls) == 1
    with Session() as db:
        stored = db.get(SeiContent, text["id"])
        assert len(stored.payload) < len(text["html"].encode())
    assert client.post(prefix + f"/contents/{text['id']}/keep").json()["saved"]
    assert client.delete(base + "/sei-cache").json()["removed"] == 0
    remote.fail = True
    assert client.get(prefix + f"/contents/{text['id']}").json()["html"] == text["html"]
    assert client.get(base + "/sei-items").json()["items"][0]["storage"] == "saved"
    assert client.get(base + "/sources").json() == []


def test_cache_expiration_and_clear_do_not_remove_inventory(client, remote):
    base, _, item = imported_inventory(client, remote)
    prefix = base + f"/sei-items/{item['id']}"
    text = client.post(prefix + "/read").json()
    with Session() as db:
        db.get(SeiContent, text["id"]).expires_at = time.time() - 1
        db.commit()
    assert client.post(prefix + f"/contents/{text['id']}/keep").status_code == 410
    assert client.get(prefix + f"/contents/{text['id']}").status_code == 404
    assert client.delete(base + "/sei-cache").json()["removed"] == 1
    assert client.get(base + "/sei-items").json()["total"] == 3


def test_new_text_versions_preserve_saved_evidence(client, remote):
    base, _, item = imported_inventory(client, remote)
    prefix = base + f"/sei-items/{item['id']}"
    old = client.post(prefix + "/read").json()
    client.post(prefix + f"/contents/{old['id']}/keep")
    with Session() as db:
        # Marked by a refresh of the listing that reported a change in the item.
        db.get(SeiContent, old["id"]).expires_at = 0
        db.commit()
    remote.document = document(content="Texto alterado na origem em outra consulta.")
    fresh = client.post(prefix + "/read").json()
    assert fresh["id"] != old["id"] and fresh["sha256"] != old["sha256"]
    assert client.get(prefix + f"/contents/{old['id']}").json()["html"] == old["html"]
    assert client.delete(base + "/sei-cache").json()["removed"] == 1
    assert client.get(prefix + f"/contents/{old['id']}").status_code == 200


def test_restricted_and_binary_documents_are_not_cached(client, remote):
    base, _, item = imported_inventory(client, remote)
    restricted = client.get(base + "/sei-items?q=12345679").json()["items"][0]
    calls = len(remote.calls)
    assert client.post(base + f"/sei-items/{restricted['id']}/read").status_code == 502
    assert len(remote.calls) == calls
    remote.binary = True
    response = client.post(base + f"/sei-items/{item['id']}/read")
    assert response.status_code == 409 and "arquivo externo" in response.json()["detail"]
    with Session() as db:
        assert db.scalars(select(SeiContent)).all() == []


def test_saved_text_and_cache_are_isolated_between_analyses(client, remote):
    base, _, item = imported_inventory(client, remote)
    other = area(client, "Outra análise")
    content = client.post(base + f"/sei-items/{item['id']}/read").json()
    assert (
        client.get(other + f"/sei-items/{item['id']}/contents/{content['id']}").status_code == 404
    )
    assert (
        client.post(other + f"/sei-items/{item['id']}/contents/{content['id']}/keep").status_code
        == 404
    )
    assert client.delete(other + "/sei-cache").json()["removed"] == 0
    assert client.get(base + f"/sei-items/{item['id']}/contents/{content['id']}").status_code == 200


def test_cache_budget_evicts_temporary_text_but_preserves_saved_version(
    client, remote, monkeypatch
):
    numbers = ["12345678", "12345680", "12345681"]
    remote.listing = listing(
        entries=[(n, f"Informe {n}", DOC_URL + "&document=" + n, "") for n in numbers]
    )
    bodies = {
        n: document(
            number=n,
            content=" ".join(hashlib.sha256(f"{n}-{i}".encode()).hexdigest() for i in range(25)),
        )
        for n in numbers
    }
    sizes = [len(sei_service.pack(parse_text(body, n))) for n, body in bodies.items()]
    monkeypatch.setattr(config, "SEI_CACHE_BYTES", max(sizes) + 40)
    base, _, _ = imported_inventory(client, remote)
    items = client.get(base + "/sei-items").json()["items"]
    versions = []
    for i, item in enumerate(items):
        remote.document = bodies[item["number"]]
        prefix = base + f"/sei-items/{item['id']}"
        result = client.post(prefix + "/read")
        assert result.status_code == 200, result.text
        version = result.json()
        versions.append((prefix, version["id"]))
        if i == 0:
            assert client.post(prefix + f"/contents/{version['id']}/keep").status_code == 200
    assert client.get(versions[0][0] + f"/contents/{versions[0][1]}").status_code == 200
    assert client.get(versions[1][0] + f"/contents/{versions[1][1]}").status_code == 404
    assert client.get(versions[2][0] + f"/contents/{versions[2][1]}").status_code == 200
    with Session() as db:
        cached = list(db.scalars(select(SeiContent).where(SeiContent.saved == 0)))
        assert sum(len(row.payload) for row in cached) <= config.SEI_CACHE_BYTES


def test_changed_metadata_during_text_fetch_is_not_cached(client, remote):
    base, _, item = imported_inventory(client, remote)
    handler = remote.handler

    def mutate(request):
        if "documento_consulta" in request.url.path:
            with Session() as db:
                db.get(SeiItem, item["id"]).fingerprint = "f" * 64
                db.commit()
        return handler(request)

    remote.handler = mutate
    response = client.post(base + f"/sei-items/{item['id']}/read")
    assert response.status_code == 502
    assert "mudou durante a leitura" in response.json()["detail"]
    with Session() as db:
        assert db.scalars(select(SeiContent)).all() == []


def test_pdf_reconciliation_requires_explicit_number_and_same_process(client, remote):
    from test_workflow import upload

    base, pid, _ = imported_inventory(client, remote)
    pdf = upload(client, base, process_id=pid)
    prefix = base + f"/sources/{pdf['source_id']}"
    assert (
        client.put(
            prefix + "/segments",
            json={
                "revision": 1,
                "documents": [
                    {
                        "title": "Informe 5",
                        "sei_number": "12345678",
                        "start_page": 1,
                        "end_page": 2,
                    },
                ],
            },
        ).status_code
        == 200
    )
    entry = client.get(base + "/sei-items?q=12345678").json()["items"][0]
    assert entry["pdf_matches"] == [
        {"source_id": pdf["source_id"], "page": 1, "title": "Informe 5"}
    ]
    assert (
        client.patch(prefix + "/process", json={"revision": 2, "process_id": None}).status_code
        == 200
    )
    assert client.get(base + "/sei-items?q=12345678").json()["items"][0]["pdf_matches"] == []


def test_external_response_size_is_limited(remote, monkeypatch):
    monkeypatch.setattr(sei_connector, "MAX_BYTES", 50)
    with AnatelClient() as client, pytest.raises(SeiError, match="limite de leitura"):
        client.inventory(NUMBER, PROCESS_URL)


def test_pasted_results_queue_every_process_of_the_analysis(client, remote):
    base = area(client)
    other = "53500.000002/2026-55"
    absent = "53500.000003/2026-00"
    first = process(client, base)
    second = client.post(base + "/processes", json={"installation": "Anatel", "number": other})
    third = client.post(base + "/processes", json={"installation": "Anatel", "number": absent})
    second, third = second.json()["id"], third.json()["id"]
    remote.listings["second"] = listing(number=other)
    remote.challenge = True
    markup = results_page([(NUMBER, "first"), (other, "second"), ("53500.999999/2026-99", "x")])
    markup += '<a href="https://example.com/md_pesq_processo_exibir.php">53500.000003/2026-00</a>'
    result = client.post(base + "/sei-collections/from-results", json={"markup": markup})
    assert result.status_code == 202, result.text
    body = result.json()
    assert body["matched"] == [NUMBER, other]
    assert body["missing"] == [absent]
    assert body["ignored"] == 1
    for row in body["items"]:
        collect_inventory(row["id"])
    rows = {r["process_id"]: r for r in client.get(base + "/sei-collections").json()}
    assert rows[first]["status"] == rows[second]["status"] == "completed"
    assert third not in rows
    # Only the signed listing pages were requested: no search, no verification, no documents.
    paths = {call.url.path.rsplit("/", 1)[-1] for call in remote.calls}
    assert paths == {"md_pesq_processo_exibir.php"}
    # Later updates of the whole batch reuse the links without a new verification.
    again = client.post(base + "/sei-collections", json={"process_ids": [first, second]})
    for row in again.json()["items"]:
        collect_inventory(row["id"])
    rows = {r["process_id"]: r for r in client.get(base + "/sei-collections").json()}
    assert rows[first]["status"] == rows[second]["status"] == "completed"


def test_pasted_results_without_links_or_matches_are_explained(client, remote):
    base = area(client)
    process(client, base)
    plain = client.post(
        base + "/sei-collections/from-results", json={"markup": f"Processo nº {NUMBER}"}
    )
    assert plain.status_code == 422 and "não trouxe links" in plain.json()["detail"]
    unrelated = client.post(
        base + "/sei-collections/from-results",
        json={"markup": results_page([("53500.999999/2026-99", "x")])},
    )
    assert unrelated.status_code == 422 and "Nenhum processo" in unrelated.json()["detail"]
    assert client.get(base + "/sei-collections").json() == []
    assert remote.calls == []


def test_process_kept_offline_answers_without_new_requests(client, remote):
    base, pid, item = imported_inventory(client, remote)
    status = client.get(base + f"/sei-offline?process_id={pid}").json()
    assert status["saved"] == 0 and status["readable"] == len(status["pending"]) >= 1
    for entry in status["pending"]:
        result = client.post(base + f"/sei-items/{entry['id']}/offline")
        assert result.status_code == 200 and result.json()["saved"], result.text
    status = client.get(base + f"/sei-offline?process_id={pid}").json()
    assert status["pending"] == [] and status["saved"] == status["readable"]
    with Session() as db:
        for row in db.scalars(select(SeiContent)):
            row.expires_at = time.time() - 1
        db.commit()
    calls = len(remote.calls)
    remote.fail = True
    assert client.delete(base + "/sei-cache").json()["removed"] == 0
    assert client.post(base + f"/sei-items/{item['id']}/read").json()["saved"]
    assert len(remote.calls) == calls
    assert client.get(base + "/sei-items").json()["items"][0]["storage"] == "saved"


def test_offline_skips_external_files(client, remote):
    base, pid, item = imported_inventory(client, remote)
    remote.binary = True
    result = client.post(base + f"/sei-items/{item['id']}/offline").json()
    assert result == {
        "item_id": item["id"],
        "saved": False,
        "reason": "binary",
        "message": result["message"],
    }
    assert client.get(base + f"/sei-offline?process_id={pid}").json()["saved"] == 0


def test_query_keeps_every_text_offline_and_reports_disk_use(client, remote, monkeypatch):
    monkeypatch.setattr(config, "SEI_AUTO_TEXTS", True)
    base = area(client)
    pid = process(client, base)
    first = collect(client, base, pid)
    state = client.get(base + f"/sei-collections/{first}").json()
    assert state["status"] == "completed"
    assert "Textos guardados offline: 1 de 1" in state["message"]
    assert "KB no disco" in state["message"]
    status = client.get(base + f"/sei-offline?process_id={pid}").json()
    assert status["saved"] == status["readable"] == 1 and status["pending"] == []
    assert 0 < status["bytes"] == status["estimated_bytes"] == status["analysis_bytes"]
    # A new query of an unchanged listing does not read the saved text again.
    reads = sum("documento_consulta" in r.url.path for r in remote.calls)
    collect(client, base, pid, source_url="")
    assert sum("documento_consulta" in r.url.path for r in remote.calls) == reads
    # A changed document is read again; the previous saved version is kept.
    remote.listing = listing(entries=[("12345678", "Informe 5 atualizado", DOC_URL, "")])
    remote.document = document(content="Texto alterado na origem.")
    collect(client, base, pid)
    assert sum("documento_consulta" in r.url.path for r in remote.calls) == reads + 1
    item = client.get(base + "/sei-items").json()["items"][0]
    assert len(item["saved_versions"]) == 2


def test_query_skips_files_and_keeps_inventory_when_texts_fail(client, remote, monkeypatch):
    monkeypatch.setattr(config, "SEI_AUTO_TEXTS", True)
    base = area(client)
    pid = process(client, base)
    remote.binary = True
    first = collect(client, base, pid)
    state = client.get(base + f"/sei-collections/{first}").json()
    assert state["status"] == "completed"
    assert "1 arquivo (PDF ou anexo) fica no SEI" in state["message"]
    assert client.get(base + "/sei-items").json()["total"] == 3


def test_storage_reports_disk_use_of_texts_and_database(client, remote):
    base, _, item = imported_inventory(client, remote)
    empty = client.get("/api/v1/storage").json()
    assert empty["sei_saved_bytes"] == empty["sei_cache_bytes"] == 0
    text = client.post(base + f"/sei-items/{item['id']}/read").json()
    assert client.get("/api/v1/storage").json()["sei_cache_bytes"] > 0
    client.post(base + f"/sei-items/{item['id']}/contents/{text['id']}/keep")
    used = client.get("/api/v1/storage").json()
    assert used["sei_saved_bytes"] > 0 and used["sei_cache_bytes"] == 0
    assert used["sei_saved_count"] == 1
    assert used["database_bytes"] > 0 and used["free_bytes"] > 0
    assert used["total_bytes"] == used["database_bytes"] + used["originals_bytes"]


def test_data_folder_move_is_validated_and_only_scheduled(client, tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    blocked = client.post("/api/v1/storage/move", json={"path": str(tmp_path / "x")})
    assert blocked.status_code == 409
    monkeypatch.setattr(config, "ANALISEI_HOME", str(home))
    state = client.get("/api/v1/storage").json()
    assert state["relocatable"] and state["pending_move"] == ""
    assert state["data_dir"] == str(config.DATA_DIR)
    assert client.post("/api/v1/storage/move", json={"path": "relativa"}).status_code == 422
    inside = client.post("/api/v1/storage/move", json={"path": str(config.DATA_DIR / "sub")})
    assert inside.status_code == 422
    full = tmp_path.parent / "cheia"
    full.mkdir(exist_ok=True)
    (full / "arquivo").write_text("x")
    assert client.post("/api/v1/storage/move", json={"path": str(full)}).status_code == 422
    target = tmp_path.parent / "novo-local" / "dados"
    moved = client.post("/api/v1/storage/move", json={"path": str(target)})
    assert moved.status_code == 200, moved.text
    assert moved.json()["pending_move"] == str(target.resolve())
    assert not target.exists()  # nothing is copied while the app is open
    assert (home / "mudar-dados-para.txt").read_text("utf-8") == str(target.resolve())
    assert client.delete("/api/v1/storage/move").json()["pending_move"] == ""
