"""Command-line entry point for generating a single synthetic log flow."""

from __future__ import annotations

import argparse

from .generator import Scenario, generate_events, render_json_lines


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate simulated application logs as JSON Lines."
    )
    parser.add_argument(
        "--scenario",
        choices=[scenario.value for scenario in Scenario],
        default=Scenario.HEALTHY.value,
        help="Request flow to generate (default: healthy).",
    )
    args = parser.parse_args()
    print(render_json_lines(generate_events(args.scenario)), end="")


if __name__ == "__main__":
    main()
