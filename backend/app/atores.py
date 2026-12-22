"""Atores e partes interessadas, reconhecidos por regras e sempre com a fonte.

Origens: o cadastro do processo no SEI (campo Interessados da listagem pública), os andamentos,
e os textos que o aplicativo já tem (textos SEI guardados e páginas de PDF). Nada é consultado
na origem aqui e nada é enviado a terceiros.

O papel vem do que está escrito: assinatura eletrônica, rótulos como "Interessado:" ou
"Relator:", endereçamento de ofícios, OAB e CNPJ. O tipo (pessoa, empresa, órgão) é inferido do
nome; quando não há indício suficiente, fica como não identificado.
"""

import html
import json
import re
import sys
import time
from collections import Counter
from datetime import datetime

from sqlalchemy import func, or_, select

from .models import (
    ActorReview,
    Document,
    Page,
    Process,
    SeiCollection,
    SeiContent,
    SeiItem,
    Source,
    analysis_processes,
)
from .resultados import (
    UNLINKED,
    latest_collection,
    load_findings,
    rules_version,
    saved_result,
)
from .sei_connector import norm
from .sei_service import unpack
from .tramitacao import summarize

MAX_SOURCES = 25

# papel -> (grupo, texto exibido). A ordem define o papel principal de quem tem vários.
ROLES = {
    "interessado_cadastro": ("partes", "Interessado no cadastro do SEI"),
    "interessado": ("partes", "Interessado"),
    "fiscalizada": ("partes", "Fiscalizado ou autuado"),
    "requerente": ("partes", "Requerente"),
    "denunciante": ("partes", "Reclamante ou denunciante"),
    "recorrente": ("partes", "Recorrente"),
    "recorrido": ("partes", "Recorrido ou representado"),
    "contratada": ("partes", "Contratado ou fornecedor"),
    "contratante": ("partes", "Contratante"),
    "prestadora": ("partes", "Prestadora ou entidade"),
    "relator": ("responsaveis", "Relator"),
    "decisao": ("responsaveis", "Assinou decisão"),
    "fiscal": ("responsaveis", "Fiscal ou gestor"),
    "signatario": ("responsaveis", "Assinou documentos"),
    "advogado": ("representantes", "Advogado (OAB)"),
    "representante": ("representantes", "Representante ou procurador"),
    "externo": ("representantes", "Assinou como usuário externo"),
    "unidade_atual": ("unidades", "Está com o processo"),
    "unidade_geradora": ("unidades", "Abriu o processo"),
    "unidade_tramite": ("unidades", "Atuou na tramitação"),
    "unidade_autora": ("unidades", "Incluiu documentos"),
    "destinatario": ("outros", "Destinatário"),
    "citada": ("outros", "Citado com CNPJ"),
}
ORDER = {role: index for index, role in enumerate(ROLES)}
GROUPS = ["partes", "responsaveis", "representantes", "unidades", "outros"]
KINDS = ("pessoa", "empresa", "orgao", "entidade", "unidade", "indefinido")
PERSON_ROLES = {"relator", "decisao", "fiscal", "signatario", "advogado", "externo"}

LABELS = [
    (role, re.compile(pattern))
    for role, pattern in (
        ("relator", r"(?:conselheir[oa] )?relator(?:\(a\)|a)?|conselheir[oa](?:\(a\))?"),
        ("interessado", r"(?:partes? )?interessad[oa]s?(?:\([oas]+\))*"),
        (
            "fiscalizada",
            r"(?:entidade|prestadora|empresa)? ?(?:fiscalizad|autuad|averiguad)[oa]s?(?:\([as]\))?",
        ),
        ("requerente", r"(?:requerente|solicitante|peticionante|proponente)s?"),
        ("denunciante", r"(?:reclamante|denunciante)s?"),
        ("recorrente", r"(?:recorrente|impugnante)s?"),
        ("recorrido", r"(?:recorrid|representad|reclamad|denunciad)[oa]s?(?:\([as]\))?"),
        ("contratada", r"(?:empresa )?contratad[oa]s?(?:\(a\))?|fornecedor(?:a|es)?|licitantes?"),
        ("contratante", r"contratantes?"),
        (
            "prestadora",
            r"prestadoras?|entidades?|outorgad[oa]s?|autorizad[oa]s?|concessionarias?|"
            r"permissionarias?|compromissarias?|razao social|nome empresarial|"
            r"nome da (?:entidade|empresa|prestadora)",
        ),
        (
            "representante",
            r"(?:representante|responsavel|procurador)(?:es|a)?(?:\(a\))?(?: lega(?:l|is))?|"
            r"representantes",
        ),
        ("advogado", r"advogad[oa]s?(?:\([as]\))*"),
        (
            "fiscal",
            r"(?:agentes? de fiscalizacao|fisca(?:l|is)|gestor(?:a|es)?|pregoeir[oa])"
            r"(?:\(a\))?(?: (?:do contrato|tecnic[oa]|administrativ[oa]|responsave(?:l|is)))?",
        ),
        ("destinatario", r"destinatari[oa]s?(?:\([as]\))*"),
    )
]
# "Procurador:" sozinho identifica o representante; "Responsável:" sozinho é vago demais.
VAGUE = re.compile(r"responsavel(?:\(a\))?")
BARE = {"interessado", "interessada", "interessados", "conselheiro", "conselheira",
        "conselheiro relator", "conselheira relatora", "relator", "relatora"}  # fmt: skip

