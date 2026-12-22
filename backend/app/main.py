import hashlib
import os
import re
import shutil
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pypdf import PdfReader
from sqlalchemy import and_, delete, func, insert, literal_column, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DBSession

from . import config
from .database import engine, get_db
from .models import (
    Analysis,
    Document,
    Job,
    Note,
    Page,
    Process,
    SavedResult,
    SeiContent,
    Source,
    analysis_processes,
)
from .processing import normalized, original_path, segment_suggestions
from .resultados import UNLINKED
from .sei_routes import router as sei_router


@asynccontextmanager
async def lifespan(_):
    # Schema changes are exclusively applied by Alembic, including for SQLite.
    with engine.connect() as connection:
        connection.exec_driver_sql("SELECT 1")
    yield


app = FastAPI(title="AnaliSEI", version="0.2.0", lifespan=lifespan)
app.include_router(sei_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)
DB = Depends(get_db)


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class AnalysisInput(Input):
    name: str = Field(min_length=1, max_length=160)
    objective: str = Field(default="", max_length=5000)


class ProcessInput(Input):
    number: str = Field(min_length=1, max_length=30)
    installation: str = Field(default="Anatel", min_length=1, max_length=120)
    subject: str = Field(default="", max_length=240)

    @field_validator("number")
    @classmethod
    def format_number(cls, value):
        if not re.fullmatch(r"[\d./-]+", value):
            raise ValueError("Informe um NUP com 17 dígitos.")
        digits = re.sub(r"\D", "", value)
        if len(digits) != 17:
            raise ValueError("Informe um NUP com 17 dígitos.")
        return f"{digits[:5]}.{digits[5:11]}/{digits[11:15]}-{digits[15:]}"


class SegmentInput(Input):
    title: str = Field(min_length=1, max_length=240)
    sei_number: str = Field(default="", max_length=40, pattern=r"^[\d]*$")
    start_page: int = Field(ge=1)
    end_page: int = Field(ge=1)


class SegmentsInput(Input):
    revision: int = Field(ge=1)
    documents: list[SegmentInput] = Field(min_length=1, max_length=500)


class NoteInput(Input):
    page: int = Field(ge=1)
    body: str = Field(min_length=1, max_length=10000)


class AssignmentInput(Input):
    revision: int = Field(ge=1)
    process_id: str | None = None


def fields(obj):
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns}


def analysis(db, analysis_id):
    row = db.get(Analysis, analysis_id)
    if not row:
        raise HTTPException(404, "Área de análise não encontrada.")
    return row


def source_in(db, analysis_id, source_id):
    analysis(db, analysis_id)
    row = db.get(Source, source_id)
    if not row or row.analysis_id != analysis_id:
        raise HTTPException(404, "Arquivo não encontrado nesta análise.")
    return row


def process_in(db, analysis_id, process_id):
    if process_id and not db.scalar(
        select(analysis_processes.c.process_id).where(
            analysis_processes.c.analysis_id == analysis_id,
            analysis_processes.c.process_id == process_id,
        )
    ):
        raise HTTPException(404, "Processo não encontrado nesta análise.")


def source_view(db, source):
    job = db.scalar(select(Job).where(Job.source_id == source.id))
    process = db.get(Process, source.process_id) if source.process_id else None
    public_job = (
        {
            key: getattr(job, key)
            for key in [
                "id",
                "status",
                "processed_pages",
                "readable_pages",
                "message",
                "attempts",
            ]
        }
        if job
        else None
    )
    return {
        **fields(source),
        "job": public_job,
        "process_number": process.number if process else None,
    }


@app.get("/api/v1/health")
def health(db: DBSession = DB):
    db.execute(select(1))
    return {
        "status": "ok",
        "version": app.version,
        "task_mode": config.TASK_MODE,
        "sei_collection_available": True,
    }


def folder_bytes(path):
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass  # removed while counting
    return total


