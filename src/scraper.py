import re, time, random
import requests
import html5lib
import elementpath
from xml.etree import ElementTree as ET
from urllib.parse import urlparse, urlunparse
import phonenumbers
from typing import Dict, Any, List, Optional, Tuple

from src.storage import load_yaml_defaults, get_all_xpaths_for_site

UA_LIST = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.3 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36",
]

BASE_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
    "DNT": "1",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}

def fetch(url: str) -> Tuple[Optional[str], int]:
    # Return (html_text or None, status_code or 0)
    for i, ua in enumerate(UA_LIST):
        headers = dict(BASE_HEADERS)
        headers["User-Agent"] = ua
        try:
            resp = requests.get(url, headers=headers, timeout=25, allow_redirects=True)
            status = resp.status_code
            # Always return text if available, even on non-200, to reduce hard failures
            text = None
            if resp.text:
                text = resp.text
            else:
                # Fallback decode
                try:
                    text = resp.content.decode(resp.encoding or "utf-8", errors="ignore")
                except Exception:
                    text = None
            if text:
                return text, status
        except Exception:
            # try next UA
            time.sleep(0.4)
            continue
    return None, 0

def strip_namespaces(elem: ET.Element):
    for el in elem.iter():
        if '}' in el.tag:
            el.tag = el.tag.split('}', 1)[1]
        for k in list(el.attrib.keys()):
            if '}' in k:
                v = el.attrib.pop(k)
                el.attrib[k.split('}', 1)[1]] = v

def to_doc(html_text: str) -> Optional[ET.Element]:
    try:
        root = html5lib.parse(html_text, treebuilder="etree")
        strip_namespaces(root)
        return root
    except Exception:
        return None

def norm_ws(s: str) -> str:
    return re.sub(r"\\s+", " ", (s or "").strip())

def normalize_phone(s: str) -> str:
    s = (s or "").strip()
    try:
        p = phonenumbers.parse(s, "US")
        if phonenumbers.is_valid_number(p):
            return phonenumbers.format_number(p, phonenumbers.PhoneNumberFormat.NATIONAL)
    except Exception:
        pass
    digits = re.sub(r"\\D+", "", s)
    return digits

def canonical_href(h: str) -> str:
    if not h:
        return ""
    try:
        u = urlparse(h.strip())
        return urlunparse((u.scheme, u.netloc, u.path, "", "", ""))
    except Exception:
        return h.strip()

def element_string_value(node: ET.Element) -> str:
    parts = []
    def _walk(n):
        if n.text:
            parts.append(n.text)
        for c in list(n):
            _walk(c)
            if c.tail:
                parts.append(c.tail)
    _walk(node)
    return norm_ws("".join(parts))

def xpath_select(doc: ET.Element, xpath: str) -> List[Any]:
    try:
        return list(elementpath.select(doc, xpath))
    except Exception:
        return []

def extract_first(doc: ET.Element, xpath: str) -> str:
    nodes = xpath_select(doc, xpath)
    if not nodes:
        return ""
    n = nodes[0]
    if isinstance(n, ET.Element):
        return element_string_value(n)
    return norm_ws(str(n))

def extract_all_text(doc: ET.Element, xpath: str, limit: int = 10) -> List[str]:
    out = []
    nodes = xpath_select(doc, xpath)
    for n in nodes[:limit]:
        if isinstance(n, ET.Element):
            out.append(element_string_value(n))
        else:
            out.append(norm_ws(str(n)))
    return [x for x in out if x]

def extract_anchor_first(doc: ET.Element, xpath: str) -> Dict[str, str]:
    nodes = xpath_select(doc, xpath)
    if not nodes:
        return {"anchor": "", "href": ""}
    n = nodes[0]
    if isinstance(n, ET.Element):
        return {"anchor": element_string_value(n), "href": canonical_href(n.get("href",""))}
    # attribute or string case
    s = norm_ws(str(n))
    if s and s.startswith("http"):
        return {"anchor": "", "href": canonical_href(s)}
    return {"anchor": s, "href": ""}

def extract_anchor_all(doc: ET.Element, xpath: str, limit: int = 10) -> List[Dict[str,str]]:
    out = []
    nodes = xpath_select(doc, xpath)
    for n in nodes[:limit]:
        if isinstance(n, ET.Element):
            out.append({"anchor": element_string_value(n), "href": canonical_href(n.get("href",""))})
        else:
            s = norm_ws(str(n))
            if s.startswith("http"):
                out.append({"anchor": "", "href": canonical_href(s)})
            else:
                out.append({"anchor": s, "href": ""})
    return [x for x in out if (x.get("anchor") or x.get("href"))]