SIGNATURE = re.compile(
    r"assinado\s+eletronicamente\s+por\s+([^,\n]{3,120}?)\s*,\s*"
    r"(?:de\s+acordo\s+com|(?:(?!em\s+\d)([^\n]{2,200}?)\s*,\s*)?em\s+(\d{2}/\d{2}/\d{4}))",
    re.I,
)
CNPJ = re.compile(r"(?<!\d)(\d{2})\.?(\d{3})\.?(\d{3})/?(\d{4})-?(\d{2})(?!\d)")
CNPJ_FORMATTED = re.compile(r"(?<!\d)\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}(?!\d)")
IDENTIFIER = re.compile(r"[\s,;:(–-]*\b(?:C\.?N\.?P\.?J|C\.?P\.?F|CNPJ/MF|inscrit[oa]|OAB)\b", re.I)
WORD = r"[A-ZÀ-Ý][A-Za-zÀ-ÿ'’.]*"
OAB = re.compile(
    rf"({WORD}(?: +(?:{WORD}|d[aeo]s?|e)){{1,8}})[\s,(–-]*"
    r"(?:advogad[oa][\s,(–-]*)?(?:inscrit[oa]\s+na\s+)?OAB\s*[/–-]?\s*[A-Z]{2}\b"
)
ADDRESS = re.compile(
    r"(?:a|ao|aos|as|ao\(a\)|a\(o\))(?: sua (?:senhoria|excelencia))?(?:,? [oa])?(?:\([oa]\))? "
    r"(?:senhor(?:a|es|as)?|sr(?:a|s)?\.?|ilm[oa]\.? sr\.?a?)(?:\(a\))?\.?(?=$|[\s:,])[:,]?"
)
TITLE = re.compile(
    r"^(?:(?:o|a)\s+)?(?:(?:conselheir[oa]|relator|presidente|senhor|sr|dr|dra|sra|doutor|exm[oa]|"
    r"ilm[oa])(?:\(a\)|a)?\.?\s+(?:(?:substitut[oa]|relator|relatora)\s+)?)+",
    re.I,
)
SUFFIX = r"(?:S\s*[./]\s*A\b\.?|S\.?A\.?(?=$|[\s,;)–-])|LTDA\b\.?|EIRELI\b|EPP\b|M\.?E\.?I?(?=$|[\s,;)–-]))"
COMPANY = re.compile(rf"(?:^|[\s–-]){SUFFIX}", re.I)
MULTIPLE = re.compile(rf"(?<=[\s–-])({SUFFIX})\s*(?:,|/|\be\b)\s*(?=[A-ZÀ-Ý])", re.I)
PUBLIC = re.compile(
    r"\b(?:agencia|ministerio|secretaria|municipio|prefeitura|governo|tribunal|procuradoria|"
    r"camara (?:municipal|dos deputados)|senado|universidade (?:federal|estadual)|"
    r"instituto federal|superintendencia|gerencia|coordenacao|departamento|policia|"
    r"advocacia-geral|controladoria|defensoria|conselho|diretoria|anatel|exercito|marinha|"
    r"estado d[aeo]|uniao federal|corpo de bombeiros|autarquia)\b"
)
CIVIL = re.compile(
    r"\b(?:associacao|sindicato|federacao|confederacao|fundacao|instituto|cooperativa|igreja|"
    r"clube|condominio|ong|organizacao|comite)\b"
)
BUSINESS = re.compile(
    r"\b(?:telecom\w*|comunicacoes|provedor|internet|net|servicos|comercio|industria|empresa|"
    r"radio|televisao|tv|tecnologia|informatica|companhia|cia|holding|participacoes|banco)\b"
)
FIRST_NAMES = set(
    "adriana adriano alan alberto alessandra alessandro alex alexandre alice aline amanda ana "
    "anderson andre andrea andreia angela antonia antonio aparecida arthur artur augusto beatriz "
    "benedito bernardo bruna bruno caio camila carla carlos carolina cassio cecilia celso cesar "
    "claudia claudio cristiane cristiano cristina daniel daniela danilo davi debora denise diego "
    "diogo edson eduarda eduardo elaine eliane elisa elton emerson enzo eric erica everton fabiana "
    "fabiano fabio fabricio felipe fernanda fernando flavia flavio francisca francisco gabriel "
    "gabriela geraldo gilberto giovana guilherme gustavo heitor helena helio henrique hugo igor "
    "isabel isabela ivan jaqueline jefferson jessica joana joao joaquim jonas jorge jose josefa "
    "julia juliana juliano julio karen karina larissa laura leandro leila leonardo leticia lucas "
    "lucia luciana luciano luis luisa luiz luiza marcel marcela marcelo marcia marcio marco marcos "
    "maria mariana marina mario marta mateus matheus mauricio mauro michele miguel monica natalia "
    "nelson nicolas otavio patricia paula paulo pedro priscila rafael rafaela raimundo raquel "
    "regina renan renata renato ricardo rita roberta roberto rodrigo rogerio ronaldo rosa rosana "
    "sandra sebastiao sergio silvia simone sonia sueli tania tatiana teresa thais thiago tiago "
    "valeria vanessa vera vicente victor vinicius vitor viviane wagner walter wellington "
    "william wilson".split()
)
CONNECTORS = {"de", "da", "do", "das", "dos", "e", "em", "para", "a", "o", "the", "of", "y"}
PLACEHOLDER = re.compile(
    r"(?:nao (?:ha|se aplica|informad|identificad)|n/a|vide|divers[oa]s|conforme|a definir|"
    r"processo\b|assunto\b|cnpj\b|cpf\b|endereco\b|data\b|telefone\b|e-mail\b|anexo\b)"
)
BLOCK = re.compile(
    r"</?(?:p|div|h[1-6]|table|thead|tbody|tfoot|tr|td|th|caption|ul|ol|li|blockquote|pre|br|hr)"
    r"\b[^>]*>",
    re.I,
)
DECISION = re.compile(r"(?:despacho decisorio|acordao|decisao|ato)\b")


