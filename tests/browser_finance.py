"""Record the live operator + customer mobile pages and assert the full flow."""
import base64
import json
import os
from pathlib import Path
import re
from io import BytesIO
from time import monotonic
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright, expect
import zxingcpp

base=os.environ.get("QRDOBR_TEST_BASE","http://127.0.0.1:8077")
folder=os.environ.get("QRDOBR_RECORD")
scale=float(os.environ.get("QRDOBR_PACE","1" if folder else "0"))
marks={}
def hold(page,label,seconds):
    marks[label]=round(monotonic()-start,3)
    print(label,marks[label],flush=True)
    if scale: page.wait_for_timeout(seconds*1000*scale)
def read_qr(el):
    expect(el).to_have_attribute("src",re.compile(r"^blob:"))
    code=zxingcpp.read_barcode(Image.open(BytesIO(el.screenshot())))
    assert code, "QR inválido"
    return code.text
def tap(el):
    el.evaluate("""el=>el.scrollIntoView({behavior:'smooth',block:'center'})""")
    if scale: el.page.wait_for_timeout(350)
    if scale:
        el.evaluate("""el=>{
          const b=el.getBoundingClientRect(), m=document.createElement('div');
          Object.assign(m.style,{position:'fixed',zIndex:1000,pointerEvents:'none',border:'3px solid #537f24',
          borderRadius:'50%',width:'26px',height:'26px',left:(b.left+b.width/2-13)+'px',top:(b.top+b.height/2-13)+'px',
          background:'#caff7477'});
          document.body.append(m);
          m.animate([{transform:'scale(.35)'},{opacity:0,transform:'scale(2.5)'}],{duration:520}).onfinish=()=>m.remove();
        }""")
        el.page.wait_for_timeout(110)
    el.tap()

def synthetic_vehicle_photo():
    # Purpose-built fixture: no plate, face, or third-party photograph.
    img=Image.new("RGB",(760,430),"#cad4d8")
    d=ImageDraw.Draw(img)
    d.rectangle((0,260,760,430),fill="#677379")
    d.line((15,373,745,373),fill="#a9b1b3",width=5)
    d.ellipse((87,319,684,378),fill="#465155")
    d.rounded_rectangle((105,216,655,329),radius=38,fill="#f4f4ee",outline="#72818a",width=4)
    d.polygon(((211,222),(274,156),(453,153),(545,222)),fill="#fafaf3",outline="#72818a",width=4)
    d.polygon(((237,216),(287,168),(354,167),(350,217)),fill="#45616f")
    d.polygon(((367,166),(442,164),(514,215),(370,216)),fill="#45616f")
    d.rounded_rectangle((114,244,175,265),radius=7,fill="#f2ba58")
    d.rounded_rectangle((601,243,646,260),radius=7,fill="#bb574c")
    for x in (217,551):
        d.ellipse((x-49,279,x+49,377),fill="#202b30")
        d.ellipse((x-27,301,x+27,355),fill="#b8c2c3")
    d.line((362,220,359,308),fill="#a8b2b3",width=3)
    d.line((376,242,407,242),fill="#718087",width=5)
    b=BytesIO();img.save(b,format="JPEG",quality=85)
    return b.getvalue()

