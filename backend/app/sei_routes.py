import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import config
from .assuntos import subjects_by_process
from .atores import KINDS, ROLES, by_process, identify, review_view, save_review
from .database import get_db
from .models import (
    ActorReview,
    Analysis,
    Document,
    Process,
    SeiCollection,
    SeiContent,
    SeiItem,
    Source,
    analysis_processes,
)
from .resultados import UNLINKED
from .sei_connector import SEARCH_URL, SeiError, norm, result_links, safe_url
from .sei_service import (
    content_view,
    keep_offline,
    offline_candidates,
    read_item,
    saved_bytes,
    unpack,
)
from .text_search import search
from .tramitacao import measure, summarize

router = APIRouter(prefix="/api/v1/analyses/{analysis_id}")
DB = Depends(get_db)


class CollectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    process_ids: list[str] = Field(min_length=1, max_length=20)
    source_url: str = Field(default="", max_length=5000)


class ResultsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    markup: str = Field(min_length=1, max_length=4_000_000)


class ActorReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    keys: list[Annotated[str, Field(min_length=1, max_length=300)]] = Field(
        min_length=1, max_length=200
    )
    status: Literal["confirmed", "corrected", "discarded", "joined"]
    name: str = Field(default="", max_length=250)
    kind: str = Field(default="", max_length=20)
    role: str = Field(default="", max_length=40)
    position: str = Field(default="", max_length=250)
    target: str = Field(default="", max_length=300)


def require_analysis(db, analysis_id):
    if db.get(Analysis, analysis_id) is None:
        raise HTTPException(404, "Área de análise não encontrada.")


def require_item(db, analysis_id, item_id):
    require_analysis(db, analysis_id)
    row = db.get(SeiItem, item_id)
    if row is None or row.analysis_id != analysis_id:
        raise HTTPException(404, "Item não encontrado nesta análise.")
    return row


def collection_view(db, row):
    return {
        key: getattr(row, key)
        for key in (
            "id",
            "analysis_id",
            "process_id",
            "status",
            "message",
            "item_count",
            "new_count",
            "changed_count",
            "attempts",
            "created_at",
            "updated_at",
        )
    } | {
        "process_number": db.get(Process, row.process_id).number,
        "source_url": row.source_url or SEARCH_URL,
    }


@router.post("/sei-collections", status_code=202)
def create_collections(analysis_id: str, body: CollectionInput, db: Session = DB):
    require_analysis(db, analysis_id)
    ids = list(dict.fromkeys(body.process_ids))
    source_url = ""
    if body.source_url:
        if len(ids) != 1:
            raise HTTPException(422, "Selecione um único processo ao informar o link público.")
        try:
            source_url = safe_url(body.source_url)
        except SeiError as exc:
            raise HTTPException(422, str(exc)) from exc
        if "/md_pesq_processo_exibir.php?" not in source_url:
            raise HTTPException(
                422, "Informe o link da listagem do processo na pesquisa pública do SEI."
            )
    processes = list(
        db.scalars(
            select(Process)
            .join(analysis_processes, analysis_processes.c.process_id == Process.id)
            .where(analysis_processes.c.analysis_id == analysis_id, Process.id.in_(ids))
            .with_for_update()
        )
    )
    if len(processes) != len(ids):
        raise HTTPException(404, "Processo não encontrado nesta análise.")
    if any(p.installation.strip().casefold() != "anatel" for p in processes):
        raise HTTPException(
            422, "A consulta pública está disponível apenas para processos da Anatel."
        )
    return {"items": enqueue(db, analysis_id, processes, {p.id: source_url for p in processes})}


def enqueue(db, analysis_id, processes, links):
    result = []
    for process in processes:
        source_url = links.get(process.id, "")
        existing = db.scalar(
            select(SeiCollection).where(
                SeiCollection.analysis_id == analysis_id,
                SeiCollection.process_id == process.id,
                SeiCollection.status.in_(["queued", "running"]),
            )
        )
        if existing is None:
            row = SeiCollection(
                analysis_id=analysis_id, process_id=process.id, source_url=source_url
            )
            db.add(row)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                row = db.scalar(
                    select(SeiCollection).where(
                        SeiCollection.analysis_id == analysis_id,
                        SeiCollection.process_id == process.id,
                        SeiCollection.status.in_(["queued", "running"]),
                    )
                )
                if row is None:
                    raise
            if config.TASK_MODE == "celery":
                try:
                    from .worker import collect

                    collect.apply_async(args=[row.id], retry=False)
                except Exception:
                    pass  # Durable queued record is recovered by the scheduler.
        else:
            row = existing
            if source_url and row.status == "queued" and row.source_url != source_url:
                row.source_url = source_url
                db.commit()
        result.append(collection_view(db, row))
    return result


