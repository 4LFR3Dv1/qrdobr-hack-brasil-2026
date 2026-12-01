"""Chromium end-to-end smoke tests. Optional QRDOBR_RECORD directory records actual clicks."""
from pathlib import Path
import os
import shutil
import time
from playwright.sync_api import sync_playwright, expect

BASE = os.environ.get("QRDOBR_TEST_BASE", "http://127.0.0.1:8077")
REC = os.environ.get("QRDOBR_RECORD")
SHOTS = os.environ.get("QRDOBR_SHOTS")
# Recording captions are added after capture, not injected into the application.
BROWSER = os.environ.get("CHROMIUM") or shutil.which("chromium")
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=BROWSER, headless=True)
    ctx = browser.new_context(viewport={"width":1366,"height":850},
                              **({"record_video_dir":REC,"record_video_size":{"width":1366,"height":850}} if REC else {}))
    page = ctx.new_page()
    started = time.monotonic()
    logs=[]
    page.on("pageerror",lambda e:logs.append(str(e)))
    def mark(label, seconds):
        if REC:
            print(f"{time.monotonic()-started:.3f} {label}", flush=True)
            page.wait_for_timeout(seconds*1000)
    page.goto(BASE)
    expect(page.get_by_role("heading",name="Da leitura do QR ao registro da operação.")).to_be_visible()
    if SHOTS:
        page.screenshot(path=str(Path(SHOTS)/"abertura.png"),full_page=True)
    mark("abertura",5)
    page.get_by_role("button",name="Iniciar demonstração →").click()
    expect(page.get_by_role("heading",name="Painel de operações")).to_be_visible()
    page.get_by_role("button",name="Mostrar QR de entrada").click()
    idx=page.get_by_alt_text("QR Entrada do estacionamento")
    expect(idx).to_have_attribute("src", __import__("re").compile(r"^blob:"))
    mark("qr de entrada",5)
    guest=browser.new_context(viewport={"width":390,"height":844}, is_mobile=True,has_touch=True).new_page()
    entrance=page.get_by_role("link",name="Abrir entrada ↗").get_attribute("href")
    guest.goto(entrance)
    expect(guest.get_by_alt_text("QR do seu ticket")).to_have_attribute("src", __import__("re").compile(r"^blob:"))
    original=guest.get_by_alt_text("QR do seu ticket").get_attribute("data-qr")
    visit=guest.locator(".visit-id").inner_text()
    expect(page.get_by_text("Ticket em branco",exact=True)).to_be_visible()
    expect(page.get_by_role("button",name="Confirmar entrada",exact=True)).to_have_count(0)
    guest.goto(entrance)
    expect(guest.locator(".visit-id")).to_have_text(visit)
    expect(guest.get_by_alt_text("QR do seu ticket")).to_have_attribute("data-qr",original)
    mark("ticket direto no navegador, sem confirmação de entrada",5)
    page.get_by_role("button",name="Substituir ticket").click()
    expect(page.get_by_text("Ticket substituído.",exact=False).first).to_be_visible()
    expect(guest.get_by_alt_text("QR do seu ticket")).not_to_have_attribute("data-qr",original)
    replacement=guest.get_by_alt_text("QR do seu ticket").get_attribute("data-qr")
    assert replacement and original!=replacement
    legacy=guest.context.new_page()
    legacy.goto(original)
    expect(legacy.get_by_text("Credencial substituída.",exact=False)).to_be_visible()
    legacy.close()
    page.get_by_text("Alternativa manual",exact=True).click()
    page.get_by_label("Link ou código da credencial").fill(original)
    page.get_by_role("button",name="Consultar").click()
    expect(page.get_by_role("alert")).to_contain_text("Credencial substituída")
    mark("ticket anterior recusado",5)
    if not page.get_by_role("button",name="Usar última emitida").is_visible():
        page.get_by_text("Alternativa manual",exact=True).click()
    page.get_by_role("button",name="Usar última emitida").click()
    page.get_by_role("button",name="Confirmar saída").click()
    expect(page.get_by_text("Saída confirmada.",exact=True)).to_be_visible()
    expect(guest.get_by_role("heading",name="Saída confirmada")).to_be_visible()
    expect(guest.locator(".visit-id")).to_have_text(visit)
    if SHOTS: guest.screenshot(path=str(Path(SHOTS)/"celular.png"),full_page=True)
    mark("saída confirmada",5)
    page.get_by_role("button",name="Evento gratuito",exact=True).click()
    page.get_by_role("button",name="Emitir credencial de teste").click()
    expect(page.get_by_alt_text("QR Credencial do evento")).to_have_attribute("src",__import__("re").compile(r"^blob:"))
    mark("credencial emitida",5)
    page.get_by_role("button",name="Usar última emitida").click()
    page.get_by_role("button",name="Confirmar check-in",exact=True).click()
    expect(page.get_by_text("Check-in confirmado.",exact=True)).to_be_visible()
    mark("check-in confirmado",5)
    page.get_by_role("button",name="Confirmar check-in",exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("Nenhum segundo check-in")
    expect(page.locator(".history").get_by_text("Check-in confirmado",exact=True)).to_have_count(1)
    if SHOTS: page.screenshot(path=str(Path(SHOTS)/"evento.png"),full_page=True)
    mark("segunda leitura recusada, histórico único",7)
    assert not logs, logs
    assert guest.locator("body").evaluate("(e) => e.scrollWidth === innerWidth")
    ctx.close()
    if REC: print(page.video.path())
    browser.close()
print("Estacionamento, evento, sessão de visitante móvel e histórico: aprovados.")
