"""Company signals: dated, public, company-material events about firms and the people who run them.

SEC ownership filings (Forms 3/4/5/144, Schedule 13D/13G) and 8-K items, parsed by code. No model is called and nothing
is spent: every signal is a rule over a filing, published as a cited claim (rejo/signals/publish.py).

What is deliberately not collected: home addresses, family, relationships, health rumours, locations or travel. SEC XML
carries addresses and ownership notes ("by spouse"); the parser never returns them and the raw XML is never stored."""

SOURCE = "rejo:company-signals"

# kind -> label
KINDS = {
    "cluster_buy": "Several insiders buying",
    "exec_buy": "CEO/CFO purchase",
    "unusual_sale": "Unusual insider sale",
    "planned_sale": "Large planned sale",
    "new_13d": "Activist-type stake (13D)",
    "stake_taken": "Company took a stake",
    "exec_change": "Executive or board change",
    "auditor_change": "Auditor change",
    "non_reliance": "Past financials unreliable",
}