with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM","/tmp/chromium"),headless=True)
    def open_phone(role):
        opts={"viewport":{"width":390,"height":844},"screen":{"width":390,"height":844},"is_mobile":True,"has_touch":True,
              "user_agent":"Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"}
        if folder:
            opts["record_video_dir"]=str(Path(folder)/role)
            opts["record_video_size"]={"width":390,"height":844}
        ctx=browser.new_context(**opts)
        page=ctx.new_page()
        marks[role+"_start"]=round(monotonic()-start,3)
        return page
    start=monotonic()
    op=open_phone("operator")
    guest=open_phone("customer")
    errors=[]
    for page in (op,guest): page.on("pageerror",lambda error: errors.append(str(error)))
    op.add_init_script("""(()=>{
      // Virtual camera: only the optical input is substituted. The app still decodes video pixels.
      navigator.mediaDevices.getUserMedia=async()=>{
        const canvas=document.createElement("canvas");
        canvas.width=640;canvas.height=480;
        const ctx=canvas.getContext("2d");
        let img=null, source=null, animation;
        function draw(t){
          if(window.testCameraFrame && source!==window.testCameraFrame){
            source=window.testCameraFrame;
            const next=new Image();next.onload=()=>{img=next;};next.src=source;
          }
          ctx.fillStyle="#1c3730";ctx.fillRect(0,0,640,480);
          const x=171+Math.sin(t/620)*11,y=-8+Math.cos(t/700)*9;
          ctx.fillStyle="#071610";ctx.beginPath();ctx.roundRect(x,y,298,544,27);ctx.fill();
          ctx.fillStyle="#f2f7eb";ctx.beginPath();ctx.roundRect(x+9,y+18,280,514,21);ctx.fill();
          ctx.fillStyle="#16362b";ctx.font="bold 23px system-ui";ctx.fillText("QRdoBR • Ticket do cliente",x+21,y+115);
          if(img)ctx.drawImage(img,x+37,y+149,224,224);
          else {ctx.font="17px system-ui";ctx.fillText("Aproxime o ticket",x+80,y+250);}
          animation=requestAnimationFrame(draw);
        }
        animation=requestAnimationFrame(draw);
        const stream=canvas.captureStream(25);
        const track=stream.getVideoTracks()[0], stop=track.stop.bind(track);
        track.stop=()=>{cancelAnimationFrame(animation);window.testCameraStopped=true;stop();};
        return stream;
      };
    })()""")
    op.goto(base)
    guest.goto(base)
    tap(op.get_by_role("button",name="Iniciar demonstração →"))
    tap(op.get_by_role("button",name="Mostrar QR de entrada"))
    entrance=read_qr(op.get_by_alt_text("QR Entrada do estacionamento"))
    expect(op.get_by_alt_text("QR Entrada do estacionamento")).to_be_visible()
    hold(op,"qr",2)
    guest.goto(entrance)
    expect(guest.get_by_role("heading",name="Seu ticket está pronto")).to_be_visible()
    visit=guest.locator(".visit-id").inner_text()
    ticket=read_qr(guest.get_by_alt_text("QR do seu ticket"))
    expect(guest.get_by_role("button",name="Solicitar entrada",exact=True)).to_have_count(0)
    hold(guest,"ticket",4)
    fill_ticket=op.get_by_role("button",name="Preencher ticket",exact=True)
    expect(fill_ticket).to_have_count(1,timeout=9000)
    expect(op.get_by_text("Ticket em branco",exact=True)).to_be_visible()
    expect(op.get_by_role("button",name="Confirmar entrada",exact=True)).to_have_count(0)
    assert visit.split()[-1] in op.get_by_text("Ticket em branco",exact=True).locator("..").inner_text()
    fill_ticket.evaluate("el=>el.scrollIntoView({behavior:'smooth',block:'center'})")
    hold(op,"blank",3)
    tap(fill_ticket)
    d=op.get_by_role("dialog")
    expect(d.get_by_role("heading",name=re.compile("Dados do carro"))).to_be_visible()
    hold(op,"vehicle_form",2)
    d.get_by_label("Placa").press_sequentially("ABC1D23",delay=110 if scale else 0)
    d.get_by_label("Modelo").press_sequentially("Hatch compacto",delay=65 if scale else 0)
    d.get_by_label("Cor").press_sequentially("Branco",delay=75 if scale else 0)
    d.get_by_label("Foto do carro").set_input_files({"name":"carro-ficticio.jpg","mimeType":"image/jpeg","buffer":synthetic_vehicle_photo()})
    expect(d.get_by_alt_text("Prévia da foto")).to_be_visible()
    hold(op,"photo",3)
    tap(d.get_by_role("button",name="Salvar dados e foto"))
    photo=guest.get_by_alt_text("Foto do veículo registrada pelo operador")
    expect(photo).to_be_visible()
    assert photo.evaluate("img=>img.complete&&img.naturalWidth>0")
    expect(guest.get_by_text("ABC1D23",exact=True)).to_be_visible()
    assert read_qr(guest.get_by_alt_text("QR do seu ticket"))==ticket
    expect(guest.locator(".visit-id")).to_have_text(visit)
    if scale:
        photo.evaluate("el=>el.scrollIntoView({behavior:'smooth',block:'center'})")
    hold(guest,"vehicle_visible",5)
    guest.goto(entrance)
    assert read_qr(guest.get_by_alt_text("QR do seu ticket"))==ticket
    expect(guest.locator(".visit-id")).to_have_text(visit)
    hold(guest,"rescan",2)
    tap(op.get_by_role("button",name="Ir para a saída"))
    expect(op.get_by_label("Link ou código da credencial")).not_to_be_visible()
    tap(op.get_by_role("button",name="Ler QR do cliente"))
    expect(op.get_by_text("Aguardando o QR do ticket…",exact=True)).to_be_visible()
    # Present the actual customer's QR image to the virtual video camera.
    hold(op,"scan",4)
    image=guest.get_by_alt_text("QR do seu ticket").screenshot()
    data_url="data:image/png;base64,"+base64.b64encode(image).decode()
    # Bind the optical frame through the test harness rather than filling a link.
    with op.expect_request(lambda r:r.url.endswith("/api/operar") and r.post_data_json.get("action")=="quote") as captured:
        op.evaluate("""async encoded=>{
          const payload=Uint8Array.from(atob(encoded.split(",")[1]), c=>c.charCodeAt(0));
          const src=URL.createObjectURL(new Blob([payload],{type:"image/png"}));
          window.testCameraFrame=src;
        }""",data_url)
    assert captured.value.post_data_json["code"]==ticket.split("#")[1]
    expect(op.get_by_text("QR lido. Valor da saída calculado.",exact=True)).to_be_visible()
    expect(op.get_by_role("dialog")).not_to_be_visible()
    assert op.evaluate("window.testCameraStopped===true")
    expect(op.get_by_text("Valor calculado",exact=True)).to_be_visible()
    expect(guest.get_by_text("Valor da saída",exact=True)).to_be_visible()
    expect(guest.get_by_text(re.compile(r"12,00"))).to_be_visible()
    expect(op.locator("#finance-summary").get_by_text(re.compile(r"12,00"))).to_have_count(1)
    hold(op,"quote",4)
    op.get_by_label("Meio usado fora do app").select_option("pix")
    hold(op,"pix",3)
    tap(op.get_by_role("button",name="Registrar recebimento"))
    expect(guest.get_by_role("heading",name="Saída confirmada")).to_be_visible()
    expect(guest.get_by_text("Recebimento confirmado",exact=True)).to_be_visible()
    expect(guest.locator(".visit-id")).to_have_text(visit)
    hold(guest,"receipt",4)
    tap(op.get_by_role("button",name="Ver caixa",exact=True))
    summary=op.locator("#finance-summary")
    expect(summary.get_by_text(re.compile(r"12,00"))).to_be_visible()
    expect(summary.get_by_text("1",exact=True)).to_be_visible()
    expect(summary.get_by_text(re.compile(r"0,00"))).to_be_visible()
    hold(op,"ledger",5)
    assert not errors,errors
    for page in (op,guest): assert page.locator("body").evaluate("e=>e.scrollWidth===innerWidth")
    marks["end"]=round(monotonic()-start,3)
    if folder:
        paths={"operator":str(op.video.path()),"customer":str(guest.video.path())}
        for page in (op,guest): page.context.close()
        (Path(folder)/"timing.json").write_text(json.dumps({**marks,**paths},indent=2))
    browser.close()
print("Duas telas; QR decodificado; visita retomada; cobrança, recebimento externo e caixa verificados.")
