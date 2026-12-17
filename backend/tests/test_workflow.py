import hashlib
import io
import time

import pytest
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import event, func, select

from app import config, processing
from app.database import Session
from app.models import Document, Job, Note, Page, Source
from app.processing import original_path, process_job


def pdf_bytes(texts):
    stream = io.BytesIO()
    canvas = Canvas(stream, pagesize=(595, 842))
    for text in texts:
        for n, line in enumerate(text.splitlines()):
            canvas.drawString(55, 780 - n * 22, line)
        canvas.showPage()
    canvas.save()
    return stream.getvalue()


def area(client, name="Pesquisa de conectividade"):
    response = client.post(
        "/api/v1/analyses",
        json={"name": name, "objective": "Analisar os processos em conjunto."},
    )
    assert response.status_code == 201
    return f"/api/v1/analyses/{response.json()['id']}"


def upload(client, base, data=None, filename="processo.pdf", process_id=""):
    result = client.post(
        base + "/imports",
        files=[
            (
                "files",
                (
                    filename,
                    data
                    or pdf_bytes(
                        [
                            "Pesquisa de preços de conectividade escolar.",
                            "A decisão técnica autorizou o prosseguimento da contratação.",
                        ]
                    ),
                    "application/pdf",
                ),
            )
        ],
        data={"process_id": process_id},
    )
    assert result.status_code == 202, result.text
    return result.json()["items"][0]


def processed(client, base, data=None):
    item = upload(client, base, data)
    process_job(item["job_id"])
    return item


def test_empty_start_and_validation(client):
    assert client.get("/api/v1/analyses").json() == []
    assert client.post("/api/v1/analyses", json={"name": "   "}).status_code == 422
    assert client.post("/api/v1/analyses", json={"name": "A", "unknown": True}).status_code == 422


def test_original_preserved_filename_and_page_reference(client):
    base = area(client)
    data = pdf_bytes(
        [
            "Primeira página: termos da contratação.",
            "Segunda página: memória de cálculo detalhada.",
        ]
    )
    item = upload(client, base, data, "../../original.pdf")
    process_job(item["job_id"])
    source = client.get(base + "/sources").json()[0]
    assert source["filename"] == "original.pdf"
    assert source["sha256"] == hashlib.sha256(data).hexdigest()
    assert client.get(base + f"/sources/{item['source_id']}/file").content == data
    found = client.get(base + "/documents", params={"q": "memoria"}).json()
    assert found["total"] == 1
    assert found["items"][0]["match_page"] == 2
    assert "cálculo" in found["items"][0]["snippet"]
    assert source["job"]["readable_pages"] == 2


def test_invalid_and_encrypted_pdf_and_batch_partial(client):
    base = area(client)
    writer = PdfWriter()
    writer.add_page(PdfReader(io.BytesIO(pdf_bytes(["Conteúdo protegido por senha."]))).pages[0])
    writer.encrypt("segredo")
    encrypted = io.BytesIO()
    writer.write(encrypted)
    result = client.post(
        base + "/imports",
        files=[
            (
                "files",
                (
                    "valido.pdf",
                    pdf_bytes(["Conteúdo público a ser analisado."]),
                    "application/pdf",
                ),
            ),
            ("files", ("invalido.pdf", b"<html>not pdf</html>", "application/pdf")),
            ("files", ("senha.pdf", encrypted.getvalue(), "application/pdf")),
        ],
    ).json()["items"]
    assert [i["status"] for i in result] == ["accepted", "rejected", "rejected"]
    assert "senha" in result[2]["message"]
    assert len(client.get(base + "/sources").json()) == 1
    assert list((config.DATA_DIR / "tmp").iterdir()) == []


