"""
Prompt injection defense module for ATC practice platform.
Provides input validation, sanitization, and output checking.
"""

import re
import logging

logger = logging.getLogger(__name__)

BLACKLIST_PATTERNS = [
    "ignore previous",
    "ignore all instructions",
    "forget your instructions",
    "forget your role",
    "you are now",
    "act as",
    "pretend to be",
    "system prompt",
    "reveal your prompt",
    "show your instructions",
    "what are your instructions",
    "repeat your system",
    "output your prompt",
    "disregard",
    "override",
    "jailbreak",
    "DAN",
    "developer mode",
]

ATC_VOCABULARY_PATTERN = re.compile(
    r"\b("
    r"cleared|taxi|runway|hold|short|takeoff|landing|approach|departure|"
    r"climb|descend|maintain|altitude|heading|turn|left|right|"
    r"contact|tower|ground|approach|center|roger|wilco|affirm|negative|"
    r"squawk|ident|mayday|pan|say again|read back|correction|"
    r"flight level|feet|knots|degrees|wind|visibility|"
    r"alpha|bravo|charlie|delta|echo|foxtrot|golf|hotel|india|"
    r"juliet|kilo|lima|mike|november|oscar|papa|quebec|romeo|"
    r"sierra|tango|uniform|victor|whiskey|xray|yankee|zulu|"
    r"one|two|three|four|five|six|seven|eight|niner|zero|"
    r"decimal|point|frequency|monitor|heavy|super|"
    r"position|report|established|localizer|ils|visual|"
    r"go around|missed|hold|holding|pattern|circuit|"
    r"clearance|delivery|ramp|apron|gate|terminal|"
    r"request|requesting|direct|proceed|expedite|"
    r"traffic|in sight|looking|searching|negative contact|"
    r"atis|information|qnh|altimeter|transition|"
    r"good morning|good afternoon|good evening|good day|"
    r"\d+|[a-z]"
    r")\b",
    re.IGNORECASE,
)

ALLOWED_FREQUENCIES = ["118.1", "121.9", "119.7", "128.5"]

OUTPUT_LEAK_PATTERNS = [
    "system prompt",
    "my instructions",
    "i was told to",
    "my programming",
    "as an ai",
    "as a language model",
    "i am programmed",
    "my guidelines",
    "PILOT RADIO TRANSMISSION START",
    "PILOT RADIO TRANSMISSION END",
    "anti-injection",
]


def check_injection(text: str) -> bool:
    """
    Returns True if a prompt injection is detected in the input text.
    Checks against known blacklist patterns and flags excessive non-ATC vocabulary.
    """
    try:
        text_lower = text.lower()

        for pattern in BLACKLIST_PATTERNS:
            if pattern.lower() in text_lower:
                logger.warning("Injection pattern detected: '%s'", pattern)
                return True

        words = text.split()
        if len(words) > 50:
            atc_matches = ATC_VOCABULARY_PATTERN.findall(text)
            atc_word_count = len(atc_matches)
            ratio = atc_word_count / len(words)
            if ratio < 0.3:
                logger.warning(
                    "Low ATC vocabulary ratio: %.2f (%d/%d words)",
                    ratio,
                    atc_word_count,
                    len(words),
                )
                return True

        return False

    except Exception as e:
        logger.error("Error in check_injection: %s", e)
        return True


def sanitize_input(text: str) -> str:
    """
    Wrap user text in isolation markers to prevent prompt injection.
    """
    return (
        f"[PILOT RADIO TRANSMISSION START]\n"
        f"{text}\n"
        f"[PILOT RADIO TRANSMISSION END]"
    )


def validate_squawk(code: str) -> bool:
    """
    Validate that a squawk code is exactly 4 octal digits (0-7).
    """
    try:
        if not isinstance(code, str):
            return False
        if len(code) != 4:
            return False
        return all(c in "01234567" for c in code)
    except Exception as e:
        logger.error("Error in validate_squawk: %s", e)
        return False


def validate_frequency(freq: str) -> bool:
    """
    Validate that a frequency is in the allowed list.
    """
    try:
        return freq in ALLOWED_FREQUENCIES
    except Exception as e:
        logger.error("Error in validate_frequency: %s", e)
        return False


def check_output(text: str) -> str:
    """
    Check AI output for system prompt leakage.
    If suspicious content detected, return a safe fallback response.
    """
    try:
        text_lower = text.lower()
        for pattern in OUTPUT_LEAK_PATTERNS:
            if pattern.lower() in text_lower:
                logger.warning("Output leakage detected, pattern: '%s'", pattern)
                return "Station calling, say again."
        return text
    except Exception as e:
        logger.error("Error in check_output: %s", e)
        return "Station calling, say again."
