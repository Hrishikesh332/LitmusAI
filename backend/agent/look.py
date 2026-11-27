import io
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from PIL import Image, ImageDraw, ImageFont, ImageStat
from pydantic import BaseModel, Field

from agent.context import Context
from agent.wording import plain
from models import BoxSource, Element, Finding, FindingKind, Page
from services.claude import image_block, prompt, text_block

TOP_HEIGHT = 2400
MIDDLE_HEIGHT = 2400
FOOTER_HEIGHT = 1600
CROP_MARGIN = 16
ELEMENT_BUDGET = 450
REFINE_LIMIT = 6
BLANK_STDDEV = 4.0
UNBOXED = {"logo", "badge"}
MUST_BE_VISIBLE = {"stat", "testimonial"}
EVIDENCE_WIDTH = 900
FOCUS_WIDTH = 1000
FOCUS_MIN_WIDTH = 900
STATE_COLOURS = {
    "confirmed": (47, 122, 82),
    "flag": (200, 55, 45),
    "unverified": (176, 125, 18),
    "looking": (10, 10, 12),
}


class SeenFinding(BaseModel):
    kind: FindingKind
    label: str
    observation: str
    concern: bool
    element_id: str | None = None
    region: Literal["top", "middle", "footer"] | None = None
    box: list[float] | None = Field(default=None, description="x, y, width, height in pixels of the region image")


class Located(BaseModel):
    found: bool
    box: list[float] = Field(default_factory=list, description="x, y, width, height in pixels of this zoomed image")


class LookOutput(BaseModel):
    first_impression: str
    findings: list[SeenFinding] = Field(default_factory=list)


class LookResult(BaseModel):
    first_impression: str
    findings: list[Finding]
    concerns: dict[str, bool]


def regions(page: Page) -> dict[str, tuple[int, int]]:
    top_end = min(page.height, TOP_HEIGHT)
    found = {"top": (0, top_end)}
    footer_start = max(top_end, page.height - FOOTER_HEIGHT)
    if footer_start > top_end:
        found["middle"] = (top_end, min(footer_start, top_end + MIDDLE_HEIGHT))
    if page.height > top_end:
        found["footer"] = (footer_start, page.height)
    return found


def element_line(element: Element) -> str:
    x, y, w, h = (round(value) for value in element.box)
    parts = [element.id, element.tag, element.zone, f"box={x},{y},{w},{h}"]
    if element.text:
        parts.append(f'text="{element.text[:120]}"')
    if element.alt:
        parts.append(f'alt="{element.alt[:80]}"')
    if element.src:
        parts.append(f"src={element.src.split('?')[0][-80:]}")
    if element.href:
        parts.append(f"href={element.href[:100]}")
    return " | ".join(parts)


def visible_elements(page: Page, spans: dict[str, tuple[int, int]]) -> list[Element]:
    inside = [element for element in page.elements if any(start <= element.box[1] < end for start, end in spans.values())]

    footer_start = spans["footer"][0] if "footer" in spans else page.height

    def rank(element: Element) -> int:
        if element.zone == "footer" or element.box[1] >= footer_start:
            return 0
        if element.tag in ("img", "svg", "picture"):
            return 1
        if element.tag.startswith("h"):
            return 2
        if any(char.isdigit() for char in element.text):
            return 3
        return 4

    return sorted(inside, key=rank)[:ELEMENT_BUDGET]


def to_page_box(seen: SeenFinding, spans: dict[str, tuple[int, int]], lookup: dict[str, Element]) -> list[float] | None:
    if seen.element_id and seen.element_id in lookup:
        return list(lookup[seen.element_id].box)
    if seen.box and len(seen.box) == 4 and seen.region in spans:
        x, y, w, h = seen.box
        return [x, y + spans[seen.region][0], w, h]
    return None


def normalized(box: list[float] | None, page: Page) -> list[float]:
    if not box or page.width <= 0 or page.height <= 0:
        return [0, 0, 0, 0]
    x, y, w, h = box
    return [
        round(max(0.0, x / page.width * 1000), 2),
        round(max(0.0, y / page.height * 1000), 2),
        round(min(1000.0, (x + w) / page.width * 1000), 2),
        round(min(1000.0, (y + h) / page.height * 1000), 2),
    ]


