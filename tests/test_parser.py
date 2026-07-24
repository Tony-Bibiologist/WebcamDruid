"""Unit tests for CommandParser."""

from __future__ import annotations

import math

import pytest

from src.parser.command_parser import Command, CommandParser


@pytest.fixture
def parser() -> CommandParser:
    return CommandParser()


def test_summon_dragon_top_left(parser: CommandParser) -> None:
    cmd = parser.parse("summon a dragon top-left")
    assert cmd == Command(
        action="summon",
        object_name="dragon",
        position="top-left",
    )


def test_put_large_butterfly_center(parser: CommandParser) -> None:
    cmd = parser.parse("put a large butterfly center")
    assert cmd == Command(
        action="summon",
        object_name="butterfly",
        position="center",
        size_override="large",
    )


def test_summon_castle_persistent(parser: CommandParser) -> None:
    cmd = parser.parse("summon a castle in the center and keep it")
    assert cmd is not None
    assert cmd.action == "summon"
    assert cmd.object_name == "castle"
    assert cmd.position == "center"
    assert cmd.persistent is True
    assert cmd.duration == math.inf


def test_remove_dragon(parser: CommandParser) -> None:
    cmd = parser.parse("remove dragon")
    assert cmd == Command(action="remove", object_name="dragon")


def test_clear_all(parser: CommandParser) -> None:
    cmd = parser.parse("clear all")
    assert cmd == Command(action="clear")


def test_spawn_tiny_fairy_top_right(parser: CommandParser) -> None:
    cmd = parser.parse("spawn a tiny fairy top-right")
    assert cmd == Command(
        action="summon",
        object_name="fairy",
        position="top-right",
        size_override="tiny",
    )


def test_place_tree_on_the_left(parser: CommandParser) -> None:
    cmd = parser.parse("place a tree on the left")
    assert cmd == Command(
        action="summon",
        object_name="tree",
        position="left",
    )


def test_default_position_center(parser: CommandParser) -> None:
    cmd = parser.parse("summon a cat")
    assert cmd == Command(
        action="summon",
        object_name="cat",
        position="center",
    )


def test_unrecognized_text_returns_none(parser: CommandParser) -> None:
    assert parser.parse("hello world") is None
    assert parser.parse("") is None
    assert parser.parse("   ") is None


def test_remove_all_maps_to_clear(parser: CommandParser) -> None:
    cmd = parser.parse("remove all")
    assert cmd == Command(action="clear")


def test_big_maps_to_large(parser: CommandParser) -> None:
    cmd = parser.parse("summon a big dog")
    assert cmd == Command(
        action="summon",
        object_name="dog",
        position="center",
        size_override="large",
    )


def test_position_aliases(parser: CommandParser) -> None:
    cmd = parser.parse("summon a bird upper")
    assert cmd == Command(
        action="summon",
        object_name="bird",
        position="top",
    )

    cmd = parser.parse("summon a fish lower")
    assert cmd == Command(
        action="summon",
        object_name="fish",
        position="bottom",
    )

    cmd = parser.parse("summon a rock middle")
    assert cmd == Command(
        action="summon",
        object_name="rock",
        position="center",
    )
