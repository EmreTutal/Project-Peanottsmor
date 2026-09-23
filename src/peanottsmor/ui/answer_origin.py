"""Where an answer's data came from, and the box that shows it.

Three origins, one colour each, so a reader sees at a glance whether the
numbers rest on the project's own catalog, on the web, or on a file they
uploaded: green for built-in data, blue for the web, orange for uploads.
A small icon sits in the bottom-right corner of the box for each origin
that took part (a document, a wifi mark, an upload arrow), tinted lighter
than the box. When several took part, the box takes the colour of the
most external one (upload over web over built-in) and shows every icon.

Origins are read from what the run recorded, never from the answer text:
`upload://` sources mean an upload, `http(s)` sources mean the web, and a
successful `lakehouse` step in the transcript means built-in data.
"""

from __future__ import annotations

import html
from typing import Literal

Origin = Literal["builtin", "web", "upload"]

#: Box colour per origin: (border/text, background) on the dark theme.
_PALETTE: dict[Origin, tuple[str, str]] = {
    "builtin": ("#3ddc84", "rgba(61, 220, 132, 0.12)"),
    "web": ("#4da3ff", "rgba(77, 163, 255, 0.12)"),
    "upload": ("#ff9f43", "rgba(255, 159, 67, 0.12)"),
}
#: Icon tint: the same hue, lighter.
_ICON_TINT: dict[Origin, str] = {
    "builtin": "#9df2c1",
    "web": "#a6d0ff",
    "upload": "#ffcf9a",
}
_LABEL_TR: dict[Origin, str] = {
    "builtin": "kayıtlı veri",
    "web": "web kaynağı",
    "upload": "yüklenen dosya",
}
#: Most external origin decides the colour.
_PRIORITY: tuple[Origin, ...] = ("upload", "web", "builtin")

_ICON_SVG: dict[Origin, str] = {
    # A sheet with a folded corner and two lines of text.
    "builtin": (
        '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="{tint}" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
        '<path d="M14 3v5h5M9 13h6M9 17h6"/></svg>'
    ),
    # Three arcs and a dot.
    "web": (
        '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="{tint}" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M2 8.5a16 16 0 0 1 20 0M5.5 12a11 11 0 0 1 13 0M9 15.5a6 6 0 0 1 6 0"/>'
        '<circle cx="12" cy="19" r="1" fill="{tint}"/></svg>'
    ),
    # A tray with an arrow rising out of it.
    "upload": (
        '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="{tint}" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2M12 15V4M7 9l5-5 5 5"/></svg>'
    ),
}


def answer_origins(sources: list[str], transcript: list[dict[str, object]]) -> tuple[Origin, ...]:
    """Every origin that took part, in display order (built-in, web, upload)."""

    # Origins come from the steps that ran, not from the answer's source
    # strings: analytics tools cite a series' provenance URL and every
    # uploaded file is listed as a source whether or not it was used, so
    # reading the strings alone lit all three icons on a plain catalog answer.
    found: set[Origin] = set()
    ok = [o for o in transcript if o.get("status") == "ok"]
    actions = {str(o.get("action")) for o in ok}
    if "lakehouse" in actions:
        found.add("builtin")
    if actions & {"web_url", "web_search"}:
        found.add("web")
    uploaded = any(o.get("action") == "upload" for o in transcript)
    used_upload = any(
        o.get("action") != "upload"
        and any(str(s).startswith("upload://") for s in (o.get("sources") or ()))
        for o in ok
    )
    if used_upload or (uploaded and not found):
        found.add("upload")
    if not found:
        found.add("upload" if any(str(s).startswith("upload://") for s in sources) else "builtin")
    return tuple(origin for origin in ("builtin", "web", "upload") if origin in found)


def box_origin(origins: tuple[Origin, ...]) -> Origin:
    for origin in _PRIORITY:
        if origin in origins:
            return origin
    return "builtin"


def answer_box_html(text: str, origins: tuple[Origin, ...]) -> str:
    """The coloured box: escaped text, origin colour, one small icon per origin."""

    primary = box_origin(origins)
    ink, background = _PALETTE[primary]
    icons = "".join(
        f'<span title="{_LABEL_TR[origin]}" style="display:inline-block;margin-left:4px;'
        f'line-height:0">{_ICON_SVG[origin].format(tint=_ICON_TINT[origin])}</span>'
        for origin in origins
    )
    body = html.escape(text).replace("\n", "<br>")
    return (
        f'<div style="position:relative;border:1px solid {ink};background:{background};'
        f'color:{ink};border-radius:8px;padding:14px 16px 22px 16px;margin:4px 0 12px 0;'
        f'font-size:1rem;line-height:1.5">'
        f"{body}"
        f'<div style="position:absolute;right:10px;bottom:6px;line-height:0">{icons}</div>'
        f"</div>"
    )


#: Sentences that describe scope or intermediate material, never the answer
#: itself: the lakehouse "N aylık satır tek tabloda toplandı" line, and a
#: multi-row sql listing.
_SECONDARY_ACTIONS = frozenset({"lakehouse", "upload", "web_url", "web_search", "catalog"})


def split_answer(answer_tr: str, transcript: list[dict[str, object]]) -> tuple[str, str]:
    """(the answer to the question, everything else) from the composed text.

    The composed answer lists every verified sentence in plan order, so the
    row-scope line and a 24-row listing arrive before the one sentence the
    person asked for. The last verified sentence from a computing step
    (sql, compute, describe, an analysis) that is not a row listing is that
    answer; the remaining text -- scope, listings, earlier steps, a stop
    reason -- is shown below it, separately.
    """

    candidates = [
        str(observation.get("verified_answer_tr"))
        for observation in transcript
        if observation.get("status") == "ok"
        and observation.get("verified_answer_tr")
        and observation.get("action") not in _SECONDARY_ACTIONS
        and "satır döndürdü:" not in str(observation.get("verified_answer_tr"))
    ]
    primary = next((text for text in reversed(candidates) if text in answer_tr), None)
    if primary is None:
        return answer_tr, ""
    rest = answer_tr.replace(primary, "", 1)
    rest = "\n".join(line for line in rest.splitlines() if line.strip())
    return primary, rest.strip()
