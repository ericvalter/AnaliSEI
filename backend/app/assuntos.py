"""Assunto principal e demanda de cada processo, a partir dos textos já disponíveis.

São regras locais sobre o que está escrito: o campo "Assunto" dos documentos, a ementa, o objeto,
as frases que apresentam o caso ("Trata-se de…") e os pedidos ("vem requerer…"). Assuntos escritos
de modo parecido são reunidos e o mais sustentado pelos documentos vira o principal. Temas e
expressões recorrentes vêm do vocabulário do texto inteiro. Tudo traz a fonte; nada é consultado
na origem nem enviado a terceiros.
"""

import math
import re
import sys
from collections import Counter, defaultdict

from sqlalchemy import select

from . import atores, text_search
from .atores import (
    available_texts,
    clean_lines,
    document_type,
    excerpt,
    iso,
    label_of,
    plain,
)
from .models import Process, SeiCollection, Source, analysis_processes
from .resultados import UNLINKED, latest_collection, rules_version, saved_result
from .sei_service import unpack
from .text_search import STOPWORDS, fold, stem

MAX_SUBJECTS = 6
MAX_SOURCES = 8
MAX_TERMS = 10

# origem da frase -> (peso, texto exibido)
KINDS = {
    "assunto": (5, "Campo Assunto"),
    "ementa": (4, "Ementa"),
    "objeto": (3, "Objeto"),
    "descricao": (3, "Descrição do caso"),
    "pedido": (2, "Pedido"),
}
HEADINGS = (
    ("assunto", re.compile(r"assuntos?")),
    ("ementa", re.compile(r"ementa")),
    ("objeto", re.compile(r"(?:do )?objeto(?: d[aeo] (?:processo|contrato|contratacao|pedido))?")),
)
NUMBERING = re.compile(r"^(?:\d{1,2}(?:\.\d{1,3})*[.)]?|[IVX]{1,5}\s*[-–.)])\s+")
OTHER_LABEL = re.compile(
    r"(?:processo|referencias?|interessad[oa]s?|data|destinatari[oa]s?|cnpj|cpf|endereco|prazo|"
    r"relator[a]?|anexos?|telefone|e-mail|de|para|cc|c/c|enviad[oa]|unidade|analise|relatorio|"
    r"fundamentacao|conclusao|introducao)\b[^:]{0,30}(?::|$)"
)
NEXT_LABEL = re.compile(
    r"\s+(?=(?:Refer[eê]ncias?|Processo(?: SEI)?(?: n[ºo°.]*)?|Interessad[oa]s?|Anexos?|"
    r"Prazo|Data)\s*:)",
    re.I,
)
PIECE = (
    r"(?:presentes? )?(?:autos?|processos?|procedimentos?|informes?|analises?|pareceres|parecer|"
)
PIECE += r"expedientes?|documentos?|notas? tecnicas?|oficios?|votos?|materias?|relatorios?|"
PIECE += r"despachos?|memorandos?|requerimentos?)"
DESCRIPTION = re.compile(
    rf"\b(?:(?:trata|cuida|versa)m?-se(?:,? (?:n?os?|n?as?|n?este|n?esta|em) {PIECE},?)?|"
    rf"(?:o|a|os|as|este|esta) {PIECE}(?: administrativ[oa])?(?: em epigrafe)? "
    r"(?:(?:trata|versa|cuida)m?|(?:tem|possui) (?:por|como) (?:objet(?:o|ivo)|finalidade|escopo)|"
    r"visa|objetiva|destina-se|foi (?:instaurad|abert|autuad)[oa] (?:para|com o objetivo de)))"
    r",? (?:de |d[oa]s? |sobre |acerca d[eoa]s? |a |ao |para )?"
)
REQUEST = re.compile(
    r"\b(?:(?:vem|vimos|venho)\b.{0,140}?\b"
    r"(?=(?:solicitar|requerer|pedir|interpor|impugnar|denunciar|reclamar|pleitear|propor)\b)|"
    r"(?=(?:solicita(?:-se|mos)?|solicito|requer(?:-se|emos)?|requeiro)\b))"
)
ABBREVIATION = re.compile(
    r"(?:\b(?:n|nº|no|art|arts|inc|sr|sra|dr|dra|fl|fls|p|pag|etc|ltda|s\.a|s|a|c|exmo|exma|ilmo|"
    r"proc|ref|res|obs|av|cia|tel))$",
    re.I,
)
# Palavras que não dizem do que o processo trata; não aproximam nem distinguem assuntos.
GENERIC = {
    stem(word) or word
    for word in (
        "assunto processo processos administrativo administrativa oficio informe documento "
        "documentos resposta encaminhamento encaminha encaminhar solicitacao solicita solicitar "
        "requerimento requer requerer pedido informacao informacoes referente relativo relativa "
        "referencia sobre anexo presente autos anatel agencia nacional telecomunicacoes despacho "
        "comunicacao intimacao notificacao ciencia providencias apresentacao apresentar proposta "
        "analise manifestacao empresa entidade prestadora servico servicos termos conforme "
        "numero data prazo dilacao copia vista juntada diversos outros interessado"
    ).split()
}
GENERIC |= STOPWORDS
PLACEHOLDER = re.compile(r"(?:nao (?:ha|se aplica|informad)|n/a\b|vide\b|a definir|xx+)")

