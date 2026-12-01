"""Browser proof with a QR decoded from the displayed image, not an href copy.

Requires playwright, Pillow, and zxing-cpp; optional QRDOBR_SHOTS saves frames.
"""
from io import BytesIO
import os
from pathlib import Path
import re
import shutil

from PIL import Image
from playwright.sync_api import expect, sync_playwright
import zxingcpp

BASE = os.environ.get("QRDOBR_TEST_BASE", "http://127.0.0.1:8077")
SHOTS = os.environ.get("QRDOBR_SHOTS")
if SHOTS:
    Path(SHOTS).mkdir(parents=True, exist_ok=True)

def decode(element):
    expect(element).to_have_attribute("src", re.compile(r"^blob:"))
    result = zxingcpp.read_barcode(Image.open(BytesIO(element.screenshot(scale="device"))))
    assert result is not None, "Rendered QR is unreadable"
    return result.text

def shot(name, page):
    if SHOTS:
        page.screenshot(path=str(Path(SHOTS) / (name + ".png")), animations="disabled")

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or shutil.which("chromium"), headless=True)
    mobile = browser.new_context(viewport={"width":390,"height":780}, is_mobile=True, has_touch=True, device_scale_factor=2)
    guest = mobile.new_page()
    operator = browser.new_page(viewport={"width":1280,"height":950}, device_scale_factor=1)
    errors=[]
    for tab in (guest,operator):
        tab.on("pageerror",lambda error: errors.append(str(error)))
    operator.goto(BASE)
    operator.get_by_role("button",name="Iniciar demonstração →").click()
    operator.get_by_role("button",name="Mostrar QR de entrada").click()
    entrance_qr = operator.get_by_alt_text("QR Entrada do estacionamento")
    entrance = decode(entrance_qr)
    assert entrance.startswith(BASE+"/entrada#")
    operator.evaluate("window.scrollTo(0,0)")
    shot("00-qr",operator)
    guest.goto(entrance)
    expect(guest.get_by_role("heading",name="Seu ticket está pronto")).to_be_visible()
    visit = guest.locator(".visit-id").inner_text()
    shot("01-ticket-automatico",guest)
    second_tab = mobile.new_page()
    second_tab.goto(entrance)
    expect(second_tab.locator(".visit-id")).to_have_text(visit)
    expect(second_tab.get_by_role("heading",name="Seu ticket está pronto")).to_be_visible()
    second_tab.close()
    expect(operator.get_by_text("Ticket em branco",exact=True)).to_be_visible()
    expect(operator.get_by_role("button",name="Confirmar entrada")).to_have_count(0)
    ticket = decode(guest.get_by_alt_text("QR do seu ticket"))
    assert ticket.startswith(BASE+"/credencial#")
    expect(guest.locator(".visit-id")).to_have_text(visit)
    shot("04-ticket",guest)
    guest.goto(entrance)
    expect(guest.locator(".visit-id")).to_have_text(visit)
    assert decode(guest.get_by_alt_text("QR do seu ticket")) == ticket
    shot("05-retomar",guest)

    operator.get_by_text("Alternativa manual",exact=True).click()
    operator.get_by_label("Link ou código da credencial").fill(ticket)
    operator.get_by_role("button",name="Confirmar saída").click()
    expect(guest.get_by_role("heading",name="Saída confirmada")).to_be_visible()
    expect(guest.locator(".visit-id")).to_have_text(visit)
    shot("06-saida",guest)
    assert guest.locator("body").evaluate("(e) => e.scrollWidth === innerWidth")
    assert not errors, errors
    browser.close()

print("QR real decodificado; solicitação, retomada, entrega automática e saída na mesma visita.")
