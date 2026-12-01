"""A response lost after commit must not issue a second event credential."""
import os
import shutil
from playwright.sync_api import sync_playwright, expect

base = os.environ.get("QRDOBR_TEST_BASE", "http://127.0.0.1:8077")
chrome = os.environ.get("CHROMIUM") or shutil.which("chromium")
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=chrome, headless=True)
    page = browser.new_page()
    page.goto(base)
    page.get_by_role("button",name="Iniciar demonstração →").click()
    page.get_by_role("button",name="Evento gratuito",exact=True).click()
    target = "**/api/registrar"
    seen = []
    def drop_after_commit(route):
        seen.append(route.request.header_value("Idempotency-Key"))
        response = route.fetch()
        assert response.status == 201
        route.abort()
    page.route(target,drop_after_commit,times=1)
    page.get_by_role("button",name="Emitir credencial de teste").click()
    expect(page.get_by_role("alert")).to_contain_text("Não foi possível confirmar")
    page.reload()
    page.get_by_role("button",name="Evento gratuito",exact=True).click()
    def watch(req):
        if req.url.endswith("/api/registrar"):
            seen.append(req.header_value("Idempotency-Key"))
    page.on("request",watch)
    page.get_by_role("button",name="Emitir credencial de teste").click()
    expect(page.get_by_role("link",name="Abrir credencial ↗")).to_be_visible()
    expect(page.locator(".history").get_by_text("Credencial emitida",exact=True)).to_have_count(1)
    assert len(seen)==2 and seen[0] and seen[0]==seen[1], seen
    browser.close()
print("Resposta perdida e recarregamento: mesma chave, uma emissão, credencial recuperada.")