@router.post("/sei-collections/from-results", status_code=202)
def create_collections_from_results(analysis_id: str, body: ResultsInput, db: Session = DB):
    """Queue every process of the analysis found in a pasted SEI results page.

    The user runs the search and the verification on the official page; this only reads the
    signed listing links that the results page already contains.
    """
    require_analysis(db, analysis_id)
    try:
        links = result_links(body.markup)
    except SeiError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not links:
        raise HTTPException(
            422,
            "O conteúdo colado não trouxe links de processos. Na página de resultados da "
            "pesquisa pública, selecione tudo, copie e cole novamente.",
        )
    processes = list(
        db.scalars(
            select(Process)
            .join(analysis_processes, analysis_processes.c.process_id == Process.id)
            .where(analysis_processes.c.analysis_id == analysis_id)
            .order_by(Process.number)
        )
    )
    anatel = [p for p in processes if p.installation.strip().casefold() == "anatel"]
    matched = [p for p in anatel if p.number in links]
    if not matched:
        raise HTTPException(
            422, "Nenhum processo da Anatel desta análise aparece nos resultados colados."
        )
    if len(matched) > 50:
        raise HTTPException(422, "Cole uma página de resultados por vez (até 50 processos).")
    known = {p.number for p in processes}
    return {
        "items": enqueue(db, analysis_id, matched, {p.id: links[p.number] for p in matched}),
        "matched": [p.number for p in matched],
        "missing": [p.number for p in anatel if p.number not in links],
        "ignored": len([n for n in links if n not in known]),
    }


@router.get("/sei-collections")
def list_collections(analysis_id: str, db: Session = DB):
    require_analysis(db, analysis_id)
    rows = db.scalars(
        select(SeiCollection)
        .where(SeiCollection.analysis_id == analysis_id)
        .order_by(SeiCollection.created_at.desc())
        .limit(40)
    )
    return [collection_view(db, row) for row in rows]


@router.get("/sei-collections/{collection_id}")
def get_collection(analysis_id: str, collection_id: str, db: Session = DB):
    require_analysis(db, analysis_id)
    row = db.get(SeiCollection, collection_id)
    if row is None or row.analysis_id != analysis_id:
        raise HTTPException(404, "Consulta não encontrada nesta análise.")
    return {**collection_view(db, row), "snapshot": unpack(row.snapshot) if row.snapshot else []}


@router.get("/processes/{process_id}/tramitacao")
def get_tramitacao(analysis_id: str, process_id: str, db: Session = DB):
    require_analysis(db, analysis_id)
    process = db.get(Process, process_id)
    if process is None:
        raise HTTPException(404, "Processo não encontrado.")
    row = db.scalar(
        select(SeiCollection)
        .where(
            SeiCollection.analysis_id == analysis_id,
            SeiCollection.process_id == process_id,
            SeiCollection.status.in_(["completed", "partial"]),
        )
        .order_by(SeiCollection.updated_at.desc())
    )
    base = {"process_id": process_id, "process_number": process.number}
    if row is None:
        return base | {
            "status": "not_collected",
            "message": "Consulte o processo no SEI para ler os andamentos.",
        }
    if row.activities is None:
        return base | {
            "status": "not_collected",
            "message": "Esta consulta é anterior à leitura de andamentos. Atualize o processo no SEI.",
        }
    activities = unpack(row.activities)
    if activities is None:
        return base | {
            "status": "unavailable",
            "message": "A listagem pública deste processo não exibe a lista de andamentos.",
        }
    return base | {"status": "ok", "collected_at": row.updated_at, **summarize(activities)}