def jpeg(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


def zoomed(screenshot: Image.Image, box: list[float], pad: float) -> tuple[Image.Image, int, int, float] | None:
    x, y, w, h = box
    left, top = max(0, int(x - pad)), max(0, int(y - pad))
    right, bottom = min(screenshot.width, int(x + w + pad)), min(screenshot.height, int(y + h + pad))
    if right - left < 8 or bottom - top < 8:
        return None
    zoom = screenshot.crop((left, top, right, bottom))
    scale = min(3.0, max(1.0, 900 / max(zoom.width, zoom.height)))
    if scale > 1:
        zoom = zoom.resize((int(zoom.width * scale), int(zoom.height * scale)))
    return zoom, left, top, scale


def refine(ctx: Context, screenshot: Image.Image, box: list[float], label: str) -> list[float]:
    view = zoomed(screenshot, box, max(80.0, 0.3 * max(box[2], box[3])))
    if not view:
        return box
    zoom, left, top, scale = view
    located = ctx.claude.structured(
        "ground",
        Located,
        prompt("ground"),
        [image_block(jpeg(zoom), "image/jpeg"), text_block(f"Target: {label}")],
    )
    if not located.found or len(located.box) != 4 or located.box[2] < 2 or located.box[3] < 2:
        return box
    rx, ry, rw, rh = located.box
    return [left + rx / scale, top + ry / scale, rw / scale, rh / scale]


def annotate(ctx: Context, page: Page, findings: list[Finding]) -> str | None:
    pinned = [
        finding for finding in findings if finding.bbox_2d[2] > finding.bbox_2d[0] and finding.bbox_2d[3] > finding.bbox_2d[1]
    ]
    if not pinned:
        return None
    image = Image.open(ctx.handle.assets / page.screenshot).convert("RGB")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=26)
    for number, finding in enumerate(pinned, start=1):
        x1, y1, x2, y2 = finding.bbox_2d
        box = (x1 / 1000 * image.width, y1 / 1000 * image.height, x2 / 1000 * image.width, y2 / 1000 * image.height)
        colour = STATE_COLOURS.get(finding.state, STATE_COLOURS["looking"])
        draw.rounded_rectangle(box, radius=6, outline=colour, width=5)
        tag = f" {number} {finding.kind.replace('_', ' ')} "
        tag_box = draw.textbbox((box[0], max(0, box[1] - 34)), tag, font=font)
        draw.rounded_rectangle(tag_box, radius=6, fill=colour)
        draw.text((box[0], max(0, box[1] - 34)), tag, font=font, fill=(255, 253, 249))
    height = int(image.height * EVIDENCE_WIDTH / image.width)
    image.resize((EVIDENCE_WIDTH, height)).save(ctx.handle.assets / "evidence.jpg", format="JPEG", quality=82)
    return ctx.handle.asset_path("evidence.jpg")


def focus_image(ctx: Context, screenshot: Image.Image, finding: Finding) -> str | None:
    x1, y1, x2, y2 = finding.bbox_2d
    if x2 <= x1 or y2 <= y1:
        return None
    left, top = x1 / 1000 * screenshot.width, y1 / 1000 * screenshot.height
    right, bottom = x2 / 1000 * screenshot.width, y2 / 1000 * screenshot.height
    width = min(screenshot.width, max(FOCUS_MIN_WIDTH, (right - left) * 1.8))
    height = min(screenshot.height, max(width * 0.6, (bottom - top) * 1.8))
    centre_x, centre_y = (left + right) / 2, (top + bottom) / 2
    area_left = int(min(max(0, centre_x - width / 2), screenshot.width - width))
    area_top = int(min(max(0, centre_y - height / 2), screenshot.height - height))
    region = screenshot.crop((area_left, area_top, int(area_left + width), int(area_top + height))).copy()
    draw = ImageDraw.Draw(region)
    colour = STATE_COLOURS.get(finding.state, STATE_COLOURS["looking"])
    draw.rounded_rectangle(
        (left - area_left - 6, top - area_top - 6, right - area_left + 6, bottom - area_top + 6),
        radius=8,
        outline=colour,
        width=4,
    )
    if region.width > FOCUS_WIDTH:
        region = region.resize((FOCUS_WIDTH, int(region.height * FOCUS_WIDTH / region.width)))
    name = f"focus-{finding.id}.jpg"
    region.save(ctx.handle.assets / name, format="JPEG", quality=85)
    return ctx.handle.asset_path(name)


def with_focus(ctx: Context, page: Page, findings: list[Finding]) -> list[Finding]:
    screenshot = Image.open(ctx.handle.assets / page.screenshot).convert("RGB")
    return [finding.model_copy(update={"focus": focus_image(ctx, screenshot, finding)}) for finding in findings]