THEMES = [
    (label, re.compile(rf"(?<!\w)(?:{pattern})"))
    for label, pattern in (
        (
            "Sanção e descumprimento de obrigações",
            r"pado\b|descumprimento de obrigac|sancao|sancoes|infrac(?:ao|oes)\b|"
            r"auto de infracao|sancionador|multas?\b",
        ),
        ("Fiscalização", r"fiscalizac|inspecao|acao fiscal|relatorio de fiscaliz"),
        (
            "Outorga e licenciamento",
            r"outorga|licenciamento|licenca de funcionamento|autorizacao (?:para|de) "
            r"(?:exploracao|prestacao|uso)|renuncia|cassacao|extincao da autorizacao",
        ),
        (
            "Radiofrequência e espectro",
            r"radiofrequencia|espectro|faixas? de frequencia|interferencia|estac(?:ao|oes) "
            r"(?:radio|terrena)|satelite",
        ),
        (
            "Certificação e homologação de produtos",
            r"homologac|certificac(?:ao|oes) de (?:produto|conformidade)|produtos? nao homologad|"
            r"produtos? para telecomunicac",
        ),
        (
            "Direitos do consumidor e atendimento",
            r"consumidor|reclamac(?:ao|oes)|atendimento ao (?:usuario|cliente)|cobranca indevida|"
            r"ressarcimento|telemarketing|chamadas abusivas",
        ),
        (
            "Qualidade do serviço",
            r"qualidade d[oe] servico|indicadores de qualidade|rqual\b|"
            r"interrupc(?:ao|oes)",
        ),
        (
            "Infraestrutura, postes e compartilhamento",
            r"compartilhamento de (?:infraestrutura|postes?)|postes?\b|torres?\b|dutos?\b|backhaul",
        ),
        (
            "Competição e interconexão",
            r"interconexao|poder de mercado|competicao|concorrenc|ofertas? de referencia|"
            r"anuencia previa|controle societario|roaming",
        ),
        (
            "Regulamentação",
            r"consulta publica|agenda regulatoria|impacto regulatorio|minuta de resolucao|"
            r"revogacao de normativ|proposta de regulamento",
        ),
        (
            "Universalização e ampliação do acesso",
            r"universalizac|pgmu\b|telefone(?:s)? de uso publico|orelh(?:ao|oes)|conectividade|"
            r"compromissos? de abrangencia|inclusao digital|fust\b",
        ),
        (
            "Arrecadação e créditos",
            r"fistel|taxa de fiscalizac|parcelamento|divida ativa|lancamento tributario|"
            r"creditos? tributari|restituicao|cadin\b",
        ),
        (
            "Bens reversíveis e concessão",
            r"bens reversiveis|concessao do stfc|contratos? de "
            r"concessao|reversibilidade",
        ),
        ("Ajustamento de conduta", r"ajustamento de conduta|obrigac(?:ao|oes) de fazer"),
        ("Numeração e portabilidade", r"numeracao|portabilidade|codigo nao geografico"),
        ("Radiodifusão e TV", r"radiodifusao|televisao|tv por assinatura|seac\b|canal virtual"),
        (
            "Contratação e gestão de contratos",
            r"licitac|pregao|contratacao d[eoa]|dispensa de licitacao|inexigibilidade|"
            r"termo aditivo|repactuac|estudo tecnico preliminar|termo de referencia",
        ),
        (
            "Pessoal e gestão interna",
            r"servidor(?:es|a)? public|ferias|aposentadoria|progressao funcional|remocao|"
            r"concurso publico|diarias e passagens|capacitac",
        ),
        (
            "Acesso à informação e dados pessoais",
            r"pedido de acesso a informacao|"
            r"dados pessoais|lgpd\b",
        ),
        (
            "Recurso e pedido de reconsideração",
            r"recurso administrativo|pedido de reconsideracao|"
            r"efeito suspensivo",
        ),
        (
            "Segurança e bloqueio de conteúdo",
            r"seguranca cibernetica|bloqueio de (?:sites?|"
            r"dominios?|conteudo)|pirataria|ordem judicial|tv box",
        ),
    )
]
BODY_MENTIONS = 3

