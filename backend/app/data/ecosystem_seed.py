"""Authored ecosystem seed for ConstraintAlpha.

Contains the canonical company list and the relationships between them.
The seed script (backend/scripts/seed_ecosystem.py) reads this and idempotently
upserts companies + ecosystem_edges.

Aliases are how we dedupe e.g. "AMD" vs "Advanced Micro Devices" (bug B1).
"""

from __future__ import annotations

# Canonical company list — name MUST be unique. Aliases include every form
# the LLM ecosystem agent has been observed to produce for the company.
COMPANIES: list[dict[str, object]] = [
    {"name": "NVIDIA",         "ticker": "NVDA",  "sector": "semiconductors",         "aliases": ["NVIDIA Corporation"]},
    {"name": "AMD",            "ticker": "AMD",   "sector": "semiconductors",         "aliases": ["Advanced Micro Devices", "Advanced Micro Devices, Inc."]},
    {"name": "Intel",          "ticker": "INTC",  "sector": "semiconductors",         "aliases": ["Intel Corporation"]},
    {"name": "TSMC",           "ticker": "TSM",   "sector": "semiconductors",         "aliases": ["Taiwan Semiconductor Manufacturing Company", "Taiwan Semiconductor Manufacturing Company Limited"]},
    {"name": "ASML",           "ticker": "ASML",  "sector": "semiconductor equipment", "aliases": ["ASML Holding", "ASML Holding N.V."]},
    {"name": "Samsung",        "ticker": "005930.KS", "sector": "semiconductors",     "aliases": ["Samsung Electronics", "Samsung Electronics Co., Ltd."]},
    {"name": "SK Hynix",       "ticker": "000660.KS", "sector": "semiconductors",     "aliases": ["SK Hynix Inc."]},
    {"name": "Micron",         "ticker": "MU",    "sector": "semiconductors",         "aliases": ["Micron Technology", "Micron Technology, Inc."]},
    {"name": "Broadcom",       "ticker": "AVGO",  "sector": "semiconductors",         "aliases": ["Broadcom Inc."]},
    {"name": "Qualcomm",       "ticker": "QCOM",  "sector": "semiconductors",         "aliases": ["Qualcomm Incorporated"]},
    {"name": "Marvell",        "ticker": "MRVL",  "sector": "semiconductors",         "aliases": ["Marvell Technology", "Marvell Technology, Inc."]},
    {"name": "Supermicro",     "ticker": "SMCI",  "sector": "hardware",               "aliases": ["Super Micro Computer", "Supermicro Computer, Inc."]},
    {"name": "Palantir",       "ticker": "PLTR",  "sector": "software",               "aliases": ["Palantir Technologies", "Palantir Technologies Inc."]},
    {"name": "Microsoft",      "ticker": "MSFT",  "sector": "software",               "aliases": ["Microsoft Corporation"]},
    {"name": "Alphabet",       "ticker": "GOOGL", "sector": "software",               "aliases": ["Google", "Alphabet Inc."]},
    {"name": "Meta",           "ticker": "META",  "sector": "software",               "aliases": ["Meta Platforms", "Meta Platforms, Inc."]},
    {"name": "Amazon",         "ticker": "AMZN",  "sector": "cloud",                  "aliases": ["Amazon.com", "Amazon.com, Inc."]},
    {"name": "Tesla",          "ticker": "TSLA",  "sector": "automotive",             "aliases": ["Tesla, Inc."]},
    {"name": "Arista Networks","ticker": "ANET",  "sector": "networking",             "aliases": ["Arista Networks, Inc."]},
]