def html_text(markup):
    """Texto com uma linha por bloco; o HTML já foi sanitizado na leitura do documento."""
    markup = re.sub(r"\s+", " ", markup)
    return html.unescape(re.sub(r"<[^>]*>", "", BLOCK.sub("\n", markup)))


def clean_lines(text):
    return [line for line in (" ".join(raw.split()) for raw in text.splitlines()) if line]


def plain(value):
    # norm() pode mudar o tamanho do texto; estes ordinais apareceriam como "o"/"a" soltos.
    return norm(value.replace("º", "").replace("ª", ""))


def clean_name(value):
    found = IDENTIFIER.search(value)
    if found:
        value = value[: found.start()]
    # Corta um segundo rótulo na mesma linha: "Relator: Fulano. Fórum Deliberativo: ...".
    value = re.split(r"[.;]\s+[A-ZÀ-Ý][\wÀ-ÿ ]{2,40}:", value)[0]
    value = TITLE.sub("", value.strip(' \t-–—:,;*•"“”'))
    value = value.strip(' \t-–—:,;*•"“”')
    if value.endswith(".") and not COMPANY.search(value):
        value = value.rstrip(".")
    if value.count("(") != value.count(")"):
        value = value.split("(")[0].strip()
    return value


def is_name(value):
    if not 3 <= len(value) <= 140 or not value[0].isalnum() or "@" in value or "http" in value:
        return False
    words = [w for w in re.findall(r"[\wÀ-ÿ'’&]+", value) if w.casefold() not in CONNECTORS]
    if not 1 <= len(words) <= 14 or sum(c.isalpha() for c in value) < 3:
        return False
    if PLACEHOLDER.match(plain(value)) or sum(c.isdigit() for c in value) > 6:
        return False
    return sum(w[0].isupper() or w[0].isdigit() for w in words) / len(words) >= 0.7


def is_person_name(value):
    words = [w for w in value.split() if w.casefold() not in CONNECTORS]
    return is_name(value) and 2 <= len(words) <= 9 and not any(c.isdigit() for c in value)


def split_names(value):
    value = MULTIPLE.sub(r"\1;", value)
    return [name for name in (clean_name(part) for part in value.split(";")) if is_name(name)]


