import io
import logging
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageFont

from agent.context import NOT_EVIDENCE, Context, host_of, quote_found
from config import settings
from models import Reason, Signal, Source, Verdict
from services.claude import prompt
from services.wayback import playable

ARCHIVABLE = {"page", "search"}
PROBLEM_FLAGS = {"red", "yellow"}
FLAG_COLOURS = {"red": (200, 55, 45), "yellow": (176, 125, 18), "green": (47, 122, 82)}
QUOTE_PAD = 8
QUOTE_MAX_SHARE = 0.6
LABEL_SIZE = 18
LABEL_LINE = 24
LABEL_WIDTH = 720
LABEL_LINES = 3
LABEL_INSET = 10
LABEL_MARGIN = 12
logger = logging.getLogger(__name__)


def source_holds(ctx: Context, signal: Signal, source: Source) -> bool:
    if host_of(source.url).endswith(NOT_EVIDENCE):
        return False
    if source.kind == "archive":
        return source.url.startswith("https://web.archive.org/web/")
    if source.quote:
        return quote_found(source.quote, ctx.store.get(source.url))
    return source.kind == "page" and signal.finding_id is not None


def archived(ctx: Context, source: Source, save: bool) -> Source:
    if source.kind == "archive":
        return source.model_copy(update={"archived_url": source.url})
    if source.kind not in ARCHIVABLE:
        return source
    snapshot = ctx.wayback.available(source.url) or (ctx.wayback.save(source.url) if save else None)
    return source.model_copy(update={"archived_url": snapshot}) if snapshot else source


def prove(ctx: Context, verdict: Verdict, signals: list[Signal]) -> tuple[Verdict, list[str]]:
    ctx.status("Checking that every reason holds up")
    by_id = {signal.id: signal for signal in signals}
    kept: list[Reason] = []
    failed: list[str] = []
    for reason in verdict.reasons:
        signal = by_id.get(reason.signal_id)
        sources = [source for source in reason.sources if signal and source_holds(ctx, signal, source)]
        if sources:
            kept.append(reason.model_copy(update={"sources": sources}))
        else:
            failed.append(reason.signal_id)

    def attach(position: int, reason: Reason) -> Reason:
        save = position < settings.archive_top_reasons and ctx.budget.left("prove") > 60
        return reason.model_copy(update={"sources": [archived(ctx, source, save) for source in reason.sources[:2]]})

    with ThreadPoolExecutor(max_workers=4) as pool:
        kept = list(pool.map(attach, range(len(kept)), kept))
    return verdict.model_copy(update={"reasons": kept}), failed


def needs_rejudge(original: Verdict, failed: list[str], proven: Verdict) -> bool:
    leading = {reason.signal_id for reason in original.reasons[:2]}
    return bool(failed) and (bool(leading & set(failed)) or len(proven.reasons) < 3)


SHOT_KINDS = {"page", "search", "probe", "archive"}


def on_screen(box: list[float] | None, size: tuple[int, int]) -> list[float] | None:
    if not box or len(box) != 4:
        return None
    x, y, w, h = box
    return box if x >= 0 and y >= 0 and x + w <= size[0] and y + h <= size[1] else None


def vision_box(ctx: Context, shot: bytes, size: tuple[int, int], quote: str) -> list[float] | None:
    found = ctx.nebius.locate(shot, prompt("pin"), f"Passage: {quote}")
    if not found:
        return None
    width, height = size
    x1, y1, x2, y2 = found
    box = [x1 / 1000 * width, y1 / 1000 * height, (x2 - x1) / 1000 * width, (y2 - y1) / 1000 * height]
    return None if box[2] * box[3] > QUOTE_MAX_SHARE * width * height else box


def wrapped(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: float) -> list[str]:
    lines: list[str] = []
    line = ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and draw.textlength(trial, font=font) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    if len(lines) <= LABEL_LINES:
        return lines
    last = lines[LABEL_LINES - 1]
    while " " in last and draw.textlength(f"{last}...", font=font) > width:
        last = last.rsplit(" ", 1)[0]
    return [*lines[: LABEL_LINES - 1], f"{last.rstrip('.,;: ')}..."]