# Relationship map. Keys must match a canonical name above.
# Each value lists names of related companies grouped by relation_type.
ECOSYSTEM: dict[str, dict[str, list[str]]] = {
    "NVIDIA": {
        "competitor": ["AMD", "Intel", "Broadcom", "Qualcomm"],
        "customer":   ["Microsoft", "Alphabet", "Meta", "Amazon", "Tesla", "Supermicro", "Palantir"],
        "supplier":   ["TSMC", "Samsung", "SK Hynix", "Micron", "ASML"],
        "adjacent":   ["Marvell", "Arista Networks"],
    },
    "AMD": {
        "competitor": ["NVIDIA", "Intel", "Qualcomm"],
        "customer":   ["Microsoft", "Alphabet", "Meta", "Amazon", "Supermicro"],
        "supplier":   ["TSMC", "Samsung", "ASML"],
        "adjacent":   ["Broadcom", "Marvell"],
    },
    "Intel": {
        "competitor": ["AMD", "NVIDIA", "Qualcomm", "Broadcom"],
        "customer":   ["Microsoft", "Alphabet", "Amazon", "Meta", "Tesla", "Supermicro"],
        "supplier":   ["ASML", "Samsung"],
        "adjacent":   ["TSMC", "Marvell"],
    },
    "TSMC": {
        "competitor": ["Samsung", "Intel"],
        "customer":   ["NVIDIA", "AMD", "Qualcomm", "Broadcom", "Marvell"],
        "supplier":   ["ASML"],
        "adjacent":   ["SK Hynix", "Micron"],
    },
    "ASML": {
        "competitor": [],
        "customer":   ["TSMC", "Samsung", "Intel", "SK Hynix", "Micron"],
        "supplier":   [],
        "adjacent":   ["NVIDIA"],
    },
    "Samsung": {
        "competitor": ["SK Hynix", "Micron", "TSMC", "Intel"],
        "customer":   ["NVIDIA", "AMD", "Microsoft", "Alphabet", "Amazon", "Meta"],
        "supplier":   ["ASML"],
        "adjacent":   ["Broadcom", "Qualcomm"],
    },
    "SK Hynix": {
        "competitor": ["Samsung", "Micron"],
        "customer":   ["NVIDIA", "AMD", "Intel", "Microsoft", "Alphabet", "Amazon", "Meta"],
        "supplier":   ["ASML"],
        "adjacent":   ["TSMC"],
    },
    "Micron": {
        "competitor": ["Samsung", "SK Hynix"],
        "customer":   ["NVIDIA", "AMD", "Intel", "Microsoft", "Alphabet", "Amazon"],
        "supplier":   ["ASML"],
        "adjacent":   ["TSMC"],
    },
    "Broadcom": {
        "competitor": ["Marvell", "Qualcomm", "NVIDIA"],
        "customer":   ["Microsoft", "Alphabet", "Meta", "Amazon", "Arista Networks"],
        "supplier":   ["TSMC", "ASML"],
        "adjacent":   ["Intel"],
    },
    "Qualcomm": {
        "competitor": ["Broadcom", "Marvell", "NVIDIA", "AMD", "Intel"],
        "customer":   ["Samsung", "Microsoft", "Alphabet"],
        "supplier":   ["TSMC", "Samsung"],
        "adjacent":   [],
    },
    "Marvell": {
        "competitor": ["Broadcom", "Qualcomm"],
        "customer":   ["Alphabet", "Amazon", "Microsoft", "Meta", "Arista Networks"],
        "supplier":   ["TSMC", "ASML"],
        "adjacent":   ["NVIDIA"],
    },
    "Supermicro": {
        "competitor": [],
        "customer":   ["Microsoft", "Alphabet", "Amazon", "Meta", "Tesla"],
        "supplier":   ["NVIDIA", "AMD", "Intel", "Broadcom"],
        "adjacent":   ["Arista Networks", "Palantir"],
    },
    "Palantir": {
        "competitor": [],
        "customer":   ["Microsoft", "Alphabet"],
        "supplier":   ["NVIDIA", "Amazon", "Microsoft", "Alphabet"],
        "adjacent":   ["Tesla", "Supermicro"],
    },
    "Microsoft": {
        "competitor": ["Alphabet", "Amazon"],
        "customer":   [],
        "supplier":   ["NVIDIA", "AMD", "Intel", "Samsung", "SK Hynix", "Micron", "Supermicro"],
        "adjacent":   ["Meta", "Palantir"],
    },
    "Alphabet": {
        "competitor": ["Microsoft", "Amazon", "Meta"],
        "customer":   [],
        "supplier":   ["NVIDIA", "AMD", "Intel", "Samsung", "SK Hynix", "Micron", "Broadcom", "Marvell"],
        "adjacent":   ["Palantir", "Tesla"],
    },
    "Meta": {
        "competitor": ["Alphabet", "Microsoft"],
        "customer":   [],
        "supplier":   ["NVIDIA", "AMD", "Samsung", "SK Hynix", "Micron", "Broadcom", "Marvell"],
        "adjacent":   ["Palantir", "Tesla"],
    },
    "Amazon": {
        "competitor": ["Microsoft", "Alphabet"],
        "customer":   [],
        "supplier":   ["NVIDIA", "AMD", "Intel", "Samsung", "SK Hynix", "Micron", "Marvell"],
        "adjacent":   ["Palantir", "Supermicro"],
    },
    "Tesla": {
        "competitor": [],
        "customer":   [],
        "supplier":   ["NVIDIA", "Samsung", "TSMC", "Broadcom"],
        "adjacent":   ["Palantir"],
    },
    "Arista Networks": {
        "competitor": [],
        "customer":   ["Microsoft", "Alphabet", "Amazon", "Meta"],
        "supplier":   ["Broadcom", "Marvell"],
        "adjacent":   ["NVIDIA", "Supermicro"],
    },
}