def cnpj_in(value):
    match = CNPJ_FORMATTED.search(value)
    return match[0] if match else ""


def label_of(text):
    text = plain(text).strip(" *•-–")
    if VAGUE.fullmatch(text):
        return None
    return next((role for role, pattern in LABELS if pattern.fullmatch(text)), None)


def excerpt(text, limit=240):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def extract(text):
    """Achados de um texto: papel, nome, cargo, CNPJ, data e o trecho que os sustenta."""
    lines = clean_lines(text)
    found = []

    def add(role, name, quote, position="", cnpj="", date=""):
        found.append(
            {
                "role": role,
                "name": name,
                "position": position,
                "cnpj": cnpj,
                "date": date,
                "excerpt": excerpt(quote),
            }
        )

    joined = " ".join(lines)
    for match in SIGNATURE.finditer(joined):
        name = clean_name(match[1])
        if not is_name(name):
            continue
        position = (match[2] or "").strip(" ,")
        external = "usuario externo" in plain(position)
        add(
            "externo" if external else "signatario",
            name,
            match[0],
            "" if external else position[:160],
            date=match[3] or "",
        )
    for match in OAB.finditer("\n".join(lines)):
        name = clean_name(match[1])
        if is_person_name(name):
            add("advogado", name, match[0])

    for index, line in enumerate(lines):
        head, colon, value = line.partition(":")
        following = lines[index + 1 : index + 21]
        role = label_of(head) if len(head) <= 60 else None
        if role and (colon or plain(head).strip() in BARE):
            quote = line
            if not value.strip():
                # Rótulo em uma célula ou linha e o valor na seguinte.
                value = following.pop(0) if following else ""
                quote = f"{head}: {value}"
                if ":" in value and label_of(value.partition(":")[0]):
                    value = ""
            names = split_names(value)
            cnpj = cnpj_in(value) or (
                cnpj_in(following[0]) if following and "cnpj" in plain(following[0][:20]) else ""
            )
            if role in {"relator", "advogado", "fiscal"}:
                names = [n for n in names if is_person_name(n)]
            for name in names:
                add(role, name, quote, cnpj=cnpj if len(names) == 1 else "")
            if names and plain(head).strip(" )").endswith("s"):
                # Rótulo no plural: os demais nomes vêm em linhas próprias, em maiúsculas.
                for extra in following:
                    if ":" in extra or extra != extra.upper() or not split_names(extra):
                        break
                    for name in split_names(extra):
                        add(role, name, f"{head}: … {extra}", cnpj=cnpj_in(extra))
            continue
        address = ADDRESS.match(plain(line)) if len(line) <= 160 else None
        if address:
            # Sem acentos combinados, plain() preserva o tamanho para letras do português.
            rest = clean_name(line[address.end() :])
            block = following[:4]
            if not rest and block:
                rest = clean_name(block.pop(0))
            if is_person_name(rest):
                position = block[0] if block and not COMPANY.search(block[0]) else ""
                if not is_name(position) or cnpj_in(position) or len(position) > 100:
                    position = ""
                quote = " · ".join([line, *following[:3]])
                add("destinatario", rest, quote, position)
                for extra in block:
                    if COMPANY.search(extra) and is_name(clean_name(extra)):
                        add("destinatario", clean_name(extra), quote)
                        break
            continue
        direct = re.match(r"(?:Aos?|Às?)\s+(.+)", line)
        if direct and len(line) <= 140 and COMPANY.search(direct[1]):
            name = clean_name(direct[1])
            if is_name(name) and COMPANY.search(name[-12:]):
                add("destinatario", name, line)
                continue
        for match in CNPJ_FORMATTED.finditer(line):
            before = line[max(0, match.start() - 220) : match.start()]
            ends = list(COMPANY.finditer(before))
            if not ends:
                continue
            candidate = re.search(
                rf"((?:{WORD}|[0-9&]+)(?:[ –-]+(?:{WORD}|[0-9&]+|d[aeo]s?|e))*)$",
                before[: ends[-1].end()].rstrip(),
            ) or re.search(
                rf"({WORD}(?: +(?:{WORD}|d[aeo]s?|e|&|/|-))* *{SUFFIX})$", before[: ends[-1].end()]
            )
            name = (
                clean_name(re.sub(r"^(?:[AO]s?|E|Da|Do) ", "", candidate[1])) if candidate else ""
            )
            if is_name(name) and COMPANY.search(name):
                add(
                    "citada",
                    name,
                    line[max(0, match.start() - 160) : match.end()],
                    cnpj=match[0],
                )
    return found


