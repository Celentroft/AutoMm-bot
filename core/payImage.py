import io

import segno
from PIL import Image

TEMPLATE = "assets/step-pay.png"
SLOT = (934, 34, 232)       # x, y and side of the white square of the template


def pay_image(uri: str) -> io.BytesIO:
    """The payment banner with its QR code."""
    left, top, side = SLOT
    code = segno.make(uri, error="m", micro=False)
    scale = max(1, side // code.symbol_size(border=2)[0])
    buffer = io.BytesIO()
    code.save(buffer, kind="png", scale=scale, border=2, dark="#0c1210", light="#ffffff")
    qr = Image.open(buffer).convert("RGB")
    with Image.open(TEMPLATE) as template:
        banner = template.convert("RGB")
    banner.paste(qr, (left + (side - qr.width) // 2, top + (side - qr.height) // 2))
    result = io.BytesIO()
    banner.save(result, "PNG", optimize=True)
    result.seek(0)
    return result
