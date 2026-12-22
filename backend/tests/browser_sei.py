"""Browser acceptance of SEI inventory/text using synthetic remote responses only."""

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent


def fixture_server(mode):
    from sei_fixtures import SECOND, FakeAnatel, listing

    from app import sei_connector

    remote = FakeAnatel()
    remote.challenge = True
    remote.listing = listing(interested=["OPERADORA ALFA S.A."])
    remote.document = remote.document.replace(
        "Assinatura de teste",
        "Assunto: Internet em aldeias rurais</p><p>Documento assinado eletronicamente por Joana Prado, Gerente de Teste, em 17/12/2026, "
        "às 10:00, conforme horário oficial de Brasília.",
    )
    remote.listings["second"] = listing(
        number=SECOND,
        history=[
            ("10/03/2026 09:00", "CGTIC", "TI", "Processo remetido pela unidade GABIN", True),
            ("20/02/2026 08:30", "GABIN", "Gabinete", "Processo público gerado", False),
        ],
    )

    def factory(**kwargs):
        remote.fail = Path(os.environ["TEST_SEI_REMOTE_DOWN"]).exists()
        return remote.factory(**kwargs)

    sei_connector.client_factory = factory
    if mode == "web":
        import uvicorn

        from app.main import app

        uvicorn.run(app, host="127.0.0.1", port=int(os.environ["TEST_WEB_PORT"]))
    else:
        import runpy

        runpy.run_module("app.worker", run_name="__main__")


