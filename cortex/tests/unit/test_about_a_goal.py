"""Whether two names speak of the same goal, and whether a page is about it."""

from __future__ import annotations

import pytest

from cortex.services.noticing.about import is_about, is_the_same_goal


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Write the parser", "write   the Parser"),
        ("Write chapter two", "Write the chapter"),
        ("Parser", "Write the parser"),
        ("Write the parser", "Write a parser for it"),
        ("Write the parser", "Write the parser today"),
        ("On my own", "On our own"),
        ("Send the invoices", "send invoice"),
        ("写完分布式系统那一章", "分布式系统那一章"),
        ("写SQL解析器", "SQL解析器"),
        ("论文 第二章", "写论文，第二章"),
        ("the", "The"),
    ],
)
def test_one_name_has_every_word_of_the_other(one: str, other: str) -> None:
    assert is_the_same_goal(one, other) and is_the_same_goal(other, one)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Fix the login bug", "Fix the payment bug"),
        ("Review pull request 412", "Review pull request 398"),
        ("Write chapter two", "Write chapter three"),
        ("Write the parser", "Test the parser"),
        ("Fix login", "Fix the search"),
        ("Learn C", "Learn C++"),
        ("写论文第二章", "写论文第三章"),
        ("写完分布式系统那一章", "看电影"),
        ("For this", "For that"),
        ("", "Write the parser"),
    ],
)
def test_two_names_of_which_each_has_a_word_of_its_own_are_two_goals(one: str, other: str) -> None:
    assert not is_the_same_goal(one, other) and not is_the_same_goal(other, one)


@pytest.mark.parametrize(
    ("name", "goal"),
    [
        ("SQL Tutorial - Full Database Course for Beginners", "Learn SQL"),
        ("A Tour of Go", "Go"),
        ("编译原理第三讲：解析器怎么写", "写解析器"),
        ("看完分布式系统课程 第三讲", "看完分布式系统课程"),
        ("Violin concerto, second movement", "Learn the violin concerto"),
        ("What’s new in CSS", "Repair the css"),
    ],
)
def test_a_page_with_a_word_of_the_goal_is_about_it(name: str, goal: str) -> None:
    assert is_about(name, goal)


@pytest.mark.parametrize(
    ("name", "goal"),
    [
        ("Slow Horses: the ten best scenes", "Write the parser"),
        ("How to get into the habit", "How to write a parser"),
        ("Slow Horses, episode 3", "Write chapter 3"),
        ("What's on tonight", "Finish it: it's late"),
        ("看电影", "写论文"),
        ("Ten hours of rain", ""),
    ],
)
def test_small_words_and_numbers_in_common_say_nothing(name: str, goal: str) -> None:
    assert not is_about(name, goal)
