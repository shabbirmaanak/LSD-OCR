"""
Minimal, offline, self-contained IP -> country/continent lookup for the
admin usage dashboard. No third-party geolocation API is called at request
time (consistent with this project's "data stays with the community"
stance) -- the whole lookup table is a small binary file bundled in the
repo (backend/data/geoip_country_ipv4.dat.gz), built once from the public
domain IPv4-to-country ranges published by the MIT-licensed
sapics/ip-location-db project (itself derived from DB-IP's free lite data).
IPv6 addresses are not covered and simply resolve to None.

To refresh the data later: download a fresh
geolite2-country-ipv4.csv/dbip-country-ipv4.csv from that project, and
re-run the same start/end/country packing used to build the .dat.gz here.
"""

import gzip
import os
import socket
import struct
from typing import Optional, Tuple

_DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "geoip_country_ipv4.dat.gz")
_RECORD_SIZE = 10  # 4 bytes start IP + 4 bytes end IP + 2 bytes country code

_buf: bytes = b""
_count: int = 0
_loaded = False


def _ensure_loaded() -> None:
    global _buf, _count, _loaded
    if _loaded:
        return
    _loaded = True
    try:
        with gzip.open(_DATA_PATH, "rb") as f:
            _buf = f.read()
        _count = len(_buf) // _RECORD_SIZE
    except Exception as e:
        print(f"GeoIP data load failed (non-fatal): {e}")
        _buf = b""
        _count = 0


def _record_at(idx: int) -> Tuple[int, int, str]:
    start, end, code = struct.unpack_from("!II2s", _buf, idx * _RECORD_SIZE)
    return start, end, code.decode("ascii")


def _ip_to_int(ip: str) -> Optional[int]:
    try:
        return struct.unpack("!I", socket.inet_aton(ip.strip()))[0]
    except (OSError, ValueError):
        return None


def lookup_country_code(ip: str) -> Optional[str]:
    """Returns the ISO 3166-1 alpha-2 country code for an IPv4 address, or
    None for private/reserved ranges, IPv6 addresses, or a gap in the data."""
    _ensure_loaded()
    if not _count:
        return None
    ip_int = _ip_to_int(ip)
    if ip_int is None:
        return None

    lo, hi, result_idx = 0, _count - 1, -1
    while lo <= hi:
        mid = (lo + hi) // 2
        start = struct.unpack_from("!I", _buf, mid * _RECORD_SIZE)[0]
        if start <= ip_int:
            result_idx = mid
            lo = mid + 1
        else:
            hi = mid - 1

    if result_idx == -1:
        return None
    start, end, code = _record_at(result_idx)
    return code if start <= ip_int <= end else None


def lookup(ip: str) -> Optional[Tuple[str, str, str]]:
    """Returns (country_code, country_name, continent) for an IPv4 address,
    or None if it can't be resolved."""
    code = lookup_country_code(ip)
    if code is None:
        return None
    info = COUNTRY_INFO.get(code)
    if info is None:
        return (code, code, "Unknown")
    name, continent = info
    return (code, name, continent)


