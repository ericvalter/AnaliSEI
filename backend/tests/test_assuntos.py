import pytest
from sei_fixtures import DOC_URL, NUMBER, SECOND, document, listing
from sqlalchemy import update
from test_sei import collect, process, remote  # noqa: F401
from test_workflow import area, pdf_bytes, processed

from app.assuntos import group_subjects, key_words, read
from app.database import Session
from app.models import Source


def said(text):
    return {f["kind"]: f["text"] for f in read(text)["statements"]}


def subjects(client, base):
    result = client.get(base + "/assuntos")
    assert result.status_code == 200, result.text
    return result.json()


def test_subject_in_the_same_line_and_under_a_numbered_heading():
    assert said("Assunto: Instalação de antena. Referência: Processo nº 53500.1") == {
        "assunto": "Instalação de antena"
    }
    text = (
        "INFORME Nº 1/2026/CPRP/SCP\n1. ASSUNTO\n1.1. Proposta de registro de contratos de postes, "
        "nos termos do art. 5º da Resolução nº 4.\n2. REFERÊNCIAS\n2.1. Lei nº 9.472."
    )
    assert said(text) == {
        "assunto": "Proposta de registro de contratos de postes, nos termos do art. 5º da "
        "Resolução nº 4"
    }
    assert said("EMENTA\nPADO. USO DE RADIOFREQUÊNCIA SEM AUTORIZAÇÃO. RECURSO NÃO PROVIDO.") == {
        "ementa": "PADO. USO DE RADIOFREQUÊNCIA SEM AUTORIZAÇÃO. RECURSO NÃO PROVIDO"
    }


def test_opening_sentences_describe_the_demand():
    assert said(
        "Trata-se de recurso da Alfa S.A. contra multa por interferência. Outra frase."
    ) == {"descricao": "Recurso da Alfa S.A. contra multa por interferência"}
    assert said("O presente Informe tem por objetivo avaliar a anuência prévia da Sra. Maria.") == {
        "descricao": "Avaliar a anuência prévia da Sra. Maria"
    }
    assert said("A Alfa vem, por seu advogado, requerer a prorrogação do prazo de instalação.") == {
        "pedido": "Requerer a prorrogação do prazo de instalação"
    }


@pytest.mark.parametrize(
    "text",
    [
        "Assunto:\nInteressado: Fulano de Tal",
        "Assunto: não informado",
        "ASSUNTO\n2. REFERÊNCIAS",
        "O assunto foi debatido na reunião.",
        "O objeto: pequeno.",
    ],
)
def test_empty_labels_and_prose_are_not_subjects(text):
    assert said(text) == {}


def entry(text, title, ref, kind="assunto"):
    return {
        "kind": kind, "text": text, "excerpt": text, "ref": ref, "sort": "",
        "words": key_words(text), "source": {"title": title},
    }  # fmt: skip


def test_similar_wording_is_joined_and_generic_letters_do_not_win():
    groups = group_subjects(
        [entry("Resposta ao Ofício nº 12", "Ofício 1", f"o{i}") for i in range(9)]
        + [
            entry("Compartilhamento de postes em Manaus", "Informe 3", "a"),
            entry("Compartilhamento dos postes na cidade de Manaus", "Análise 4", "b"),
            entry("Renúncia da outorga de SCM", "Requerimento", "c"),
        ]
    )
    assert groups[0]["documents"] == 2 and "Manaus" in groups[0]["entries"][0]["text"]
    assert len(groups) == 3 and groups[-1]["documents"] == 9


def test_themes_need_the_subject_or_repeated_mentions():
    assert read("Assunto: Compartilhamento de postes em Manaus")["themes"]
    assert not read("O poste citado e os postes vizinhos.")["themes"]
    assert read("Os postes. Mais postes. Outros postes.")["themes"]


def test_process_on_top_with_sources_and_registered_type(client, remote):  # noqa: F811
    remote.listing = listing([("12345678", "Informe 5", DOC_URL, "")])
    remote.document = document(
        content="</p><p><b>Assunto:</b> Compartilhamento de postes em Manaus</p><p>Trata-se de "
        "pedido de compartilhamento de postes em Manaus pela Alfa S.A. Segue análise.</p><p>"
    )
    base = area(client)
    collect(client, base, process(client, base))
    before = subjects(client, base)[0]
    assert before["main"] is None and before["registered_type"] == "Processo sintético"
    assert before["coverage"]["sei_without_text"] == 1
    item = client.get(base + "/sei-items").json()["items"][0]
    client.post(base + f"/sei-items/{item['id']}/read")
    row = subjects(client, base)[0]
    assert row["number"] == NUMBER and not row["close"] and not row["others"]
    assert row["main"]["text"] == "Compartilhamento de postes em Manaus"
    assert row["main"]["documents"] == 1
    source = row["main"]["sources"][0]
    assert source["item_id"] == item["id"] and source["origin"] == "Campo Assunto"
    assert source["words"] == "Compartilhamento de postes em Manaus"
    assert row["demand"]["text"].startswith("Pedido de compartilhamento de postes")
    assert row["themes"][0]["label"] == "Infraestrutura, postes e compartilhamento"


def test_pdfs_expressions_and_unlinked_files(client):
    base = area(client)
    ids = [
        client.post(base + "/processes", json={"number": number, "installation": "Outro"}).json()[
            "id"
        ]
        for number in (NUMBER, SECOND)
    ]
    processed(
        client,
        base,
        pdf_bytes(
            [
                "Assunto: Uso de antena coletiva\nA antena coletiva opera. A antena coletiva falhou.",
                "Assunto: Outro caso citado\nA antena coletiva foi desligada.",
            ]
        ),
    )
    data = subjects(client, base)
    assert [p["id"] for p in data] == [*ids, "sem-processo"]
    assert data[0]["main"] is None and data[2]["main"]["text"] == "Uso de antena coletiva"
    # A segunda página é do mesmo documento: o assunto citado nela não concorre.
    assert not data[2]["others"] and data[2]["main"]["sources"][0]["page"] == 1
    assert "antena coletiva" in [t["text"].lower() for t in data[2]["terms"]]
    with Session() as db:
        db.execute(update(Source).values(process_id=ids[1]))
        db.commit()
    data = subjects(client, base)
    assert len(data) == 2 and data[1]["main"]["text"] == "Uso de antena coletiva"
    assert client.get("/api/v1/analyses/x/assuntos").status_code == 404