def save_crop(ctx: Context, screenshot: Image.Image, box: list[float] | None, name: str, visible: bool) -> str | None:
    if not box or box[2] < 2 or box[3] < 2:
        return None
    x, y, w, h = box
    area = (
        max(0, int(x - CROP_MARGIN)),
        max(0, int(y - CROP_MARGIN)),
        min(screenshot.width, int(x + w + CROP_MARGIN)),
        min(screenshot.height, int(y + h + CROP_MARGIN)),
    )
    if area[2] <= area[0] or area[3] <= area[1]:
        return None
    region = screenshot.crop(area)
    if visible and max(ImageStat.Stat(region.convert("L")).stddev) < BLANK_STDDEV:
        return None
    region.save(ctx.handle.assets / name)
    return ctx.handle.asset_path(name)


def safe_refine(ctx: Context, screenshot: Image.Image, box: list[float], label: str) -> list[float]:
    try:
        return refine(ctx, screenshot, box, label)
    except Exception:
        return box


def look_at(ctx: Context, page: Page) -> LookResult:
    ctx.status("Looking over the homepage")
    screenshot = Image.open(ctx.handle.assets / page.screenshot).convert("RGB")
    spans = regions(page)
    content = []
    for name, (start, end) in spans.items():
        buffer = io.BytesIO()
        screenshot.crop((0, start, screenshot.width, min(end, screenshot.height))).save(buffer, format="JPEG", quality=85)
        content.append(text_block(f"Region '{name}': page pixels y={start} to y={end}, width {page.width}."))
        content.append(image_block(buffer.getvalue(), "image/jpeg"))
    if page.mobile_screenshot and (ctx.handle.assets / page.mobile_screenshot).exists():
        mobile = Image.open(ctx.handle.assets / page.mobile_screenshot).convert("RGB")
        content.append(text_block("Mobile view at 390px wide. Use it for your first impression only; do not point at it."))
        content.append(image_block(jpeg(mobile), "image/jpeg"))
    if page.via_archive:
        content.append(
            text_block(
                "Note: the live site did not load, so these screenshots are of an archived copy from the Wayback Machine. "
                "Missing styles, broken layout or missing images are likely archive artifacts: do not report them as "
                "broken_ui or template_tell. Judge the content, claims, logos and badges instead."
            )
        )
    elements = visible_elements(page, spans)
    hidden = "\n".join(f"{item.element_id or '-'} | {item.reason} | {item.text}" for item in page.hidden_texts)
    content.append(
        text_block(
            f"Vendor website: {page.final_url}\nTitle: {page.title}\n"
            f"Site platform hints: {', '.join(page.platform_hints) or 'none'}\n"
            f"Footer text: {page.footer_text[:1500]}\n\n"
            f"<elements>\n" + "\n".join(element_line(element) for element in elements) + "\n</elements>\n\n"
            f"<hidden_text>\n{hidden or 'none found'}\n</hidden_text>"
        )
    )
    output = ctx.claude.structured("look", LookOutput, prompt("look"), content)
    lookup = {element.id: element for element in page.elements}
    seen_findings = output.findings[:24]
    boxes = [None if seen.kind in UNBOXED else to_page_box(seen, spans, lookup) for seen in seen_findings]
    exact = [bool(seen.element_id and seen.element_id in lookup) for seen in seen_findings]
    sources: list[BoxSource] = ["page" if pinned else "claude" for pinned in exact]
    loose = [index for index in range(len(seen_findings)) if boxes[index] and not exact[index]][:REFINE_LIMIT]
    if loose:
        ctx.status(f"Zooming in on {len(loose)} spots to tighten the boxes")
        with ThreadPoolExecutor(max_workers=3) as pool:
            tightened = list(
                pool.map(lambda index: safe_refine(ctx, screenshot, boxes[index], seen_findings[index].label), loose)
            )
        for index, box in zip(loose, tightened, strict=True):
            boxes[index] = box
    findings: list[Finding] = []
    concerns: dict[str, bool] = {}
    for seen, box, source in zip(seen_findings, boxes, sources, strict=True):
        finding_id = ctx.next_id("F")
        crop = save_crop(ctx, screenshot, box, f"crop-{finding_id}.png", seen.kind in MUST_BE_VISIBLE)
        finding = Finding(
            id=finding_id,
            kind=seen.kind,
            label=seen.label,
            observation=seen.observation,
            bbox_2d=normalized(box, page) if crop else [0, 0, 0, 0],
            element_id=seen.element_id if seen.element_id in lookup else None,
            crop=crop,
            box_by=source if crop else None,
        )
        findings.append(finding)
        concerns[finding_id] = seen.concern
        ctx.handle.emit("pin", finding)
    ctx.handle.run.first_impression = plain(output.first_impression)
    ctx.handle.run.findings = findings
    return LookResult(first_impression=output.first_impression, findings=findings, concerns=concerns)
