"""Resultados de assuntos e atores guardados no banco, para não refazer a análise a cada abertura.

Cada processo tem um resultado por tipo de análise, com a assinatura do que o produziu: textos,
listagem, PDFs, correções e as próprias regras. Enquanto nada disso muda, o resultado guardado é
devolvido como está. Quando muda, só aquele processo é refeito, e os achados dos textos já lidos
são reaproveitados: apenas os textos novos são lidos.
"""

import hashlib
import inspect
import json
import logging
import threading
import time

from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError

from .database import Session
from .models import (
    Page,
    Process,
    SavedResult,
    SeiCollection,
    SeiContent,
    SeiItem,
    Source,
)
from .sei_service import pack, unpack

UNLINKED = "sem-processo"  # recorte dos PDFs importados sem processo vinculado
logger = logging.getLogger(__name__)
# Duas telas abertas juntas pedem o mesmo resultado: a segunda espera e usa o que a primeira gravou.
_lock = threading.RLock()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def rules_version(*parts):
    """Muda sozinha quando o código das regras (módulos ou funções) muda."""
    return digest([inspect.getsource(part) for part in parts])


class Findings:
    """Achados por versão de texto; versões de texto e páginas de PDF são imutáveis."""

    def __init__(self, known=None):
        self.known = known or {}
        self.used = {}

    def read(self, key, text, rule):
        if key not in self.used:
            self.used[key] = self.known[key] if key in self.known else rule(text())
        return self.used[key]


def load_findings(db, analysis_id, kind, rules, scope=None):
    query = select(SavedResult.findings).where(
        SavedResult.analysis_id == analysis_id,
        SavedResult.kind == kind,
        SavedResult.rules == rules,
    )
    if scope is not None:
        query = query.where(SavedResult.scope == scope)
    known = {}
    for packed in db.scalars(query):
        known |= unpack(packed)
    return Findings(known)


def latest_collection(analysis_id, process_id, *columns):
    return (
        select(*columns)
        .where(
            SeiCollection.analysis_id == analysis_id,
            SeiCollection.process_id == process_id,
            # Uma consulta em andamento já gravou a listagem quando tem snapshot.
            SeiCollection.snapshot.is_not(None),
        )
        .order_by(SeiCollection.updated_at.desc())
        .limit(1)
    )


def inputs(db, analysis_id, scope):
    """O que entra na análise de um processo, sem ler os textos."""
    parts = []
    if scope != UNLINKED:
        parts.append(
            db.execute(
                select(Process.number, Process.installation, Process.subject).where(
                    Process.id == scope
                )
            ).all()
        )
        parts.append(
            db.execute(
                latest_collection(analysis_id, scope, SeiCollection.id, SeiCollection.attempts)
            ).all()
        )
        items = [
            SeiItem.analysis_id == analysis_id,
            SeiItem.process_id == scope,
            SeiItem.present == 1,
        ]
        parts.append(
            db.execute(
                select(SeiItem.id, SeiItem.fingerprint, SeiItem.url)
                .where(*items)
                .order_by(SeiItem.id)
            ).all()
        )
        parts.append(
            db.execute(
                select(SeiContent.id, SeiContent.saved, SeiContent.fetched_at)
                .join(SeiItem, SeiContent.item_id == SeiItem.id)
                .where(*items, or_(SeiContent.saved == 1, SeiContent.expires_at > time.time()))
                .order_by(SeiContent.id)
            ).all()
        )
    sources = [
        Source.analysis_id == analysis_id,
        Source.process_id.is_(None) if scope == UNLINKED else Source.process_id == scope,
    ]
    parts.append(
        db.execute(select(Source.id, Source.revision).where(*sources).order_by(Source.id)).all()
    )
    parts.append(
        db.scalars(
            select(Page.id)
            .join(Source, Page.source_id == Source.id)
            .where(*sources)
            .order_by(Page.id)
        ).all()
    )
    return [[list(row) if not isinstance(row, str) else row for row in part] for part in parts]


def saved_result(db, analysis_id, scope, kind, rules, compute, extra=()):
    """Devolve o resultado guardado ou o calcula com ``compute(findings)`` e guarda."""
    # A assinatura é feita antes da leitura: se algo mudar no meio, a próxima abertura refaz.
    signature = digest([rules, inputs(db, analysis_id, scope), list(extra)])
    query = select(SavedResult.result).where(
        SavedResult.analysis_id == analysis_id,
        SavedResult.scope == scope,
        SavedResult.kind == kind,
        SavedResult.signature == signature,
    )
    packed = db.scalar(query)
    if packed is not None:
        return unpack(packed)
    with _lock:
        packed = db.scalar(query)
        if packed is not None:
            return unpack(packed)
        findings = load_findings(db, analysis_id, kind, rules, scope)
        result = compute(findings)
        try:
            with Session() as own:
                row = own.scalar(
                    select(SavedResult).where(
                        SavedResult.analysis_id == analysis_id,
                        SavedResult.scope == scope,
                        SavedResult.kind == kind,
                    )
                )
                if row is None:
                    row = SavedResult(analysis_id=analysis_id, scope=scope, kind=kind)
                    own.add(row)
                row.rules, row.signature, row.updated_at = rules, signature, time.time()
                row.result, row.findings = pack(result), pack(findings.used)
                own.commit()
        except SQLAlchemyError as exc:  # sem gravar, o resultado ainda vale para esta abertura
            logger.warning("Resultado não guardado: tipo=%s (%s)", kind, type(exc).__name__)
        return result
