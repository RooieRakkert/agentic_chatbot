"""Ingestion: source file -> validated blob -> parsed pages -> sections -> chunks -> database.

Each stage is a plain function (KISS, no pipeline framework); `pipeline.py` wires them.
"""