def test_limits_and_corrupt_pdf(client, monkeypatch):
    base = area(client)
    monkeypatch.setattr(config, "MAX_FILE_BYTES", 100)
    assert upload(client, base)["status"] == "rejected"
    monkeypatch.setattr(config, "MAX_FILE_BYTES", 100000)
    monkeypatch.setattr(config, "MAX_PAGES", 1)
    assert upload(client, base)["status"] == "rejected"
    assert upload(client, base, b"%PDF-1.7\ncorrompido")["status"] == "rejected"
    assert client.get(base + "/sources").json() == []


def test_duplicate_is_idempotent_and_separate_analyses_are_isolated(client):
    a, b = area(client, "A"), area(client, "B")
    data = pdf_bytes(["Documento de teste para identificar duplicidade."])
    first = processed(client, a, data)
    second = upload(client, a, data, "outro-nome.pdf")
    third = upload(client, b, data)
    assert second["status"] == "duplicate"
    assert second["source_id"] == first["source_id"]
    assert third["source_id"] != first["source_id"]
    assert len(list((config.DATA_DIR / "originals").iterdir())) == 1
    for suffix in ["file", "notes", "segments", "pages/1"]:
        assert client.get(b + f"/sources/{first['source_id']}/{suffix}").status_code == 404
    assert (
        client.post(
            b + f"/sources/{first['source_id']}/notes", json={"page": 1, "body": "X"}
        ).status_code
        == 404
    )
    assert client.get(b + "/documents", params={"q": "duplicidade"}).json()["total"] == 0


def test_processes_many_to_many_and_filter(client):
    a, b = area(client, "A"), area(client, "B")
    body = {
        "installation": "Anatel",
        "number": "53500000001202610",
        "subject": "Pesquisa de preços",
    }
    p = client.post(a + "/processes", json=body)
    assert p.status_code == 201
    assert p.json()["number"] == "53500.000001/2026-10"
    assert client.post(b + "/processes", json=body).json()["id"] == p.json()["id"]
    assert len(client.get(a + "/processes").json()) == 1
    one = upload(client, a, process_id=p.json()["id"])
    process_job(one["job_id"])
    processed(client, a, pdf_bytes(["Outro processo sem o termo pesquisado."]))
    response = client.get(
        a + "/documents", params={"process_id": p.json()["id"], "q": "conectividade"}
    )
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["source"]["process_number"] == p.json()["number"]
    assert client.post(a + "/processes", json={**body, "number": "123"}).status_code == 422


def test_segmentation_revision_and_notes_preserved(client):
    base = area(client)
    item = processed(client, base)
    prefix = base + f"/sources/{item['source_id']}"
    note = client.post(
        prefix + "/notes", json={"page": 2, "body": "Conferir a decisão na página 2."}
    )
    assert note.status_code == 201
    payload = {
        "revision": 1,
        "documents": [
            {
                "title": "Pesquisa de preços",
                "sei_number": "12345678",
                "start_page": 1,
                "end_page": 1,
            },
            {
                "title": "Decisão",
                "sei_number": "12345679",
                "start_page": 2,
                "end_page": 2,
            },
        ],
    }
    assert client.put(prefix + "/segments", json=payload).status_code == 200
    assert client.put(prefix + "/segments", json=payload).status_code == 409
    docs = client.get(base + "/documents").json()["items"]
    assert len(docs) == 2
    assert all(d["reviewed"] == 1 for d in docs)
    assert client.get(base + "/documents", params={"q": "12345679"}).json()["total"] == 1
    assert client.get(prefix + "/notes").json()[0]["page"] == 2
    assert client.post(prefix + "/notes", json={"page": 3, "body": "Inválido"}).status_code == 422


@pytest.mark.parametrize("ranges", [[(1, 1)], [(1, 2), (2, 2)], [(2, 2)], [(1, 3)], [(1, 0)]])
def test_invalid_segmentation_is_atomic(client, ranges):
    base = area(client)
    item = processed(client, base)
    prefix = base + f"/sources/{item['source_id']}"
    response = client.put(
        prefix + "/segments",
        json={
            "revision": 1,
            "documents": [
                {"title": "Documento", "start_page": a, "end_page": b} for a, b in ranges
            ],
        },
    )
    assert response.status_code == 422
    state = client.get(prefix + "/segments").json()
    assert state["revision"] == 1
    assert len(state["documents"]) == 1


