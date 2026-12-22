import hashlib
import json
import logging
import time
import uuid
import zlib

from sqlalchemy import and_, delete, func, or_, select, update

from . import config
from .database import Session
from .models import Analysis, Process, SeiCollection, SeiContent, SeiItem
from .sei_connector import AnatelClient, SeiError, norm

logger = logging.getLogger(__name__)


def pack(value):
    return zlib.compress(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8"))


def unpack(value):
    return json.loads(zlib.decompress(value))


def collect_inventory(collection_id):
    token, now = str(uuid.uuid4()), time.time()
    with Session() as db:
        claimed = db.execute(
            update(SeiCollection)
            .where(
                SeiCollection.id == collection_id,
                or_(
                    SeiCollection.status == "queued",
                    and_(SeiCollection.status == "running", SeiCollection.lease_until < now),
                ),
            )
            .values(
                status="running",
                token=token,
                lease_until=now + 300,
                updated_at=now,
                attempts=SeiCollection.attempts + 1,
                message="Consultando a listagem pública do SEI.",
            )
        )
        db.commit()
        if not claimed.rowcount:
            return
        collection = db.get(SeiCollection, collection_id)
        process = db.get(Process, collection.process_id)
        number = process.number
        source_url = collection.source_url
        if not source_url:
            previous = db.scalar(
                select(SeiCollection)
                .where(
                    SeiCollection.analysis_id == collection.analysis_id,
                    SeiCollection.process_id == collection.process_id,
                    SeiCollection.status.in_(["completed", "partial"]),
                )
                .order_by(SeiCollection.created_at.desc())
            )
            source_url = previous.source_url if previous else ""
    try:
        with AnatelClient() as client:
            inventory = client.inventory(number, source_url)
        with Session() as db:
            collection = db.scalar(
                select(SeiCollection).where(SeiCollection.id == collection_id).with_for_update()
            )
            if collection is None or collection.token != token or collection.status != "running":
                return
            existing = {
                (row.kind, row.number): row
                for row in db.scalars(
                    select(SeiItem)
                    .where(
                        SeiItem.analysis_id == collection.analysis_id,
                        SeiItem.process_id == collection.process_id,
                    )
                    .order_by(SeiItem.id)
                    .with_for_update()
                )
            }
            seen, new, changed = set(), 0, 0
            timestamp = time.time()
            for item in inventory["items"]:
                key = (item["kind"], item["number"])
                seen.add(key)
                semantic = {k: v for k, v in item.items() if k != "url"}
                fingerprint = hashlib.sha256(pack(semantic)).hexdigest()
                row = existing.get(key)
                change = "unchanged"
                if row is None:
                    row = SeiItem(
                        analysis_id=collection.analysis_id,
                        process_id=collection.process_id,
                        first_seen=timestamp,
                    )
                    db.add(row)
                    new += 1
                    change = "new"
                elif row.fingerprint != fingerprint or not row.present:
                    changed += 1
                    change = "changed"
                    db.execute(
                        update(SeiContent).where(SeiContent.item_id == row.id).values(expires_at=0)
                    )
                for name, value in item.items():
                    setattr(row, name, value)
                row.fingerprint, row.change = fingerprint, change
                row.collection_id, row.present, row.last_seen = collection.id, 1, timestamp
                row.search_text = norm(
                    " ".join(
                        str(value) for name, value in semantic.items() if name != "restriction"
                    )
                )
            if inventory["complete"]:
                for key, row in existing.items():
                    if key not in seen:
                        row.present, row.change, row.collection_id = 0, "missing", collection.id
            collection.snapshot = pack(inventory["items"])
            collection.activities = pack(inventory.get("activities"))
            collection.header = pack(inventory.get("header"))
            collection.source_url = inventory["source_url"]
            collection.item_count, collection.new_count, collection.changed_count = (
                len(seen),
                new,
                changed,
            )
            final_status = "completed" if inventory["complete"] else "partial"
            summary = (
                f"{len(seen)} itens listados; {new} novos e {changed} atualizados."
                if inventory["complete"]
                else f"Listagem parcial: {len(seen)} itens lidos. A contagem da origem não pôde ser conciliada."
            )
            # The inventory is committed now; the query stays "running" while the texts are kept.
            collection.message = (
                f"{summary} Baixando os textos SEI." if config.SEI_AUTO_TEXTS else summary
            )
            collection.updated_at, collection.lease_until = timestamp, time.time() + 300
            analysis_id, process_id = collection.analysis_id, collection.process_id
            db.commit()
        try:
            texts = config.SEI_AUTO_TEXTS and keep_process_texts(
                collection_id, token, analysis_id, process_id, summary
            )
        except Exception as exc:  # the inventory is already saved
            logger.warning(
                "Textos SEI não baixados: collection=%s tipo=%s", collection_id, type(exc).__name__
            )
            texts = "Os textos SEI não puderam ser baixados agora; atualize para tentar de novo."
        with Session() as db:
            db.execute(
                update(SeiCollection)
                .where(SeiCollection.id == collection_id, SeiCollection.token == token)
                .values(
                    status=final_status,
                    message=f"{summary} {texts or 'Textos não foram baixados.'}"[:500],
                    updated_at=time.time(),
                    lease_until=0,
                )
            )
            db.commit()
        return True
    except Exception as exc:
        code = exc.code if isinstance(exc, SeiError) else "failed"
        message = (
            str(exc)
            if isinstance(exc, SeiError)
            else "Falha ao registrar a consulta. Tente novamente."
        )
        logger.warning(
            "Consulta SEI interrompida: collection=%s motivo=%s tipo=%s",
            collection_id,
            code,
            type(exc).__name__,
        )
        with Session() as db:
            db.execute(
                update(SeiCollection)
                .where(SeiCollection.id == collection_id, SeiCollection.token == token)
                .values(
                    status=code if code in {"interaction_required", "not_found"} else "failed",
                    message=message[:500],
                    updated_at=time.time(),
                    lease_until=0,
                )
            )
            db.commit()
        return False


def pending_collection_ids():
    with Session() as db:
        return list(
            db.scalars(
                select(SeiCollection.id)
                .where(
                    or_(
                        SeiCollection.status == "queued",
                        and_(
                            SeiCollection.status == "running",
                            SeiCollection.lease_until < time.time(),
                        ),
                    )
                )
                .order_by(SeiCollection.created_at)
                .limit(20)
            )
        )


def content_view(row):
    return {
        "id": row.id,
        "item_id": row.item_id,
        "sha256": row.sha256,
        "source_url": row.source_url,
        "fetched_at": row.fetched_at,
        "expires_at": row.expires_at,
        "saved": bool(row.saved),
        **unpack(row.payload),
    }


def cached_query(analysis_id):
    return (
        select(SeiContent)
        .join(SeiItem, SeiContent.item_id == SeiItem.id)
        .where(SeiItem.analysis_id == analysis_id, SeiContent.saved == 0)
    )


def clear_expired(db, analysis_id):
    ids = select(SeiItem.id).where(SeiItem.analysis_id == analysis_id)
    db.execute(
        delete(SeiContent).where(
            SeiContent.item_id.in_(ids),
            SeiContent.saved == 0,
            SeiContent.expires_at <= time.time(),
        )
    )


def read_item(db, item):
    if item.kind != "document" or not item.url or item.access != "linked" or not item.present:
        raise SeiError(
            "unavailable", "O teor deste item não está disponível para leitura pelo aplicativo."
        )
    clear_expired(db, item.analysis_id)
    # Saved versions answer without a new request until the listing reports a change
    # (collect_inventory then sets expires_at to 0).
    cached = db.scalar(
        select(SeiContent)
        .where(
            SeiContent.item_id == item.id,
            or_(
                SeiContent.expires_at > time.time(),
                and_(SeiContent.saved == 1, SeiContent.expires_at > 0),
            ),
        )
        .order_by(SeiContent.saved.desc(), SeiContent.fetched_at.desc())
    )
    if cached:
        result = content_view(cached)
        db.commit()
        return result
    # Release the DB transaction before waiting on the external service.
    item_id, url, number, fingerprint = item.id, item.url, item.number, item.fingerprint
    analysis_id = item.analysis_id
    db.commit()
    with AnatelClient() as client:
        result = client.read_text(url, number)
    payload = pack({"html": result["html"], "text": result["text"]})
    if len(payload) > config.SEI_CACHE_BYTES:
        raise SeiError(
            "unavailable", "O texto ultrapassa o limite de cache. Abra o documento no SEI."
        )
    db.expire_all()
    db.scalar(select(Analysis).where(Analysis.id == analysis_id).with_for_update())
    current = db.scalar(select(SeiItem).where(SeiItem.id == item_id).with_for_update())
    if (
        current is None
        or current.fingerprint != fingerprint
        or not current.present
        or current.access != "linked"
    ):
        raise SeiError("unavailable", "A listagem mudou durante a leitura. Atualize o inventário.")
    clear_expired(db, analysis_id)
    row = db.scalar(
        select(SeiContent)
        .where(SeiContent.item_id == item_id, SeiContent.sha256 == result["sha256"])
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        # Evict oldest temporary entries, preserving every explicitly saved version.
        cached_rows = list(db.scalars(cached_query(analysis_id).order_by(SeiContent.fetched_at)))
        size = sum(len(c.payload) for c in cached_rows)
        for old in cached_rows:
            if size + len(payload) <= config.SEI_CACHE_BYTES:
                break
            size_of_old = len(old.payload)
            removed = db.execute(
                delete(SeiContent).where(SeiContent.id == old.id, SeiContent.saved == 0)
            )
            if removed.rowcount:
                size -= size_of_old
        row = SeiContent(
            item_id=item_id,
            sha256=result["sha256"],
            payload=payload,
            source_url=result["source_url"],
            fetched_at=time.time(),
            expires_at=time.time() + config.SEI_CACHE_HOURS * 3600,
        )
        db.add(row)
    else:
        row.expires_at = time.time() + config.SEI_CACHE_HOURS * 3600
        # Saved versions keep the timestamp and original URL of that preserved observation.
        if not row.saved:
            row.fetched_at, row.source_url = time.time(), result["source_url"]
    db.commit()
    return content_view(row)


def offline_candidates(db, analysis_id, process_id=""):
    """Present text documents of the listing that the app is able to read."""
    conditions = [
        SeiItem.analysis_id == analysis_id,
        SeiItem.kind == "document",
        SeiItem.present == 1,
        SeiItem.access == "linked",
        SeiItem.url != "",
    ]
    if process_id:
        conditions.append(SeiItem.process_id == process_id)
    items = list(db.scalars(select(SeiItem).where(*conditions).order_by(SeiItem.number)))
    current = (
        set(
            db.scalars(
                select(SeiContent.item_id).where(
                    SeiContent.item_id.in_([i.id for i in items]),
                    SeiContent.saved == 1,
                    SeiContent.expires_at > 0,
                )
            )
        )
        if items
        else set()
    )
    return items, current


def keep_offline(db, item):
    """Reads the text (reusing cache or saved copy) and keeps it without expiration."""
    result = read_item(db, item)
    row = db.scalar(select(SeiContent).where(SeiContent.id == result["id"]).with_for_update())
    row.saved = 1
    db.commit()
    return {"item_id": item.id, "content_id": row.id, "saved": True}


def size_text(size):
    if size < 1024 * 1024:
        return f"{max(1, round(size / 1024))} KB"
    return f"{size / 1024 / 1024:.1f} MB".replace(".", ",")


def saved_bytes(db, analysis_id, process_id=""):
    query = (
        select(func.coalesce(func.sum(func.length(SeiContent.payload)), 0))
        .join(SeiItem, SeiContent.item_id == SeiItem.id)
        .where(SeiItem.analysis_id == analysis_id, SeiContent.saved == 1)
    )
    if process_id:
        query = query.where(SeiItem.process_id == process_id)
    return int(db.scalar(query) or 0)


def keep_process_texts(collection_id, token, analysis_id, process_id, summary):
    """Reads and keeps every text document of the listing that has no current saved version.

    Runs after each inventory query, one document at a time, with a short pause between
    requests. Files (PDF, attachments) are skipped and stay with the user on the SEI page.
    """
    with Session() as db:
        items, saved = offline_candidates(db, analysis_id, process_id)
        pending = [i.id for i in items if i.id not in saved]
    kept, files, failed, stopped, reasons = 0, 0, 0, "", {}
    for index, item_id in enumerate(pending):
        with Session() as db:
            progress = db.execute(
                update(SeiCollection)
                .where(SeiCollection.id == collection_id, SeiCollection.token == token)
                .values(
                    message=f"{summary} Baixando textos SEI: {index + 1} de {len(pending)}."[:500],
                    lease_until=time.time() + 300,
                    updated_at=time.time(),
                )
            )
            db.commit()
            if not progress.rowcount:
                return ""
            item = db.get(SeiItem, item_id)
            try:
                keep_offline(db, item)
                kept += 1
            except SeiError as exc:
                db.rollback()
                if exc.code == "binary":
                    files += 1
                elif exc.code == "interaction_required":
                    stopped = str(exc)
                    logger.warning("Download de textos interrompido: SEI %s (%s)", item.number, exc)
                    break
                else:
                    failed += 1
                    reasons[str(exc)] = reasons.get(str(exc), 0) + 1
                    logger.warning(
                        "Texto SEI não guardado: SEI %s motivo=%s (%s)", item.number, exc.code, exc
                    )
            except Exception as exc:  # one bad document must not lose the inventory
                db.rollback()
                failed += 1
                reasons["Erro interno ao gravar o texto."] = (
                    reasons.get("Erro interno ao gravar o texto.", 0) + 1
                )
                logger.warning(
                    "Texto SEI não guardado: item=%s tipo=%s", item_id, type(exc).__name__
                )
        if config.SEI_TEXT_PAUSE:
            time.sleep(config.SEI_TEXT_PAUSE)
    with Session() as db:
        items, saved = offline_candidates(db, analysis_id, process_id)
        size = saved_bytes(db, analysis_id, process_id)
    parts = [
        f"Textos guardados offline: {len(saved)} de {len(items)} ({size_text(size)} no disco)."
        if items
        else "Nenhum texto SEI legível nesta listagem."
    ]
    if files:
        parts.append(
            f"{files} {'arquivo' if files == 1 else 'arquivos'} (PDF ou anexo) {'fica' if files == 1 else 'ficam'} no SEI."
        )
    if failed:
        parts.append(
            f"{failed} não {'pôde' if failed == 1 else 'puderam'} ser lidos; atualize para tentar de novo."
        )
        # The most frequent reasons, so the user can tell what the origin answered.
        top = sorted(reasons.items(), key=lambda r: -r[1])[:2]
        parts.append("Motivo: " + "; ".join(f"{m} ({n})" for m, n in top))
    if stopped:
        parts.append(f"Download interrompido: {stopped}")
    return " ".join(parts)