@app.get("/api/v1/storage")
def storage(db: DBSession = DB):
    """Disk space used by the application, for the user to follow large downloads."""
    url = engine.url
    if url.get_backend_name() == "sqlite" and url.database:
        database = sum(
            os.path.getsize(url.database + suffix)
            for suffix in ("", "-wal", "-shm", "-journal")
            if os.path.exists(url.database + suffix)
        )
    else:
        database = int(db.scalar(text("select pg_database_size(current_database())")) or 0)
    saved, cached = (
        int(
            db.scalar(
                select(func.coalesce(func.sum(func.length(SeiContent.payload)), 0)).where(
                    SeiContent.saved == flag
                )
            )
            or 0
        )
        for flag in (1, 0)
    )
    originals = folder_bytes(config.DATA_DIR / "originals")
    move = pending_move()
    return {
        "data_dir": str(config.DATA_DIR),
        "relocatable": bool(config.ANALISEI_HOME) and url.get_backend_name() == "sqlite",
        "pending_move": move,
        "database_bytes": database,
        "sei_saved_bytes": saved,
        "sei_cache_bytes": cached,
        "sei_saved_count": db.scalar(select(func.count(SeiContent.id)).where(SeiContent.saved == 1))
        or 0,
        "originals_bytes": originals,
        "total_bytes": database + originals,
        "free_bytes": shutil.disk_usage(config.DATA_DIR).free,
    }


MOVE_FILE = "mudar-dados-para.txt"


class MoveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=3, max_length=400)


def pending_move():
    if not config.ANALISEI_HOME:
        return ""
    request = Path(config.ANALISEI_HOME) / MOVE_FILE
    try:
        return request.read_text("utf-8").strip() if request.exists() else ""
    except OSError:
        return ""


@app.post("/api/v1/storage/move")
def request_move(body: MoveInput, db: DBSession = DB):
    """Schedules the copy of the data folder; iniciar.ps1 does it at the next start,
    with the application closed, and keeps the old folder."""
    if not config.ANALISEI_HOME or engine.url.get_backend_name() != "sqlite":
        raise HTTPException(
            409, "Mudar o local só é possível na versão iniciada pelo iniciar.bat (sem Docker)."
        )
    target = Path(body.path.strip().strip('"'))
    if not target.is_absolute():
        raise HTTPException(
            422, "Informe o caminho completo da pasta, por exemplo D:\\AnaliSEI-dados."
        )
    target = target.resolve()
    current = config.DATA_DIR.resolve()
    if target == current:
        raise HTTPException(422, "Esta já é a pasta atual dos dados.")
    if target.is_relative_to(current) or current.is_relative_to(target):
        raise HTTPException(
            422, "Escolha uma pasta fora da pasta atual dos dados (e que não a contenha)."
        )
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise HTTPException(
            422, "A pasta escolhida já tem arquivos. Escolha uma pasta vazia ou nova."
        )
    parent = target if target.exists() else target.parent
    while not parent.exists() and parent != parent.parent:
        parent = parent.parent
    if not parent.exists():
        raise HTTPException(422, "Esse disco ou pasta não existe neste computador.")
    try:
        probe = parent / ".analisei-teste-gravacao"
        probe.write_bytes(b"ok")
        probe.unlink()
    except OSError as exc:
        raise HTTPException(422, "Não é possível gravar nessa pasta.") from exc
    needed = storage(db)["total_bytes"]
    if shutil.disk_usage(parent).free < needed * 1.1 + 50 * 1024 * 1024:
        raise HTTPException(422, "Não há espaço livre suficiente nesse disco para copiar os dados.")
    (Path(config.ANALISEI_HOME) / MOVE_FILE).write_text(str(target), "utf-8")
    return storage(db)


@app.delete("/api/v1/storage/move")
def cancel_move(db: DBSession = DB):
    if config.ANALISEI_HOME:
        (Path(config.ANALISEI_HOME) / MOVE_FILE).unlink(missing_ok=True)
    return storage(db)