def name_key(name):
    value = re.sub(r"\bs\s*[./]?\s*a\b\.?", " sa ", plain(name))
    value = re.sub(r"\bltda\b\.?", " ltda ", value)
    return " ".join(re.findall(r"[a-z0-9&]+", value))


def kind_of(name, roles, cnpjs):
    text = plain(name)
    if roles & {"unidade_atual", "unidade_geradora", "unidade_tramite", "unidade_autora"}:
        return "unidade"
    if roles & PERSON_ROLES:
        return "pessoa"
    if COMPANY.search(name):
        return "empresa"
    if PUBLIC.search(text):
        return "orgao"
    if CIVIL.search(text):
        return "entidade"
    if cnpjs or BUSINESS.search(text):
        return "empresa"
    first = text.split()[0] if text else ""
    if first in FIRST_NAMES and is_person_name(name):
        return "pessoa"
    return "indefinido"


def document_type(title):
    return re.split(r"\s*(?:\d|\(|nº|n\.)", title, maxsplit=1)[0].strip(" -–") or "Documento"


def iso(date):
    """Data brasileira em formato ordenável; vazio quando ausente ou inválida."""
    match = re.match(r"(\d{2})/(\d{2})/(\d{4})", date or "")
    if not match:
        return ""
    try:
        return datetime(int(match[3]), int(match[2]), int(match[1])).strftime("%Y-%m-%d")
    except ValueError:
        return ""


def review_view(row):
    if row is None:
        return None
    fields = ("id", "status", "name", "kind", "role", "position", "updated_at")
    return {field: getattr(row, field) for field in fields}


def display_name(actor):
    names = actor["names"]
    return actor.get("main_name") or max(names, key=lambda n: (names[n], n != n.upper(), n))


