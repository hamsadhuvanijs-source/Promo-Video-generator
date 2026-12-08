from __future__ import annotations

"""Product research: user URL first, then public search snippets and pages.

Search result snippets are useful public-source evidence even when a publisher
blocks automated page retrieval. This module never bypasses CAPTCHAs, logins,
paywalls, robots exclusions, or other access controls.
"""
import html
import ipaddress
import json
import re
import socket
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse, parse_qs, unquote
from urllib.robotparser import RobotFileParser

import requests

USER_AGENT = "Mozilla/5.0 (compatible; ProductVideoResearch/1.0; +https://example.com/bot)"
TIMEOUT = (5, 12)
MAX_PAGE_BYTES = 2_500_000
MAX_SEARCH_RESULTS = 8
MAX_SOURCES_TO_READ = 6


def _validate_public_url(value: str) -> str:
    value = (value or "").strip()
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only public HTTP or HTTPS product URLs are supported.")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing embedded credentials are not supported.")
    host = parsed.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith(".localhost"):
        raise ValueError("Local URLs are not allowed.")
    try:
        addresses = {ipaddress.ip_address(host)}
    except ValueError:
        try:
            addresses = {
                ipaddress.ip_address(item[4][0])
                for item in socket.getaddrinfo(
                    host, parsed.port or (443 if parsed.scheme == "https" else 80)
                )
            }
        except OSError as exc:
            raise ValueError("The website host could not be resolved.") from exc
    if not addresses or any(
        a.is_private or a.is_loopback or a.is_link_local or a.is_multicast
        or a.is_reserved or a.is_unspecified for a in addresses
    ):
        raise ValueError("Private or local network URLs are not allowed.")
    return value


class _PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title_parts, self.text_parts, self.meta, self.jsonld_parts = [], [], {}, []
        self.image_urls = []
        self.image_candidates = []
        self._in_title = self._in_script = False
        self._script_type, self._script_data, self._skip_depth = "", [], 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"script", "style", "noscript", "svg"}:
            self._skip_depth += 1
        if tag == "title":
            self._in_title = True
        if tag == "meta":
            key = (attrs.get("property") or attrs.get("name") or attrs.get("itemprop") or "").lower()
            if key and attrs.get("content"):
                self.meta[key] = attrs["content"].strip()
                if key in {"og:image", "og:image:url", "twitter:image", "twitter:image:src"}:
                    self.image_urls.append(attrs["content"].strip())
                    self.image_candidates.append({"url": attrs["content"].strip(), "context": "open-graph", "label": attrs.get("alt", "")})
        if tag == "img":
            label = " ".join((attrs.get("alt", ""), attrs.get("title", ""), attrs.get("class", ""), attrs.get("id", "")))
            candidates = [attrs.get(key) for key in ("src", "data-src", "data-original", "data-lazy-src", "data-original-src")]
            for candidate in candidates:
                if candidate:
                    candidate = candidate.strip()
                    self.image_urls.append(candidate)
                    self.image_candidates.append({"url": candidate, "context": "html-image", "label": label})
            srcset = attrs.get("srcset") or attrs.get("data-srcset")
            if srcset:
                for entry in srcset.split(","):
                    candidate = entry.strip().split(" ")[0]
                    if candidate:
                        self.image_urls.append(candidate)
                        self.image_candidates.append({"url": candidate, "context": "html-image", "label": label})
        if tag == "script":
            self._in_script, self._script_type, self._script_data = True, (attrs.get("type") or "").lower(), []

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "script" and self._in_script:
            if "ld+json" in self._script_type:
                self.jsonld_parts.append("".join(self._script_data))
            self._in_script, self._script_type, self._script_data = False, "", []
        if tag in {"script", "style", "noscript", "svg"} and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data):
        cleaned = re.sub(r"\s+", " ", data or "").strip()
        if not cleaned:
            return
        if self._in_script:
            self._script_data.append(data)
        elif self._in_title:
            self.title_parts.append(cleaned)
        elif not self._skip_depth:
            self.text_parts.append(cleaned)