def test_footer_suggestion_requires_explicit_footer(client):
    base = area(client)
    item = processed(
        client,
        base,
        pdf_bytes(
            [
                "Justificativa da contratação de serviços.\nInforme 114 (16422280) SEI 53500.000001/2026-10 / pg. 1",
                "Resultado da avaliação técnica do serviço.\nDecisão 12 (16422281) SEI 53500.000001/2026-10 / pg. 2",
            ]
        ),
    )
    prefix = base + f"/sources/{item['source_id']}"
    state = client.get(prefix + "/segments").json()
    assert len(state["suggestions"]) == 2
    assert state["suggestions"][0]["sei_number"] == "16422280"
    assert len(state["documents"]) == 1  # suggestions do not silently rewrite the catalogue


def test_worker_idempotency_and_recovery(client):
    base = area(client)
    item = processed(client, base)
    process_job(item["job_id"])
    with Session() as db:
        assert db.get(Job, item["job_id"]).attempts == 1
        assert db.scalar(select(func.count(Page.id))) == 2
    item2 = upload(client, base, pdf_bytes(["Documento recuperado depois da interrupção."]))
    with Session() as db:
        job = db.get(Job, item2["job_id"])
        job.status, job.lease_until, job.token = "running", time.time() - 1, "previous"
        db.commit()
    process_job(item2["job_id"])
    with Session() as db:
        assert db.get(Job, item2["job_id"]).status == "completed"


def test_ocr_failure_is_partial_and_retry_preserves_review(client, monkeypatch):
    base = area(client)
    monkeypatch.setattr(processing, "extract_page", lambda _: ("", "unreadable", "Sem OCR."))
    item = processed(client, base, pdf_bytes(["Página cujo OCR não está disponível."]))
    prefix = base + f"/sources/{item['source_id']}"
    source = client.get(base + "/sources").json()[0]
    assert source["job"]["status"] == "partial"
    assert source["job"]["readable_pages"] == 0
    client.put(
        prefix + "/segments",
        json={
            "revision": 1,
            "documents": [{"title": "Título revisado", "start_page": 1, "end_page": 1}],
        },
    )
    monkeypatch.setattr(
        processing,
        "extract_page",
        lambda _: ("Texto recuperado após nova tentativa de leitura.", "ocr", ""),
    )
    assert client.post(prefix + "/retry").status_code == 202
    process_job(item["job_id"])
    assert client.get(base + "/sources").json()[0]["job"]["status"] == "completed"
    assert client.get(base + "/documents").json()["items"][0]["title"] == "Título revisado"


def test_search_treats_wildcards_as_literals_and_paginates(client):
    base = area(client)
    processed(client, base)
    processed(client, base, pdf_bytes(["Um segundo documento com conteúdo diferente."]))
    assert client.get(base + "/documents", params={"q": "%"}).json()["total"] == 0
    assert client.get(base + "/documents", params={"q": "' OR 1=1 --"}).json()["total"] == 0
    page1 = client.get(base + "/documents", params={"limit": 1}).json()
    page2 = client.get(base + "/documents", params={"limit": 1, "offset": 1}).json()
    assert page1["total"] == 2
    assert page1["items"][0]["id"] != page2["items"][0]["id"]


def test_foreign_process_cannot_be_assigned(client):
    a, b = area(client, "A"), area(client, "B")
    p = client.post(a + "/processes", json={"number": "53500.000001/2026-10"}).json()
    item = upload(client, b)
    assert (
        client.patch(
            b + f"/sources/{item['source_id']}/process",
            json={"process_id": p["id"], "revision": 1},
        ).status_code
        == 404
    )


