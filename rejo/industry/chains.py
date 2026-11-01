"""Industries, their value chains and their KPIs: the vocabulary every page, prompt and graph uses.

A static, reviewed table (code, not model output). Each GICS sub-industry belongs to exactly one industry and sits at
one default stage of that industry's value chain; a claim may refine the stage. The AI-infrastructure chain keeps the
old L1-L5 layers as stages, so nothing extracted before is lost."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Industry:
    slug: str
    name: str
    sector: str
    stages: tuple[str, ...]
    kpis: tuple[str, ...]
    subs: dict[str, str] = field(default_factory=dict)   # sub-industry -> stage
    blurb: str = ""


I = Industry
INDUSTRIES: tuple[Industry, ...] = (
    I("ai-infrastructure", "Semis & AI infrastructure", "Information Technology",
      ("Power & cooling", "Equipment", "Foundry & memory", "Chips", "Cloud & datacenter", "Models", "Apps"),
      ("revenue growth", "gross margin", "backlog", "capex", "HBM / wafer supply", "datacenter capacity", "lead times"),
      {"Semiconductor Materials & Equipment": "Equipment", "Semiconductors": "Chips", "Electronic Components": "Chips",
       "Technology Hardware, Storage & Peripherals": "Cloud & datacenter", "Communications Equipment": "Cloud & datacenter",
       "Electronic Manufacturing Services": "Foundry & memory", "Electronic Equipment & Instruments": "Equipment",
       "Technology Distributors": "Cloud & datacenter", "Data Center REITs": "Cloud & datacenter"},
      "From the power and tools that make chips to the clouds and models that use them."),
    I("software-internet", "Software & internet", "Information Technology",
      ("Infrastructure", "Platforms", "Applications", "Services", "Advertising & commerce"),
      ("ARR", "net revenue retention", "RPO", "seats", "operating margin", "AI attach"),
      {"Application Software": "Applications", "Systems Software": "Platforms", "Internet Services & Infrastructure": "Infrastructure",
       "IT Consulting & Other Services": "Services", "Interactive Media & Services": "Advertising & commerce",
       "Data Processing & Outsourced Services": "Services", "Health Care Technology": "Applications"}),
    I("telecom-media", "Telecom & media", "Communication Services",
      ("Networks & towers", "Carriers", "Cable & broadband", "Content", "Distribution & ads"),
      ("subscribers", "ARPU", "churn", "capex", "box office / streaming adds", "ad revenue"),
      {"Integrated Telecommunication Services": "Carriers", "Wireless Telecommunication Services": "Carriers",
       "Cable & Satellite": "Cable & broadband", "Movies & Entertainment": "Content", "Interactive Home Entertainment": "Content",
       "Broadcasting": "Distribution & ads", "Publishing": "Content", "Advertising": "Distribution & ads",
       "Telecom Tower REITs": "Networks & towers"}),
    I("pharma-biotech", "Pharma & biotech", "Health Care",
      ("Discovery", "Clinical trials", "Regulatory", "Manufacturing", "Launch & market access", "Payers"),
      ("trial readouts", "PDUFA dates", "scripts", "net price", "pipeline", "patent cliffs"),
      {"Pharmaceuticals": "Launch & market access", "Biotechnology": "Clinical trials"}),
    I("medtech-tools", "Medtech & life-science tools", "Health Care",
      ("Tools & reagents", "Devices", "Distribution", "Providers", "Payers"),
      ("procedure volumes", "organic growth", "orders", "approvals", "recalls"),
      {"Life Sciences Tools & Services": "Tools & reagents", "Health Care Equipment": "Devices", "Health Care Supplies": "Devices",
       "Health Care Distributors": "Distribution", "Health Care Services": "Providers", "Health Care Facilities": "Providers",
       "Managed Health Care": "Payers", "Health Care REITs": "Providers"}),
    I("oil-gas", "Oil & gas", "Energy",
      ("Upstream E&P", "Oilfield services", "Midstream", "Refining & marketing", "Integrated"),
      ("production", "realised price", "crack spread", "rig count", "breakeven", "buybacks"),
      {"Oil & Gas Exploration & Production": "Upstream E&P", "Oil & Gas Equipment & Services": "Oilfield services",
       "Oil & Gas Storage & Transportation": "Midstream", "Oil & Gas Refining & Marketing": "Refining & marketing",
       "Integrated Oil & Gas": "Integrated", "Coal & Consumable Fuels": "Upstream E&P"}),
    I("utilities-power", "Utilities & power", "Utilities",
      ("Generation", "Transmission", "Distribution", "Retail & trading"),
      ("rate base", "load growth", "PPAs", "allowed ROE", "capex plan", "datacenter demand"),
      {"Electric Utilities": "Distribution", "Multi-Utilities": "Distribution", "Independent Power Producers & Energy Traders": "Generation",
       "Water Utilities": "Distribution", "Gas Utilities": "Distribution", "Heavy Electrical Equipment": "Generation"}),
    I("banks", "Banks & lending", "Financials",
      ("Funding & deposits", "Lending", "Credit", "Fees & markets", "Capital"),
      ("NII", "NIM", "deposits", "loan growth", "charge-offs", "CET1"),
      {"Diversified Banks": "Lending", "Regional Banks": "Lending", "Consumer Finance": "Credit",
       "Investment Banking & Brokerage": "Fees & markets", "Diversified Capital Markets": "Fees & markets",
       "Multi-Sector Holdings": "Capital"}),
    I("payments-markets", "Payments, exchanges & asset managers", "Financials",
      ("Payments", "Exchanges & data", "Asset management", "Custody"),
      ("payment volume", "take rate", "trading volumes", "AUM", "net flows"),
      {"Transaction & Payment Processing Services": "Payments", "Financial Exchanges & Data": "Exchanges & data",
       "Asset Management & Custody Banks": "Asset management"}),
    I("insurance", "Insurance", "Financials",
      ("Underwriting", "Distribution", "Reinsurance", "Investments"),
      ("combined ratio", "premium growth", "catastrophe losses", "reserve development", "investment yield"),
      {"Property & Casualty Insurance": "Underwriting", "Life & Health Insurance": "Underwriting", "Multi-line Insurance": "Underwriting",
       "Insurance Brokers": "Distribution", "Reinsurance": "Reinsurance"}),
    I("industrials-aero", "Aerospace, defense & machinery", "Industrials",
      ("Components", "Systems & machinery", "Primes & OEMs", "Aftermarket & services"),
      ("backlog", "book-to-bill", "orders", "deliveries", "margins", "defense budgets"),
      {"Aerospace & Defense": "Primes & OEMs", "Industrial Machinery & Supplies & Components": "Components",
       "Electrical Components & Equipment": "Components", "Industrial Conglomerates": "Systems & machinery",
       "Construction Machinery & Heavy Transportation Equipment": "Primes & OEMs", "Agricultural & Farm Machinery": "Primes & OEMs",
       "Trading Companies & Distributors": "Aftermarket & services", "Building Products": "Components",
       "Construction & Engineering": "Systems & machinery", "Environmental & Facilities Services": "Aftermarket & services",
       "Diversified Support Services": "Aftermarket & services", "Research & Consulting Services": "Aftermarket & services",
       "Human Resource & Employment Services": "Aftermarket & services"}),
    I("transport", "Transport & logistics", "Industrials",
      ("Freight & parcel", "Rail", "Trucking", "Airlines", "Ground mobility"),
      ("volumes", "yields", "load factor", "operating ratio", "fuel costs"),
      {"Air Freight & Logistics": "Freight & parcel", "Rail Transportation": "Rail", "Cargo Ground Transportation": "Trucking",
       "Passenger Airlines": "Airlines", "Passenger Ground Transportation": "Ground mobility"}),
    I("autos-ev", "Autos & EV", "Consumer Discretionary",
      ("Materials & batteries", "Components", "OEMs", "Dealers & finance"),
      ("deliveries", "ASP", "EV mix", "inventory days", "incentives", "tariffs"),
      {"Automobile Manufacturers": "OEMs", "Automotive Parts & Equipment": "Components", "Automotive Retail": "Dealers & finance"}),
    I("retail-consumer", "Retail, leisure & consumer brands", "Consumer Discretionary",
      ("Brands", "Distribution", "Retailers", "Travel & leisure", "Housing"),
      ("comps", "traffic", "gross margin", "inventory", "bookings", "RevPAR"),
      {"Broadline Retail": "Retailers", "Apparel Retail": "Retailers", "Other Specialty Retail": "Retailers",
       "Home Improvement Retail": "Retailers", "Computer & Electronics Retail": "Retailers", "Homefurnishing Retail": "Retailers",
       "Apparel, Accessories & Luxury Goods": "Brands", "Footwear": "Brands", "Consumer Electronics": "Brands",
       "Leisure Products": "Brands", "Distributors": "Distribution", "Restaurants": "Travel & leisure",
       "Hotels, Resorts & Cruise Lines": "Travel & leisure", "Casinos & Gaming": "Travel & leisure",
       "Specialized Consumer Services": "Travel & leisure", "Homebuilding": "Housing", "Hotel & Resort REITs": "Travel & leisure"}),
    I("staples", "Food, beverage & household", "Consumer Staples",
      ("Agriculture", "Brands & producers", "Distribution", "Grocery & mass retail"),
      ("organic growth", "price/mix", "volumes", "input costs", "GLP-1 impact"),
      {"Packaged Foods & Meats": "Brands & producers", "Soft Drinks & Non-alcoholic Beverages": "Brands & producers",
       "Household Products": "Brands & producers", "Personal Care Products": "Brands & producers", "Distillers & Vintners": "Brands & producers",
       "Brewers": "Brands & producers", "Tobacco": "Brands & producers", "Agricultural Products & Services": "Agriculture",
       "Food Distributors": "Distribution", "Food Retail": "Grocery & mass retail",
       "Consumer Staples Merchandise Retail": "Grocery & mass retail"}),
    I("materials-mining", "Materials, chemicals & mining", "Materials",
      ("Mining", "Metals", "Chemicals", "Packaging & building materials"),
      ("commodity prices", "volumes", "cash costs", "spreads", "capacity utilisation"),
      {"Copper": "Mining", "Gold": "Mining", "Diversified Metals & Mining": "Mining", "Steel": "Metals",
       "Specialty Chemicals": "Chemicals", "Commodity Chemicals": "Chemicals", "Diversified Chemicals": "Chemicals",
       "Industrial Gases": "Chemicals", "Fertilizers & Agricultural Chemicals": "Chemicals",
       "Construction Materials": "Packaging & building materials", "Paper & Plastic Packaging Products & Materials": "Packaging & building materials",
       "Metal, Glass & Plastic Containers": "Packaging & building materials"}),
    I("real-estate", "Real estate", "Real Estate",
      ("Development", "Residential", "Commercial", "Specialty", "Services"),
      ("occupancy", "same-store NOI", "rent growth", "cap rates", "FFO"),
      {"Multi-Family Residential REITs": "Residential", "Single-Family Residential REITs": "Residential",
       "Retail REITs": "Commercial", "Office REITs": "Commercial", "Industrial REITs": "Commercial",
       "Self-Storage REITs": "Specialty", "Timber REITs": "Specialty", "Other Specialized REITs": "Specialty",
       "Real Estate Services": "Services"}),
    I("blockchain", "Blockchain & digital assets", "Digital Assets",
      ("Base layers", "Infrastructure", "DeFi", "Stablecoins & RWA", "Apps", "On/off-ramps & treasuries"),
      ("tvl", "tvl_change_7d", "fees_7d", "price_change_7d", "price vs 20-day average", "stablecoin supply", "staked share",
       "token unlocks", "active addresses"),
      {}, "Chains, protocols, tokens and stablecoins, plus the listed companies that bridge them to markets (exchanges, "
          "miners, treasury holders). Not a GICS sector: entities are placed here by rejo's chain universe."),
)

BY_SLUG = {i.slug: i for i in INDUSTRIES}
_SUB = {sub: (i, stage) for i in INDUSTRIES for sub, stage in i.subs.items()}
_SECTOR_DEFAULT = {"Information Technology": "software-internet", "Communication Services": "telecom-media",
                   "Health Care": "medtech-tools", "Energy": "oil-gas", "Utilities": "utilities-power", "Financials": "banks",
                   "Industrials": "industrials-aero", "Consumer Discretionary": "retail-consumer", "Consumer Staples": "staples",
                   "Materials": "materials-mining", "Real Estate": "real-estate"}
# Old AI-stack layers -> stages of the AI-infrastructure chain.
LAYER_STAGE = {"L1": "Power & cooling", "L2": "Chips", "L3": "Cloud & datacenter", "L4": "Models", "L5": "Apps"}


def industry_of(sector: str | None, sub_industry: str | None) -> Industry | None:
    if sub_industry and sub_industry in _SUB:
        return _SUB[sub_industry][0]
    return BY_SLUG.get(_SECTOR_DEFAULT.get(sector or "", ""))


def stage_of(sector: str | None, sub_industry: str | None) -> str | None:
    if sub_industry and sub_industry in _SUB:
        return _SUB[sub_industry][1]
    ind = industry_of(sector, sub_industry)
    return ind.stages[0] if ind else None


def stage_index(ind: Industry, stage: str | None) -> int:
    try:
        return ind.stages.index(stage or "")
    except ValueError:
        return len(ind.stages)


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def tree() -> list[dict]:
    """sector -> industries -> sub-industries (static part)."""
    out: dict[str, dict] = {}
    for i in INDUSTRIES:
        sec = out.setdefault(i.sector, {"sector": i.sector, "industries": []})
        sec["industries"].append({"slug": i.slug, "name": i.name, "stages": list(i.stages), "kpis": list(i.kpis),
                                  "subs": sorted(i.subs), "blurb": i.blurb})
    return list(out.values())


def prompt_block(slugs: list[str]) -> str:
    """The industries' stages and KPIs, for extraction / question / thesis prompts."""
    lines = []
    for s in slugs:
        i = BY_SLUG.get(s)
        if i:
            lines.append(f"- {i.name}: value chain {' -> '.join(i.stages)}; KPIs: {', '.join(i.kpis)}")
    return "\n".join(lines)
