"""Stateless embroidery endpoints: every request carries the original file
plus the edit list, so there is no server-side session to manage."""

from __future__ import annotations

import json
import re

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import ValidationError

from fastapi.concurrency import run_in_threadpool

from . import digitize
from .digitize import DigitizeOptions
from .editor import EXPORT_FORMATS, EditError, EditList, apply_edits, describe, read_pattern, write_pattern

PREFIX = "/api/em"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024

router = APIRouter(prefix=PREFIX)


def _error(status: int, code: str, message: str) -> HTTPException:
    """Errors carry a code so the frontend can show them in the user's language."""
    return HTTPException(status, {"code": code, "message": message})


async def _load(file: UploadFile, ops: str):
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise _error(413, "file_too_large", "File is too large (max 10 MB)")
    try:
        edits = EditList.model_validate(json.loads(ops or "{}"))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise _error(422, "invalid_edits", f"Invalid edits: {exc}") from exc
    try:
        return apply_edits(read_pattern(data, file.filename or ""), edits.ops)
    except EditError as exc:
        raise _error(400, exc.code, str(exc)) from exc


async def _image(file: UploadFile, options: str) -> tuple[bytes, DigitizeOptions]:
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise _error(413, "file_too_large", "File is too large (max 10 MB)")
    try:
        opts = DigitizeOptions.model_validate(json.loads(options or "{}"))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise _error(422, "invalid_options", f"Invalid options: {exc}") from exc
    return data, opts


@router.post("/image/analyze")
async def image_analyze(file: UploadFile = File(...), options: str = Form("{}")) -> dict:
    """Color-reduce the image and report how well it will stitch."""
    data, opts = await _image(file, options)
    try:
        # CPU-bound (numpy/scipy); keep the event loop free for other games.
        return await run_in_threadpool(lambda: digitize.analyze(digitize.prepare(data, opts), opts))
    except EditError as exc:
        raise _error(400, exc.code, str(exc)) from exc


@router.post("/image/digitize")
async def image_digitize(file: UploadFile = File(...), options: str = Form("{}")) -> Response:
    """Convert the image to a PES file (which the editor then opens)."""
    data, opts = await _image(file, options)
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", (file.filename or "design").rsplit(".", 1)[0]) or "design"

    def run() -> bytes:
        pattern = digitize.build_pattern(digitize.prepare(data, opts), opts, stem[:16])
        return write_pattern(pattern, "pes")

    try:
        pes = await run_in_threadpool(run)
    except EditError as exc:
        raise _error(400, exc.code, str(exc)) from exc
    return Response(
        content=pes,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{stem}.pes"'},
    )


@router.get("/formats")
async def formats() -> list[dict]:
    return [{"extension": ext, "label": label} for ext, (label, _) in EXPORT_FORMATS.items()]


@router.post("/preview")
async def preview(file: UploadFile = File(...), ops: str = Form("{}")) -> dict:
    return describe(await _load(file, ops))


@router.post("/export")
async def export(
    file: UploadFile = File(...),
    ops: str = Form("{}"),
    format: str = Form("pes"),
) -> Response:
    pattern = await _load(file, ops)
    ext = format.lower()
    try:
        data = write_pattern(pattern, ext)
    except EditError as exc:
        raise _error(400, exc.code, str(exc)) from exc
    stem = (file.filename or "design").rsplit(".", 1)[0]
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", stem) or "design"
    return Response(
        content=data,
        media_type=EXPORT_FORMATS[ext][1],
        headers={"Content-Disposition": f'attachment; filename="{stem}_edited.{ext}"'},
    )