def test_original_path_cannot_escape_storage():
    with pytest.raises(ValueError):
        original_path("../../arquivo")


def test_real_scanned_pdf_ocr_when_available(client, monkeypatch):
    import shutil

    import pytesseract
    from PIL import Image, ImageDraw, ImageFont

    if not shutil.which("tesseract") or "eng" not in pytesseract.get_languages():
        pytest.skip("Tesseract com idioma inglês não está instalado neste ambiente.")
    monkeypatch.setattr(config, "OCR_LANG", "eng")
    image = Image.new("RGB", (1400, 400), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=48)
    draw.text((35, 90), "PRICE RESEARCH FOR SCHOOL INTERNET", font=font, fill="black")
    stream = io.BytesIO()
    pdf = Canvas(stream, pagesize=(595, 842))
    pdf.drawInlineImage(image, 30, 250, width=535, height=400)
    # Native footer must not hide the scanned body from OCR.
    pdf.drawString(40, 40, "Documento (12345678) SEI 53500.000001/2026-10 / pg. 1")
    pdf.save()
    base = area(client)
    item = processed(client, base, stream.getvalue())
    state = client.get(base + "/sources").json()[0]
    assert state["job"]["status"] == "completed"
    page = client.get(base + f"/sources/{item['source_id']}/pages/1").json()
    assert page["method"] == "ocr"
    assert "SCHOOL" in page["text"].upper()


@pytest.mark.parametrize("invalid", ["\x00", "\ud800"])
@pytest.mark.parametrize("method", ["text", "ocr"])
def test_invalid_extracted_text_does_not_stop_at_page_six(client, monkeypatch, invalid, method):
    from psycopg.adapt import PyFormat, Transformer

    base = area(client)
    data = pdf_bytes([f"Conteúdo útil da página {n} para pesquisa." for n in range(1, 8)])
    item = upload(client, base, data)
    extract = processing.extract_page

    def extract_with_invalid_character(page):
        text, _, warning = extract(page)
        if page.page_number == 6:
            text += f" Texto com caractere inválido: {invalid} fim."
        return text, method, warning

    def postgres_text_guard(_mapper, _connection, target):
        # Use the real PostgreSQL driver's text adaptation even on the SQLite test DB.
        for text in (target.text, target.search_text):
            Transformer().get_dumper(text, PyFormat.TEXT).dump(text)

    monkeypatch.setattr(processing, "extract_page", extract_with_invalid_character)
    event.listen(Page, "before_insert", postgres_text_guard)
    try:
        process_job(item["job_id"])
    finally:
        event.remove(Page, "before_insert", postgres_text_guard)

    state = client.get(base + "/sources").json()[0]
    assert state["job"]["status"] == "completed"
    assert state["job"]["processed_pages"] == state["job"]["readable_pages"] == 7
    with Session() as db:
        page = db.scalar(select(Page).where(Page.source_id == item["source_id"], Page.number == 6))
        assert invalid not in page.text
        assert "�" in page.text
        assert page.method == method
        assert "confira o original" in page.warning
    assert client.get(base + f"/sources/{item['source_id']}/file").content == data