class Registry:
    def __init__(self):
        self.actors = {}

    def add(self, key, finding, source):
        actor = self.actors.setdefault(
            key,
            {
                "names": Counter(),
                "cnpjs": Counter(),
                "positions": {},
                "roles": {},
                "documents": {},
                "types": Counter(),
                "sources": {},
                "keys": {key},
                "joined": [],
                "review": None,
            },
        )
        actor["names"][finding["name"]] += 1
        if finding.get("cnpj"):
            actor["cnpjs"][finding["cnpj"]] += 1
        date = iso(finding.get("date")) or iso(source.get("date"))
        if finding.get("position"):
            known = actor["positions"].get(finding["position"], "")
            actor["positions"][finding["position"]] = max(known, date)
        role, reference = finding["role"], source["ref"]
        actor["roles"].setdefault(role, set()).add(reference)
        if source["kind"] in ("sei", "pdf") and reference not in actor["documents"]:
            actor["types"][document_type(source["title"])] += 1
        if source["kind"] in ("sei", "pdf"):
            actor["documents"][reference] = date
        actor["sources"].setdefault(
            (role, reference),
            {k: v for k, v in source.items() if k != "ref"}
            | {
                "role": role,
                "role_label": ROLES[role][1],
                "excerpt": finding["excerpt"],
                "sort": date,
            },
        )

    def merge_by_cnpj(self):
        """O mesmo CNPJ é a mesma empresa, ainda que o nome esteja escrito de outro modo."""
        owner = {}
        for key in list(self.actors):
            actor = self.actors[key]
            target = next((owner[c] for c in actor["cnpjs"] if c in owner), None)
            if target is None:
                for cnpj in actor["cnpjs"]:
                    owner[cnpj] = key
                continue
            self.absorb(target, key)
            into = self.actors[target]
            into["keys"] |= actor["keys"]
            for cnpj in into["cnpjs"]:
                owner[cnpj] = target

    def absorb(self, target, key):
        into, actor = self.actors[target], self.actors.pop(key)
        for field in ("names", "cnpjs"):
            into[field].update(actor[field])
        for reference in actor["documents"].keys() - into["documents"].keys():
            title = next(s["title"] for (_, r), s in actor["sources"].items() if r == reference)
            into["types"][document_type(title)] += 1
        for role, references in actor["roles"].items():
            into["roles"].setdefault(role, set()).update(references)
        for field in ("positions", "documents", "sources"):
            into[field] = actor[field] | into[field]
        into["joined"] += actor["joined"]

    def apply_reviews(self, reviews):
        """Aplica as correções do usuário por cima da identificação automática."""
        known = {row.id: set(json.loads(row.keys)) | {row.key} for row in reviews}
        by_key = {key: row for row in reviews for key in known[row.id]}
        for actor in self.actors.values():
            actor["review"] = next((by_key[k] for k in sorted(actor["keys"]) if k in by_key), None)
        owner = {k: key for key, actor in self.actors.items() for k in actor["keys"]}

        def destination(row):
            seen, target = {row.id}, row.target
            while (following := by_key.get(target)) and following.status == "joined":
                if following.id in seen:
                    return None  # Junções em círculo: mantém os atores separados.
                seen.add(following.id)
                target = following.target
            return target

        moves = [
            (key, actor["review"], destination(actor["review"]))
            for key, actor in self.actors.items()
            if actor["review"] and actor["review"].status == "joined"
        ]
        for key, row, target in moves:
            into = owner.get(target)
            if into is None or into == key or into not in self.actors:
                continue
            main = self.actors[into]
            main.setdefault("main_name", display_name(main))
            name = display_name(self.actors[key])
            self.absorb(into, key)
            main["joined"].append({"id": row.id, "name": name})

    def view(self):
        result = []
        for key, actor in self.actors.items():
            roles = sorted(actor["roles"], key=ORDER.get)
            name = display_name(actor)
            found = {
                "name": name,
                "kind": kind_of(name, set(roles), actor["cnpjs"]),
                "names": sorted(actor["names"]),
            }
            shown_roles = [
                {"key": r, "label": ROLES[r][1], "count": len(actor["roles"][r])} for r in roles
            ]
            positions = [
                p for p, _ in sorted(actor["positions"].items(), key=lambda p: p[1])[::-1]
            ][:6]
            kind, review = found["kind"], actor["review"]
            if review and review.status == "joined":
                # O ator principal não aparece neste recorte; ao menos usa o nome escolhido.
                name = review.name or name
            elif review:
                name, kind = review.name or name, review.kind or kind
                if review.role in ROLES:
                    shown_roles = [
                        {
                            "key": review.role,
                            "label": ROLES[review.role][1],
                            "count": len(actor["documents"]),
                        }
                    ]
                if review.position:
                    positions = [review.position]
            sources = sorted(actor["sources"].values(), key=lambda s: s["sort"], reverse=True)
            # Uma fonte de cada papel primeiro, depois as mais recentes.
            chosen = [next(s for s in sources if s["role"] == role) for role in roles]
            chosen += [s for s in sources if not any(s is c for c in chosen)]
            dates = sorted(d for d in actor["documents"].values() if d)
            variants = {name_key(n): n for n in actor["names"] if name_key(n) != name_key(name)}
            result.append(
                {
                    "key": key,
                    "name": name,
                    "aliases": sorted(variants.values()),
                    "kind": kind,
                    "group": ROLES[shown_roles[0]["key"]][0],
                    "cnpjs": sorted(actor["cnpjs"]),
                    "positions": positions,
                    "roles": shown_roles,
                    "keys": sorted(actor["keys"]),
                    "found": found,
                    "joined": actor["joined"],
                    "review": review_view(review),
                    "documents": len(actor["documents"]),
                    "document_types": [
                        {"type": t, "count": c} for t, c in actor["types"].most_common(4)
                    ],
                    "processes": sorted({s["process_number"] for s in sources}),
                    "first": dates[0] if dates else "",
                    "last": dates[-1] if dates else "",
                    "source_count": len(sources),
                    "sources": [
                        {k: v for k, v in s.items() if k != "sort"} for s in chosen[:MAX_SOURCES]
                    ],
                }
            )
        result.sort(
            key=lambda a: (
                GROUPS.index(a["group"]),
                ORDER[a["roles"][0]["key"]],
                -a["documents"],
                norm(a["name"]),
            )
        )
        return result


def add_document(registry, findings, source):
    decision = DECISION.match(plain(source["title"]))
    for finding in findings:
        if decision and finding["role"] == "signatario":
            finding = finding | {"role": "decisao"}
        registry.add(name_key(finding["name"]), finding, source)


def add_header(registry, collection, number):
    header = unpack(collection.header) or {}
    source = {
        "ref": f"cadastro:{number}",
        "kind": "cadastro",
        "title": "Cadastro do processo no SEI",
        "process_number": number,
        "date": "",
    }
    for name in header.get("interested", []):
        name = " ".join(name.split())
        registry.add(
            name_key(name),
            {"role": "interessado_cadastro", "name": name, "excerpt": f"Interessados: {name}"},
            source,
        )


