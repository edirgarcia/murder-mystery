"""Pure embroidery editing on top of pyembroidery.

The client never holds the authoritative pattern: it keeps the original
uploaded file plus an ordered list of edit operations, and the server
re-applies those operations for every preview and export. That keeps a
single implementation of every edit (this module) and makes undo trivial
on the client (pop the last op).

Units: pyembroidery coordinates are in 1/10 mm.
"""

from __future__ import annotations

import io
import math
import re
from dataclasses import dataclass
from typing import Annotated, Literal, Union

import pyembroidery as pe
from pydantic import BaseModel, Field

MAX_STITCHES = 500_000

# Formats offered for download: extension -> (label, media type).
EXPORT_FORMATS: dict[str, tuple[str, str]] = {
    "pes": ("Brother PES", "application/octet-stream"),
    "dst": ("Tajima DST", "application/octet-stream"),
    "jef": ("Janome JEF", "application/octet-stream"),
    "exp": ("Melco EXP", "application/octet-stream"),
    "vp3": ("Pfaff VP3", "application/octet-stream"),
    "xxx": ("Singer XXX", "application/octet-stream"),
    "svg": ("SVG image", "image/svg+xml"),
    "png": ("PNG image", "image/png"),
}

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class EditError(ValueError):
    """Raised for unreadable files or invalid edit operations.

    ``code`` is a stable identifier the frontend translates; the message is
    the English fallback.
    """

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


# --- Edit operations -------------------------------------------------------


class RecolorOp(BaseModel):
    op: Literal["recolor"]
    block: int = Field(ge=0)
    color: str
    description: str | None = None


class DeleteBlockOp(BaseModel):
    op: Literal["delete_block"]
    block: int = Field(ge=0)


class RotateOp(BaseModel):
    op: Literal["rotate"]
    degrees: float  # clockwise, as seen on screen


class FlipOp(BaseModel):
    op: Literal["flip"]
    axis: Literal["horizontal", "vertical"]


class ScaleOp(BaseModel):
    op: Literal["scale"]
    factor: float = Field(gt=0.1, le=5.0)


class RenameOp(BaseModel):
    op: Literal["rename"]
    name: str = Field(max_length=64)


EditOp = Annotated[
    Union[RecolorOp, DeleteBlockOp, RotateOp, FlipOp, ScaleOp, RenameOp],
    Field(discriminator="op"),
]


class EditList(BaseModel):
    ops: list[EditOp] = []


# --- Reading / writing -----------------------------------------------------


def _format_entry(ext: str) -> dict | None:
    for fmt in pe.supported_formats():
        if fmt["extension"] == ext:
            return fmt
    return None