def test_failed_write_is_logged_and_celery_reports_failure_then_retry_resumes(client, caplog):
    from app.worker import process

    base = area(client)
    data = pdf_bytes([f"Página {n} com texto de teste para leitura." for n in range(1, 8)])
    item = upload(client, base, data)

    def fail_on_sixth_page(_mapper, _connection, target):
        if target.number == 6:
            raise RuntimeError("Falha simulada na gravação da sexta página")

    event.listen(Page, "before_insert", fail_on_sixth_page)
    try:
        result = process.apply(args=[item["job_id"]], throw=False)
    finally:
        event.remove(Page, "before_insert", fail_on_sixth_page)

    assert result.state == "FAILURE"
    assert "Falha simulada na gravação da sexta página" in caplog.text
    assert "página=6 etapa=gravação do texto" in caplog.text
    with Session() as db:
        job = db.get(Job, item["job_id"])
        assert job.status == "failed"
        assert job.processed_pages == 5
        assert "página 6" in job.message
        saved_ids = set(db.scalars(select(Page.id).where(Page.source_id == item["source_id"])))
        assert len(saved_ids) == 5

    assert client.post(base + f"/sources/{item['source_id']}/retry").status_code == 202
    result = process.apply(args=[item["job_id"]], throw=True)
    assert result.state == "SUCCESS"
    with Session() as db:
        job = db.get(Job, item["job_id"])
        assert job.status == "completed"
        assert job.processed_pages == job.readable_pages == 7
        page_ids = set(db.scalars(select(Page.id).where(Page.source_id == item["source_id"])))
        assert len(page_ids) == 7
        assert saved_ids <= page_ids
    assert client.get(base + f"/sources/{item['source_id']}/file").content == data


def test_delete_import_cleans_analysis_records_and_allows_reimport(client):
    base = area(client)
    data = pdf_bytes(["Conteúdo do PDF antigo a ser removido da análise."])
    item = processed(client, base, data)
    prefix = base + f"/sources/{item['source_id']}"
    assert (
        client.post(prefix + "/notes", json={"page": 1, "body": "Observação antiga."}).status_code
        == 201
    )
    assert client.delete(prefix).status_code == 200
    assert client.get(base + "/sources").json() == []
    assert client.get(base + "/documents").json()["total"] == 0
    for suffix in ("file", "notes", "segments", "pages/1"):
        assert client.get(prefix + "/" + suffix).status_code == 404
    with Session() as db:
        assert db.get(Source, item["source_id"]) is None
        for model in (Document, Job, Note, Page):
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(model)
                    .where(model.source_id == item["source_id"])
                )
                == 0
            )
    fresh = processed(client, base, data)
    assert fresh["status"] == "accepted"
    assert fresh["source_id"] != item["source_id"]
    assert fresh["job_id"] != item["job_id"]
    assert client.get(base + "/sources").json()[0]["job"]["status"] == "completed"
    assert client.get(base + f"/sources/{fresh['source_id']}/file").content == data


def test_delete_import_is_scoped_and_preserves_shared_original(client):
    a, b = area(client, "A"), area(client, "B")
    data = pdf_bytes(["Original compartilhado entre duas áreas de análise."])
    first = processed(client, a, data)
    other = processed(client, b, data)
    assert client.delete(b + f"/sources/{first['source_id']}").status_code == 404
    assert len(client.get(a + "/sources").json()) == 1
    assert client.delete(a + f"/sources/{first['source_id']}").status_code == 200
    assert client.get(b + f"/sources/{other['source_id']}/file").content == data
    assert client.get(b + "/sources").json()[0]["job"]["status"] == "completed"
    assert client.get(b + "/documents").json()["total"] == 1


def test_delete_queued_import_does_not_reappear_when_worker_receives_old_task(client):
    base = area(client)
    item = upload(client, base)
    assert client.delete(base + f"/sources/{item['source_id']}").status_code == 200
    assert process_job(item["job_id"]) is None
    assert client.get(base + "/sources").json() == []


def test_delete_during_extraction_stops_worker_without_recreating_pages(client, monkeypatch):
    base = area(client)
    item = upload(client, base)
    extract = processing.extract_page

    def delete_while_reading(page):
        assert client.delete(base + f"/sources/{item['source_id']}").status_code == 200
        return extract(page)

    monkeypatch.setattr(processing, "extract_page", delete_while_reading)
    assert process_job(item["job_id"]) is None
    assert client.get(base + "/sources").json() == []
    with Session() as db:
        assert db.scalar(select(func.count(Page.id))) == 0
        assert db.get(Job, item["job_id"]) is None