def add_units(registry, collection, items, number):
    source = {"kind": "andamentos", "process_number": number, "date": ""}
    activities = unpack(collection.activities) if collection and collection.activities else None
    if activities:
        summary = summarize(activities)
        first = summary["activities"][0]["unit"]
        for unit in summary["units"]:
            passages = unit["passages"]
            text = (
                f"{unit['activities']} andamentos em {passages} "
                f"{'passagem' if passages == 1 else 'passagens'}; "
                f"cerca de {unit['total_days']:.0f} dias com o processo."
            )
            roles = ["unidade_tramite"]
            if unit["unit"] == first:
                roles.append("unidade_geradora")
            if unit["open_now"]:
                roles.append("unidade_atual")
            for role in roles:
                registry.add(
                    "unidade:" + norm(unit["unit"]),
                    {
                        "role": role,
                        "name": unit["unit"],
                        "position": unit["unit_name"],
                        "excerpt": text,
                    },
                    source | {"ref": f"andamentos:{number}", "title": "Andamentos do processo"},
                )
    for unit, count in Counter(i.unit.strip() for i in items if i.unit.strip()).items():
        registry.add(
            "unidade:" + norm(unit),
            {
                "role": "unidade_autora",
                "name": unit,
                "excerpt": f"{count} {'item' if count == 1 else 'itens'} da listagem do processo.",
            },
            source
            | {"kind": "listagem", "ref": f"listagem:{number}", "title": "Listagem de documentos"},
        )


def available_texts(db, analysis_id, processes, process_id, coverage):
    """Textos que o aplicativo já tem, um a um: (chave da versão, leitura do texto, fonte).

    ``processes`` são os do recorte, por id; ``coverage`` recebe o que foi e o que não foi lido.
    """
    # Textos SEI: a versão disponível mais recente de cada documento.
    filters = [
        SeiItem.analysis_id == analysis_id,
        SeiItem.process_id.in_(processes),
        SeiItem.present == 1,
    ]
    texts = {}
    for item, content_id, saved in db.execute(
        select(SeiItem, SeiContent.id, SeiContent.saved)
        .join(SeiContent, SeiContent.item_id == SeiItem.id)
        .where(*filters, or_(SeiContent.saved == 1, SeiContent.expires_at > time.time()))
        .order_by(SeiContent.fetched_at.desc())
    ):
        texts.setdefault(item.id, (item, content_id, saved))
    linked = db.scalar(
        select(func.count(SeiItem.id)).where(
            *filters, SeiItem.kind == "document", SeiItem.access == "linked"
        )
    )
    coverage |= {
        "sei_texts": len(texts),
        "sei_without_text": max(0, (linked or 0) - len(texts)),
        "pdf_pages": 0,
    }
    read_numbers = set()
    for item, content_id, saved in texts.values():
        read_numbers.add((item.process_id, item.number))
        yield (
            f"sei:{content_id}",
            lambda content_id=content_id: html_text(
                unpack(
                    db.scalar(select(SeiContent.payload).where(SeiContent.id == content_id))
                ).get("html", "")
            ),
            {
                "ref": f"sei:{item.process_id}:{item.number}",
                "kind": "sei",
                "title": item.title,
                "sei_number": item.number,
                "process_number": processes[item.process_id].number,
                "date": item.document_date,
                "item_id": item.id,
                "content_id": content_id,
                "url": item.url,
                "saved": bool(saved),
            },
        )

    # PDFs: por página, para que a fonte abra no lugar certo.
    source_filters = [Source.analysis_id == analysis_id]
    if process_id == UNLINKED:
        source_filters.append(Source.process_id.is_(None))
    elif process_id:
        source_filters.append(Source.process_id == process_id)
    for source in db.scalars(select(Source).where(*source_filters)).all():
        documents = db.scalars(
            select(Document).where(Document.source_id == source.id).order_by(Document.start_page)
        ).all()
        process = processes.get(source.process_id)
        for page_id, number, text in db.execute(
            select(Page.id, Page.number, Page.text)
            .where(Page.source_id == source.id)
            .order_by(Page.number)
        ):
            coverage["pdf_pages"] += 1
            doc = next((d for d in documents if d.start_page <= number <= d.end_page), None)
            if doc and doc.sei_number and (source.process_id, doc.sei_number) in read_numbers:
                continue  # O mesmo documento já foi lido como texto SEI.
            yield (
                f"pdf:{page_id}",
                lambda text=text: text,
                {
                    "ref": f"pdf:{doc.id if doc else source.id}",
                    "kind": "pdf",
                    "title": (doc.title if doc else "") or source.filename,
                    "sei_number": doc.sei_number if doc else "",
                    "process_number": process.number if process else "",
                    "date": "",
                    "source_id": source.id,
                    "page": number,
                },
            )


RULES = rules_version(sys.modules[__name__], norm, summarize)