def extension_of(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def read_pattern(data: bytes, filename: str) -> pe.EmbPattern:
    ext = extension_of(filename)
    fmt = _format_entry(ext)
    if fmt is None or "reader" not in fmt or fmt.get("category") not in ("embroidery", "stitch"):
        raise EditError("unsupported_file_type", f"Unsupported file type: .{ext or '?'}")
    try:
        pattern = pe.read_embroidery(fmt["reader"], io.BytesIO(data))
    except Exception as exc:  # malformed files raise all sorts of errors
        raise EditError("unreadable_file", f"Could not read file: {exc}") from exc
    if pattern is None or not pattern.stitches:
        raise EditError("no_stitches", "File contains no stitches")
    if len(pattern.stitches) > MAX_STITCHES:
        raise EditError("design_too_large", "Design is too large")
    return pattern


def write_pattern(pattern: pe.EmbPattern, ext: str) -> bytes:
    fmt = _format_entry(ext)
    if ext not in EXPORT_FORMATS or fmt is None or "writer" not in fmt:
        raise EditError("unsupported_export_format", f"Unsupported export format: .{ext}")
    buf = io.BytesIO()
    # PES v6 keeps thread names/catalog numbers that Brother software shows.
    settings = {"version": 6} if ext == "pes" else None
    pe.write_embroidery(fmt["writer"], pattern, buf, settings)
    return buf.getvalue()


# --- Color blocks ----------------------------------------------------------


@dataclass
class Block:
    thread: pe.EmbThread
    stitches: list[list[int]]  # [x, y, command]


def _split_blocks(pattern: pe.EmbPattern) -> list[Block]:
    """Split stitches into one block per thread, dropping COLOR_CHANGE/END."""
    blocks: list[list[list[int]]] = [[]]
    for x, y, cmd in pattern.stitches:
        c = cmd & pe.COMMAND_MASK
        if c == pe.COLOR_CHANGE:
            blocks.append([])
        elif c == pe.END:
            break
        else:
            blocks[-1].append([x, y, c])
    # A leading color change (some formats) leaves an empty first block.
    if not blocks[0] and len(blocks) > 1 and len(blocks) > len(pattern.threadlist):
        blocks.pop(0)
    result = []
    for i, stitches in enumerate(blocks):
        if i < len(pattern.threadlist):
            thread = pattern.threadlist[i]
        else:
            thread = pattern.get_thread_or_filler(i)
        result.append(Block(thread, stitches))
    return result


def _join_blocks(blocks: list[Block], extras: dict) -> pe.EmbPattern:
    out = pe.EmbPattern()
    out.extras.update(extras)
    first = True
    for block in blocks:
        if not block.stitches:
            continue
        if not first:
            out.add_stitch_relative(pe.COLOR_CHANGE)
            # Make sure we travel (not sew) to the start of the new block.
            if block.stitches[0][2] != pe.JUMP:
                x, y, _ = block.stitches[0]
                out.add_stitch_absolute(pe.TRIM, x, y)
                out.add_stitch_absolute(pe.JUMP, x, y)
        first = False
        out.add_thread(block.thread)
        for x, y, c in block.stitches:
            out.add_stitch_absolute(c, x, y)
    out.add_stitch_relative(pe.END)
    return out


# --- Applying edits --------------------------------------------------------


def _transform(blocks: list[Block], fn) -> None:
    pts = [s for b in blocks for s in b.stitches]
    if not pts:
        return
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    cx = (min(xs) + max(xs)) / 2
    cy = (min(ys) + max(ys)) / 2
    for p in pts:
        nx, ny = fn(p[0] - cx, p[1] - cy)
        p[0] = round(nx + cx)
        p[1] = round(ny + cy)


def apply_edits(pattern: pe.EmbPattern, ops: list) -> pe.EmbPattern:
    blocks = _split_blocks(pattern)
    extras = {k: v for k, v in pattern.extras.items() if not k.startswith("pec_graphic")}

    for op in ops:
        if isinstance(op, RecolorOp):
            if op.block >= len(blocks):
                raise EditError("no_such_block", f"No color block {op.block}")
            if not _HEX_RE.match(op.color):
                raise EditError("invalid_color", f"Invalid color: {op.color}")
            old = blocks[op.block].thread
            new = pe.EmbThread()
            new.set_hex_color(op.color)
            new.description = op.description if op.description is not None else "Custom"
            # The catalog number belongs to the old color; keep brand only.
            new.brand = old.brand
            blocks[op.block].thread = new
        elif isinstance(op, DeleteBlockOp):
            if op.block >= len(blocks):
                raise EditError("no_such_block", f"No color block {op.block}")
            if len(blocks) == 1:
                raise EditError("last_block", "Cannot delete the only color block")
            blocks.pop(op.block)
        elif isinstance(op, RotateOp):
            # Screen Y points down, so a positive angle is clockwise on screen.
            r = math.radians(op.degrees)
            cos, sin = math.cos(r), math.sin(r)
            _transform(blocks, lambda x, y: (x * cos - y * sin, x * sin + y * cos))
        elif isinstance(op, FlipOp):
            if op.axis == "horizontal":
                _transform(blocks, lambda x, y: (-x, y))
            else:
                _transform(blocks, lambda x, y: (x, -y))
        elif isinstance(op, ScaleOp):
            f = op.factor
            _transform(blocks, lambda x, y: (x * f, y * f))
        elif isinstance(op, RenameOp):
            extras["name"] = op.name
            extras["Name"] = op.name

    return _join_blocks(blocks, extras)


# --- Preview ---------------------------------------------------------------


def describe(pattern: pe.EmbPattern) -> dict:
    """JSON-friendly summary + per-block stitch geometry for the canvas."""
    blocks = _split_blocks(pattern)
    min_x, min_y, max_x, max_y = pattern.bounds()
    stitch_count = sum(1 for b in blocks for s in b.stitches if s[2] == pe.STITCH)
    jump_count = sum(1 for b in blocks for s in b.stitches if s[2] == pe.JUMP)
    trim_count = sum(1 for b in blocks for s in b.stitches if s[2] == pe.TRIM)
    return {
        "name": pattern.extras.get("Name") or pattern.extras.get("name") or "",
        "hoop": pattern.extras.get("hoop_name"),
        "bounds": [min_x, min_y, max_x, max_y],
        "width_mm": round((max_x - min_x) / 10, 1),
        "height_mm": round((max_y - min_y) / 10, 1),
        "stitch_count": stitch_count,
        "jump_count": jump_count,
        "trim_count": trim_count,
        "blocks": [
            {
                "color": b.thread.hex_color(),
                "description": b.thread.description,
                "catalog_number": b.thread.catalog_number,
                "brand": b.thread.brand,
                "stitch_count": sum(1 for s in b.stitches if s[2] == pe.STITCH),
                # Flat [x, y, cmd, x, y, cmd, ...] keeps the payload small.
                "stitches": [v for s in b.stitches for v in s],
            }
            for b in blocks
        ],
    }
