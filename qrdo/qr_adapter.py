"""Native QR rendering; no knowledge of QRdoBR operations."""
from ctypes import CDLL, POINTER, Structure, c_char_p, c_int, c_ubyte
from threading import Lock
from .domain import need


class QR(Structure):
    _fields_ = [("version", c_int), ("width", c_int), ("data", POINTER(c_ubyte))]


qr_lib = CDLL("libqrencode.so.4")
qr_lib.QRcode_encodeData.argtypes = (c_int, c_char_p, c_int, c_int)
qr_lib.QRcode_encodeData.restype = POINTER(QR)
qr_lib.QRcode_free.argtypes = (POINTER(QR),)
qr_lib.QRcode_free.restype = None
qr_lock = Lock()


def qr_svg(value):
    raw = value.encode("utf-8")
    with qr_lock:
        p = qr_lib.QRcode_encodeData(len(raw), raw, 0, 1)
        need(p, 400, "Não foi possível gerar este QR.")
        try:
            n, data = p.contents.width, p.contents.data
            path = "".join(f"M{x+4},{y+4}h1v1h-1z" for y in range(n) for x in range(n) if data[y*n+x] & 1)
        finally:
            qr_lib.QRcode_free(p)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n+8} {n+8}" '
            f'shape-rendering="crispEdges"><rect width="100%" height="100%" fill="#fff"/>'
            f'<path fill="#102e28" d="{path}"/></svg>').encode()
