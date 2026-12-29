"""Embroidery file viewer/editor (Brother PES and other machine formats)."""

from ..shared.registry import ToolRegistration
from .routes import router

TOOL = ToolRegistration(slug="embroidery", router=router)
