"""Preparation steps for public relational datasets.

A preparation flattens a normalized database into the shape a hospital export arrives
in, so that the converter can read it like any other export. It runs before the trusted
boundary, which is why it is the one place in the package that names a dataset's
tables: the converter itself must not know which hospital produced the data.
"""
