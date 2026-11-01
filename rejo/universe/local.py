"""Home-market language for non-US companies: local press covers them earlier and deeper than English wires.

COUNTRY_LANG: country -> (Google News hl, gl, ceid) edition.
LOCAL_NAME: ticker -> the company's name as local press writes it (native script where it differs).
"""

from __future__ import annotations

COUNTRY_LANG: dict[str, tuple[str, str, str]] = {
    "Japan": ("ja", "JP", "JP:ja"), "South Korea": ("ko", "KR", "KR:ko"), "Taiwan": ("zh-TW", "TW", "TW:zh-Hant"),
    "China": ("zh-CN", "CN", "CN:zh-Hans"), "Germany": ("de", "DE", "DE:de"), "France": ("fr", "FR", "FR:fr"),
    "Netherlands": ("nl", "NL", "NL:nl"), "Switzerland": ("de", "CH", "CH:de"), "Italy": ("it", "IT", "IT:it"),
    "Spain": ("es", "ES", "ES:es"), "Sweden": ("sv", "SE", "SE:sv"), "Finland": ("fi", "FI", "FI:fi"),
    "Denmark": ("da", "DK", "DK:da"), "Norway": ("no", "NO", "NO:no"), "Belgium": ("fr", "BE", "BE:fr"),
    "Brazil": ("pt-BR", "BR", "BR:pt-419"), "Argentina": ("es-419", "AR", "AR:es-419"), "India": ("en-IN", "IN", "IN:en"),
    "Canada": ("en-CA", "CA", "CA:en"), "United Kingdom": ("en-GB", "GB", "GB:en"), "Australia": ("en-AU", "AU", "AU:en"),
    "Singapore": ("en-SG", "SG", "SG:en"), "Luxembourg": ("fr", "FR", "FR:fr"),
}

LOCAL_NAME: dict[str, str] = {
    "TSM": "台積電", "2317.TW": "鴻海", "2454.TW": "聯發科", "ASX": "日月光", "UMC": "聯電",
    "005930.KS": "삼성전자", "000660.KS": "SK하이닉스",
    "8035.T": "東京エレクトロン", "6857.T": "アドバンテスト", "SONY": "ソニーグループ", "9984.T": "ソフトバンクグループ",
    "TM": "トヨタ自動車", "HMC": "本田技研工業", "MUFG": "三菱UFJフィナンシャル・グループ", "TAK": "武田薬品工業",
    "HTHIY": "日立製作所", "MHVYF": "三菱重工業",
    "TCEHY": "腾讯", "BABA": "阿里巴巴", "PDD": "拼多多", "JD": "京东", "BIDU": "百度", "NTES": "网易", "BYDDY": "比亚迪",
    "SAP": "SAP", "SIEGY": "Siemens", "MBGYY": "Mercedes-Benz", "BMWYY": "BMW", "VWAGY": "Volkswagen", "ADDYY": "adidas",
    "IFNNY": "Infineon", "BASFY": "BASF", "ALIZY": "Allianz", "RNMBY": "Rheinmetall", "DTEGY": "Deutsche Telekom",
    "SMMNY": "Siemens Healthineers", "LVMUY": "LVMH", "HESAY": "Hermès", "LRLCY": "L'Oréal", "SNY": "Sanofi",
    "TTE": "TotalEnergies", "EADSY": "Airbus", "SAFRY": "Safran", "SBGSY": "Schneider Electric", "IDEXY": "Inditex",
    "SAN": "Banco Santander", "IBDRY": "Iberdrola", "ENLAY": "Enel", "RACE": "Ferrari", "STLA": "Stellantis",
    "NVO": "Novo Nordisk", "ERIC": "Ericsson", "NOK": "Nokia", "ATLKY": "Atlas Copco", "EQNR": "Equinor",
    "PBR": "Petrobras", "VALE": "Vale", "NU": "Nubank", "MELI": "Mercado Libre", "ASML": "ASML", "PHG": "Philips",
    "ING": "ING", "NVS": "Novartis", "RHHBY": "Roche", "UBS": "UBS", "NSRGY": "Nestlé", "ABBNY": "ABB",
}


def edition(country: str | None) -> tuple[str, str, str] | None:
    """Google News edition for a non-US home market (None for US companies: the default edition covers them)."""
    if not country or country == "United States":
        return None
    return COUNTRY_LANG.get(country)
