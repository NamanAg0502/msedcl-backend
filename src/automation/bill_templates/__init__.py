"""Bill template strategies for handling different bill download patterns.

This package implements the Strategy Pattern to handle various bill page templates
encountered on the MSEDCL portal.
"""

from src.automation.bill_templates.base import BillTemplateStrategy

__all__ = ["BillTemplateStrategy"]