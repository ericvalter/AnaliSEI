"""End-to-end pilot check against an isolated application and a synthetic PDF.

Run from backend: python tests/browser_smoke.py
Requires requirements-browser.txt and `python -m playwright install chromium`.
An existing Chromium binary can be selected with BROWSER_EXECUTABLE.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright
from reportlab.pdfgen.canvas import Canvas

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent


def run():
    assert (ROOT / "frontend/dist/index.html").exists(), "Execute npm run build no frontend."
    with tempfile.TemporaryDirectory(prefix="analisei-browser-") as temporary:
        directory = Path(temporary)
        original = directory / "processo_teste.pdf"
        pdf = Canvas(str(original), pagesize=(595, 842))
        for title, body, number in [
            (
                "Informe técnico",
                "Pesquisa de preços de conectividade escolar.",
                "16422280",
            ),
            (
                "Decisão",
                "Aprovação da pesquisa e prosseguimento da contratação.",
                "16422281",
            ),
        ]:
            pdf.setFont("Helvetica-Bold", 20)
            pdf.drawString(55, 775, title)
            pdf.setFont("Helvetica", 12)
            pdf.drawString(55, 730, body)
            pdf.drawString(
                55,
                700,
                "A comparação considera as propostas recebidas de três fornecedores.",
            )
            pdf.setFont("Helvetica", 9)
            pdf.drawString(55, 40, f"{title} ({number}) SEI 53500.000001/2026-10 / pg. 1")
            pdf.showPage()
        pdf.save()
        port = os.getenv("TEST_WEB_PORT", "8100")
        origin = f"http://127.0.0.1:{port}"
        env = {
            **os.environ,
            "TASK_MODE": "local",
            "WEB_DIR": str(ROOT / "frontend/dist"),
            "DATA_DIR": str(directory / "files"),
            "DATABASE_URL": f"sqlite:///{directory / 'test.db'}",
        }
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=BACKEND,
            env=env,
            check=True,
        )
        with open(directory / "server.log", "w+") as log:
            server = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    port,
                ],
                cwd=BACKEND,
                env=env,
                stdout=log,
                stderr=log,
            )
            worker = subprocess.Popen(
                [sys.executable, "-m", "app.worker"],
                cwd=BACKEND,
                env=env,
                stdout=log,
                stderr=log,
            )
            try:
                for _ in range(100):
                    try:
                        urllib.request.urlopen(origin + "/api/v1/health", timeout=0.2).close()
                        break
                    except OSError:
                        time.sleep(0.1)
                else:
                    raise RuntimeError("Servidor de teste indisponível.")
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(
                        executable_path=os.getenv("BROWSER_EXECUTABLE") or None,
                        args=json.loads(os.getenv("BROWSER_ARGS", "[]")),
                        headless=True,
                    )
                    page = browser.new_page(viewport={"width": 1440, "height": 1000})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))

                    def screenshot(name):
                        destination = os.getenv("TEST_SCREENSHOT_DIR")
                        if destination:
                            Path(destination).mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(Path(destination) / name), full_page=True)

                    page.goto(origin)
                    page.get_by_role("button", name="Criar primeira análise").click()
                    page.get_by_role("textbox", name="Nome da análise").fill(
                        "Conectividade escolar"
                    )
                    page.get_by_role("textbox", name="Objetivo").fill(
                        "Examinar a pesquisa de preços e as decisões."
                    )
                    page.get_by_role("button", name="Criar análise", exact=True).click()
                    page.get_by_role("button", name=re.compile("^Processos")).first.click()
                    page.get_by_role("button", name="Adicionar processo", exact=True).click()
                    page.get_by_role("textbox", name="Número do processo").fill(
                        "53500.000001/2026-10"
                    )
                    page.get_by_role("textbox", name="Objeto").fill(
                        "Contratação de conectividade escolar"
                    )
                    page.get_by_role("dialog").get_by_role(
                        "button", name="Cadastrar processo", exact=True
                    ).click()
                    page.get_by_role("button", name=re.compile("^Documentos")).first.click()
                    page.get_by_role("button", name="Importar PDFs", exact=True).click()
                    page.get_by_label("Vincular ao processo").select_option(
                        label="53500.000001/2026-10 · Anatel"
                    )
                    page.get_by_label("Selecionar arquivos PDF").set_input_files(str(original))
                    page.get_by_role("button", name="Importar 1 PDF", exact=True).click()
                    page.get_by_role("button", name="Concluir", exact=True).click()
                    page.get_by_text("Leitura concluída", exact=True).first.wait_for(timeout=15000)
                    page.get_by_label("Buscar documentos").fill("aprovação")
                    page.get_by_text("Aprovação da pesquisa", exact=False).wait_for()
                    screenshot("catalogo_busca.png")
                    page.get_by_role("button", name="Abrir processo_teste.pdf", exact=True).click()
                    assert page.get_by_label("Página do PDF", exact=True).input_value() == "2"
                    page.wait_for_function("document.querySelector('canvas')?.width > 0")
                    page.get_by_label("Observação sobre a página", exact=True).fill(
                        "Conferir os fundamentos da decisão."
                    )
                    page.get_by_role("button", name="Salvar observação", exact=True).click()
                    page.get_by_text("Conferir os fundamentos", exact=False).wait_for()
                    page.get_by_role("button", name="Separar documentos", exact=True).click()
                    page.get_by_role(
                        "button", name="Usar sugestão dos rodapés", exact=False
                    ).click()
                    assert page.get_by_role("group").count() == 2
                    page.get_by_role("button", name="Salvar separação", exact=True).click()
                    page.get_by_role("dialog").wait_for(state="hidden")
                    page.get_by_role("tab", name="Texto", exact=True).click()
                    page.get_by_text("Aprovação da pesquisa", exact=False).wait_for()
                    screenshot("leitor.png")
                    page.get_by_role("button", name="Voltar ao catálogo").click()
                    page.get_by_label("Buscar documentos").fill("")
                    page.get_by_role("button", name="Abrir Decisão", exact=True).wait_for()
                    screenshot("catalogo.png")
                    page.reload()
                    page.get_by_role("button", name="Abrir Decisão", exact=True).wait_for()
                    page.set_viewport_size({"width": 390, "height": 844})
                    screenshot("mobile.png")
                    overflow = page.evaluate(
                        "({width:innerWidth,scroll:document.documentElement.scrollWidth,elements:[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1).map(e=>({tag:e.tagName,class:e.className,right:e.getBoundingClientRect().right})).slice(0,15)})"
                    )
                    assert overflow["scroll"] <= overflow["width"], overflow
                    page.set_viewport_size({"width": 1440, "height": 1000})
                    page.get_by_role("button", name="Importar PDFs", exact=True).click()
                    page.get_by_label("Selecionar arquivos PDF").set_input_files(str(original))
                    page.get_by_role("button", name="Importar 1 PDF", exact=True).click()
                    delete_old = page.get_by_role("button", name="Excluir PDF antigo", exact=True)
                    delete_old.wait_for()
                    page.once("dialog", lambda dialog: dialog.dismiss())
                    delete_old.click()
                    assert delete_old.is_visible()
                    page.once("dialog", lambda dialog: dialog.accept())
                    delete_old.click()
                    page.get_by_text("PDF antigo excluído.", exact=False).wait_for()
                    page.get_by_label("Selecionar arquivos PDF").set_input_files(str(original))
                    page.get_by_role("button", name="Importar 1 PDF", exact=True).click()
                    page.get_by_text("Recebido. Acompanhe a leitura", exact=False).wait_for()
                    page.get_by_role("button", name="Concluir", exact=True).click()
                    page.get_by_text("Leitura concluída", exact=True).first.wait_for(timeout=15000)
                    page.get_by_role(
                        "button", name=re.compile("Importações e cobertura")
                    ).first.click()
                    page.once("dialog", lambda dialog: dialog.accept())
                    page.get_by_role("button", name="Excluir PDF", exact=True).click()
                    page.get_by_text("Nenhuma importação ainda", exact=True).wait_for()
                    page.reload()
                    page.get_by_role("button", name=re.compile("^Documentos")).first.click()
                    page.get_by_text("Importar primeiros PDFs", exact=True).wait_for()
                    assert not errors, errors
                    browser.close()
                    print(
                        "Fluxo completo passou: análise, processo, importação, busca, página 2, observação, separação, recarga, tela móvel, confirmação de exclusão, reimportação e exclusão pela cobertura."
                    )
            except Exception:
                log.flush()
                log.seek(0)
                print(log.read()[-6000:], file=sys.stderr)
                raise
            finally:
                server.terminate()
                worker.terminate()
                server.wait(timeout=10)
                worker.wait(timeout=10)


if __name__ == "__main__":
    run()