def reviews_mark(db, analysis_id):
    rows = db.execute(
        select(ActorReview.id, ActorReview.updated_at)
        .where(ActorReview.analysis_id == analysis_id)
        .order_by(ActorReview.id)
    )
    return [list(row) for row in rows]


def identify(db, analysis_id, process_id=""):
    """Atores com as fontes; por processo, o resultado fica guardado até algo mudar."""
    if not process_id:
        findings = load_findings(db, analysis_id, "atores", RULES)
        return identify_now(db, analysis_id, "", findings)
    # O trecho das unidades diz há quantos dias elas estão com o processo: vale por um dia.
    today = datetime.now().strftime("%Y-%m-%d")
    return saved_result(
        db,
        analysis_id,
        process_id,
        "atores",
        RULES,
        lambda findings: identify_now(db, analysis_id, process_id, findings),
        [today, reviews_mark(db, analysis_id)],
    )


def identify_now(db, analysis_id, process_id, findings):
    query = (
        select(Process)
        .join(analysis_processes, analysis_processes.c.process_id == Process.id)
        .where(analysis_processes.c.analysis_id == analysis_id)
        .order_by(Process.number)
    )
    if process_id:
        query = query.where(Process.id == process_id)
    processes = {} if process_id == UNLINKED else {p.id: p for p in db.scalars(query)}
    registry = Registry()
    without_header = []

    for process in processes.values():
        latest = db.scalar(latest_collection(analysis_id, process.id, SeiCollection))
        if latest is not None and latest.header is not None:
            add_header(registry, latest, process.number)
        elif process.installation.strip().casefold() == "anatel":
            without_header.append(process.number)
        items = db.execute(
            select(SeiItem.unit).where(
                SeiItem.analysis_id == analysis_id,
                SeiItem.process_id == process.id,
                SeiItem.present == 1,
                SeiItem.kind == "document",
            )
        ).all()
        add_units(registry, latest, items, process.number)

    coverage = {}
    for key, text, source in available_texts(db, analysis_id, processes, process_id, coverage):
        add_document(registry, findings.read(key, text, extract), source)
    registry.merge_by_cnpj()
    registry.apply_reviews(
        db.scalars(
            select(ActorReview)
            .where(ActorReview.analysis_id == analysis_id)
            .order_by(ActorReview.updated_at)
        ).all()
    )
    return {
        "roles": [{"key": r, "label": label, "group": g} for r, (g, label) in ROLES.items()],
        "actors": registry.view(),
        "coverage": coverage | {"without_header": without_header},
    }


def save_review(db, analysis_id, keys, values):
    """Uma correção por ator: a nova substitui a anterior do mesmo ator."""
    keys = sorted(set(keys))
    row = None
    for other in db.scalars(select(ActorReview).where(ActorReview.analysis_id == analysis_id)):
        if set(json.loads(other.keys)) & set(keys):
            if row is None:
                row = other
            else:
                db.delete(other)
    db.flush()
    if row is None:
        row = ActorReview(analysis_id=analysis_id)
        db.add(row)
    row.key, row.keys, row.updated_at = keys[0], json.dumps(keys), time.time()
    for field in ("status", "name", "kind", "role", "position", "target"):
        setattr(row, field, values.get(field, ""))
    db.commit()
    return row


def by_process(db, analysis_id):
    """Resumo com o processo no topo: quem são os atores de cada um, sem as fontes."""
    rows = db.scalars(
        select(Process)
        .join(analysis_processes, analysis_processes.c.process_id == Process.id)
        .where(analysis_processes.c.analysis_id == analysis_id)
        .order_by(Process.number)
    ).all()
    scopes = [(p.id, p.number, p.subject) for p in rows]
    if db.scalar(
        select(Source.id)
        .where(Source.analysis_id == analysis_id, Source.process_id.is_(None))
        .limit(1)
    ):
        scopes.append((UNLINKED, "", ""))
    reviews = reviews_mark(db, analysis_id)
    return [
        {"id": process_id, "number": number, "subject": subject}
        | saved_result(
            db,
            analysis_id,
            process_id,
            "atores-resumo",
            RULES,
            lambda _, process_id=process_id: summary(identify(db, analysis_id, process_id)),
            [reviews],
        )
        for process_id, number, subject in scopes
    ]


def summary(found):
    fields = ("key", "name", "kind", "group", "aliases", "cnpjs", "positions")
    return {
        "coverage": found["coverage"],
        "actors": [
            {k: actor[k] for k in fields}
            | {"roles": [{"key": r["key"], "label": r["label"]} for r in actor["roles"]]}
            for actor in found["actors"]
            if not (actor["review"] and actor["review"]["status"] == "discarded")
        ],
    }
