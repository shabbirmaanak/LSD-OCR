"""
Spelling-variant normalization for the phonetic dictionary's English side, shared
between the dictionary import script and the server-side conversion engine. People
type the same word differently ("chu"/"CHU"/"choo"); normalizing both the dictionary
keys and runtime lookups the same way lets all those variants share one entry.
"""
import re


def normalize_key(word: str) -> str:
    if not word:
        return ""
    s = word.lower()
    s = re.sub(r"[^a-z]", "", s)
    s = s.replace("aa", "a").replace("ee", "i").replace("oo", "u")
    s = re.sub(r"(.)\1+", r"\1", s)  # collapse doubled/tripled letters
    return s
