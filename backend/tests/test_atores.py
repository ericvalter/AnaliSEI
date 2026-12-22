import time

import pytest
from sei_fixtures import NUMBER, PROCESS_URL, document, listing
from sqlalchemy import select, update
from test_sei import collect, process, remote  # noqa: F401
from test_tramitacao import HISTORY
from test_workflow import area, pdf_bytes, processed

from app.atores import extract, html_text, kind_of, name_key
from app.database import Session
from app.models import SeiCollection, SeiContent, Source
from app.sei_connector import parse_inventory

SIGNED = (
    "Documento assinado eletronicamente por {}, em 02/12/2026, às 09:12, conforme horário "
    "oficial de Brasília, com fundamento no art. 23, inciso II, da Portaria nº 912/2017 da Anatel."
)


def pairs(text):
    return [(f["role"], f["name"]) for f in extract(text)]


def test_header_lists_every_registered_interested_party():
    data = parse_inventory(
        listing(interested=["OPERADORA ALFA S.A.", "MARIA & FILHOS LTDA"]), NUMBER, PROCESS_URL
    )
    assert data["header"] == {
        "type": "Processo sintético",
        "registered": "17/12/2026",
        "interested": ["OPERADORA ALFA S.A.", "MARIA & FILHOS LTDA"],
    }
    assert parse_inventory(listing(), NUMBER, PROCESS_URL)["header"]["interested"] == []


def test_signatures_bring_name_position_and_date():
    text = (
        SIGNED.format("João da Silva Neto, Superintendente de Competição, Substituto(a)")
        + "\n"
        + SIGNED.format("Ana Souza, Usuário Externo")
        + "\n"
        + SIGNED.format("Pedro Lima")
    )
    found = extract(text)
    assert [(f["role"], f["name"], f["position"], f["date"]) for f in found] == [
        (
            "signatario",
            "João da Silva Neto",
            "Superintendente de Competição, Substituto(a)",
            "02/12/2026",
        ),
        ("externo", "Ana Souza", "", "02/12/2026"),
        ("signatario", "Pedro Lima", "", "02/12/2026"),
    ]


def test_labels_in_lines_cells_and_plural_lists():
    markup = (
        "<p><b>INTERESSADOS:</b> OPERADORA ALFA S.A.<br>REDE BETA LTDA</p><p>ASSUNTO: Teste</p>"
        "<table><tr><td>Prestadora:</td><td>Gama Telecom S/A - CNPJ 11.222.333/0001-44</td></tr>"
        "</table><p>Relator: Conselheiro Carlos Prado. Fórum Deliberativo: Reunião nº 9.</p>"
        "<p>Interessado: Alfa S.A. e Delta Ltda.</p>"
    )
    found = extract(html_text(markup))
    assert [(f["role"], f["name"], f["cnpj"]) for f in found if f["role"] != "citada"] == [
        ("interessado", "OPERADORA ALFA S.A.", ""),
        ("interessado", "REDE BETA LTDA", ""),
        ("prestadora", "Gama Telecom S/A", "11.222.333/0001-44"),
        ("relator", "Carlos Prado", ""),
        ("interessado", "Alfa S.A.", ""),
        ("interessado", "Delta Ltda.", ""),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "Interessado: deve apresentar os documentos no prazo de dez dias.",
        "Prestadora: pessoa jurídica que presta serviço de telecomunicações.",
        "Interessado: não informado",
        "O interessado foi notificado: Fulano de Tal respondeu.",
        "Responsável: verificar",
        "Entidade:",
        "Interessado:\nAssunto: Outorga",
        "O documento foi assinado eletronicamente por todos os participantes da reunião.",
        "À Superintendência para providências.",
    ],
)
def test_prose_and_empty_labels_are_not_actors(text):
    assert extract(text) == []


def test_addressees_lawyers_and_companies_with_cnpj():
    found = pairs(
        "Ao Senhor\nMarcos Teles\nDiretor Regulatório\nOperadora Alfa S.A.\nRua Um, 10\n"
        "A Rede Beta Ltda., inscrita no CNPJ sob o nº 11.222.333/0001-44, respondeu.\n"
        "Paula Reis\nOAB/DF 12.345"
    )
    assert found == [
        ("advogado", "Paula Reis"),
        ("destinatario", "Marcos Teles"),
        ("destinatario", "Operadora Alfa S.A."),
        ("citada", "Rede Beta Ltda."),
    ]


def test_kind_is_only_stated_with_evidence():
    assert kind_of("OPERADORA ALFA S.A.", set(), {}) == "empresa"
    assert kind_of("Agência Nacional de Telecomunicações", set(), {}) == "orgao"
    assert kind_of("Associação de Rádios", set(), {}) == "entidade"
    assert kind_of("JOÃO DA SILVA", {"interessado"}, {}) == "pessoa"
    assert kind_of("ALFA BRASIL", {"interessado"}, {}) == "indefinido"
    assert name_key("Operadora Alfa S/A") == name_key("OPERADORA ALFA S.A.")