# Rodapés e cabeçalhos repetidos em todo documento SEI.
BOILERPLATE = re.compile(
    r"assinado eletronicamente|codigo verificador|codigo crc|autenticidade|horario oficial|"
    r"criado por|versao \d|setor de autarquias|\bcep\b|https?:|www\.|@|\btelefone|"
    r"\bsei n|\bcnpj\b|portaria n.{0,3} ?912|agencia nacional de telecomunicacoes$"
)
TERM_NOISE = STOPWORDS | set(
    "ser sao foi foram sido esta este estes estas esse essa isso ela ele elas eles seu sua seus "
    "suas nao mais como quando ou se sob sobre entre ate apos ja tambem deve devem pode podem "
    "qualquer cada todos todas outro outra outros outras mesmo mesma qual quais cujo cuja onde "
    "art arts inciso incisos paragrafo caput alinea item itens lei decreto portaria resolucao "
    "regulamento regimento interno aprovado aprovada termos forma caso conforme acordo presente "
    "referido referida respectivo respectiva sendo tendo vista meio partir sera serao havia ter "
    "tem dia dias mes ano anos janeiro fevereiro marco abril maio junho julho agosto setembro "
    "outubro novembro dezembro senhor senhora anatel agencia nacional telecomunicacoes processo "
    "documento informe oficio despacho brasilia anexo superintendente gerente coordenador "
    "conselho diretor eletronicamente nº".split()
)
PART = re.compile(r"[^.,;:()\[\]/“”\"!?–—|]+")
HAS_DIGIT = re.compile(r"\d")
CONNECTORS = STOPWORDS | {"sem"}  # Só dentro da expressão: "uso sem autorização".
WORDS = re.compile(r"[^\W_]+(?:-[^\W_]+)*")


def tidy(value):
    value = NEXT_LABEL.split(" ".join(value.split()))[0]
    value = NUMBERING.sub("", value).strip(" \t-–—:;,*•\"“”'")
    if value.endswith(".") and not re.search(r"(?:S\.A|Ltda|etc)\.$", value, re.I):
        value = value[:-1]
    return value[:1].upper() + value[1:]


def sentence(text, limit=320):
    """Até o primeiro ponto final que não seja de abreviação."""
    text = NUMBERING.sub("", text.strip())
    for match in re.finditer(r"[.;!?](?=\s+[A-ZÀ-Ý\"“(]|\s*$)", text):
        if (
            match[0] == "."
            and ABBREVIATION.search(text[: match.start()])
            and match.end() < len(text.rstrip())
        ):
            continue
        text = text[: match.start()]
        break
    return excerpt(text, limit)


