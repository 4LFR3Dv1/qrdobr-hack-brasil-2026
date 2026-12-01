"""Application service. Authorization, commands, receipts, and read models."""
from base64 import b64decode, urlsafe_b64encode
from binascii import Error as DecodeError
from datetime import datetime, timezone
from hashlib import sha256
import hmac
import json
import re
from secrets import token_urlsafe
import time
import uuid

from .domain import Action, Kind, POLICIES, Rejected, State, decide, need

TTL = 24 * 3600
TOKEN = re.compile(r"[A-Za-z0-9_-]{24,80}\Z")
NONCE = re.compile(r"[A-Za-z0-9_-]{16,96}\Z")


def safe_token(value):
    return isinstance(value, str) and TOKEN.fullmatch(value)


def digest(value):
    return sha256(value.encode()).hexdigest()


def at(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds")


def kind_of(value):
    try:
        return Kind(value)
    except (ValueError, TypeError):
        raise Rejected(400, "Escolha uma operação válida.", "invalid_kind") from None


def credentials_public(row):
    return {"id": row["id"], "state": row["state"], "kind": row["kind"], "revision": row["revision"]}


class QRdoBR:
    def __init__(self, store, guest_secret, clock=time.time, demo_tariff=1200):
        self.store, self.guest_secret, self.clock = store, guest_secret, clock
        need(type(demo_tariff) is int and 0 < demo_tariff <= 100000, 400, "Tarifa de demonstração inválida.")
        self.demo_tariff = demo_tariff

    def health(self):
        with self.store.unit() as unit:
            unit.ping()

    def operator(self, unit, key, now):
        ws = unit.workspace(digest(key), now)
        need(ws, 401, "Abra uma sessão de demo para usar o painel.", "session_required")
        return ws

    def start_demo(self, key):
        now = int(self.clock())
        with self.store.unit(write=True) as unit:
            session = unit.workspace(digest(key), now)
            if session:
                return unit.dashboard(session["id"]), 200, None
            ws, new_key = uuid.uuid4().hex, token_urlsafe(32)
            contexts = {kind: token_urlsafe(18) for kind in Kind}
            need(unit.open_workspace(ws, digest(new_key), now+TTL, now, contexts, 500),
                 429, "Capacidade da demo atingida.", "capacity")
            return unit.dashboard(ws), 201, new_key

    def dashboard(self, key):
        with self.store.unit() as unit:
            return unit.dashboard(self.operator(unit, key, int(self.clock()))["id"])

    def authorize_credential(self, unit, key, now, ws=None, kind=None):
        need(safe_token(key), 400, "Cole um link ou código de credencial válido.", "invalid_credential")
        o = unit.credential_operation(digest(key))
        need(o and (not ws or o["ws"] == ws), 404, "Credencial não encontrada nesta sessão.", "credential_not_found")
        need(not kind or o["kind"] == kind, 409, "Credencial de outro tipo de operação.", "wrong_context")
        need(not o["revoked"], 410, "Credencial substituída. Use a credencial nova.", "credential_replaced")
        need(o["expires"] > now and o["session_expires"] > now, 410, "Credencial expirada.", "credential_expired")
        return o

    def get_credential(self, key):
        with self.store.unit() as unit:
            return credentials_public(self.authorize_credential(unit, key, int(self.clock())))

    def inspect(self, key, raw_kind, code):
        now = int(self.clock())
        kind = kind_of(raw_kind)
        with self.store.unit() as unit:
            w = self.operator(unit, key, now)
            return credentials_public(self.authorize_credential(unit, code, now, w["id"], kind))

    @staticmethod
    def parking_context(unit, slug, now):
        need(safe_token(slug), 400, "Link de entrada inválido.", "invalid_context")
        context = unit.parking_context(slug, now)
        need(context, 404, "Este link de estacionamento não está disponível.", "context_not_found")
        return context

    def guest_ticket(self, oid, revision):
        message = f"qrdobr/mobile-ticket/v1/{oid}/{revision}".encode()
        return urlsafe_b64encode(hmac.digest(self.guest_secret, message, "sha256")).decode().rstrip("=")

    def guest_status(self, slug, guest_key):
        now = int(self.clock())
        with self.store.unit() as unit:
            self.parking_context(unit, slug, now)
            row = unit.guest_visit(slug, digest(guest_key)) if guest_key else None
            if not row:
                return {"visit": None}
            visit = credentials_public(row)
            vehicle = unit.vehicle(row["id"])
            if vehicle: visit["vehicle"] = vehicle
            finance = unit.finance(row["id"])
            if finance: visit["finance"] = finance
            if row["state"] == State.ACTIVE and row["guest_revision"] and row["expires"] > now:
                visit["code"] = self.guest_ticket(row["id"], row["guest_revision"])
            return {"visit": visit}

    def command(self, route, payload, key, nonce, guest_key=""):
        if nonce is not None:
            need(isinstance(nonce,str) and NONCE.fullmatch(nonce), 400, "Identificador de comando inválido.", "invalid_command_key")
        now = int(self.clock())
        with self.store.unit(write=True) as unit:
            if route in ("/api/pedir","/api/entrar"):
                slug = payload.get("context")
                context = self.parking_context(unit, slug, now)
                need(guest_key, 401, "Abra novamente o link de entrada neste navegador.", "guest_required")
                browser_hash = digest(guest_key)
                scope = f"visitor:{slug}:{browser_hash}"
                ws = context["ws"]
            else:
                ws = self.operator(unit, key, now)["id"]
                scope = "operator"
            canonical = json.dumps([route, payload], ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
            fp = digest(canonical)
            issued_code = (urlsafe_b64encode(hmac.digest(key.encode(), f"qrdobr/credential/v1/{ws}/{nonce}/{fp}".encode(), "sha256")).decode().rstrip("=") if nonce and key else None)
            if nonce:
                receipt = unit.receipt(ws, scope, nonce)
                if receipt:
                    need(hmac.compare_digest(receipt["fingerprint"], fp), 409,
                         "Este identificador já pertence a outro comando.", "command_key_conflict")
                    result = json.loads(receipt["response"])
                    if result.pop("_guest_issued", False):
                        result["code"] = self.guest_ticket(result["id"], result["revision"])
                    elif result.pop("_issued", False):
                        result["code"] = issued_code
                    return result, receipt["status"], True
            guest_issued = False
            if route == "/api/entrar":
                prior = unit.guest_visit(slug, browser_hash)
                if prior and prior["state"] == State.ACTIVE:
                    result, status = credentials_public(prior), 200
                else:
                    if prior and prior["state"] == State.REQUESTED:
                        oid, revision = prior["id"],prior["revision"] + 1
                        need(unit.transition(oid,prior["revision"],State.ACTIVE),409,"A visita mudou.")
                        status=200
                    else:
                        need(unit.operations_count(slug)<60,429,"Limite de registros desta demo atingido.","record_limit")
                        oid, revision, status=uuid.uuid4().hex,1,201
                        unit.insert_operation(oid,slug,State.ACTIVE,at(now))
                        unit.bind_guest(slug,browser_hash,oid)
                    self.issue(unit,oid,now,self.guest_ticket(oid,revision),guest_revision=revision)
                    unit.append(oid,"Ticket retirado no QR fixo","Visitante",at(now),revision)
                    result={"id":oid,"kind":Kind.PARKING,"state":State.ACTIVE,"revision":revision}
            elif route == "/api/pedir":
                prior = unit.guest_visit(slug, browser_hash)
                if prior and prior["state"] in (State.REQUESTED, State.ACTIVE):
                    result, status = dict(prior), 200
                else:
                    result, status = self.register(unit, Kind.PARKING, slug, now, "Visitante", None), 201
                    unit.bind_guest(slug, browser_hash, result["id"])
                result = {k: result[k] for k in ("id", "state", "revision")}
            elif route == "/api/registrar":
                kind = kind_of(payload.get("kind"))
                result = self.register(unit, kind, unit.context(ws, kind)["slug"], now, "Operador", issued_code)
                status = 201
            elif payload.get("action") == "vehicle":
                result, status = self.save_vehicle(unit,ws,payload,now), 200
            elif payload.get("action") in ("quote", "pay"):
                result, status = self.parking_finance(unit, ws, payload, now), 200
            else:
                result, guest_issued = self.transition(unit, ws, payload, now, issued_code)
                status = 200
            if nonce:
                sealed = dict(result)
                if sealed.get("code"):
                    sealed.pop("code")
                    sealed["_guest_issued" if guest_issued else "_issued"] = True
                unit.record_receipt(ws, scope, nonce, fp, sealed, status)
            return result, status, False

    @staticmethod
    def issue(unit, oid, now, code, replace=False, guest_revision=None):
        code = code or token_urlsafe(24)
        unit.put_credential(digest(code), oid, now + TTL, replace, guest_revision)
        return code

    def register(self, unit, kind, context, now, actor, code):
        need(unit.operations_count(context) < 60, 429, "Limite de registros desta demo atingido.", "record_limit")
        effect = POLICIES[kind].initial
        oid = uuid.uuid4().hex
        unit.insert_operation(oid, context, effect.next_state, at(now))
        new_code = self.issue(unit, oid, now, code) if effect.ticket == "issue" else None
        unit.append(oid, effect.event, actor, at(now), 1)
        return {"id":oid, "kind":kind, "state":effect.next_state, "revision":1, "code":new_code}

    def save_vehicle(self, unit, ws, payload, now):
        oid=payload.get("id")
        need(isinstance(oid,str) and re.fullmatch("[a-f0-9]{32}",oid),400,"Ticket inválido.")
        row=unit.operation(ws,Kind.PARKING,oid)
        need(row,404,"Ticket não encontrado neste estacionamento.")
        need(row["state"]==State.ACTIVE,409,"A visita não está ativa.")
        revision=payload.get("expected_revision")
        need(type(revision) is int and revision==row["revision"],409,"O ticket mudou. Atualize e tente de novo.","stale_revision")
        plate,model,color=(payload.get(k) for k in ("plate","model","color"))
        need(isinstance(plate,str) and len(plate)<=12,400,"Informe a placa.")
        plate=plate.strip().upper().replace("-","")
        need(re.fullmatch(r"[A-Z]{3}[0-9][A-Z0-9][0-9]{2}",plate),400,"Informe uma placa brasileira válida.")
        need(all(isinstance(v,str) and 1<=len(v.strip())<=50 and v.isprintable() for v in (model,color)),400,"Informe o modelo e a cor.")
        photo=payload.get("photo")
        if not photo:
            previous=unit.vehicle(oid)
            photo=previous["photo"] if previous else None
        need(isinstance(photo,str) and 10<len(photo)<=180000,400,"Adicione uma foto de até 130 KB.")
        try:
            data=b64decode(photo,validate=True)
        except (DecodeError,ValueError):
            raise Rejected(400,"Foto inválida.") from None
        need(data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"),400,"Use uma foto JPEG.")
        need(unit.transition(oid,revision,State.ACTIVE),409,"A visita mudou.")
        unit.record_vehicle(oid,plate,model.strip(),color.strip(),photo,at(now))
        unit.append(oid,"Veículo e foto registrados","Operador",at(now),revision+1)
        return {"id":oid,"kind":Kind.PARKING,"state":State.ACTIVE,"revision":revision+1,
                "message":"Dados e foto do carro registrados."}

    def parking_finance(self, unit, ws, payload, now):
        need(payload.get("kind") == Kind.PARKING, 400, "O financeiro é exclusivo do estacionamento.")
        o = self.authorize_credential(unit, payload.get("code"), now, ws, Kind.PARKING)
        finance = unit.finance(o["id"])
        if payload["action"] == "quote" and finance and not finance["paid_at"]:
            return {**credentials_public(o), "finance":finance, "message":"Valor já calculado."}
        need(o["state"] == State.ACTIVE, 409, "A visita não está ativa.", "invalid_transition")
        stamped = at(now)
        oid, revision = o["id"], o["revision"]
        if payload["action"] == "quote":
            unit.create_quote(oid, self.demo_tariff, stamped)
            next_state, event = State.ACTIVE, "Valor da saída calculado"
        else:
            need(finance and not finance["paid_at"], 409, "Calcule o valor da saída antes de confirmar.", "quote_required")
            method, cents = payload.get("method"), payload.get("cents")
            need(method in ("pix", "cartao", "dinheiro"), 400, "Selecione um meio de pagamento.", "invalid_method")
            need(type(cents) is int and cents == finance["cents"], 409, "O valor mudou. Confira o total antes de confirmar.", "amount_mismatch")
            need(unit.confirm_payment(oid, method, stamped, "QR-"+oid.upper()), 409,
                 "Recebimento já confirmado.", "payment_already_confirmed")
            next_state, event = State.CLOSED, "Recebimento registrado · saída confirmada"
        need(unit.transition(oid, revision, next_state), 409, "A visita mudou.", "stale_revision")
        unit.append(oid,event,"Operador",stamped,revision+1)
        return {**credentials_public(o), "state":next_state,"revision":revision+1,
                "finance":unit.finance(oid),"message":event+"."}

    def transition(self, unit, ws, payload, now, issued_code):
        kind = kind_of(payload.get("kind"))
        try:
            action = Action(payload.get("action"))
        except (ValueError, TypeError):
            raise Rejected(400, "Ação desconhecida.", "invalid_action") from None
        if action in (Action.CLOSE, Action.CHECKIN):
            o = self.authorize_credential(unit, payload.get("code"), now, ws, kind)
        else:
            oid = payload.get("id")
            need(isinstance(oid, str) and re.fullmatch("[a-f0-9]{32}", oid), 400, "Registro inválido.", "invalid_operation")
            o = unit.operation(ws, kind, oid)
            need(o, 404, "Registro não encontrado nesta sessão.", "operation_not_found")
        if "expected_revision" in payload:
            revision = payload["expected_revision"]
            need(type(revision) is int and revision >= 1, 400, "Revisão inválida.", "invalid_revision")
            need(revision == o["revision"], 409, "O registro mudou. Atualize o painel e confira o estado.", "stale_revision")
        if action == Action.CLOSE:
            need(not unit.finance(o["id"]), 409, "Registre o recebimento para encerrar esta visita.", "payment_required")
        effect = decide(kind, State(o["state"]), action)
        need(unit.transition(o["id"], o["revision"], effect.next_state),
             409, "O registro mudou. Atualize o painel e confira o estado.", "stale_revision")
        guest_revision = None
        code = None
        if effect.ticket != "none":
            if kind == Kind.PARKING and unit.is_guest_visit(o["id"]):
                guest_revision = o["revision"] + 1
                issued_code = self.guest_ticket(o["id"], guest_revision)
            code = self.issue(unit, o["id"], now, issued_code, effect.ticket == "replace", guest_revision)
        unit.append(o["id"], effect.event, "Operador", at(now), o["revision"]+1)
        message = "Ticket substituído. A sessão e o histórico foram preservados." if action == Action.REPLACE else effect.event + "."
        return {**credentials_public(o), "state":effect.next_state, "revision":o["revision"]+1,"code":code,"message":message}, guest_revision is not None
