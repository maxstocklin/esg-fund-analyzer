

import fitz  # pymupdf
from PIL import Image
import io

def render_page_with_highlight(pdf_path: str, page_num_1based: int, needles: list[str]):
    doc = fitz.open(pdf_path)
    page = doc[page_num_1based - 1]

    # Add highlight annotations for each needle
    found_any = False
    for needle in needles:
        if not needle:
            continue
        # keep it reasonably sized for search robustness
        n = needle.strip()
        if len(n) > 300:
            n = n[:300]

        rects = page.search_for(n)
        if rects:
            found_any = True
            for r in rects[:10]:  # cap to avoid crazy overlays
                page.add_highlight_annot(r)

    # Render page to PNG
    pix = page.get_pixmap(dpi=150)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    doc.close()
    return img, found_any
