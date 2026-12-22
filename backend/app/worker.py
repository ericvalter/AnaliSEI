import time

from celery import Celery
from sqlalchemy import and_, or_, select

from .config import REDIS_URL
from .database import Session
from .models import Job
from .processing import process_job
from .sei_service import collect_inventory, pending_collection_ids

celery = Celery("analisei", broker=REDIS_URL)
celery.conf.update(
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_soft_time_limit=7200,
    task_time_limit=7260,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 7500},
    beat_schedule={"recover-pending": {"task": "analisei.reconcile", "schedule": 60.0}},
)


@celery.task(name="analisei.process")
def process(job_id):
    if process_job(job_id) is False:
        raise RuntimeError(
            f"Falha na leitura do PDF: job={job_id}. Consulte o erro registrado acima."
        )


@celery.task(name="analisei.collect", rate_limit="20/m")
def collect(collection_id):
    if collect_inventory(collection_id) is False:
        raise RuntimeError(f"Consulta SEI não concluída: collection={collection_id}.")


def pending_ids():
    with Session() as db:
        return list(
            db.scalars(
                select(Job.id)
                .where(
                    or_(
                        Job.status == "queued",
                        and_(Job.status == "running", Job.lease_until < time.time()),
                    )
                )
                .limit(100)
            )
        )


@celery.task(name="analisei.reconcile")
def reconcile():
    for job_id in pending_ids():
        process.delay(job_id)
    for collection_id in pending_collection_ids():
        collect.delay(collection_id)


if __name__ == "__main__":
    # Persistent single-process alternative for development without Redis.
    try:
        while True:
            for job_id in pending_ids():
                process_job(job_id)
            for collection_id in pending_collection_ids():
                collect_inventory(collection_id)
            time.sleep(1)
    except KeyboardInterrupt:
        pass