def key_words(text):
    words = WORDS.findall(fold(text)[0])
    roots = {stem(w) or w for w in words if len(w) > 2 and not any(c.isdigit() for c in w)}
    return frozenset(roots - GENERIC)


def is_subject(value):
    letters = sum(c.isalpha() for c in value)
    return 8 <= letters and not PLACEHOLDER.match(plain(value)) and len(value.split()) >= 2


def statements(lines, folds):
    """Frases que dizem do que o documento trata: a primeira de cada origem."""
    found = {}

    def add(kind, value, quote):
        value = tidy(value)
        if kind not in found and is_subject(value):
            found[kind] = {"kind": kind, "text": excerpt(value, 320), "excerpt": excerpt(quote)}

    for index, line in enumerate(lines):
        head, colon, value = line.partition(":")
        name = plain(NUMBERING.sub("", head)).strip(" *•-–.") if len(head) <= 60 else ""
        kind = next((k for k, pattern in HEADINGS if pattern.fullmatch(name)), None)
        if kind:
            following = lines[index + 1] if index + 1 < len(lines) else ""
            if colon and value.strip():
                add(kind, sentence(value) if kind != "ementa" else excerpt(value, 320), line)
            elif following and not (
                OTHER_LABEL.match(plain(NUMBERING.sub("", following)).strip())
                or label_of(following.partition(":")[0])
            ):
                text = following if kind == "ementa" else sentence(following)
                add(kind, text, f"{head.strip()}: {following}")
            continue
        for kind, pattern in (("descricao", DESCRIPTION), ("pedido", REQUEST)):
            if kind in found:
                continue
            folded, origin = folds[index]
            match = pattern.search(folded)
            if match:
                start = origin[match.end()]
                quote = line[origin[match.start()] :]
                add(kind, sentence(line[start:]), sentence(quote))
    return list(found.values())


def expressions(lines, folds):
    """Expressões de duas ou três palavras de conteúdo e quantas vezes aparecem."""
    counts, shown = Counter(), {}
    for line, (folded, origin) in zip(lines, folds, strict=True):
        for part in PART.finditer(folded):
            words = [
                (m[0], part.start() + m.start(), part.start() + m.end())
                for m in WORDS.finditer(part[0])
            ]
            # 2: palavra de conteúdo; 1: só liga duas delas; 0: interrompe a expressão.
            use = [
                1
                if w in CONNECTORS
                else 0
                if len(w) < 3 or w in TERM_NOISE or HAS_DIGIT.search(w)
                else 2
                for w, _, _ in words
            ]
            for start, first in enumerate(use):
                if first != 2:
                    continue
                content = 1
                for end in range(start + 1, min(len(words), start + 6)):
                    if use[end] == 0 or content == 3:
                        break
                    if use[end] == 1:
                        continue
                    content += 1
                    a, b = words[start][1], words[end][2]
                    key = " ".join(folded[a:b].split())
                    counts[key] += 1
                    if key not in shown:
                        shown[key] = " ".join(line[origin[a] : origin[b]].split())
    return {key: (shown[key], count) for key, count in counts.most_common(40)}


def read(text):
    lines = clean_lines(text)
    folds = [fold(line) for line in lines]
    found = statements(lines, folds)
    stated = plain(" ".join(f["text"] for f in found))
    useful = [index for index, (folded, _) in enumerate(folds) if not BOILERPLATE.search(folded)]
    body = " ".join(folds[index][0] for index in useful)
    themes = {}
    for index, (_, pattern) in enumerate(THEMES):
        if pattern.search(stated):
            themes[index] = 3  # Está no próprio assunto, não só mencionado no texto.
        elif sum(1 for _ in pattern.finditer(body)) >= BODY_MENTIONS:
            themes[index] = 1
    terms = expressions([lines[i] for i in useful], [folds[i] for i in useful])
    return {"statements": found, "themes": list(themes.items()), "terms": terms}