def actors(client, base, **params):
    result = client.get(base + "/atores", params=params)
    assert result.status_code == 200, result.text
    return result.json()


def test_process_actors_join_registry_texts_and_units(client, remote):  # noqa: F811
    remote.listing = listing(history=HISTORY, interested=["OPERADORA ALFA S.A."])
    remote.document = document(
        content="</p><p>Interessado: Operadora Alfa S/A</p><p>CNPJ: 11.222.333/0001-44</p><p>"
        + SIGNED.format("João da Silva, Gerente")
    )
    base = area(client)
    pid = process(client, base)
    assert actors(client, base)["coverage"]["without_header"] == [NUMBER]
    collect(client, base, pid)
    before = actors(client, base, process_id=pid)
    assert before["coverage"]["sei_without_text"] == 1 and not before["coverage"]["without_header"]
    item = client.get(base + "/sei-items").json()["items"][0]
    client.post(base + f"/sei-items/{item['id']}/read")

    data = actors(client, base, process_id=pid)
    assert data["coverage"]["sei_texts"] == 1 and data["coverage"]["sei_without_text"] == 0
    found = {a["name"]: a for a in data["actors"]}
    company = data["actors"][0]
    assert name_key(company["name"]) == "operadora alfa sa" and company["group"] == "partes"
    assert [r["key"] for r in company["roles"]] == ["interessado_cadastro", "interessado"]
    assert company["kind"] == "empresa" and company["cnpjs"] == ["11.222.333/0001-44"]
    assert company["aliases"] == [] and company["processes"] == [NUMBER]
    signer = found["João da Silva"]
    assert signer["group"] == "responsaveis" and signer["positions"] == ["Gerente"]
    assert signer["sources"][0]["item_id"] == item["id"] and signer["last"] == "2026-12-02"
    assert "João da Silva" in signer["sources"][0]["excerpt"]
    assert found["GABIN"]["positions"] == ["Gabinete"]
    assert [r["key"] for r in found["GABIN"]["roles"]] == [
        "unidade_atual",
        "unidade_geradora",
        "unidade_tramite",
    ]
    with Session() as db:
        db.scalar(select(SeiContent)).expires_at = time.time() - 1
        db.execute(update(SeiCollection).values(header=None))
        db.commit()
    # Texto vencido e consulta anterior à leitura do cabeçalho deixam de contar, com aviso.
    data = actors(client, base)
    assert data["coverage"]["without_header"] == [NUMBER]
    assert {a["group"] for a in data["actors"]} == {"unidades"}


def test_decision_signers_are_distinguished(client, remote):  # noqa: F811
    from sei_fixtures import DOC_URL

    remote.listing = listing([("12345678", "Despacho Decisório 7", DOC_URL, "")])
    remote.document = document(content=SIGNED.format("João da Silva, Superintendente"))
    base = area(client)
    collect(client, base, process(client, base))
    item = client.get(base + "/sei-items").json()["items"][0]
    client.post(base + f"/sei-items/{item['id']}/read")
    signer = actors(client, base)["actors"][0]
    assert [r["key"] for r in signer["roles"]] == ["decisao"]
    assert signer["document_types"] == [{"type": "Despacho Decisório", "count": 1}]


def test_pdf_pages_and_same_cnpj_under_two_names(client):
    base = area(client)
    processed(
        client,
        base,
        pdf_bytes(
            [
                "Contratada: Rede Beta Ltda - CNPJ 11.222.333/0001-44",
                "Fornecedor: Beta Internet Ltda - CNPJ 11.222.333/0001-44",
            ]
        ),
    )
    data = actors(client, base)
    assert data["coverage"]["pdf_pages"] == 2 and len(data["actors"]) == 1
    actor = data["actors"][0]
    assert {actor["name"], *actor["aliases"]} == {"Rede Beta Ltda", "Beta Internet Ltda"}
    assert actor["sources"][0]["kind"] == "pdf" and actor["sources"][0]["page"] in (1, 2)


def test_process_of_another_area_is_not_found(client):
    base = area(client)
    assert client.get(base + "/atores?process_id=x").status_code == 404
    assert client.get("/api/v1/analyses/x/atores").status_code == 404


def review(client, base, actor, status, **values):
    result = client.put(
        base + "/atores/revisao", json={"keys": actor["keys"], "status": status, **values}
    )
    assert result.status_code == 200, result.text
    return result.json()


def named(client, base, name, **params):
    return next(a for a in actors(client, base, **params)["actors"] if a["name"] == name)