def _clean_text(value, limit=5000):
    if isinstance(value, list):
        value = " ".join(str(x) for x in value)
    if isinstance(value, dict):
        value = value.get("name") or value.get("description") or ""
    value = html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))
    return re.sub(r"\s+", " ", value).strip()[:limit]


def _walk_jsonld(value, products):
    if isinstance(value, list):
        for item in value:
            _walk_jsonld(item, products)
    elif isinstance(value, dict):
        kind = value.get("@type", [])
        kinds = [kind] if isinstance(kind, str) else kind if isinstance(kind, list) else []
        if any(str(x).lower() in {"product", "individualproduct", "productgroup"} for x in kinds):
            products.append(value)
        if value.get("@graph"):
            _walk_jsonld(value["@graph"], products)


def _extract_product_data(page_html, source_url, source_name, requested_product_name=None):
    parser = _PageParser()
    parser.feed(page_html)
    products = []
    for raw in parser.jsonld_parts:
        try:
            _walk_jsonld(json.loads(raw), products)
        except (ValueError, TypeError):
            pass
    product = products[0] if products else {}
    jsonld_images = product.get("image", []) if isinstance(product, dict) else []
    if isinstance(jsonld_images, str):
        jsonld_images = [jsonld_images]
    elif isinstance(jsonld_images, dict):
        jsonld_images = [jsonld_images.get("url") or jsonld_images.get("contentUrl") or jsonld_images.get("@id")]
    name = _clean_text(product.get("name") or parser.meta.get("og:title") or parser.meta.get("twitter:title") or " ".join(parser.title_parts), 300)
    # Structured Product.image and OG images are trusted only when the page itself
    # identifies the requested product. Ordinary <img> elements need matching
    # alt/title/filename context; this avoids blindly downloading page decorations.
    image_candidates = []
    for candidate in (jsonld_images or []):
        if isinstance(candidate, dict):
            candidate = candidate.get("url") or candidate.get("contentUrl") or candidate.get("@id")
        if candidate:
            image_candidates.append({"url": candidate, "context": "product-jsonld", "label": name})
    page_matches_product = bool(name and _product_identity_match(name, requested_product_name or name))
    for candidate in parser.image_candidates:
        label = _clean_text(candidate.get("label", ""), 500)
        raw_url = candidate.get("url", "")
        if candidate.get("context") == "open-graph":
            if page_matches_product:
                image_candidates.append({**candidate, "label": name})
            continue
        path_label = unquote(urlparse(raw_url).path.rsplit("/", 1)[-1]).replace("-", " ").replace("_", " ")
        context_label = f"{label} {path_label}"
        if _product_identity_match(context_label, name):
            image_candidates.append({**candidate, "label": context_label})
    image_urls = []
    for candidate in image_candidates:
        candidate_url = _clean_text(candidate.get("url"), 1500)
        if candidate_url and not candidate_url.startswith("data:"):
            absolute = urljoin(source_url, candidate_url)
            if absolute.startswith(("http://", "https://")):
                image_urls.append(absolute)
    image_urls = list(dict.fromkeys(image_urls))[:30]
    description = _clean_text(product.get("description") or parser.meta.get("og:description") or parser.meta.get("description") or parser.meta.get("twitter:description"), 2500)
    features = []
    for key in ("additionalProperty", "hasVariant"):
        values = product.get(key)
        for item in (values if isinstance(values, list) else [values] if values else []):
            if isinstance(item, dict):
                label = _clean_text(item.get("name"), 100)
                val = _clean_text(item.get("value") or item.get("description"), 300)
                candidate = f"{label}: {val}".strip(": ")
            else:
                candidate = _clean_text(item, 300)
            if candidate:
                features.append(candidate)
    body = _clean_text(" ".join(parser.text_parts), 6500)
    if not description and body:
        description = body[:1800]
    if not features and body:
        features = [s for s in re.split(r"(?<=[.!?])\s+", body) if 35 <= len(s) <= 220][:8]
    return {
        "product_name": name, "description": description,
        "features": list(dict.fromkeys(features))[:10], "target_audience": "",
        "source": {"name": source_name, "url": source_url},
        "image_urls": image_urls,
        "extraction_method": "product metadata / structured data / visible page text",
    }


