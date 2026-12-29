"""Regression tests for lossless forwarding from the top-level CLI parser."""
import argparse

import pytest

from src.main import _extract_subcommand_argv


def _parser(command, configure):
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("-v", "--verbose", action="store_true")
    subparsers = parser.add_subparsers(dest="command", required=True)
    child = subparsers.add_parser(command)
    configure(child)
    return parser


@pytest.mark.parametrize(
    ("command", "configure", "argv", "expected"),
    [
        (
            "classify",
            lambda p: (
                p.add_argument("path"),
                p.add_argument("--output", "-o"),
                p.add_argument("--auto", action="store_true"),
                p.add_argument("--model"),
            ),
            ["classify", "/tmp/input", "--output", "/tmp/out", "--model", "local", "--auto"],
            ["/tmp/input", "--output", "/tmp/out", "--model", "local", "--auto"],
        ),
        (
            "chat",
            lambda p: p.add_argument("--model"),
            ["chat", "--model", "qwen3"],
            ["--model", "qwen3"],
        ),
        (
            "voice",
            lambda p: p.add_argument("--timeout", type=int, default=10),
            ["voice", "--timeout", "8"],
            ["--timeout", "8"],
        ),
        (
            "rag",
            lambda p: (p.add_argument("query"), p.add_argument("--path", nargs="?", default=".")),
            ["rag", "بحث تجريبي", "--path", "/tmp/docs"],
            ["بحث تجريبي", "--path", "/tmp/docs"],
        ),
        (
            "source-archive",
            lambda p: (p.add_argument("stage"), p.add_argument("--source", action="append", required=True)),
            ["source-archive", "ingest", "--source", "/tmp/a", "--source", "/tmp/b"],
            ["ingest", "--source", "/tmp/a", "--source", "/tmp/b"],
        ),
    ],
)
def test_forwarding_preserves_original_option_names_and_values(command, configure, argv, expected):
    parser = _parser(command, configure)
    namespace = parser.parse_args(argv)

    assert _extract_subcommand_argv(parser, argv, namespace.command) == expected


def test_global_option_value_equal_to_command_is_not_mistaken_for_subcommand():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config")
    subparsers = parser.add_subparsers(dest="command", required=True)
    child = subparsers.add_parser("classify")
    child.add_argument("path")
    argv = ["--config", "classify", "classify", "input.pdf"]
    namespace = parser.parse_args(argv)

    assert _extract_subcommand_argv(parser, argv, namespace.command) == ["input.pdf"]


def test_omitted_optional_defaults_are_not_forwarded():
    parser = _parser("voice", lambda p: p.add_argument("--timeout", type=int, default=10))
    argv = ["voice"]
    namespace = parser.parse_args(argv)

    assert namespace.timeout == 10
    assert _extract_subcommand_argv(parser, argv, namespace.command) == []