@app.post("/api/v1/storage/open")
def open_folder():
    """Opens the data folder in Windows Explorer (local, single-user pilot)."""
    if os.name != "nt":
        raise HTTPException(409, "Abrir a pasta só funciona no Windows.")
    os.startfile(config.DATA_DIR)  # noqa: S606
    return {"opened": True}


@app.get("/api/v1/analyses")
def analyses(db: DBSession = DB):
    return [fields(a) for a in db.scalars(select(Analysis).order_by(Analysis.created_at.desc()))]


@app.post("/api/v1/analyses", status_code=201)
def create_analysis(body: AnalysisInput, db: DBSession = DB):
    row = Analysis(**body.model_dump())
    db.add(row)
    db.commit()
    return fields(row)


@app.get("/api/v1/analyses/{analysis_id}/processes")
def processes(analysis_id: str, db: DBSession = DB):
    analysis(db, analysis_id)
    return [
        fields(p)
        for p in db.scalars(
            select(Process)
            .join(analysis_processes, analysis_processes.c.process_id == Process.id)
            .where(analysis_processes.c.analysis_id == analysis_id)
            .order_by(Process.number)
        )
    ]


@app.post("/api/v1/analyses/{analysis_id}/processes", status_code=201)
def create_process(analysis_id: str, body: ProcessInput, db: DBSession = DB):
    analysis(db, analysis_id)
    row = db.scalar(
        select(Process).where(
            Process.number == body.number, Process.installation == body.installation
        )
    )
    if not row:
        row = Process(**body.model_dump())
        db.add(row)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            row = db.scalar(
                select(Process).where(
                    Process.number == body.number,
                    Process.installation == body.installation,
                )
            )
    linked = db.scalar(
        select(analysis_processes.c.process_id).where(
            analysis_processes.c.analysis_id == analysis_id,
            analysis_processes.c.process_id == row.id,
        )
    )
    if not linked:
        try:
            db.execute(
                insert(analysis_processes).values(analysis_id=analysis_id, process_id=row.id)
            )
            db.commit()
        except IntegrityError:
            db.rollback()
    return fields(row)


@app.get("/api/v1/analyses/{analysis_id}/sources")
def sources(analysis_id: str, db: DBSession = DB):
    analysis(db, analysis_id)
    return [
        source_view(db, s)
        for s in db.scalars(
            select(Source)
            .where(Source.analysis_id == analysis_id)
            .order_by(Source.created_at.desc())
        )
    ]


