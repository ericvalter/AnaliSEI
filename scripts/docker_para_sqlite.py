"""Copia o banco PostgreSQL do Docker para um arquivo SQLite.

Executado uma vez, dentro do conteiner ``web`` (pasta /app), pelo script
``exportar-dados-docker.ps1``. Nao altera o banco de origem: apenas le as
tabelas e grava um arquivo SQLite novo, criado pelas migracoes do proprio
conteiner, para que o esquema corresponda exatamente ao do banco copiado.

Uso: python docker_para_sqlite.py /caminho/novo/analisei.db
"""

import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, func, insert, select, text

from app import models  # noqa: F401  (registra as tabelas em Base.metadata)
from app.database import Base
from app.database import engine as source

BATCH = 200


def main():
    if len(sys.argv) != 2:
        sys.exit("Informe o caminho do arquivo SQLite de destino.")
    destination = Path(sys.argv[1]).resolve()
    if destination.exists():
        sys.exit(f"O arquivo {destination} ja existe; nada foi alterado.")
    if source.dialect.name != "postgresql":
        sys.exit("A origem nao e o PostgreSQL do Docker; nada foi alterado.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    url = f"sqlite:///{destination}"

    # Cria o esquema com as migracoes do mesmo codigo que usa o banco de origem.
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        check=True,
        env={**os.environ, "DATABASE_URL": url},
    )
    target = create_engine(url)

    with source.connect() as src, target.begin() as dst:
        version = "SELECT version_num FROM alembic_version"
        src_version = src.execute(text(version)).scalars().all()
        dst_version = dst.execute(text(version)).scalars().all()
        if src_version != dst_version:
            raise SystemExit(
                f"Versao do banco ({src_version}) difere das migracoes ({dst_version})."
            )
        dst.execute(text("PRAGMA foreign_keys=OFF"))
        for table in Base.metadata.sorted_tables:
            batch = []
            for row in src.execution_options(yield_per=BATCH).execute(select(table)):
                batch.append(row._asdict())
                if len(batch) >= BATCH:
                    dst.execute(insert(table), batch)
                    batch = []
            if batch:
                dst.execute(insert(table), batch)

    # Confere a quantidade de registros de cada tabela.
    failures = []
    with source.connect() as src, target.connect() as dst:
        for table in Base.metadata.sorted_tables:
            count = select(func.count()).select_from(table)
            expected = src.execute(count).scalar_one()
            copied = dst.execute(count).scalar_one()
            status = "ok" if expected == copied else "DIFERENTE"
            print(f"  {table.name}: {copied} de {expected} registros ({status})")
            if expected != copied:
                failures.append(table.name)
        problems = dst.execute(text("PRAGMA foreign_key_check")).all()
        integrity = dst.execute(text("PRAGMA integrity_check")).scalar_one()
    target.dispose()
    if failures or problems or integrity != "ok":
        destination.unlink(missing_ok=True)
        sys.exit(
            "A copia nao conferiu e foi descartada "
            f"(tabelas: {failures}, referencias: {len(problems)}, integridade: {integrity})."
        )
    print("Banco copiado e conferido.")


if __name__ == "__main__":
    main()
