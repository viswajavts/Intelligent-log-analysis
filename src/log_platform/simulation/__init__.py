"""Synthetic service-log generation for controlled development scenarios."""

from .generator import Scenario, generate_events, render_json_lines

__all__ = ["Scenario", "generate_events", "render_json_lines"]