def choose_yelp_page_type(doc, yelp_defaults: Dict[str, Any]) -> Dict[str, Any]:
    page_types = yelp_defaults.get("page_types", [])
    for pt in page_types:
        det = pt.get("detect")
        if not det:
            continue
        found = xpath_select(doc, det)
        if found:
            return pt
    return page_types[0] if page_types else {}

def select_xpath_list(site: str, field: str, doc) -> List[Dict[str, Any]]:
    db_map = get_all_xpaths_for_site(site)
    if field in (db_map or {}):
        return sorted(db_map[field], key=lambda x: x.get("priority", 999999))
    d = load_yaml_defaults() or {}
    if site == "yelp":
        yelp_d = d.get("yelp", {})
        pt = choose_yelp_page_type(doc, yelp_d)
        fields = pt.get("fields", {})
        return fields.get(field, [])
    else:
        site_d = (d.get(site, {}) or {})
        return site_d.get(field, [])

def extract_field(site: str, field: str, doc) -> Dict[str, Any]:
    items = select_xpath_list(site, field, doc)
    if field == "website":
        for it in items:
            res = extract_anchor_first(doc, it.get("xpath",""))
            if res.get("anchor") or res.get("href"):
                return res
        return {"anchor": "", "href": ""}
    else:
        for it in items:
            val = extract_first(doc, it.get("xpath",""))
            if val:
                return {"value": val}
        return {"value": ""}

def compare(field: str, extracted: Dict[str, Any], ssot: Dict[str, str]) -> bool:
    if field == "phone":
        return normalize_phone(extracted.get("value","")) == normalize_phone(ssot.get("phone",""))
    if field == "website":
        return canonical_href(extracted.get("href","")) == canonical_href(ssot.get("website",""))
    if field == "address":
        a = re.sub(r"[,\\n]", " ", extracted.get("value","")).lower().strip()
        b = re.sub(r"[,\\n]", " ", ssot.get("address","")).lower().strip()
        return re.sub(r"\\s+", " ", a) == re.sub(r"\\s+", " ", b)
    if field == "name":
        return extracted.get("value","").strip().lower() == (ssot.get("name","").strip().lower())
    if field == "hours":
        A = re.sub(r"\\s+", " ", extracted.get("value","").lower().strip())
        B = re.sub(r"\\s+", " ", (ssot.get("hours","") or "").lower().strip())
        return (A == B) if (A or B) else False
    return False

def scrape_url(url: str):
    html_text, status = fetch(url)
    if not html_text:
        return None, status
    return to_doc(html_text), status

def scan_client(client: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    ssot = {
        "name": client.get("ssot_name",""),
        "address": client.get("ssot_address",""),
        "phone": client.get("ssot_phone",""),
        "website": client.get("ssot_website",""),
        "hours": client.get("ssot_hours",""),
    }
    site_urls = {
        "google": client.get("url_google",""),
        "apple": client.get("url_apple",""),
        "bing": client.get("url_bing",""),
        "yelp": client.get("url_yelp",""),
        "yahoo": client.get("url_yahoo",""),
    }

    out: Dict[str, Dict[str, Any]] = {}
    for site, url in site_urls.items():
        site_data = { "name": {}, "address": {}, "phone": {}, "website": {}, "hours": {} }
        if not url:
            out[site] = site_data
            continue
        time.sleep(random.uniform(0.8, 1.8))
        doc, status = scrape_url(url)
        if doc is None:
            out[site] = site_data
            continue
        for field in ["name","address","phone","website","hours"]:
            extracted = extract_field(site, field, doc)
            site_data[field] = extracted
            try:
                site_data[field]["match"] = compare(field, extracted, ssot)
            except Exception:
                site_data[field]["match"] = False
        out[site] = site_data
    return out

def test_xpath_on_url(url: str, xpath: str, field: str, want_all: bool = True):
    doc, status = scrape_url(url)
    if doc is None:
        return {"ok": False, "error": f"Failed to fetch or parse HTML (status {status})"}
    if field == "website":
        if want_all:
            results = extract_anchor_all(doc, xpath, limit=20)
            return {"ok": True, "status": status, "results": results}
        else:
            res = extract_anchor_first(doc, xpath)
            return {"ok": True, "status": status, "result": res}
    else:
        if want_all:
            vals = extract_all_text(doc, xpath, limit=50)
            return {"ok": True, "status": status, "results": vals}
        else:
            val = extract_first(doc, xpath)
            return {"ok": True, "status": status, "result": {"value": val}}
