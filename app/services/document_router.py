# === Document Classification Logic ===
import pdfplumber
from pdf2image import convert_from_path
from enum import Enum
from dataclasses import dataclass
from typing import List, Dict, Any

class DocumentType(Enum):
    NATIVE_DIGITAL = "native_digital"
    SCANNED_IMAGE = "scanned_image"
    MIXED = "mixed"

class ProcessingState(Enum):
    RECEIVED = "received"
    VALIDATING = "validating"
    CLASSIFYING = "classifying"
    NATIVE_DIGITAL = "native_digital"
    SCANNED_IMAGE = "scanned_image"
    MIXED_PDF = "mixed"
    PARSING_TEXT = "parsing_text"
    RASTERIZING = "rasterizing"
    OCR_PROCESSING = "ocr_processing"
    EXTRACTION_COMPLETE = "extraction_complete"
    GST_VALIDATION = "gst_validation"
    VALIDATED = "validated"
    FLAGGED_FOR_REVIEW = "flagged_for_review"
    HUMAN_REVIEW = "human_review"
    INVENTORY_SYNC = "inventory_sync"
    REJECTED = "rejected"
    COMPLETED = "completed"

@dataclass
class PageClassification:
    page_number: int
    has_text_layer: bool
    char_count: int
    has_images: bool
    image_area_ratio: float  # % of page covered by images

@dataclass
class DocumentClassification:
    doc_type: DocumentType
    page_classifications: List[PageClassification]
    total_pages: int
    digital_pages: List[int]
    image_pages: List[int]

CHAR_DENSITY_THRESHOLD = 10  # minimum chars per page to be "digital"
IMAGE_AREA_THRESHOLD = 0.85  # if >85% of page is image, treat as scanned

def classify_document(pdf_path: str) -> DocumentClassification:
    """
    Classifies each page of a PDF as digital-text or scanned-image.
    """
    page_classifications = []
    digital_pages = []
    image_pages = []

    with pdfplumber.open(pdf_path) as pdf:
        for i, page in enumerate(pdf.pages):
            chars = page.chars
            char_count = len(chars)

            page_area = page.width * page.height
            image_area = 0
            if page.images:
                for img in page.images:
                    img_w = abs(img.get("x1", 0) - img.get("x0", 0))
                    img_h = abs(img.get("top", 0) - img.get("bottom", 0))
                    image_area += img_w * img_h
            image_area_ratio = image_area / page_area if page_area > 0 else 0

            has_text = char_count >= CHAR_DENSITY_THRESHOLD
            has_dominant_image = image_area_ratio >= IMAGE_AREA_THRESHOLD

            is_digital = has_text and not has_dominant_image

            pc = PageClassification(
                page_number=i + 1,
                has_text_layer=has_text,
                char_count=char_count,
                has_images=bool(page.images),
                image_area_ratio=round(image_area_ratio, 4),
            )
            page_classifications.append(pc)

            if is_digital:
                digital_pages.append(i + 1)
            else:
                image_pages.append(i + 1)

    total = len(page_classifications)
    if len(digital_pages) == total:
        doc_type = DocumentType.NATIVE_DIGITAL
    elif len(image_pages) == total:
        doc_type = DocumentType.SCANNED_IMAGE
    else:
        doc_type = DocumentType.MIXED

    return DocumentClassification(
        doc_type=doc_type,
        page_classifications=page_classifications,
        total_pages=total,
        digital_pages=digital_pages,
        image_pages=image_pages,
    )

def rasterize_pages(pdf_path: str, page_numbers: List[int], dpi: int = 300) -> List[Any]:
    """
    Convert specific PDF pages to high-resolution PIL images for OCR.
    Falls back gracefully to pdfplumber image rendering if poppler/pdf2image is missing.
    """
    results = []
    try:
        from pdf2image import convert_from_path
        for pg in page_numbers:
            imgs = convert_from_path(
                pdf_path,
                dpi=dpi,
                first_page=pg,
                last_page=pg,
                fmt="png",
            )
            if imgs:
                results.append(imgs[0])
    except Exception as exc:
        logger.warning(f"pdf2image failed ({exc}); using pdfplumber image rendering fallback.")
        try:
            import pdfplumber
            with pdfplumber.open(pdf_path) as pdf:
                for pg in page_numbers:
                    if 1 <= pg <= len(pdf.pages):
                        page_img = pdf.pages[pg - 1].to_image(resolution=dpi).original
                        results.append(page_img)
        except Exception as fallback_exc:
            logger.error(f"pdfplumber image rendering also failed: {fallback_exc}")
            raise RuntimeError(f"Unable to rasterize PDF pages: {exc} | fallback: {fallback_exc}") from fallback_exc

    return results

def extract_native_text(pdf_path: str, page_numbers: List[int]) -> List[Dict[str, Any]]:
    """
    Direct text + table extraction from native digital pages using pdfplumber.
    """
    results = []
    with pdfplumber.open(pdf_path) as pdf:
        for pg_num in page_numbers:
            page = pdf.pages[pg_num - 1]

            text = page.extract_text(
                layout=True,
                x_density=7.25,
                y_density=13,
            )

            table_settings = {
                "vertical_strategy": "text",
                "horizontal_strategy": "text",
                "min_words_vertical": 2,
                "min_words_horizontal": 1,
                "snap_tolerance": 5,
                "join_tolerance": 5,
                "edge_min_length": 20,
                "text_tolerance": 3,
            }
            tables = page.extract_tables(table_settings)

            words = page.extract_words(
                keep_blank_chars=True,
                use_text_flow=True,
                extra_attrs=["fontname", "size"],
            )

            results.append({
                "page_number": pg_num,
                "text": text,
                "tables": tables,
                "words": words,
                "page_width": float(page.width),
                "page_height": float(page.height),
            })
    return results
