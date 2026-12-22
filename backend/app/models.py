import time
import uuid

from sqlalchemy import (
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def new_id():
    return str(uuid.uuid4())


analysis_processes = Table(
    "analysis_processes",
    Base.metadata,
    Column("analysis_id", ForeignKey("analyses.id"), primary_key=True),
    Column("process_id", ForeignKey("processes.id"), primary_key=True),
)


class Analysis(Base):
    __tablename__ = "analyses"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160))
    objective: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class Process(Base):
    __tablename__ = "processes"
    __table_args__ = (UniqueConstraint("installation", "number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    number: Mapped[str] = mapped_column(String(30))
    installation: Mapped[str] = mapped_column(String(120))
    subject: Mapped[str] = mapped_column(String(240), default="")


class Source(Base):
    __tablename__ = "sources"
    __table_args__ = (UniqueConstraint("analysis_id", "sha256"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id"), index=True)
    process_id: Mapped[str | None] = mapped_column(ForeignKey("processes.id"), nullable=True)
    sha256: Mapped[str] = mapped_column(String(64))
    filename: Mapped[str] = mapped_column(String(240))
    page_count: Mapped[int] = mapped_column(Integer)
    byte_count: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id"), index=True)
    title: Mapped[str] = mapped_column(String(240))
    sei_number: Mapped[str] = mapped_column(String(40), default="")
    search_text: Mapped[str] = mapped_column(Text, default="")
    start_page: Mapped[int] = mapped_column(Integer)
    end_page: Mapped[int] = mapped_column(Integer)
    reviewed: Mapped[int] = mapped_column(Integer, default=0)


class Page(Base):
    __tablename__ = "pages"
    __table_args__ = (UniqueConstraint("source_id", "number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, default="")
    search_text: Mapped[str] = mapped_column(Text, default="")
    method: Mapped[str] = mapped_column(String(20))
    warning: Mapped[str] = mapped_column(String(240), default="")


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id"), unique=True)
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    processed_pages: Mapped[int] = mapped_column(Integer, default=0)
    readable_pages: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(String(500), default="")
    lease_until: Mapped[float] = mapped_column(Float, default=0)
    token: Mapped[str] = mapped_column(String(36), default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[float] = mapped_column(Float, default=time.time)


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id"), index=True)
    page: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class SeiCollection(Base):
    __tablename__ = "sei_collections"
    __table_args__ = (
        Index(
            "uq_sei_collections_active",
            "analysis_id",
            "process_id",
            unique=True,
            sqlite_where=text("status IN ('queued', 'running')"),
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id"), index=True)
    process_id: Mapped[str] = mapped_column(ForeignKey("processes.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    message: Mapped[str] = mapped_column(String(500), default="Consulta aguardando processamento.")
    source_url: Mapped[str] = mapped_column(Text, default="")
    snapshot: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    # Andamentos da listagem (JSON comprimido); "null" quando a origem não os exibiu.
    activities: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    # Cabeçalho da listagem: tipo, data de registro e interessados (JSON comprimido).
    header: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    item_count: Mapped[int] = mapped_column(Integer, default=0)
    new_count: Mapped[int] = mapped_column(Integer, default=0)
    changed_count: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    token: Mapped[str] = mapped_column(String(36), default="")
    lease_until: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    updated_at: Mapped[float] = mapped_column(Float, default=time.time)


class SeiItem(Base):
    __tablename__ = "sei_items"
    __table_args__ = (UniqueConstraint("analysis_id", "process_id", "kind", "number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id"), index=True)
    process_id: Mapped[str] = mapped_column(ForeignKey("processes.id"), index=True)
    collection_id: Mapped[str] = mapped_column(ForeignKey("sei_collections.id"))
    number: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(500))
    document_date: Mapped[str] = mapped_column(String(40), default="")
    included_date: Mapped[str] = mapped_column(String(40), default="")
    unit: Mapped[str] = mapped_column(String(120), default="")
    url: Mapped[str] = mapped_column(Text, default="")
    access: Mapped[str] = mapped_column(String(30), default="unknown")
    restriction: Mapped[str] = mapped_column(Text, default="")
    search_text: Mapped[str] = mapped_column(Text, default="")
    fingerprint: Mapped[str] = mapped_column(String(64))
    change: Mapped[str] = mapped_column(String(20), default="new")
    present: Mapped[int] = mapped_column(Integer, default=1)
    first_seen: Mapped[float] = mapped_column(Float, default=time.time)
    last_seen: Mapped[float] = mapped_column(Float, default=time.time)


class SeiContent(Base):
    __tablename__ = "sei_contents"
    __table_args__ = (UniqueConstraint("item_id", "sha256"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    item_id: Mapped[str] = mapped_column(ForeignKey("sei_items.id"), index=True)
    payload: Mapped[bytes] = mapped_column(LargeBinary)
    sha256: Mapped[str] = mapped_column(String(64))
    source_url: Mapped[str] = mapped_column(Text)
    fetched_at: Mapped[float] = mapped_column(Float, default=time.time)
    expires_at: Mapped[float] = mapped_column(Float)
    saved: Mapped[int] = mapped_column(Integer, default=0)


class ActorReview(Base):
    """Correção do usuário sobre um ator identificado; a identificação original não é alterada."""

    __tablename__ = "actor_reviews"
    __table_args__ = (UniqueConstraint("analysis_id", "key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id"), index=True)
    key: Mapped[str] = mapped_column(String(300))
    # Todos os nomes normalizados reunidos no ator quando a correção foi feita (JSON).
    keys: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(250), default="")
    kind: Mapped[str] = mapped_column(String(20), default="")
    role: Mapped[str] = mapped_column(String(40), default="")
    position: Mapped[str] = mapped_column(String(250), default="")
    target: Mapped[str] = mapped_column(String(300), default="")
    updated_at: Mapped[float] = mapped_column(Float, default=time.time)


class SavedResult(Base):
    """Resultado de uma análise por processo, refeito só quando a assinatura das entradas muda."""

    __tablename__ = "saved_results"
    __table_args__ = (UniqueConstraint("analysis_id", "scope", "kind"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id"), index=True)
    # Processo, ou "sem-processo" para os PDFs não vinculados.
    scope: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(20))
    rules: Mapped[str] = mapped_column(String(64))
    signature: Mapped[str] = mapped_column(String(64))
    result: Mapped[bytes] = mapped_column(LargeBinary)
    # Achados de cada texto lido (JSON comprimido), para ler só os textos novos.
    findings: Mapped[bytes] = mapped_column(LargeBinary)
    updated_at: Mapped[float] = mapped_column(Float, default=time.time)