@app.post("/api/v1/analyses/{analysis_id}/imports", status_code=202)
def import_files(
    analysis_id: str,
    files: Annotated[list[UploadFile], File()],
    process_id: Annotated[str, Form()] = "",
    db: DBSession = DB,
):
    analysis(db, analysis_id)
    process_in(db, analysis_id, process_id)
    if not 1 <= len(files) <= 20:
        raise HTTPException(422, "Envie de 1 a 20 PDFs por lote.")
    results = []
    for upload in files:
        filename = Path((upload.filename or "arquivo.pdf").replace("\\", "/")).name[:240]
        filename = "".join(c for c in filename if c.isprintable()) or "arquivo.pdf"
        fd, temporary = tempfile.mkstemp(dir=config.DATA_DIR / "tmp", suffix=".pdf")
        try:
            digest, size = hashlib.sha256(), 0
            with os.fdopen(fd, "wb") as dest:
                while chunk := upload.file.read(1024 * 1024):
                    size += len(chunk)
                    if size > config.MAX_FILE_BYTES:
                        raise ValueError(
                            f"Arquivo excede {config.MAX_FILE_BYTES // (1024 * 1024)} MB."
                        )
                    digest.update(chunk)
                    dest.write(chunk)
            with open(temporary, "rb") as stream:
                if not stream.read(1024).lstrip().startswith(b"%PDF-"):
                    raise ValueError("O arquivo não é um PDF válido.")
                stream.seek(0)
                try:
                    pdf = PdfReader(stream, strict=False)
                    if pdf.is_encrypted:
                        raise ValueError("PDF protegido: forneça uma cópia sem senha.")
                    count = len(pdf.pages)
                except ValueError:
                    raise
                except Exception as exc:
                    raise ValueError("Não foi possível abrir este PDF.") from exc
            if not 1 <= count <= config.MAX_PAGES:
                raise ValueError(f"O PDF deve conter entre 1 e {config.MAX_PAGES} páginas.")
            sha = digest.hexdigest()
            previous = db.scalar(
                select(Source).where(Source.analysis_id == analysis_id, Source.sha256 == sha)
            )
            if previous:
                results.append(
                    {
                        "filename": filename,
                        "status": "duplicate",
                        "source_id": previous.id,
                        "message": "Arquivo já importado nesta análise. Exclua o PDF antigo se quiser importar novamente.",
                    }
                )
                continue
            # Atomic publish of immutable bytes; never trust the supplied filename as a path.
            try:
                os.link(temporary, original_path(sha))
            except FileExistsError:
                pass
            source = Source(
                analysis_id=analysis_id,
                process_id=process_id or None,
                sha256=sha,
                filename=filename,
                page_count=count,
                byte_count=size,
            )
            db.add(source)
            try:
                db.flush()
                doc = Document(
                    source_id=source.id,
                    title=filename,
                    start_page=1,
                    end_page=count,
                    search_text=normalized(filename),
                )
                job = Job(source_id=source.id)
                db.add_all([doc, job])
                db.commit()
            except IntegrityError:
                db.rollback()
                previous = db.scalar(
                    select(Source).where(Source.analysis_id == analysis_id, Source.sha256 == sha)
                )
                if not previous:
                    raise
                results.append(
                    {
                        "filename": filename,
                        "status": "duplicate",
                        "source_id": previous.id,
                        "message": "Arquivo já recebido por outra importação.",
                    }
                )
                continue
            if config.TASK_MODE == "celery":
                try:
                    from .worker import process

                    process.apply_async(args=[job.id], retry=False)
                except Exception:
                    # The durable job remains queued and is recovered by the scheduler.
                    job.message = "Aguardando o serviço de processamento."
                    db.commit()
            results.append(
                {
                    "filename": filename,
                    "status": "accepted",
                    "source_id": source.id,
                    "job_id": job.id,
                }
            )
        except ValueError as exc:
            results.append({"filename": filename, "status": "rejected", "message": str(exc)[:240]})
        finally:
            Path(temporary).unlink(missing_ok=True)
            upload.file.close()
    return {"items": results}


@app.delete("/api/v1/analyses/{analysis_id}/sources/{source_id}")
def delete_source(analysis_id: str, source_id: str, db: DBSession = DB):
    source_in(db, analysis_id, source_id)
    # Serialize with the worker's page writes before removing the job and its source.
    db.scalar(select(Job).where(Job.source_id == source_id).with_for_update())
    for model in (Note, Page, Document, Job):
        db.execute(delete(model).where(model.source_id == source_id))
    # Sem PDFs não vinculados, esse resultado deixaria de ser refeito e guardaria trechos do PDF.
    db.execute(
        delete(SavedResult).where(
            SavedResult.analysis_id == analysis_id, SavedResult.scope == UNLINKED
        )
    )
    db.execute(delete(Source).where(Source.id == source_id, Source.analysis_id == analysis_id))
    db.commit()
    # Immutable original bytes may be shared with another analysis or an in-flight import.
    # Keep them in the archive; a new import creates fresh records and processing state.
    return {"message": "PDF excluído desta análise. Você pode importar o arquivo novamente."}