def run():
    sys.path.insert(0, str(BACKEND))  # sei_fixtures imports the app package
    from sei_fixtures import SECOND, results_page

    with tempfile.TemporaryDirectory(prefix="analisei-sei-browser-") as temporary:
        directory = Path(temporary)
        port = os.getenv("TEST_WEB_PORT", "8101")
        origin = "http://127.0.0.1:" + port
        env = {
            **os.environ,
            "TASK_MODE": "local",
            "TEST_WEB_PORT": port,
            "WEB_DIR": str(ROOT / "frontend/dist"),
            "DATA_DIR": str(directory / "files"),
            "DATABASE_URL": f"sqlite:///{directory / 'test.db'}",
            "TEST_SEI_REMOTE_DOWN": str(directory / "remote_down"),
            "PYTHONPATH": str(BACKEND) + os.pathsep + str(BACKEND / "tests"),
        }
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env, check=True
        )
        with open(directory / "server.log", "w+") as log:
            processes = [
                subprocess.Popen(
                    [
                        sys.executable,
                        "-c",
                        f"from browser_sei import fixture_server; fixture_server('{mode}')",
                    ],
                    cwd=BACKEND,
                    env=env,
                    stdout=log,
                    stderr=log,
                )
                for mode in ("web", "worker")
            ]

            def api(path, data=None):
                request = urllib.request.Request(
                    origin + "/api/v1" + path,
                    data=json.dumps(data).encode() if data is not None else None,
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(request, timeout=10) as response:
                    return json.load(response)

            try:
                for _ in range(100):
                    try:
                        api("/health")
                        break
                    except OSError:
                        time.sleep(0.1)
                else:
                    raise RuntimeError("Servidor não iniciou")
                analysis = api(
                    "/analyses",
                    {
                        "name": "Inventário de teste",
                        "objective": "Validar inventário e texto sob demanda.",
                    },
                )
                base = f"/analyses/{analysis['id']}"
                process = api(
                    base + "/processes",
                    {"number": "53500.000001/2026-10", "installation": "Anatel"},
                )
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(
                        executable_path=os.getenv("BROWSER_EXECUTABLE") or None,
                        args=json.loads(os.getenv("BROWSER_ARGS", "[]")),
                        headless=True,
                    )
                    context = browser.new_context(viewport={"width": 1440, "height": 1000})
                    context.grant_permissions(["clipboard-read", "clipboard-write"], origin=origin)
                    # The official search page is never contacted by this synthetic test.
                    context.route(
                        "https://sei.anatel.gov.br/**",
                        lambda route: route.fulfill(content_type="text/html", body="<p>stub</p>"),
                    )
                    page = context.new_page()
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(origin)
                    page.get_by_role("button", name="Inventário SEI", exact=True).click()
                    page.get_by_label("Processo para consulta SEI").select_option(process["id"])
                    page.get_by_role("button", name="Consultar SEI", exact=True).click()
                    page.get_by_text("Verificação necessária", exact=False).first.wait_for(
                        timeout=15000
                    )
                    assert api(base + "/sources") == []
                    number = process["number"]
                    awaiting = page.get_by_label("Processos aguardando verificação")
                    awaiting.get_by_text(number, exact=True).wait_for()
                    with context.expect_page() as popup:
                        page.get_by_role("link", name="Abrir pesquisa pública", exact=True).click()
                    popup.value.close()
                    page.get_by_text(f"Número {number} copiado.", exact=False).wait_for()
                    assert page.evaluate("navigator.clipboard.readText()") == number
                    link_field = page.get_by_label("Link público da listagem")
                    link_field.fill(
                        "https://sei.anatel.gov.br/sei/modulos/pesquisa/md_pesq_processo_pesquisar.php"
                    )
                    page.get_by_text("não parece ser a página de listagem", exact=False).wait_for()
                    link_field.fill("")
                    page.get_by_label("Processo para consulta SEI").select_option("")
                    page.get_by_role("button", name=f"Informar link de {number}").click()
                    page.wait_for_function(
                        "document.activeElement?.ariaLabel === 'Link público da listagem'"
                    )
                    page.evaluate(
                        """link => {
                            const data = new DataTransfer();
                            data.setData('text/plain', link);
                            document.activeElement.dispatchEvent(
                                new ClipboardEvent('paste', { clipboardData: data, bubbles: true })
                            );
                        }""",
                        "https://sei.anatel.gov.br/sei/modulos/pesquisa/md_pesq_processo_exibir.php?md_pesq_parametros=synthetic_process",
                    )
                    page.get_by_text("Inventário atualizado", exact=False).first.wait_for(
                        timeout=15000
                    )
                    assert awaiting.count() == 0
                    page.get_by_role("cell", name="Acesso restrito", exact=False).wait_for()
                    assert page.get_by_role("button", name="Ler texto", exact=True).count() == 1
                    assert api(base + "/sources") == []
                    assert list((directory / "files/originals").iterdir()) == []
                    # The query itself keeps the texts offline and reports the disk use.
                    page.get_by_text(
                        "Textos guardados offline: 1 de 1", exact=False
                    ).first.wait_for(timeout=15000)
                    page.get_by_text("O texto SEI está guardado", exact=False).wait_for()
                    assert page.get_by_role("button", name="Baixar textos que faltam").count() == 0
                    disk = page.get_by_role("region", name="Espaço em disco")
                    disk.get_by_text("Textos SEI salvos", exact=False).wait_for()
                    if os.getenv("ANALISEI_HOME"):
                        disk.get_by_role("button", name="Mudar local").click()
                        disk.get_by_label("Nova pasta dos dados").fill(str(directory / "novo"))
                        disk.get_by_role("button", name="Agendar mudança").click()
                        disk.get_by_text("Mudança agendada", exact=False).wait_for()
                    page.screenshot(path=os.getenv("SCREENSHOT") or str(directory / "offline.png"))
                    page.get_by_role("button", name="Ler texto", exact=True).click()
                    dialog = page.get_by_role("dialog")
                    dialog.get_by_text(
                        "Pesquisa de preços de conectividade escolar.", exact=True
                    ).wait_for()
                    assert dialog.locator(".sei-text-content table").count() == 1
                    assert not page.evaluate("Boolean(window.stolen)")
                    # Already kept by "Guardar processo offline".
                    dialog.get_by_role("button", name="Texto salvo offline", exact=True).wait_for()
                    with page.expect_download() as saved:
                        dialog.get_by_role("button", name="Baixar", exact=True).click()
                    assert saved.value.suggested_filename.startswith("SEI ")
                    assert saved.value.suggested_filename.endswith(".html")
                    body = Path(saved.value.path()).read_text("utf-8")
                    assert "Pesquisa de preços de conectividade escolar." in body
                    assert "<table" in body and "<script" not in body
                    page.get_by_role("button", name="Fechar leitor de texto", exact=True).click()
                    page.once("dialog", lambda d: d.accept())
                    page.get_by_role("button", name="Limpar cache", exact=True).click()
                    page.get_by_text("Cache limpo.", exact=False).wait_for()
                    (directory / "remote_down").touch()
                    page.reload()
                    page.get_by_role("region", name="Espaço em disco").get_by_text(
                        "Textos SEI salvos (1)", exact=True
                    ).wait_for()
                    page.get_by_role("button", name="Processos", exact=False).first.click()
                    page.get_by_role("button", name="Ver textos", exact=False).click()
                    assert (
                        page.get_by_label("Processo para consulta SEI").input_value()
                        == process["id"]
                    )
                    with page.expect_download() as offline:
                        page.get_by_role("button", name="Baixar", exact=True).click()
                    assert "Pesquisa de preços de conectividade escolar." in Path(
                        offline.value.path()
                    ).read_text("utf-8")
                    page.get_by_role("button", name="Abrir texto salvo", exact=True).click()
                    page.get_by_role("dialog").get_by_text(
                        "Pesquisa de preços de conectividade escolar.", exact=True
                    ).wait_for()
                    page.get_by_role("button", name="Fechar leitor de texto", exact=True).click()
                    # Assunto: na linha do processo e na tela própria, com a fonte aberta.
                    page.get_by_role("button", name="Processos", exact=False).first.click()
                    page.locator(".process-row-subject", has_text="Internet em").wait_for()
                    page.get_by_role("button", name="Assunto", exact=True).click()
                    topic = page.get_by_role("region", name=f"Assunto de {number}")
                    topic.locator(".subject-main", has_text="Internet em").wait_for()
                    evidence = topic.get_by_role("region", name="Documentos que indicam o assunto")
                    evidence.get_by_role("button", name="Informe 5", exact=True).click()
                    page.get_by_role("dialog").locator("mark").first.wait_for()
                    page.get_by_role("button", name="Fechar leitor de texto", exact=True).click()
                    page.get_by_label("Filtrar assuntos").fill("aposentadoria")
                    page.get_by_text("Nenhum processo encontrado", exact=True).wait_for()
                    # Atores: cadastro do SEI e assinatura do texto salvo, com a fonte aberta.
                    page.get_by_role("button", name="Processos", exact=False).first.click()
                    page.get_by_role("button", name="Atores", exact=True).click()
                    assert page.get_by_label("Processo dos atores").input_value() == process["id"]
                    # O processo é o topo; fechado, já indica as partes interessadas.
                    top = page.get_by_role("region", name=f"Atores de {process['number']}")
                    head = top.get_by_role("button", name=process["number"])
                    head.click()
                    top.get_by_role("button", name="OPERADORA ALFA S.A.").wait_for()
                    top.get_by_text("Empresa", exact=True).wait_for()
                    assert top.get_by_text("Joana Prado").count() == 0
                    head.click()
                    parties = page.get_by_role("region", name="Partes interessadas")
                    parties.get_by_text("Interessado no cadastro do SEI", exact=True).wait_for()
                    parties.get_by_text("Empresa", exact=True).wait_for()
                    signers = page.get_by_role("region", name="Responsáveis")
                    signers.get_by_role("button", name="Joana Prado").click()
                    signers.get_by_text("Gerente de Teste", exact=False).first.wait_for()
                    if os.getenv("SCREENSHOT_ATORES"):
                        page.screenshot(path=os.environ["SCREENSHOT_ATORES"])
                    # Correção manual: vale na hora, sobrevive à recarga e pode ser desfeita.
                    signers.get_by_role("button", name="Corrigir", exact=True).click()
                    form = signers.get_by_role("form", name="Corrigir Joana Prado")
                    form.get_by_label("Nome").fill("Joana Prado Lima")
                    form.get_by_label("Papel").select_option("relator")
                    if os.getenv("SCREENSHOT_CORRIGIR"):
                        page.screenshot(path=os.environ["SCREENSHOT_CORRIGIR"])
                    form.get_by_role("button", name="Salvar correção").click()
                    signers.get_by_text("Corrigido por você", exact=True).wait_for()
                    signers.get_by_text("Relator", exact=True).wait_for()
                    signers.get_by_role("button", name="Descartar", exact=True).click()
                    page.get_by_role("button", name="Ver descartados (1)").click()
                    assert signers.count() == 0
                    page.get_by_role("button", name="Restaurar", exact=True).click()
                    signers.get_by_role("button", name="Joana Prado").wait_for()
                    signers.get_by_role("button", name="Juntar com outro").click()
                    joining = signers.get_by_role("form", name="Juntar Joana Prado")
                    joining.get_by_role("combobox").select_option(
                        label="OPERADORA ALFA S.A. (Empresa)"
                    )
                    joining.get_by_role("button", name="Juntar", exact=True).click()
                    signers.wait_for(state="detached")
                    parties.get_by_role("button", name="OPERADORA ALFA").click()
                    parties.get_by_role("button", name="Separar", exact=True).click()
                    signers.get_by_role("button", name="Joana Prado").click()
                    signers.get_by_role("button", name="Informe 5", exact=True).click()
                    page.get_by_role("dialog").locator("mark").first.wait_for()
                    page.get_by_role("button", name="Fechar leitor de texto", exact=True).click()
                    signers.get_by_role("button", name="Pesquisar este nome").click()
                    page.locator(".text-hit mark").first.wait_for()
                    # Pesquisa nos textos: alcança o texto salvo, sem consultar a origem.
                    page.get_by_role("button", name="Pesquisa nos textos", exact=True).click()
                    page.get_by_label("Pesquisar nos textos").fill("preco conectividades")
                    hit = page.locator(".text-hit").first
                    hit.get_by_text("Texto SEI salvo", exact=True).wait_for()
                    hit.locator("mark", has_text="preços").wait_for()
                    assert hit.locator("mark").all_inner_texts() == ["preços", "conectividade"]
                    hit.locator(".text-hit-title").click()
                    reader = page.get_by_role("dialog")
                    reader.get_by_text("2 ocorrências destacadas", exact=True).wait_for()
                    reader.get_by_role("button", name="Voltar à pesquisa", exact=True).click()
                    page.get_by_label("Pesquisar nos textos").fill("conectividade -escolar")
                    page.get_by_text("Nenhum documento encontrado", exact=True).wait_for()
                    page.get_by_role("button", name="Inventário SEI", exact=True).click()
                    page.get_by_label("Processo para consulta SEI").select_option(process["id"])
                    page.get_by_role("button", name="Consultar SEI", exact=True).click()
                    page.get_by_text("Falha na consulta", exact=False).first.wait_for(timeout=15000)
                    assert api(base + "/sei-items")["total"] == 3
                    page.get_by_label("Buscar no inventário SEI").fill("Informe")
                    page.wait_for_function(
                        "document.querySelector('.sei-table tbody')?.rows.length === 1"
                    )
                    # Batch: one pasted results page queues every process of the analysis.
                    (directory / "remote_down").unlink()
                    page.get_by_label("Buscar no inventário SEI").fill("")
                    page.reload()
                    page.get_by_role("button", name="Inventário SEI", exact=True).click()
                    page.get_by_label("Números dos processos para o lote").fill(
                        f"{process['number']}\n{SECOND.replace('.', '').replace('/', '').replace('-', '')}"
                    )
                    with context.expect_page() as popup:
                        page.get_by_role("link", name="Copiar pesquisa e abrir Anatel").click()
                    popup.value.close()
                    query = f"{process['number']} ou {SECOND}"
                    assert page.get_by_label("Pesquisa montada").input_value() == query
                    assert page.evaluate("navigator.clipboard.readText()") == query
                    page.get_by_text("Pesquisa copiada com 2 processos", exact=False).wait_for()
                    page.wait_for_function(
                        "n => [...document.querySelectorAll('option')].some(o => o.text === n)",
                        arg=SECOND,
                    )
                    page.get_by_label("Colar resultados da pesquisa pública").focus()
                    page.evaluate(
                        """markup => {
                            const data = new DataTransfer();
                            data.setData('text/html', markup);
                            data.setData('text/plain', 'resultados');
                            document.activeElement.dispatchEvent(
                                new ClipboardEvent('paste', { clipboardData: data, bubbles: true })
                            );
                        }""",
                        results_page(
                            [
                                (process["number"], "synthetic_process"),
                                (SECOND, "second"),
                                ("53500.999999/2026-99", "other"),
                            ]
                        ),
                    )
                    page.get_by_text("2 processos enviados para consulta", exact=False).wait_for()
                    page.get_by_text("foi ignorado", exact=False).wait_for()
                    page.get_by_text(
                        f"{SECOND} · Inventário atualizado", exact=False
                    ).first.wait_for(timeout=15000)
                    page.get_by_role("button", name="Processos", exact=False).first.click()
                    rows = page.locator(".process-row")
                    page.get_by_text("1 envio", exact=True).wait_for()
                    assert process["number"] in rows.first.inner_text()
                    for order in ("Mais longos", "Mais movimentados"):
                        page.get_by_role("button", name=order).click()
                        assert SECOND in rows.first.inner_text()
                        page.get_by_text("1 processo sem andamentos lidos", exact=False).wait_for()
                        page.get_by_role("button", name="Número", exact=True).click()
                    page.set_viewport_size({"width": 390, "height": 844})
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    assert not errors, errors
                    browser.close()
                print(
                    "Inventário e texto passaram no navegador: verificação, link público, lote colado, restritos, tabela, cache, offline, pesquisa nos textos, ordem dos processos, falha preservando dados, busca e tela móvel."
                )
            except Exception:
                log.flush()
                log.seek(0)
                print(log.read()[-8000:], file=sys.stderr)
                raise
            finally:
                for p in processes:
                    p.terminate()
                for p in processes:
                    p.wait(timeout=10)


if __name__ == "__main__":
    run()