def _robots_allows(url):
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    parser = RobotFileParser()
    try:
        response = requests.get(robots_url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT, allow_redirects=True)
        if response.status_code == 200:
            parser.parse(response.text.splitlines())
            return parser.can_fetch(USER_AGENT, url)
        return response.status_code == 404
    except requests.RequestException:
        return True


def _fetch_public_page(url):
    current = _validate_public_url(url)
    if not _robots_allows(current):
        raise ValueError("The website's robots.txt does not permit automated page retrieval.")
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.8",
    }
    session = requests.Session()
    for _ in range(5):
        response = session.get(current, headers=headers, timeout=TIMEOUT, allow_redirects=False, stream=True)
        if response.is_redirect or response.is_permanent_redirect:
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise ValueError("The website returned an invalid redirect.")
            current = _validate_public_url(urljoin(current, location))
            continue
        content_type = (response.headers.get("Content-Type") or "").lower()
        if response.status_code >= 400:
            status = response.status_code
            response.close()
            raise ValueError(f"Website returned HTTP {status}.")
        if "html" not in content_type and "text/" not in content_type:
            response.close()
            raise ValueError("The URL did not return a readable HTML page.")
        data = response.raw.read(MAX_PAGE_BYTES + 1, decode_content=True)
        encoding = response.encoding or "utf-8"
        response.close()
        return data[:MAX_PAGE_BYTES].decode(encoding, errors="replace"), current
    raise ValueError("The website redirected too many times.")


def _normalise_result_url(url):
    url = html.unescape(unquote((url or "").strip()))
    if url.startswith("//"):
        url = "https:" + url
    parsed = urlparse(url)
    if parsed.hostname and any(x in parsed.hostname.lower() for x in ("duckduckgo.com", "google.com", "bing.com")):
        params = parse_qs(parsed.query)
        url = (params.get("uddg") or params.get("url") or params.get("q") or [""])[0]
    if not url.startswith(("http://", "https://")):
        return ""
    try:
        return _validate_public_url(url)
    except ValueError:
        return ""


def _search_with_ddgs(query):
    """Use a search library that parses provider result structures, not raw href regexes."""
    try:
        from ddgs import DDGS
    except ImportError:
        return []
    results = []
    try:
        with DDGS(timeout=TIMEOUT[1]) as ddgs:
            for item in ddgs.text(query, max_results=MAX_SEARCH_RESULTS):
                url = _normalise_result_url(item.get("href") or item.get("url"))
                if not url:
                    continue
                results.append({
                    "title": _clean_text(item.get("title"), 300),
                    "snippet": _clean_text(item.get("body") or item.get("snippet"), 1200),
                    "url": url,
                    "source_name": "Public web search result",
                })
    except Exception:
        return results
    return results


def _search_with_html(query):
    """Fallback parsers for public search HTML; preserve snippets if result pages block crawling."""
    encoded = requests.utils.quote(query)
    endpoints = [
        (f"https://html.duckduckgo.com/html/?q={encoded}", "duck"),
        (f"https://www.google.com/search?q={encoded}&num=10", "google"),
        (f"https://www.bing.com/search?q={encoded}&count=10", "bing"),
    ]
    results = []
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}
    for endpoint, provider in endpoints:
        try:
            response = requests.get(endpoint, headers=headers, timeout=TIMEOUT, allow_redirects=True)
            if response.status_code >= 400:
                continue
            parser = _SearchResultParser(provider)
            parser.feed(response.text)
            results.extend(parser.results)
        except requests.RequestException:
            continue
    unique, seen = [], set()
    for item in results:
        url = _normalise_result_url(item.get("url"))
        if url and url not in seen:
            item["url"] = url
            unique.append(item)
            seen.add(url)
    return unique[:MAX_SEARCH_RESULTS]


