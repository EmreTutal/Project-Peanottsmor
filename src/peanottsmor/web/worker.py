"""Internal parser worker. It has no credentials and denies socket creation."""

from __future__ import annotations

import base64
import json
import socket
import sys

from .errors import WebError


def _network_denied(*args: object, **kwargs: object) -> None:
    del args, kwargs
    raise RuntimeError("parser workers cannot open network sockets")


def main() -> int:
    socket.socket = _network_denied  # type: ignore[assignment]
    try:
        request = json.load(sys.stdin)
        content = base64.b64decode(request["content"], validate=True)
        if request.get("operation", "parse") == "render_pdf_pages":
            try:
                import pymupdf  # type: ignore[import-not-found]
            except ImportError as exc:
                raise WebError("parser_unavailable", "PDF görüntüleyicisi kurulu değil") from exc
            document = pymupdf.open(stream=content, filetype="pdf")
            try:
                images = []
                for page_number in request["page_numbers"]:
                    if not 1 <= int(page_number) <= document.page_count:
                        raise WebError("arguments_invalid", "PDF OCR sayfası dosyada yok")
                    page = document.load_page(int(page_number) - 1)
                    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
                    images.append(
                        {
                            "page": int(page_number),
                            "content": base64.b64encode(pixmap.tobytes("png")).decode("ascii"),
                        }
                    )
            finally:
                document.close()
            json.dump({"ok": True, "images": images}, sys.stdout)
        else:
            from .parsers import ParserRegistry

            document = ParserRegistry().parse(
                content,
                media_type=str(request["media_type"]),
                source_url=str(request["source_url"]),
            )
            json.dump({"ok": True, "document": document.to_dict()}, sys.stdout)
        return 0
    except WebError as exc:
        json.dump(
            {"ok": False, "error_code": exc.error_code, "message": str(exc)},
            sys.stdout,
        )
        return 0
    except Exception:
        json.dump(
            {"ok": False, "error_code": "parser_failed", "message": "Belge ayrıştırılamadı"},
            sys.stdout,
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
