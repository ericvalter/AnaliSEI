import logging
import re
import time
import unicodedata
import uuid

import pdfplumber
import pytesseract
from sqlalchemy import and_, func, or_, select, update

from . import config
from .database import Session
from .models import Job, Page, Source

logger = logging.getLogger(__name__)


def normalized(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)
    )


def useful(text: str) -> bool:
    return sum(c.isalnum() for c in text) >= 20


def original_path(sha: str):
    if not re.fullmatch(r"[a-f0-9]{64}", sha):
        raise ValueError("Identificador de arquivo inválido.")
    return config.DATA_DIR / "originals" / f"{sha}.pdf"


def extract_page(page):
    text = page.extract_text(layout=False) or ""
    image_area = max((image["width"] * image["height"] for image in page.images), default=0)
    scanned_body = image_area > page.width * page.height * 0.3 and len(text.strip()) < 600
    if useful(text) and not scanned_body:
        return text, "text", ""
    try:
        if page.width * page.height * (150 / 72) ** 2 > 20_000_000:
            return text, "unreadable", "Dimensões da página excedem o limite para OCR."
        image = page.to_image(resolution=150).original
        # Limit memory before invoking the external OCR process.
        if image.width * image.height > 20_000_000:
            return text, "unreadable", "Imagem excede o limite para OCR."
        ocr = pytesseract.image_to_string(image, lang=config.OCR_LANG, timeout=90)
        if useful(ocr):
            return ocr, "ocr", ""
        return (
            text or ocr,
            "unreadable",
            "Sem texto suficiente após OCR; conferir a página original.",
        )
    except Exception:
        return (
            text,
            "unreadable",
            "OCR indisponível ou sem resultado; conferir a página original.",
        )


def process_job(job_id: str) -> bool | None:
    """Return False on failure, True on completion, or None if not claimed."""
    token = str(uuid.uuid4())
    now = time.time()
    with Session() as db:
        claimed = db.execute(
            update(Job)
            .where(
                Job.id == job_id,
                or_(
                    Job.status == "queued",
                    and_(Job.status == "running", Job.lease_until < now),
                ),
            )
            .values(
                status="running",
                token=token,
                lease_until=now + 300,
                attempts=Job.attempts + 1,
                updated_at=now,
                message="Lendo páginas do PDF.",
            )
        )
        db.commit()
        if not claimed.rowcount:
            return
        job = db.get(Job, job_id)
        if job is None:
            return
        source = db.get(Source, job.source_id)
        if source is None:
            return
        source_id, sha = source.id, source.sha256
    number = None
    stage = "abertura do PDF"
    try:
        with pdfplumber.open(original_path(sha)) as pdf:
            for number, page in enumerate(pdf.pages, 1):
                stage = "consulta das páginas já lidas"
                with Session() as db:
                    existing = db.scalar(
                        select(Page).where(Page.source_id == source_id, Page.number == number)
                    )
                    if existing:
                        continue
                try:
                    stage = "extração do texto"
                    text, method, warning = extract_page(page)
                except Exception:
                    logger.exception(
                        "Falha de extração: job=%s source=%s página=%s", job_id, source_id, number
                    )
                    text, method, warning = (
                        "",
                        "unreadable",
                        "Falha de leitura; conferir a página original.",
                    )
                # PostgreSQL text rejects NUL and UTF-8 cannot encode lone surrogates.
                # Mark replacements in the derived text; the original PDF is unchanged.
                safe_text = re.sub(r"[\x00\ud800-\udfff]", "\ufffd", text)
                if safe_text != text:
                    text = safe_text
                    warning = (
                        warning + " Caracteres inválidos substituídos por �; confira o original."
                    ).strip()[:240]
                stage = "gravação do texto"
                with Session() as db:
                    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
                    if job is None or job.token != token or job.status != "running":
                        return
                    db.add(
                        Page(
                            source_id=source_id,
                            number=number,
                            text=text,
                            search_text=normalized(text),
                            method=method,
                            warning=warning,
                        )
                    )
                    db.flush()
                    job.processed_pages = db.scalar(
                        select(func.count(Page.id)).where(Page.source_id == source_id)
                    )
                    job.readable_pages = db.scalar(
                        select(func.count(Page.id)).where(
                            Page.source_id == source_id, Page.method != "unreadable"
                        )
                    )
                    job.lease_until, job.updated_at = time.time() + 300, time.time()
                    db.commit()
                stage = "liberação da página"
                page.close()
        stage = "finalização da leitura"
        with Session() as db:
            job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
            if job is None or job.token != token:
                return
            job.status = "completed" if job.readable_pages == job.processed_pages else "partial"
            job.message = (
                "Leitura concluída."
                if job.status == "completed"
                else "Há páginas sem leitura útil. Confira a cobertura."
            )
            job.updated_at, job.lease_until = time.time(), 0
            db.commit()
        return True
    except Exception:
        logger.exception(
            "Falha de processamento: job=%s source=%s página=%s etapa=%s",
            job_id,
            source_id,
            number,
            stage,
        )
        location = f"na página {number}" if number is not None else "ao abrir o PDF"
        with Session() as db:
            db.execute(
                update(Job)
                .where(Job.id == job_id, Job.token == token)
                .values(
                    status="failed",
                    message=(
                        f"Falha {location} durante {stage}. "
                        "O original foi preservado; tente novamente."
                    ),
                    lease_until=0,
                    updated_at=time.time(),
                )
            )
            db.commit()
        return False


def segment_suggestions(pages, total):
    # Only explicit SEI footer identities are used, never a number cited in body text.
    footer = re.compile(
        r"^(.+?)\s*\((\d{6,12})\)\s*(?:SEI\s+[\d./-]+\s*/\s*)?(?:pg\.|página)\s*\d+\s*$",
        re.IGNORECASE,
    )
    groups = []
    for page in pages:
        match = next(
            (m for line in page.text.splitlines()[-6:] if (m := footer.match(line.strip()))),
            None,
        )
        if not match:
            return []
        title, number = match.groups()
        if groups and groups[-1]["sei_number"] == number:
            groups[-1]["end_page"] = page.number
        else:
            groups.append(
                {
                    "title": title.strip(),
                    "sei_number": number,
                    "start_page": page.number,
                    "end_page": page.number,
                }
            )
    return groups if pages and len(pages) == total else []