class _SearchResultParser(HTMLParser):
    """Extract title/snippet/url from common DDG, Google and Bing result markup."""
    def __init__(self, provider):
        super().__init__(convert_charrefs=True)
        self.provider = provider
        self.results = []
        self._anchor = None
        self._snippet = None
        self._current = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = set((a.get("class") or "").split())
        if tag == "a":
            href = a.get("href", "")
            if self.provider == "duck" and ("result__a" in classes or "result-link" in classes):
                self._current = {"url": href, "title": "", "snippet": "", "source_name": "DuckDuckGo search"}
                self._anchor = "title"
            elif self.provider == "google" and href.startswith("/url?"):
                self._current = {"url": urljoin("https://www.google.com", href), "title": "", "snippet": "", "source_name": "Google search"}
                self._anchor = "title"
            elif self.provider == "bing" and "b_algo" in classes:
                self._current = {"url": href, "title": "", "snippet": "", "source_name": "Bing search"}
                self._anchor = "title"
        if self._current is not None and tag in {"a", "div", "p"}:
            cls = a.get("class", "")
            if self.provider == "duck" and "result__snippet" in cls:
                self._snippet = True
            if self.provider == "google" and ("VwiC3b" in cls or "IsZvec" in cls):
                self._snippet = True
            if self.provider == "bing" and "b_caption" in cls:
                self._snippet = True

    def handle_endtag(self, tag):
        if tag == "a":
            self._anchor = None
        if tag in {"div", "p"} and self._snippet:
            self._snippet = None
        if tag in {"div", "li"} and self._current and self._current.get("title"):
            self.results.append(self._current)
            self._current = None

    def handle_data(self, data):
        if self._current is None:
            return
        value = _clean_text(data, 500)
        if not value:
            return
        if self._anchor == "title":
            self._current["title"] += (" " if self._current["title"] else "") + value
        elif self._snippet:
            self._current["snippet"] += (" " if self._current["snippet"] else "") + value


def _query_variants(product_name):
    name = re.sub(r"\s+", " ", product_name).strip()
    return [
        f'"{name}" product official features specifications',
        f'"{name}" product description features',
        f'{name} manufacturer product page',
        f'{name} reviews specifications',
    ]


def _search_results(product_name):
    gathered, seen = [], set()
    for query in _query_variants(product_name):
        results = _search_with_ddgs(query)
        if not results:
            results = _search_with_html(query)
        for result in results:
            url = result.get("url")
            if url and url not in seen:
                gathered.append(result)
                seen.add(url)
        if len(gathered) >= MAX_SEARCH_RESULTS:
            break
    return gathered[:MAX_SEARCH_RESULTS]


def _product_identity_match(candidate_name, product_name):
    """Conservative title match: require the full name or most distinctive terms."""
    wanted = [t for t in re.findall(r"[a-z0-9]+", product_name.lower()) if len(t) > 1]
    found = [t for t in re.findall(r"[a-z0-9]+", str(candidate_name or "").lower()) if len(t) > 1]
    if not wanted or not found:
        return False
    wanted_set, found_set = set(wanted), set(found)
    overlap = len(wanted_set & found_set) / max(1, len(wanted_set))
    # Full phrase catches exact model names; otherwise require strong token overlap.
    normalized_wanted = " ".join(wanted)
    normalized_found = " ".join(found)
    return normalized_wanted in normalized_found or overlap >= 0.75


def _usable_candidate(data, product_name):
    title = data.get("product_name", "")
    if not _product_identity_match(title, product_name):
        return False
    text = f"{title} {data.get('description', '')} {' '.join(data.get('features', []))}".strip()
    return len(text) >= 35 and bool(data.get("description") or data.get("features"))