def three_actors(client):
    base = area(client)
    processed(
        client,
        base,
        pdf_bytes(
            ["Interessado: Alfa Brasil", "Requerente: Alfa Brasil Norte", "Relator: Ana Reis"]
        ),
    )
    return base


def test_corrections_override_and_can_be_undone(client):
    base = three_actors(client)
    actor = named(client, base, "Alfa Brasil")
    assert actor["kind"] == "indefinido" and actor["review"] is None
    saved = review(
        client, base, actor, "corrected",
        name="Alfa Brasil Telecomunicações", kind="empresa", role="fiscalizada", position="Grupo",
    )  # fmt: skip
    fixed = named(client, base, "Alfa Brasil Telecomunicações")
    assert fixed["kind"] == "empresa" and fixed["positions"] == ["Grupo"]
    assert [r["key"] for r in fixed["roles"]] == ["fiscalizada"]
    # O que foi identificado continua registrado e com a fonte.
    assert fixed["found"]["name"] == "Alfa Brasil"
    assert fixed["sources"][0]["role_label"] == "Interessado"
    # Uma nova correção substitui a anterior em vez de acumular.
    assert review(client, base, fixed, "discarded")["id"] == saved["id"]
    assert named(client, base, "Alfa Brasil")["review"]["status"] == "discarded"
    assert client.delete(base + f"/atores/revisao/{saved['id']}").status_code == 200
    assert named(client, base, "Alfa Brasil")["review"] is None
    assert client.delete(base + f"/atores/revisao/{saved['id']}").status_code == 404


def test_joined_actors_share_sources_and_can_be_separated(client):
    base = three_actors(client)
    north, main = named(client, base, "Alfa Brasil Norte"), named(client, base, "Alfa Brasil")
    review(client, base, main, "corrected", kind="empresa")
    joined = review(client, base, north, "joined", target=main["key"], name="Alfa Brasil")
    data = actors(client, base)["actors"]
    assert len(data) == 2
    both = next(a for a in data if a["name"] == "Alfa Brasil")
    assert {r["key"] for r in both["roles"]} == {"interessado", "requerente"}
    assert both["aliases"] == ["Alfa Brasil Norte"] and both["kind"] == "empresa"
    assert both["joined"] == [{"id": joined["id"], "name": "Alfa Brasil Norte"}]
    # Corrigir o ator reunido não altera a junção.
    review(client, base, both, "confirmed")
    client.delete(base + f"/atores/revisao/{joined['id']}")
    assert len(actors(client, base)["actors"]) == 3
    # Junções em círculo não fazem ninguém desaparecer.
    review(client, base, north, "joined", target=main["key"])
    review(client, base, main, "joined", target=north["key"])
    assert len(actors(client, base)["actors"]) == 3


def test_corrections_are_validated_and_stay_in_their_area(client):
    base = three_actors(client)
    actor = named(client, base, "Ana Reis")
    url = base + "/atores/revisao"
    for values in (
        {"status": "corrected", "kind": "x"},
        {"status": "corrected", "role": "x"},
        {"status": "joined"},
        {"status": "joined", "target": actor["key"]},
        {"status": "outro"},
    ):
        assert client.put(url, json={"keys": actor["keys"], **values}).status_code == 422
    saved = review(client, base, actor, "confirmed")
    other = client.post("/api/v1/analyses", json={"name": "Outra"}).json()["id"]
    assert (
        client.delete(f"/api/v1/analyses/{other}/atores/revisao/{saved['id']}").status_code == 404
    )


def test_overview_is_grouped_by_process(client):
    base = area(client)
    first = client.post(
        base + "/processes", json={"number": NUMBER, "installation": "Outro", "subject": "Outorga"}
    ).json()["id"]
    second = client.post(
        base + "/processes", json={"number": "53500.000002/2026-55", "installation": "Outro"}
    ).json()["id"]
    source = processed(client, base, pdf_bytes(["Interessado: Alfa Ltda", "Relator: Ana Reis"]))
    loose = client.get(base + "/atores/processos").json()
    assert [p["id"] for p in loose] == [first, second, "sem-processo"]
    assert [a["name"] for a in loose[2]["actors"]] == ["Alfa Ltda", "Ana Reis"]
    assert len(actors(client, base, process_id="sem-processo")["actors"]) == 2
    with Session() as db:
        db.execute(update(Source).values(process_id=first))
        db.commit()
    assert source
    review(client, base, named(client, base, "Ana Reis"), "discarded")
    data = client.get(base + "/atores/processos").json()
    assert [(p["number"], [a["name"] for a in p["actors"]]) for p in data] == [
        (NUMBER, ["Alfa Ltda"]),
        ("53500.000002/2026-55", []),
    ]
    assert data[0]["subject"] == "Outorga" and data[0]["actors"][0]["group"] == "partes"
    assert client.get("/api/v1/analyses/x/atores/processos").status_code == 404