COUNTRY_INFO = {
    'AD': ('Andorra', 'Europe'),
    'AE': ('United Arab Emirates', 'Asia'),
    'AF': ('Afghanistan', 'Asia'),
    'AG': ('Antigua and Barbuda', 'North America'),
    'AI': ('Anguilla', 'North America'),
    'AL': ('Albania', 'Europe'),
    'AM': ('Armenia', 'Asia'),
    'AO': ('Angola', 'Africa'),
    'AQ': ('Antarctica', 'Antarctica'),
    'AR': ('Argentina', 'South America'),
    'AS': ('American Samoa', 'Oceania'),
    'AT': ('Austria', 'Europe'),
    'AU': ('Australia', 'Oceania'),
    'AW': ('Aruba', 'North America'),
    'AX': ('Åland Islands', 'Europe'),
    'AZ': ('Azerbaijan', 'Asia'),
    'BA': ('Bosnia and Herzegovina', 'Europe'),
    'BB': ('Barbados', 'North America'),
    'BD': ('Bangladesh', 'Asia'),
    'BE': ('Belgium', 'Europe'),
    'BF': ('Burkina Faso', 'Africa'),
    'BG': ('Bulgaria', 'Europe'),
    'BH': ('Bahrain', 'Asia'),
    'BI': ('Burundi', 'Africa'),
    'BJ': ('Benin', 'Africa'),
    'BL': ('Saint Barthélemy', 'North America'),
    'BM': ('Bermuda', 'North America'),
    'BN': ('Brunei', 'Asia'),
    'BO': ('Bolivia', 'South America'),
    'BQ': ('Bonaire, Sint Eustatius and Saba', 'North America'),
    'BR': ('Brazil', 'South America'),
    'BS': ('Bahamas', 'North America'),
    'BT': ('Bhutan', 'Asia'),
    'BV': ('Bouvet Island', 'Antarctica'),
    'BW': ('Botswana', 'Africa'),
    'BY': ('Belarus', 'Europe'),
    'BZ': ('Belize', 'North America'),
    'CA': ('Canada', 'North America'),
    'CC': ('Cocos (Keeling) Islands', 'Asia'),
    'CD': ('DR Congo', 'Africa'),
    'CF': ('Central African Republic', 'Africa'),
    'CG': ('Congo', 'Africa'),
    'CH': ('Switzerland', 'Europe'),
    'CI': ("Côte d'Ivoire", 'Africa'),
    'CK': ('Cook Islands', 'Oceania'),
    'CL': ('Chile', 'South America'),
    'CM': ('Cameroon', 'Africa'),
    'CN': ('China', 'Asia'),
    'CO': ('Colombia', 'South America'),
    'CR': ('Costa Rica', 'North America'),
    'CU': ('Cuba', 'North America'),
    'CV': ('Cape Verde', 'Africa'),
    'CW': ('Curaçao', 'North America'),
    'CX': ('Christmas Island', 'Asia'),
    'CY': ('Cyprus', 'Asia'),
    'CZ': ('Czechia', 'Europe'),
    'DE': ('Germany', 'Europe'),
    'DJ': ('Djibouti', 'Africa'),
    'DK': ('Denmark', 'Europe'),
    'DM': ('Dominica', 'North America'),
    'DO': ('Dominican Republic', 'North America'),
    'DZ': ('Algeria', 'Africa'),
    'EC': ('Ecuador', 'South America'),
    'EE': ('Estonia', 'Europe'),
    'EG': ('Egypt', 'Africa'),
    'EH': ('Western Sahara', 'Africa'),
    'ER': ('Eritrea', 'Africa'),
    'ES': ('Spain', 'Europe'),
    'ET': ('Ethiopia', 'Africa'),
    'FI': ('Finland', 'Europe'),
    'FJ': ('Fiji', 'Oceania'),
    'FK': ('Falkland Islands (Malvinas)', 'South America'),
    'FM': ('Micronesia', 'Oceania'),
    'FO': ('Faroe Islands', 'Europe'),
    'FR': ('France', 'Europe'),
    'GA': ('Gabon', 'Africa'),
    'GB': ('United Kingdom', 'Europe'),
    'GD': ('Grenada', 'North America'),
    'GE': ('Georgia', 'Asia'),
    'GF': ('French Guiana', 'South America'),
    'GG': ('Guernsey', 'Europe'),
    'GH': ('Ghana', 'Africa'),
    'GI': ('Gibraltar', 'Europe'),
    'GL': ('Greenland', 'North America'),
    'GM': ('Gambia', 'Africa'),
    'GN': ('Guinea', 'Africa'),
    'GP': ('Guadeloupe', 'North America'),
    'GQ': ('Equatorial Guinea', 'Africa'),
    'GR': ('Greece', 'Europe'),
    'GS': ('South Georgia and the South Sandwich Islands', 'South America'),
    'GT': ('Guatemala', 'North America'),
    'GU': ('Guam', 'Oceania'),
    'GW': ('Guinea-Bissau', 'Africa'),
    'GY': ('Guyana', 'South America'),
    'HK': ('Hong Kong', 'Asia'),
    'HM': ('Heard Island and McDonald Islands', 'Antarctica'),
    'HN': ('Honduras', 'North America'),
    'HR': ('Croatia', 'Europe'),
    'HT': ('Haiti', 'North America'),
    'HU': ('Hungary', 'Europe'),
    'ID': ('Indonesia', 'Asia'),
    'IE': ('Ireland', 'Europe'),
    'IL': ('Israel', 'Asia'),
    'IM': ('Isle of Man', 'Europe'),
    'IN': ('India', 'Asia'),
    'IO': ('British Indian Ocean Territory', 'Asia'),
    'IQ': ('Iraq', 'Asia'),
    'IR': ('Iran', 'Asia'),
    'IS': ('Iceland', 'Europe'),
    'IT': ('Italy', 'Europe'),
    'JE': ('Jersey', 'Europe'),
    'JM': ('Jamaica', 'North America'),
    'JO': ('Jordan', 'Asia'),
    'JP': ('Japan', 'Asia'),
    'KE': ('Kenya', 'Africa'),
    'KG': ('Kyrgyzstan', 'Asia'),
    'KH': ('Cambodia', 'Asia'),
    'KI': ('Kiribati', 'Oceania'),
    'KM': ('Comoros', 'Africa'),
    'KN': ('Saint Kitts and Nevis', 'North America'),
    'KP': ('North Korea', 'Asia'),
    'KR': ('South Korea', 'Asia'),
    'KW': ('Kuwait', 'Asia'),
    'KY': ('Cayman Islands', 'North America'),
    'KZ': ('Kazakhstan', 'Asia'),
    'LA': ("Lao People's Democratic Republic", 'Asia'),
    'LB': ('Lebanon', 'Asia'),
    'LC': ('Saint Lucia', 'North America'),
    'LI': ('Liechtenstein', 'Europe'),
    'LK': ('Sri Lanka', 'Asia'),
    'LR': ('Liberia', 'Africa'),
    'LS': ('Lesotho', 'Africa'),
    'LT': ('Lithuania', 'Europe'),
    'LU': ('Luxembourg', 'Europe'),
    'LV': ('Latvia', 'Europe'),
    'LY': ('Libya', 'Africa'),
    'MA': ('Morocco', 'Africa'),
    'MC': ('Monaco', 'Europe'),
    'MD': ('Moldova', 'Europe'),
    'ME': ('Montenegro', 'Europe'),
    'MF': ('Saint Martin (French part)', 'North America'),
    'MG': ('Madagascar', 'Africa'),
    'MH': ('Marshall Islands', 'Oceania'),
    'MK': ('North Macedonia', 'Europe'),
    'ML': ('Mali', 'Africa'),
    'MM': ('Myanmar', 'Asia'),
    'MN': ('Mongolia', 'Asia'),
    'MO': ('Macao', 'Asia'),
    'MP': ('Northern Mariana Islands', 'Oceania'),
    'MQ': ('Martinique', 'North America'),
    'MR': ('Mauritania', 'Africa'),
    'MS': ('Montserrat', 'North America'),
    'MT': ('Malta', 'Europe'),
    'MU': ('Mauritius', 'Africa'),
    'MV': ('Maldives', 'Asia'),
    'MW': ('Malawi', 'Africa'),
    'MX': ('Mexico', 'North America'),
    'MY': ('Malaysia', 'Asia'),
    'MZ': ('Mozambique', 'Africa'),
    'NA': ('Namibia', 'Africa'),
    'NC': ('New Caledonia', 'Oceania'),
    'NE': ('Niger', 'Africa'),
    'NF': ('Norfolk Island', 'Oceania'),
    'NG': ('Nigeria', 'Africa'),
    'NI': ('Nicaragua', 'North America'),
    'NL': ('Netherlands', 'Europe'),
    'NO': ('Norway', 'Europe'),
    'NP': ('Nepal', 'Asia'),
    'NR': ('Nauru', 'Oceania'),
    'NU': ('Niue', 'Oceania'),
    'NZ': ('New Zealand', 'Oceania'),
    'OM': ('Oman', 'Asia'),
    'PA': ('Panama', 'North America'),
    'PE': ('Peru', 'South America'),
    'PF': ('French Polynesia', 'Oceania'),
    'PG': ('Papua New Guinea', 'Oceania'),
    'PH': ('Philippines', 'Asia'),
    'PK': ('Pakistan', 'Asia'),
    'PL': ('Poland', 'Europe'),
    'PM': ('Saint Pierre and Miquelon', 'North America'),
    'PN': ('Pitcairn', 'Oceania'),
    'PR': ('Puerto Rico', 'North America'),
    'PS': ('Palestine', 'Asia'),
    'PT': ('Portugal', 'Europe'),
    'PW': ('Palau', 'Oceania'),
    'PY': ('Paraguay', 'South America'),
    'QA': ('Qatar', 'Asia'),
    'RE': ('Réunion', 'Africa'),
    'RO': ('Romania', 'Europe'),
    'RS': ('Serbia', 'Europe'),
    'RU': ('Russia', 'Europe'),
    'RW': ('Rwanda', 'Africa'),
    'SA': ('Saudi Arabia', 'Asia'),
    'SB': ('Solomon Islands', 'Oceania'),
    'SC': ('Seychelles', 'Africa'),
    'SD': ('Sudan', 'Africa'),
    'SE': ('Sweden', 'Europe'),
    'SG': ('Singapore', 'Asia'),
    'SH': ('Saint Helena, Ascension and Tristan da Cunha', 'Africa'),
    'SI': ('Slovenia', 'Europe'),
    'SJ': ('Svalbard and Jan Mayen', 'Europe'),
    'SK': ('Slovakia', 'Europe'),
    'SL': ('Sierra Leone', 'Africa'),
    'SM': ('San Marino', 'Europe'),
    'SN': ('Senegal', 'Africa'),
    'SO': ('Somalia', 'Africa'),
    'SR': ('Suriname', 'South America'),
    'SS': ('South Sudan', 'Africa'),
    'ST': ('Sao Tome and Principe', 'Africa'),
    'SV': ('El Salvador', 'North America'),
    'SX': ('Sint Maarten (Dutch part)', 'North America'),
    'SY': ('Syria', 'Asia'),
    'SZ': ('Eswatini', 'Africa'),
    'TC': ('Turks and Caicos Islands', 'North America'),
    'TD': ('Chad', 'Africa'),
    'TF': ('French Southern Territories', 'Antarctica'),
    'TG': ('Togo', 'Africa'),
    'TH': ('Thailand', 'Asia'),
    'TJ': ('Tajikistan', 'Asia'),
    'TK': ('Tokelau', 'Oceania'),
    'TL': ('Timor-Leste', 'Asia'),
    'TM': ('Turkmenistan', 'Asia'),
    'TN': ('Tunisia', 'Africa'),
    'TO': ('Tonga', 'Oceania'),
    'TR': ('Turkey', 'Asia'),
    'TT': ('Trinidad and Tobago', 'North America'),
    'TV': ('Tuvalu', 'Oceania'),
    'TW': ('Taiwan', 'Asia'),
    'TZ': ('Tanzania', 'Africa'),
    'UA': ('Ukraine', 'Europe'),
    'UG': ('Uganda', 'Africa'),
    'UM': ('United States Minor Outlying Islands', 'Oceania'),
    'US': ('United States', 'North America'),
    'UY': ('Uruguay', 'South America'),
    'UZ': ('Uzbekistan', 'Asia'),
    'VA': ('Vatican City', 'Europe'),
    'VC': ('Saint Vincent and the Grenadines', 'North America'),
    'VE': ('Venezuela', 'South America'),
    'VG': ('Virgin Islands, British', 'North America'),
    'VI': ('Virgin Islands, U.S.', 'North America'),
    'VN': ('Vietnam', 'Asia'),
    'VU': ('Vanuatu', 'Oceania'),
    'WF': ('Wallis and Futuna', 'Oceania'),
    'WS': ('Samoa', 'Oceania'),
    'XK': ('Kosovo', 'Europe'),
    'YE': ('Yemen', 'Asia'),
    'YT': ('Mayotte', 'Africa'),
    'ZA': ('South Africa', 'Africa'),
    'ZM': ('Zambia', 'Africa'),
    'ZW': ('Zimbabwe', 'Africa'),
}
