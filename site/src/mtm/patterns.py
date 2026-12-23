"""Bounded pattern reuse for the deterministic interpreter.

A single dispatch can touch more expressions than Python's shared regex
cache holds. Keep this cache inside the Python worker, keyed only by the
expression and flags. Do not cache strings being analysed, matches, results,
or decisions here. Keep the standard library and other callers untouched.
"""

from functools import lru_cache
from re import I as I, IGNORECASE as IGNORECASE, compile as compile, escape as escape


@lru_cache(maxsize=1024)
def _compiled(pattern, flags):
    return compile(pattern, flags)


def _pattern(pattern, flags):
    if isinstance(pattern, str) and len(pattern) <= 4096:
        return _compiled(pattern, flags)
    return compile(pattern, flags)


def search(pattern, string, flags=0):
    return _pattern(pattern, flags).search(string)


def match(pattern, string, flags=0):
    return _pattern(pattern, flags).match(string)


def fullmatch(pattern, string, flags=0):
    return _pattern(pattern, flags).fullmatch(string)


def finditer(pattern, string, flags=0):
    return _pattern(pattern, flags).finditer(string)


def findall(pattern, string, flags=0):
    return _pattern(pattern, flags).findall(string)


def sub(pattern, repl, string, count=0, flags=0):
    return _pattern(pattern, flags).sub(repl, string, count=count)


def split(pattern, string, maxsplit=0, flags=0):
    return _pattern(pattern, flags).split(string, maxsplit=maxsplit)