@router.get("/tramitacao")
def compare_tramitacao(analysis_id: str, db: Session = DB):
    """Tempo e movimentação dos processos da análise que têm andamentos lidos."""
    require_analysis(db, analysis_id)
    latest = {}
    for collection_id, process_id in db.execute(
        select(SeiCollection.id, SeiCollection.process_id)
        .where(
            SeiCollection.analysis_id == analysis_id,
            SeiCollection.status.in_(["completed", "partial"]),
        )
        .order_by(SeiCollection.updated_at.desc())
    ):
        latest.setdefault(process_id, collection_id)
    result = []
    for process_id, collection_id in latest.items():
        packed = db.scalar(
            select(SeiCollection.activities).where(SeiCollection.id == collection_id)
        )
        activities = unpack(packed) if packed is not None else None
        if activities:
            result.append({"process_id": process_id, **measure(activities)})
    return result


@router.get("/atores")
def list_actors(analysis_id: str, process_id: str = "", db: Session = DB):
    """Atores e partes interessadas de um processo ou de toda a análise, com as fontes."""
    require_analysis(db, analysis_id)
    if process_id not in ("", UNLINKED) and not db.scalar(
        select(analysis_processes.c.process_id).where(
            analysis_processes.c.analysis_id == analysis_id,
            analysis_processes.c.process_id == process_id,
        )
    ):
        raise HTTPException(404, "Processo não encontrado nesta análise.")
    return identify(db, analysis_id, process_id)


@router.get("/atores/processos")
def list_actors_by_process(analysis_id: str, db: Session = DB):
    require_analysis(db, analysis_id)
    return by_process(db, analysis_id)


@router.get("/assuntos")
def list_subjects(analysis_id: str, db: Session = DB):
    """Assunto principal e demanda de cada processo, reconhecidos nos textos disponíveis."""
    require_analysis(db, analysis_id)
    return subjects_by_process(db, analysis_id)


@router.put("/atores/revisao")
def review_actor(analysis_id: str, body: ActorReviewInput, db: Session = DB):
    require_analysis(db, analysis_id)
    if body.kind and body.kind not in KINDS:
        raise HTTPException(422, "Tipo de ator desconhecido.")
    if body.role and body.role not in ROLES:
        raise HTTPException(422, "Papel desconhecido.")
    if body.status == "joined" and (not body.target or body.target in body.keys):
        raise HTTPException(422, "Escolha outro ator para juntar.")
    return review_view(save_review(db, analysis_id, body.keys, body.model_dump(exclude={"keys"})))


@router.delete("/atores/revisao/{review_id}")
def undo_actor_review(analysis_id: str, review_id: str, db: Session = DB):
    """Desfaz a correção; o ator volta a aparecer como foi identificado."""
    row = db.get(ActorReview, review_id)
    if row is None or row.analysis_id != analysis_id:
        raise HTTPException(404, "Correção não encontrada nesta análise.")
    db.delete(row)
    db.commit()
    return {"undone": True}


@router.get("/sei-items")
def list_items(
    analysis_id: str,
    q: str = "",
    process_id: str = "",
    include_missing: bool = False,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    db: Session = DB,
):
    require_analysis(db, analysis_id)
    conditions = [SeiItem.analysis_id == analysis_id]
    if not include_missing:
        conditions.append(SeiItem.present == 1)
    if process_id:
        conditions.append(SeiItem.process_id == process_id)
    for word in norm(q).split()[:12]:
        conditions.append(SeiItem.search_text.contains(word, autoescape=True))
    query = select(SeiItem).where(*conditions)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = list(
        db.scalars(
            query.order_by(SeiItem.last_seen.desc(), SeiItem.number).offset(offset).limit(limit)
        )
    )
    ids = [row.id for row in rows]
    versions = (
        list(
            db.scalars(
                select(SeiContent)
                .where(SeiContent.item_id.in_(ids))
                .order_by(SeiContent.fetched_at.desc())
            )
        )
        if ids
        else []
    )
    matches = (
        db.execute(
            select(Document, Source)
            .join(Source, Source.id == Document.source_id)
            .where(
                Source.analysis_id == analysis_id,
                Document.sei_number.in_([row.number for row in rows]),
            )
        ).all()
        if ids
        else []
    )
    process_numbers = (
        {
            p.id: p.number
            for p in db.scalars(
                select(Process).where(Process.id.in_([row.process_id for row in rows]))
            )
        }
        if ids
        else {}
    )
    result = []
    for row in rows:
        saved = [
            {"id": v.id, "fetched_at": v.fetched_at, "sha256": v.sha256}
            for v in versions
            if v.item_id == row.id and v.saved
        ]
        cached = any(v.item_id == row.id and v.expires_at > time.time() for v in versions)
        result.append(
            {
                key: getattr(row, key)
                for key in (
                    "id",
                    "process_id",
                    "number",
                    "kind",
                    "title",
                    "document_date",
                    "included_date",
                    "unit",
                    "url",
                    "access",
                    "restriction",
                    "change",
                    "present",
                    "first_seen",
                    "last_seen",
                )
            }
            | {
                "process_number": process_numbers[row.process_id],
                "saved_versions": saved,
                "storage": "saved" if saved else "cached" if cached else "listed",
                "pdf_matches": [
                    {"source_id": s.id, "page": d.start_page, "title": d.title}
                    for d, s in matches
                    if d.sei_number == row.number and s.process_id == row.process_id
                ],
            }
        )
    return {"items": result, "total": total}