def similar(a, b):
    if not a or not b:
        return a == b
    common = len(a & b)
    # Um assunto resumido e outro detalhado são o mesmo quando o menor está quase todo no maior.
    return common / len(a | b) >= 0.5 or (common >= 2 and common / min(len(a), len(b)) >= 0.7)


def group_subjects(entries):
    """Reúne frases parecidas; cada grupo compara com sua frase de maior peso."""
    groups = []
    for entry in sorted(entries, key=lambda e: (-KINDS[e["kind"]][0], e["sort"], e["ref"])):
        words = entry["words"]
        group = next((g for g in groups if similar(g["words"], words)), None)
        if group is None:
            groups.append({"words": words, "entries": [entry]})
        else:
            group["entries"].append(entry)
    for group in groups:
        best, documents = {}, defaultdict(set)
        for entry in group["entries"]:
            kind = document_type(entry["source"]["title"])
            best[kind] = max(best.get(kind, 0), KINDS[entry["kind"]][0])
            documents[kind].add(entry["ref"])
        # Muitos ofícios iguais pesam menos do que o mesmo assunto em peças diferentes.
        score = sum(best[k] * (1 + math.log2(len(documents[k]))) for k in best)
        # Só palavras genéricas ("Encaminhamento de documentos") não identificam o assunto.
        group["score"] = score * (1 if len(group["words"]) >= 2 else 0.2)
        group["documents"] = len(set().union(*documents.values()))
        group["types"] = Counter({k: len(v) for k, v in documents.items()})
    return sorted(groups, key=lambda g: (-g["score"], -g["documents"]))


def source_view(entry):
    return {k: v for k, v in entry["source"].items() if k != "ref"} | {
        "origin": KINDS[entry["kind"]][1],
        "excerpt": entry["excerpt"],
        # Começo da frase, para destacar no leitor.
        "words": " ".join(entry["excerpt"].rstrip("…").split(": ")[-1].split()[:8]),
    }


def subject_view(group):
    entries = group["entries"]
    top = max(KINDS[e["kind"]][0] for e in entries)
    # Texto exibido: o mais repetido entre os da melhor origem; empate, o mais completo.
    best = [e for e in entries if KINDS[e["kind"]][0] == top]
    repeated = Counter(plain(e["text"]) for e in best)
    main = max(best, key=lambda e: (repeated[plain(e["text"])], min(len(e["text"]), 160)))
    sources, seen = [], set()
    for entry in [main, *entries]:
        if (entry["ref"], entry["kind"]) in seen:
            continue
        seen.add((entry["ref"], entry["kind"]))
        sources.append(source_view(entry))
    return {
        "text": main["text"],
        "documents": group["documents"],
        "types": [{"type": t, "count": c} for t, c in group["types"].most_common(4)],
        "source_count": len(sources),
        "sources": sources[:MAX_SOURCES],
    }


def pick_terms(rows, spread, scopes):
    """As expressões presentes em mais documentos do processo e em menos processos da análise."""
    ranked = sorted(
        rows.values(),
        key=lambda r: (
            -r["documents"] * (0.3 + math.log((1 + scopes) / (1 + spread[r["key"]]))),
            -r["count"],
            -len(r["key"]),
            r["key"],
        ),
    )
    chosen, used = [], []
    for row in ranked:
        words = set(row["key"].split()) - CONNECTORS
        if any(len(words & other) >= 2 for other in used):
            continue  # Pedaço ou extensão de uma expressão já escolhida.
        used.append(words)
        chosen.append(row)
        if len(chosen) == MAX_TERMS:
            break
    return [{"text": r["text"], "documents": r["documents"]} for r in chosen]


def registered_type(db, analysis_id, process_id):
    header = db.scalar(latest_collection(analysis_id, process_id, SeiCollection.header))
    return ((unpack(header) if header else None) or {}).get("type", "")