@app.post("/api/v1/analyses/{analysis_id}/sources/{source_id}/retry", status_code=202)
def retry(analysis_id: str, source_id: str, db: DBSession = DB):
    source_in(db, analysis_id, source_id)
    job = db.scalar(select(Job).where(Job.source_id == source_id).with_for_update())
    if job.status == "running" and job.lease_until > time.time():
        raise HTTPException(409, "O arquivo ainda está sendo processado.")
    # Preserve reviewed segments and notes. Unreadable pages alone are extracted again.
    db.execute(delete(Page).where(Page.source_id == source_id, Page.method == "unreadable"))
    job.status, job.token, job.lease_until = "queued", "", 0
    job.processed_pages = db.scalar(select(func.count(Page.id)).where(Page.source_id == source_id))
    job.readable_pages = job.processed_pages
    job.message, job.updated_at = "Nova tentativa solicitada.", time.time()
    db.commit()
    return {"job_id": job.id, "status": "queued"}


@app.patch("/api/v1/analyses/{analysis_id}/sources/{source_id}/process")
def assign_process(analysis_id: str, source_id: str, body: AssignmentInput, db: DBSession = DB):
    source_in(db, analysis_id, source_id)
    process_in(db, analysis_id, body.process_id)
    changed = db.execute(
        update(Source)
        .where(Source.id == source_id, Source.revision == body.revision)
        .values(process_id=body.process_id, revision=Source.revision + 1)
    )
    if not changed.rowcount:
        db.rollback()
        raise HTTPException(409, "O arquivo mudou. Recarregue antes de salvar.")
    db.commit()
    db.expire_all()
    return source_view(db, db.get(Source, source_id))


@app.get("/api/v1/analyses/{analysis_id}/sources/{source_id}/segments")
def segments(analysis_id: str, source_id: str, db: DBSession = DB):
    source = source_in(db, analysis_id, source_id)
    docs = list(
        db.scalars(
            select(Document).where(Document.source_id == source_id).order_by(Document.start_page)
        )
    )
    pages = list(db.scalars(select(Page).where(Page.source_id == source_id).order_by(Page.number)))
    return {
        "revision": source.revision,
        "documents": [fields(d) for d in docs],
        "suggestions": segment_suggestions(pages, source.page_count),
    }


@app.put("/api/v1/analyses/{analysis_id}/sources/{source_id}/segments")
def update_segments(analysis_id: str, source_id: str, body: SegmentsInput, db: DBSession = DB):
    source = source_in(db, analysis_id, source_id)
    ordered = sorted(body.documents, key=lambda d: d.start_page)
    expected = 1
    for doc in ordered:
        if (
            doc.start_page != expected
            or doc.end_page < doc.start_page
            or doc.end_page > source.page_count
        ):
            raise HTTPException(
                422,
                "Os documentos devem cobrir todas as páginas, sem lacunas ou sobreposição.",
            )
        expected = doc.end_page + 1
    if expected != source.page_count + 1:
        raise HTTPException(422, "A separação deve incluir todas as páginas do arquivo.")
    changed = db.execute(
        update(Source)
        .where(Source.id == source_id, Source.revision == body.revision)
        .values(revision=Source.revision + 1)
    )
    if not changed.rowcount:
        db.rollback()
        raise HTTPException(409, "A separação mudou. Recarregue antes de salvar.")
    db.execute(delete(Document).where(Document.source_id == source_id))
    for doc in ordered:
        db.add(
            Document(
                source_id=source_id,
                **doc.model_dump(),
                reviewed=1,
                search_text=normalized(doc.title + " " + doc.sei_number),
            )
        )
    db.commit()
    return {
        "revision": body.revision + 1,
        "message": "Separação salva. As observações por página foram preservadas.",
    }


def text_condition(db, query):
    words = normalized(query).split()[:12]
    substring = and_(*(Page.search_text.contains(word, autoescape=True) for word in words))
    if db.bind.dialect.name == "postgresql":
        configuration = literal_column("'portuguese'")
        return or_(
            substring,
            func.to_tsvector(configuration, Page.text).op("@@")(
                func.plainto_tsquery(configuration, query)
            ),
        )
    return substring