@router.get("/text-search")
def text_search(
    analysis_id: str,
    q: Annotated[str, Query(max_length=300)] = "",
    process_id: str = "",
    origin: Annotated[str, Query(pattern="^(all|pdf|sei)$")] = "all",
    variations: bool = True,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    db: Session = DB,
):
    require_analysis(db, analysis_id)
    return search(db, analysis_id, q, process_id, origin, variations, offset, limit)


@router.post("/sei-items/{item_id}/read")
def read_text(analysis_id: str, item_id: str, db: Session = DB):
    item = require_item(db, analysis_id, item_id)
    try:
        return read_item(db, item)
    except SeiError as exc:
        raise HTTPException(
            409 if exc.code in {"binary", "interaction_required"} else 502, str(exc)
        ) from exc


@router.get("/sei-items/{item_id}/contents/{content_id}")
def get_text(analysis_id: str, item_id: str, content_id: str, db: Session = DB):
    require_item(db, analysis_id, item_id)
    row = db.get(SeiContent, content_id)
    if row is None or row.item_id != item_id or (not row.saved and row.expires_at <= time.time()):
        raise HTTPException(404, "Versão textual não disponível. Abra o texto novamente.")
    return content_view(row)


@router.post("/sei-items/{item_id}/contents/{content_id}/keep")
def keep_text(analysis_id: str, item_id: str, content_id: str, db: Session = DB):
    require_item(db, analysis_id, item_id)
    row = db.scalar(
        select(SeiContent)
        .where(SeiContent.id == content_id, SeiContent.item_id == item_id)
        .with_for_update()
    )
    if row is None or (not row.saved and row.expires_at <= time.time()):
        raise HTTPException(410, "O cache expirou. Abra o texto novamente antes de salvar.")
    row.saved = 1
    db.commit()
    return content_view(row)


@router.get("/sei-offline")
def offline_status(analysis_id: str, process_id: str = "", db: Session = DB):
    require_analysis(db, analysis_id)
    items, saved = offline_candidates(db, analysis_id, process_id)
    count = sum(1 for i in items if i.id in saved)
    size = saved_bytes(db, analysis_id, process_id)
    return {
        "readable": len(items),
        "saved": count,
        # Compressed texts kept in the database; the estimate uses the average saved text.
        "bytes": size,
        "estimated_bytes": size + (size // count if count else 0) * (len(items) - count),
        "analysis_bytes": saved_bytes(db, analysis_id),
        "pending": [
            {"id": i.id, "number": i.number, "process_id": i.process_id}
            for i in items
            if i.id not in saved
        ],
    }


@router.post("/sei-items/{item_id}/offline")
def save_offline(analysis_id: str, item_id: str, db: Session = DB):
    item = require_item(db, analysis_id, item_id)
    try:
        return keep_offline(db, item)
    except SeiError as exc:
        db.rollback()
        # Refusal from the origin stops the batch; other failures skip only this item.
        if exc.code == "interaction_required":
            raise HTTPException(409, str(exc)) from exc
        return {"item_id": item.id, "saved": False, "reason": exc.code, "message": str(exc)}


@router.delete("/sei-cache")
def clear_cache(analysis_id: str, db: Session = DB):
    require_analysis(db, analysis_id)
    db.scalar(select(Analysis).where(Analysis.id == analysis_id).with_for_update())
    ids = select(SeiItem.id).where(SeiItem.analysis_id == analysis_id)
    removed = db.execute(
        delete(SeiContent).where(SeiContent.item_id.in_(ids), SeiContent.saved == 0)
    )
    db.commit()
    return {
        "removed": removed.rowcount,
        "message": "Cache limpo. Inventário e textos salvos foram preservados.",
    }