def analyse(db, analysis_id, process, process_id, findings):
    coverage, entries, demands = {}, [], []
    themes, theme_documents = Counter(), defaultdict(set)
    terms, term_documents, seen = {}, defaultdict(set), set()
    processes = {process.id: process} if process else {}
    for key, text, source in available_texts(db, analysis_id, processes, process_id, coverage):
        found = findings.read(key, text, read)
        for statement in found["statements"]:
            if (source["ref"], statement["kind"]) in seen:
                continue  # Nas páginas seguintes do PDF costuma ser citação de outra peça.
            seen.add((source["ref"], statement["kind"]))
            entry = statement | {
                "source": source,
                "ref": source["ref"],
                "sort": iso(source["date"]) or "9999",
                "words": key_words(statement["text"]),
            }
            entries.append(entry)
            if statement["kind"] in ("descricao", "pedido"):
                demands.append(entry)
        for index, weight in found["themes"]:
            themes[index] += weight
            theme_documents[index].add(source["ref"])
        for name, (shown, count) in found["terms"].items():
            row = terms.setdefault(name, {"key": name, "text": shown, "count": 0})
            if row["text"].isupper():
                row["text"] = shown  # Prefere a grafia comum à de títulos e ementas.
            row["count"] += count
            term_documents[name].add(source["ref"])
    for name, row in terms.items():
        row["documents"] = len(term_documents[name])
    total = len(set().union(*term_documents.values())) if terms else 0
    # Em um acervo com vários documentos, expressão de um só documento não é recorrente.
    terms = {
        k: r for k, r in terms.items() if r["count"] >= 3 and (total < 3 or r["documents"] >= 2)
    }
    groups = group_subjects(entries)
    useful = [g for g in groups if g["score"] >= 1] or groups
    subjects = [subject_view(g) for g in useful[:MAX_SUBJECTS]]
    demand = None
    if subjects:
        # A frase que explica o assunto principal, quando algum documento a traz.
        words, refs = useful[0]["words"], {e["ref"] for e in useful[0]["entries"]}
        related = [
            e
            for e in demands
            if plain(e["text"]) != plain(subjects[0]["text"])
            and (similar(words, e["words"]) or e["ref"] in refs and len(words & e["words"]) >= 2)
        ]
        if related:
            chosen = max(
                related, key=lambda e: (e["kind"] == "descricao", len(e["words"]), e["ref"])
            )
            demand = {"text": chosen["text"], "source": source_view(chosen)}
    return {
        "id": process_id,
        "number": process.number if process else "",
        "subject": process.subject if process else "",
        "registered_type": registered_type(db, analysis_id, process_id) if process else "",
        "main": subjects[0] if subjects else None,
        # O segundo assunto quase tão sustentado quanto o primeiro: a escolha é incerta.
        "close": len(useful) > 1 and useful[1]["score"] >= 0.8 * useful[0]["score"],
        "demand": demand,
        "others": subjects[1:],
        "themes": [
            {"label": THEMES[i][0], "documents": len(theme_documents[i])}
            for i, _ in themes.most_common(3)
        ],
        "terms": terms,
        "coverage": coverage,
    }


RULES = rules_version(sys.modules[__name__], atores, text_search)


def subjects_by_process(db, analysis_id):
    """O processo no topo: assunto principal, demanda, temas e expressões de cada um."""
    scopes = [
        (process, process.id)
        for process in db.scalars(
            select(Process)
            .join(analysis_processes, analysis_processes.c.process_id == Process.id)
            .where(analysis_processes.c.analysis_id == analysis_id)
            .order_by(Process.number)
        )
    ]
    if db.scalar(
        select(Source.id)
        .where(Source.analysis_id == analysis_id, Source.process_id.is_(None))
        .limit(1)
    ):
        scopes.append((None, UNLINKED))
    result = [
        saved_result(
            db,
            analysis_id,
            process_id,
            "assuntos",
            RULES,
            lambda findings, process=process, process_id=process_id: analyse(
                db, analysis_id, process, process_id, findings
            ),
        )
        for process, process_id in scopes
    ]
    spread = Counter(name for row in result for name in row["terms"])
    for row in result:
        row["terms"] = pick_terms(row["terms"], spread, len(result))
    return result