@app.get("/api/v1/analyses/{analysis_id}/documents")
def documents(
    analysis_id: str,
    q: str = Query("", max_length=200),
    process_id: str = "",
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: DBSession = DB,
):
    analysis(db, analysis_id)
    filters = [Source.analysis_id == analysis_id]
    if process_id:
        filters.append(Source.process_id == process_id)
    matching_page = None
    if q.strip():
        matching_page = text_condition(db, q.strip())
        page_exists = (
            select(Page.id)
            .where(
                Page.source_id == Source.id,
                Page.number >= Document.start_page,
                Page.number <= Document.end_page,
                matching_page,
            )
            .exists()
        )
        filters.append(
            or_(
                Document.search_text.contains(normalized(q.strip()), autoescape=True),
                page_exists,
            )
        )
    base = select(Document).join(Source, Document.source_id == Source.id).where(*filters)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    docs = list(
        db.scalars(
            base.order_by(Source.created_at.desc(), Document.start_page).limit(limit).offset(offset)
        )
    )
    items = []
    for doc in docs:
        source = db.get(Source, doc.source_id)
        page = None
        if matching_page is not None:
            page = db.scalar(
                select(Page)
                .where(
                    Page.source_id == source.id,
                    Page.number >= doc.start_page,
                    Page.number <= doc.end_page,
                    matching_page,
                )
                .order_by(Page.number)
                .limit(1)
            )
        snippet = ""
        if page:
            first_word = normalized(q).split()[0]
            start = max(0, normalized(page.text).find(first_word) - 80)
            snippet = page.text[start : start + 260]
        items.append(
            {
                **fields(doc),
                "source": source_view(db, source),
                "match_page": page.number if page else doc.start_page,
                "snippet": snippet,
            }
        )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@app.get("/api/v1/analyses/{analysis_id}/sources/{source_id}/file")
def file(analysis_id: str, source_id: str, db: DBSession = DB):
    source = source_in(db, analysis_id, source_id)
    path = original_path(source.sha256)
    if not path.is_file():
        raise HTTPException(404, "Original não encontrado no armazenamento.")
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=source.filename,
        content_disposition_type="inline",
    )


@app.get("/api/v1/analyses/{analysis_id}/sources/{source_id}/pages/{number}")
def page(analysis_id: str, source_id: str, number: int, db: DBSession = DB):
    source = source_in(db, analysis_id, source_id)
    if not 1 <= number <= source.page_count:
        raise HTTPException(404, "Página inexistente.")
    row = db.scalar(select(Page).where(Page.source_id == source_id, Page.number == number))
    return (
        fields(row)
        if row
        else {
            "number": number,
            "text": "",
            "method": "pending",
            "warning": "Página ainda não processada.",
        }
    )


@app.get("/api/v1/analyses/{analysis_id}/sources/{source_id}/notes")
def notes(analysis_id: str, source_id: str, db: DBSession = DB):
    source_in(db, analysis_id, source_id)
    return [
        fields(n)
        for n in db.scalars(
            select(Note).where(Note.source_id == source_id).order_by(Note.created_at.desc())
        )
    ]


@app.post("/api/v1/analyses/{analysis_id}/sources/{source_id}/notes", status_code=201)
def create_note(analysis_id: str, source_id: str, body: NoteInput, db: DBSession = DB):
    source = source_in(db, analysis_id, source_id)
    if body.page > source.page_count:
        raise HTTPException(422, "Página inexistente.")
    row = Note(source_id=source_id, **body.model_dump())
    db.add(row)
    db.commit()
    return fields(row)


web_dir = os.getenv("WEB_DIR", "")
if web_dir and Path(web_dir).is_dir():
    app.mount("/", StaticFiles(directory=web_dir, html=True), name="frontend")