def label(image: Image.Image, outline: tuple[float, float, float, float], text: str, colour: tuple[int, int, int]) -> None:
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=LABEL_SIZE)
    lines = wrapped(draw, text, font, min(LABEL_WIDTH, image.width - 2 * LABEL_MARGIN) - 2 * LABEL_INSET)
    width = max(draw.textlength(line, font=font) for line in lines) + 2 * LABEL_INSET
    height = LABEL_LINE * len(lines) + 2 * LABEL_INSET
    left = min(max(LABEL_MARGIN, outline[0]), image.width - LABEL_MARGIN - width)
    below = outline[3] + 8
    top = below if below + height <= image.height - LABEL_MARGIN else max(LABEL_MARGIN, outline[1] - 8 - height)
    draw.rounded_rectangle((left, top, left + width, top + height), radius=6, fill=colour)
    for index, line in enumerate(lines):
        draw.text((left + LABEL_INSET, top + LABEL_INSET + index * LABEL_LINE), line, font=font, fill=(255, 253, 249))


def mark_quote(
    ctx: Context, shot: bytes, hint: list[float] | None, quote: str, reason: Reason, borrowed: bool = False
) -> bytes | None:
    image = Image.open(io.BytesIO(shot)).convert("RGB")
    problem = reason.flag in PROBLEM_FLAGS
    box = None
    if problem and quote and ctx.nebius.available:
        try:
            box = vision_box(ctx, shot, image.size, quote)
        except Exception as error:
            logger.warning("The vision model could not box the quote for %s: %s", reason.signal_id, error)
    box = box or on_screen(hint, image.size)
    if not box:
        return None if borrowed or problem else shot
    colour = FLAG_COLOURS[reason.flag or "yellow"]
    x, y, w, h = box
    outline = (x - QUOTE_PAD, y - QUOTE_PAD, x + w + QUOTE_PAD, y + h + QUOTE_PAD)
    ImageDraw.Draw(image).rounded_rectangle(outline, radius=6, outline=colour, width=4)
    if problem:
        label(image, outline, f"{(reason.flag or 'yellow').title()} flag: {reason.text}", colour)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


def shoot_sources(ctx: Context, verdict: Verdict) -> Verdict:
    pending = [
        (position, reason.sources[0])
        for position, reason in enumerate(verdict.reasons)
        if reason.sources and reason.sources[0].kind in SHOT_KINDS and not (reason.focus and reason.sources[0].kind == "page")
    ]
    if not pending:
        return verdict
    ctx.status("Screenshotting the evidence, with each problem boxed in its source")

    sources = dict(pending)

    def quote_of(position: int) -> str:
        return "" if sources[position].kind == "archive" else sources[position].quote

    def capture(position: int) -> tuple[int, bytes, list[float] | None]:
        source = sources[position]
        candidates = [(source.url, ctx.owned_by_vendor(source.url))]
        if source.archived_url and source.archived_url != source.url:
            candidates.append((playable(source.archived_url), False))
        for url, vendor_owned in candidates:
            try:
                shot, hint = ctx.browser.shoot(url, quote_of(position), vendor_owned)
            except Exception:
                continue
            if shot:
                return position, shot, hint
        return position, b"", None

    def mark(item: tuple[int, bytes, list[float] | None, bool]) -> tuple[int, str | None]:
        position, shot, hint, borrowed = item
        marked = mark_quote(ctx, shot, hint, quote_of(position), verdict.reasons[position], borrowed)
        if not marked:
            return position, None
        name = f"shot-{position + 1}.jpg"
        (ctx.handle.assets / name).write_bytes(marked)
        return position, ctx.handle.asset_path(name)

    with ThreadPoolExecutor(max_workers=3) as pool:
        captured = list(pool.map(capture, sources))
        taken = {sources[position].url: shot for position, shot, _ in captured if shot}
        ready = [
            (position, shot or taken.get(sources[position].url, b""), hint, not shot)
            for position, shot, hint in captured
            if shot or sources[position].url in taken
        ]
        shots = dict(pool.map(mark, ready))
    reasons = [
        reason.model_copy(update={"evidence_shot": shots.get(position)}) for position, reason in enumerate(verdict.reasons)
    ]
    return verdict.model_copy(update={"reasons": reasons})