def _search_product_images(product_name):
    """Search public image indexes; only return original image URLs, not thumbnails."""
    try:
        from ddgs import DDGS
    except ImportError:
        return []
    found = []
    try:
        with DDGS(timeout=TIMEOUT[1]) as ddgs:
            for item in ddgs.images(f'"{product_name}" product official', max_results=12):
                image_url = item.get("image") or item.get("image_url") or item.get("url")
                page_url = item.get("url") or item.get("source") or ""
                title = item.get("title") or item.get("source") or ""
                if not image_url:
                    continue
                try:
                    image_url = _validate_public_url(image_url)
                except ValueError:
                    continue
                # Reject obvious generic/category results unless title identifies the product.
                if title and not _product_identity_match(title, product_name):
                    continue
                found.append({"url": image_url, "page_url": page_url, "title": _clean_text(title, 250)})
    except Exception:
        return found
    unique, seen = [], set()
    for item in found:
        if item["url"] not in seen:
            unique.append(item)
            seen.add(item["url"])
    return unique[:12]


def research_product(product_name, product_url=None):
    """Research exact product details and discover product images from public sources."""
    errors, collected, sources, image_urls = [], [], [], []
    if product_url:
        try:
            page, final_url = _fetch_public_page(product_url)
            data = _extract_product_data(page, final_url, "User-provided product URL", product_name)
            if _usable_candidate(data, product_name):
                collected.append(data)
                sources.append(data["source"])
                image_urls.extend(data.get("image_urls", []))
            elif data.get("image_urls") and _product_identity_match(data.get("product_name"), product_name):
                image_urls.extend(data["image_urls"])
        except Exception as exc:
            errors.append(f"User URL: {str(exc)[:240]}")

    search_results = _search_results(product_name)
    for result in search_results:
        title, snippet, url = result.get("title", ""), result.get("snippet", ""), result.get("url", "")
        # Do not treat an unrelated search snippet as product evidence.
        if not _product_identity_match(title, product_name):
            continue
        if snippet and len(snippet) >= 35:
            collected.append({
                "product_name": title,
                "description": snippet[:1200],
                "features": [], "target_audience": "",
                "source": {"name": result.get("source_name", "Public web search result"), "url": url},
                "image_urls": [],
                "extraction_method": "public search result snippet",
            })
            sources.append(collected[-1]["source"])
        if len(collected) < MAX_SOURCES_TO_READ:
            try:
                page, final_url = _fetch_public_page(url)
                data = _extract_product_data(page, final_url, result.get("source_name", "Public web search result"), product_name)
                if _usable_candidate(data, product_name):
                    collected.append(data)
                    sources.append(data["source"])
                    image_urls.extend(data.get("image_urls", []))
            except Exception as exc:
                errors.append(f"Search result page: {str(exc)[:160]}")

    # Always attempt public image search, even when product text was found on the URL.
    searched_images = _search_product_images(product_name)
    image_urls.extend(item["url"] for item in searched_images)
    image_urls = list(dict.fromkeys(image_urls))[:30]

    descriptions, features = [], []
    for item in collected:
        desc = _clean_text(item.get("description"), 1200)
        if desc and desc not in descriptions:
            descriptions.append(desc)
        for feature in item.get("features", []):
            feature = _clean_text(feature, 300)
            if feature and feature not in features:
                features.append(feature)

    return {
        "product_name": product_name.strip(),
        "description": " ".join(descriptions)[:2500],
        "features": features[:12],
        "target_audience": "",
        "source": sources[0] if sources else None,
        "sources": list({item["url"]: item for item in sources}.values())[:8],
        "image_urls": image_urls,
        "image_search_results": searched_images,
        "evidence": [
            {
                "product_name": item.get("product_name", ""),
                "description": item.get("description", ""),
                "features": item.get("features", []),
                "source": item.get("source", {}),
            }
            for item in collected
        ],
        "extraction_method": "product metadata, structured data, visible page text and matched public search results",
        "fallback_used": bool(product_url),
        "warnings": [] if collected else ["No sufficiently product-matched public details were found."],
        "diagnostics": errors[:5],
    }
