"""Bill templates for MSEDCL bill parsing.

Templates define extraction patterns for different bill types.
"""

from src.parser.templates.ht_industrial import HT_INDUSTRIAL_TEMPLATE

TEMPLATES = {
    "ht_industrial": HT_INDUSTRIAL_TEMPLATE,
}

__all__ = ["TEMPLATES", "HT_INDUSTRIAL_TEMPLATE"]
