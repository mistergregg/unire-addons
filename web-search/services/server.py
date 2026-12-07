#!/usr/bin/env python3
"""The engine of the Web search add-on: `unire search` and `unire fetch`.

Unire runs this file in a stock python image (addon.json, services) and hands the
agent's commands to it as POST /search and POST /fetch with {"tool", "args"}; the
plain-text answer goes back to the agent. Everything about web search lives here:
which providers there are, their order, the page reader, and the rule that a page an
agent asks for may not be on the owner's private network.

Standard library only, so the image needs nothing installed. Settings come from the
environment (addon.json fills them in from the add-on's settings).
"""
import http.client
import ipaddress
import json
import os
import socket
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.setrecursionlimit(5000)

MAX_COUNT = 10
MAX_SNIPPET = 400
MAX_RESPONSE = 4 << 20  # most bytes read from a provider's answer
MAX_PAGE = 3 << 20  # most bytes read from a page
MAX_REDIRECTS = 5

SEARCH_LABELS = {
    "builtin": "SearXNG (built-in)",
    "searxng": "SearXNG (your server)",
    "google": "Google Programmable Search",
    "ollama": "Ollama hosted search",
}
FETCH_LABELS = {"jina": "Jina reader", "builtin": "Built-in reader"}


# ---- settings ----

def _int(value, default, low, high):
    try:
        n = int(float(str(value).strip()))
    except ValueError:
        return default
    return max(low, min(high, n))


def parse_order(value, options):
    """The options that are on, in order, from "a,!b,c". An option left out is off."""
    seen, out = set(), []
    for part in str(value or "").split(","):
        part = part.strip()
        if not part or part.startswith("!"):
            if part.startswith("!"):
                seen.add(part[1:])
            continue
        if part in options and part not in seen:
            seen.add(part)
            out.append(part)
    return out


class Config:
    def __init__(self, env=None):
        e = os.environ if env is None else env
        get = lambda k, d="": (e.get(k) or d).strip()
        self.mode = get("MODE", "builtin")
        self.search_order = parse_order(get("SEARCH_ORDER", "builtin,searxng,google,ollama"), SEARCH_LABELS)
        self.fetch_order = parse_order(get("FETCH_ORDER", "jina,builtin"), FETCH_LABELS)
        self.builtin_url = get("BUILTIN_SEARXNG_URL")
        self.searxng_url = get("SEARXNG_URL")
        self.google_key, self.google_cx = get("GOOGLE_KEY"), get("GOOGLE_CX")
        self.google_base = get("GOOGLE_BASE", "https://www.googleapis.com")
        self.ollama_key = get("OLLAMA_KEY")
        self.ollama_base = get("OLLAMA_BASE", "https://ollama.com")
        self.jina_url, self.jina_key = get("JINA_URL"), get("JINA_KEY")
        self.count = _int(get("COUNT", "5"), 5, 1, MAX_COUNT)
        self.safe = get("SAFE_SEARCH", "true").lower() != "false"
        self.language = get("LANGUAGE")
        self.timeout = _int(get("TIMEOUT", "15"), 15, 3, 60)
        self.max_chars = _int(get("MAX_CHARS", "20000"), 20000, 500, 100000)
        self.allowed = parse_allowed(get("ALLOWED_ADDRESSES"))


# ---- the private-address rule ----

class Entry:
    """One allowed destination: a host name, an address or a network, with an optional port."""

    def __init__(self, text):
        self.text = text.strip()
        self.host = self.ip = self.net = None
        self.port = 0
        t = self.text
        if t.startswith("["):  # [::1]:80
            t, _, rest = t[1:].partition("]")
            if rest.startswith(":") and rest[1:].isdigit():
                self.port = int(rest[1:])
        elif t.count(":") == 1 and t.rsplit(":", 1)[1].isdigit():
            t, port = t.rsplit(":", 1)
            self.port = int(port)
        try:
            if "/" in t:
                self.net = ipaddress.ip_network(t, strict=False)
            else:
                self.ip = ipaddress.ip_address(t)
        except ValueError:
            self.host = t.lower() or None

    def matches(self, host, ip, port):
        if self.port and self.port != port:
            return False
        if self.host:
            return self.host == host.lower()
        if self.ip:
            return self.ip == ip
        if self.net:
            return ip in self.net
        return False


def parse_allowed(text):
    return [Entry(p) for p in str(text or "").replace("\n", ",").split(",") if p.strip()]


class Guard:
    """Decides which addresses a page an agent asked for may be fetched from.

    A public address is fine. A private one (10.x, 192.168.x, 172.16-31.x, carrier-grade
    NAT such as Tailscale, and the like) is refused unless an entry the owner listed
    covers it. Loopback, link-local (cloud metadata lives there), unspecified and
    multicast addresses are refused whatever the list says: this service itself is on
    one of them. allow_all is for tests only."""

    def __init__(self, allowed=(), allow_all=False):
        self.allowed = list(allowed)
        self.allow_all = allow_all

    def check(self, host, ip, port):
        """Returns None when the connection may be made, else the reason it may not."""
        if self.allow_all:
            return None
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast:
            return "this address is never allowed (loopback, link-local or unspecified)"
        if ip.is_global:
            return None
        if any(e.matches(host, ip, port) for e in self.allowed):
            return None
        return "private network address (add it to the add-on's allowed addresses to read pages there)"

    def connect(self, host, port, timeout):
        """Resolves the name itself and connects to an address it checked, so the name
        cannot resolve to something else the second time."""
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except socket.gaierror:
            raise OSError("cannot resolve " + host)
        reason, last = None, None
        for family, _, _, _, addr in infos:
            ip = ipaddress.ip_address(addr[0].split("%")[0])
            why = self.check(host, ip, port)
            if why:
                reason = why
                continue
            try:
                return socket.create_connection((str(ip), port), timeout)
            except OSError as err:
                last = err
        if reason and last is None:
            raise Blocked("blocked %s:%d (%s)" % (host, port, reason))
        raise last or OSError("cannot connect to " + host)


class Blocked(OSError):
    pass


class GuardedHTTP(http.client.HTTPConnection):
    def __init__(self, host, port, guard, timeout):
        super().__init__(host, port, timeout=timeout)
        self._guard = guard

    def connect(self):
        self.sock = self._guard.connect(self.host, self.port, self.timeout)


class GuardedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, port, guard, timeout):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._guard = guard

    def connect(self):
        raw = self._guard.connect(self.host, self.port, self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


# ---- results ----

def one_line(s, limit):
    s = " ".join(str(s or "").split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def check_url(raw):
    """An http or https address with a host and no user name; raises ValueError."""
    raw = (raw or "").strip()
    try:
        u = urllib.parse.urlsplit(raw)
        host = u.hostname
    except ValueError:
        u, host = None, None
    if not u or u.scheme not in ("http", "https") or not host:
        raise ValueError("%r is not an http:// or https:// address" % raw[:100])
    if u.username or u.password:
        raise ValueError("an address with a user name or password is not allowed")
    return u


def clean(results, count):
    out, seen = [], set()
    for r in results:
        url = (r.get("url") or "").strip()
        try:
            check_url(url)
        except ValueError:
            continue
        if url in seen:
            continue
        seen.add(url)
        title = one_line(r.get("title"), 200) or url
        out.append({"title": title, "url": url, "snippet": one_line(r.get("snippet"), MAX_SNIPPET)})
        if len(out) == count:
            break
    return out


def format_results(query, provider, results):
    lines = ['Search results for "%s" (from %s):' % (query, provider)]
    for i, r in enumerate(results, 1):
        lines.append("")
        lines.append("%d. %s" % (i, r["title"]))
        lines.append("   " + r["url"])
        if r["snippet"]:
            lines.append("   " + r["snippet"])
    lines.append("")
    lines.append("Open one with: unire fetch <address>")
    return "\n".join(lines) + "\n"


def format_page(page, provider, limit):
    text = (page.get("markdown") or "").strip()
    note = ""
    if len(text) > limit:
        note = "\n\n[Cut here: %d more characters. The page continues; fetch a more specific address if you need the rest.]" % (len(text) - limit)
        text = text[:limit]
    head = "Source: %s (via %s)\n" % (page.get("url", ""), provider)
    title = one_line(page.get("title"), 200)
    if title:
        head = "# %s\n%s" % (title, head)
    return head + "\n" + text + note + "\n"


def failure(what, attempts):
    lines = [what + " found nothing."]
    for name, err in attempts:
        lines.append("- %s: %s" % (name, one_line(err, 300) if err else "no results"))
    return "\n".join(lines) + "\n"


# ---- providers (the owner's own servers and the hosted ones: no address rule) ----

class Failed(Exception):
    pass


def status_error(code, body):
    msg = one_line(body, 160)
    if code in (401, 403):
        return Failed("refused (%d): check the key or address. %s" % (code, msg))
    if code == 429:
        return Failed("too many requests (429): %s" % msg)
    return Failed("answered %d: %s" % (code, msg))


def request(method, url, timeout, headers=None, body=None):
    """One request to a provider. Returns (status, bytes)."""
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(MAX_RESPONSE + 1)[:MAX_RESPONSE]
    except urllib.error.HTTPError as err:
        return err.code, err.read(65536)
    except (urllib.error.URLError, OSError) as err:
        raise Failed(str(getattr(err, "reason", err)))


def search_searxng(base, query, cfg):
    params = {"q": query, "format": "json", "pageno": "1", "safesearch": "2" if cfg.safe else "0"}
    if cfg.language:
        params["language"] = cfg.language
    status, body = request("GET", base.rstrip("/") + "/search?" + urllib.parse.urlencode(params), cfg.timeout,
                           {"Accept": "application/json"})
    if status == 403:
        raise Failed("SearXNG refused the JSON format: add json to search.formats in its settings.yml")
    if status != 200:
        raise status_error(status, body.decode("utf-8", "replace"))
    try:
        data = json.loads(body)
    except ValueError:
        raise Failed("SearXNG did not answer with JSON")
    return [{"title": r.get("title"), "url": r.get("url"), "snippet": r.get("content")} for r in data.get("results", [])]


def search_google(query, cfg):
    params = {"key": cfg.google_key, "cx": cfg.google_cx, "q": query, "num": str(min(cfg.count, 10))}
    if cfg.safe:
        params["safe"] = "active"
    if cfg.language:
        params["lr"] = "lang_" + cfg.language.lower().split("-")[0]
    url = cfg.google_base.rstrip("/") + "/customsearch/v1?" + urllib.parse.urlencode(params)
    try:
        status, body = request("GET", url, cfg.timeout)
    except Failed as err:
        raise Failed(str(err).replace(cfg.google_key, "***"))
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        data = {}
    if status != 200:
        message = (data.get("error") or {}).get("message") if isinstance(data, dict) else None
        if message:
            raise Failed("Google answered %d: %s" % (status, one_line(message, 200)))
        raise status_error(status, body.decode("utf-8", "replace"))
    return [{"title": i.get("title"), "url": i.get("link"), "snippet": i.get("snippet")} for i in data.get("items", [])]


def search_ollama(query, cfg):
    payload = json.dumps({"query": query, "max_results": cfg.count}).encode()
    status, body = request("POST", cfg.ollama_base.rstrip("/") + "/api/web_search", cfg.timeout,
                           {"Content-Type": "application/json", "Authorization": "Bearer " + cfg.ollama_key}, payload)
    if status != 200:
        raise status_error(status, body.decode("utf-8", "replace"))
    try:
        data = json.loads(body)
    except ValueError:
        raise Failed("the Ollama server did not answer with JSON")
    return [{"title": r.get("title"), "url": r.get("url"), "snippet": r.get("content") or r.get("snippet")} for r in data.get("results", [])]


def search_provider(pid, query, cfg):
    """Runs one provider. Raises Failed with the reason, including "not set up"."""
    if pid == "builtin":
        if cfg.mode == "external":
            raise Failed("not set up: the built-in SearXNG is off (the add-on's mode is external)")
        if not cfg.builtin_url:
            raise Failed("not set up: the built-in SearXNG has no address")
        return search_searxng(cfg.builtin_url, query, cfg)
    if pid == "searxng":
        if not cfg.searxng_url:
            raise Failed("not set up: needs the address of your SearXNG server")
        return search_searxng(cfg.searxng_url, query, cfg)
    if pid == "google":
        if not cfg.google_key or not cfg.google_cx:
            raise Failed("not set up: needs an API key and a search engine id")
        return search_google(query, cfg)
    if pid == "ollama":
        if not cfg.ollama_key:
            raise Failed("not set up: needs an ollama.com API key")
        return search_ollama(query, cfg)
    raise Failed("unknown provider")


def do_search(query, cfg):
    query = (query or "").strip().strip("\"'").strip()
    if not query:
        return "unire: the search is empty"
    query = query[:400]
    if not cfg.search_order:
        return "Web search has no search provider switched on. Tell the owner if you need it; go on without it.\n"
    attempts = []
    for pid in cfg.search_order:
        label = SEARCH_LABELS[pid]
        try:
            results = clean(search_provider(pid, query, cfg), cfg.count)
        except Failed as err:
            attempts.append((label, str(err)))
            continue
        if results:
            return format_results(query, label, results)
        attempts.append((label, None))
    return failure("The search", attempts)


# ---- reading pages ----

def read_jina(page_url, cfg):
    headers = {"Accept": "text/plain", "X-Return-Format": "markdown"}
    if cfg.jina_key:
        headers["Authorization"] = "Bearer " + cfg.jina_key
    status, body = request("GET", cfg.jina_url.rstrip("/") + "/" + page_url, cfg.timeout, headers)
    if status != 200:
        raise status_error(status, body.decode("utf-8", "replace"))
    text = body.decode("utf-8", "replace")
    head, found, content = text.partition("Markdown Content:")
    if not found:
        return {"title": "", "url": page_url, "markdown": text.strip()}
    title = ""
    for line in head.splitlines():
        if line.startswith("Title:"):
            title = line[len("Title:"):].strip()
    return {"title": title, "url": page_url, "markdown": content.strip()}


def fetch_guarded(page_url, cfg, guard):
    """Downloads a page the agent chose, through the address rule, following redirects
    (each one checked again). Returns (final url, content type, body bytes)."""
    url = page_url
    for _ in range(MAX_REDIRECTS + 1):
        u = check_url(url)
        port = u.port or (443 if u.scheme == "https" else 80)
        conn_cls = GuardedHTTPS if u.scheme == "https" else GuardedHTTP
        conn = conn_cls(u.hostname, port, guard, cfg.timeout)
        path = urllib.parse.urlunsplit(("", "", u.path or "/", u.query, ""))
        try:
            conn.request("GET", path, headers={
                "Host": u.netloc.rpartition("@")[2],
                "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.1",
                "User-Agent": "Mozilla/5.0 (compatible; UnireFetch/1.0)",
                "Accept-Encoding": "identity",
            })
            resp = conn.getresponse()
            if resp.status in (301, 302, 303, 307, 308) and resp.getheader("Location"):
                url = urllib.parse.urljoin(url, resp.getheader("Location"))
                resp.read(0)
                continue
            if resp.status != 200:
                raise Failed("the page answered %d" % resp.status)
            body = resp.read(MAX_PAGE + 1)
            if len(body) > MAX_PAGE:
                raise Failed("the page is over 3 MB")
            return url, (resp.getheader("Content-Type") or "").split(";")[0].strip().lower(), body
        except Blocked as err:
            raise Failed(str(err))
        except (OSError, http.client.HTTPException) as err:
            raise Failed(str(err))
        finally:
            conn.close()
    raise Failed("too many redirects")


def read_builtin(page_url, cfg, guard):
    final, kind, body = fetch_guarded(page_url, cfg, guard)
    text = body.decode("utf-8", "replace")
    if kind in ("", "text/html", "application/xhtml+xml"):
        title, md = extract(text, final)
        return {"title": title, "url": final, "markdown": md}
    if kind.startswith("text/") or kind in ("application/json", "application/xml"):
        return {"title": "", "url": final, "markdown": text.strip()}
    raise Failed("a %s file cannot be read as text" % kind)


def do_fetch(args, cfg, guard=None):
    first = (args or "").split()
    raw = first[0].strip("\"'") if first else ""
    try:
        check_url(raw)
    except ValueError as err:
        return "unire: " + str(err)
    if not cfg.fetch_order:
        return "Reading pages has no reader switched on. Tell the owner if you need it; go on without it.\n"
    guard = guard or Guard(cfg.allowed)
    attempts = []
    for rid in cfg.fetch_order:
        label = FETCH_LABELS[rid]
        try:
            if rid == "jina":
                if not cfg.jina_url:
                    raise Failed("not set up: needs the address of the Jina reader")
                page = read_jina(raw, cfg)
            else:
                page = read_builtin(raw, cfg, guard)
        except Failed as err:
            attempts.append((label, str(err)))
            continue
        if (page.get("markdown") or "").strip():
            return format_page(page, label, cfg.max_chars)
        attempts.append((label, None))
    return failure("Reading that page", attempts)


# ---- page to markdown ----

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
DROPPED = {"script", "style", "noscript", "template", "iframe", "svg", "canvas", "form", "nav", "header", "footer", "aside",
           "button", "input", "select", "textarea", "dialog", "audio", "video", "object", "embed", "head"}
FURNITURE_ROLES = {"navigation", "banner", "contentinfo", "complementary", "search", "dialog"}
CLOSES_P = {"p", "div", "section", "article", "main", "ul", "ol", "li", "table", "pre", "blockquote", "h1", "h2", "h3",
            "h4", "h5", "h6", "header", "footer", "nav", "aside", "form", "hr", "figure", "dl"}
BLOCKS = {"p", "div", "section", "article", "main", "figure", "figcaption", "details", "summary", "address", "dl", "dt", "dd", "hr", "body"}
MAX_DEPTH = 400


class Node:
    __slots__ = ("tag", "attrs", "children", "text")

    def __init__(self, tag, attrs=None, text=None):
        self.tag, self.attrs, self.children, self.text = tag, attrs or {}, [], text


class TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#document")
        self.stack = [self.root]

    def _close(self, tag, stop):
        """Closes an open `tag` (an implied end tag) unless a tag in `stop` comes first."""
        for i in range(len(self.stack) - 1, 0, -1):
            t = self.stack[i].tag
            if t == tag:
                del self.stack[i:]
                return
            if t in stop:
                return

    def handle_starttag(self, tag, attrs):
        if tag in CLOSES_P:
            self._close("p", {"div", "section", "article", "main", "li", "td", "th", "table", "blockquote"})
        if tag == "li":
            self._close("li", {"ul", "ol"})
        elif tag in ("td", "th"):
            self._close("td", {"tr", "table"})
            self._close("th", {"tr", "table"})
        elif tag == "tr":
            self._close("tr", {"table"})
        node = Node(tag, {k: (v or "") for k, v in attrs})
        self.stack[-1].children.append(node)
        if tag not in VOID and len(self.stack) < MAX_DEPTH:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and len(self.stack) > 1 and self.stack[-1].tag == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(Node("#text", text=data))


def plain_text(n):
    if n.tag == "#text":
        return n.text
    return "".join(plain_text(c) for c in n.children)


def text_len(n, only_links=False, in_link=False):
    if n.tag == "#text":
        return len(" ".join(n.text.split())) if (not only_links or in_link) else 0
    in_link = in_link or n.tag == "a"
    return sum(text_len(c, only_links, in_link) for c in n.children)


def furniture(n):
    if "hidden" in n.attrs or n.attrs.get("aria-hidden") == "true":
        return True
    return n.attrs.get("role") in FURNITURE_ROLES


def is_menu(n):
    if n.tag not in ("ul", "ol", "div", "section", "table"):
        return False
    total = text_len(n)
    return 0 < total < 600 and text_len(n, True) * 10 > total * 7


def prune(n):
    kept = []
    for c in n.children:
        if c.tag != "#text" and (c.tag in DROPPED or (furniture(c) and c.tag not in ("body", "html"))):
            continue
        if c.tag != "#text":
            prune(c)
            if is_menu(c):
                continue
        kept.append(c)
    n.children = kept


def find_all(n, pred, out):
    if pred(n):
        out.append(n)
    for c in n.children:
        find_all(c, pred, out)
    return out


def page_title(doc):
    og = title = ""
    for n in find_all(doc, lambda x: x.tag in ("title", "meta"), []):
        if n.tag == "title" and not title:
            title = plain_text(n)
        elif n.tag == "meta" and n.attrs.get("property") == "og:title" and not og:
            og = n.attrs.get("content", "")
    return one_line(og, 200) or one_line(title, 200)


def pick_root(doc):
    body = next(iter(find_all(doc, lambda x: x.tag == "body", [])), None)
    main = next(iter(find_all(doc, lambda x: x.tag == "main", [])), None)
    articles = find_all(doc, lambda x: x.tag == "article" or x.attrs.get("role") == "main", [])
    article = max(articles, key=text_len, default=None)
    for c in (main, article):
        if c is not None and text_len(c) > 200:
            return c
    return body or doc


class Markdown:
    def __init__(self, base):
        self.base = base
        self.s = ""
        self.list_depth = 0
        self.ordered = []
        self.quote = 0
        self.pre = False

    def write(self, text):
        self.s += text

    def ends(self, x):
        return self.s.endswith(x)

    def break_block(self):
        if not self.s or self.ends("\n\n"):
            return
        self.write("\n" if self.ends("\n") else "\n\n")

    def start_line(self):
        if self.s and not self.ends("\n"):
            self.write("\n")

    def prefix(self):
        return "> " * self.quote

    def text(self, s):
        if self.pre:
            self.write(s)
            return
        collapsed = " ".join(s.split())
        if not collapsed:
            if s and not self.ends(" ") and not self.ends("\n") and self.s:
                self.write(" ")
            return
        if self.ends(" ") and collapsed[0] in ".,;:!?)":
            self.s = self.s.rstrip(" ")  # a space written after a link, before the punctuation after it
        if not self.s or self.ends("\n"):
            self.write(self.prefix())
        elif s[0] in " \n\t" and not self.ends(" "):
            self.write(" ")
        self.write(collapsed)
        if s[-1] in " \n\t" and not self.ends(" "):
            self.write(" ")

    def link(self, href):
        href = (href or "").strip()
        low = href.lower()
        if not href or href.startswith("#") or low.startswith(("javascript:", "mailto:")):
            return ""
        try:
            u = urllib.parse.urlsplit(urllib.parse.urljoin(self.base, href))
        except ValueError:
            return ""
        if u.scheme not in ("http", "https"):
            return ""
        return urllib.parse.urlunsplit((u.scheme, u.netloc, u.path, u.query, ""))

    def wrap(self, n, mark):
        t = one_line(plain_text(n), 300)
        if t:
            self.text(" ")
            self.write(mark + t + mark + " ")

    def children(self, n):
        for c in n.children:
            self.node(c)

    def node(self, n):
        tag = n.tag
        if tag == "#text":
            self.text(n.text)
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            t = one_line(plain_text(n), 300)
            if t:
                self.break_block()
                self.write(self.prefix() + "#" * int(tag[1]) + " " + t + "\n\n")
        elif tag == "br":
            self.write("\n")
        elif tag == "hr":
            self.break_block()
        elif tag == "pre":
            code = plain_text(n).strip("\n")
            if code.strip():
                self.break_block()
                self.write("```\n" + code + "\n```\n\n")
        elif tag in ("code", "kbd", "samp"):
            t = one_line(plain_text(n), 300)
            if t:
                self.text(" ")
                self.write("`" + t + "` ")
        elif tag in ("strong", "b"):
            self.wrap(n, "**")
        elif tag in ("em", "i"):
            self.wrap(n, "*")
        elif tag == "a":
            t = one_line(plain_text(n), 300)
            href = self.link(n.attrs.get("href"))
            if not t:
                return
            if not href:
                self.text(" " + t + " ")
                return
            self.text(" ")
            self.write("[" + t + "](" + href + ") ")
        elif tag == "img":
            return  # pictures are not text
        elif tag in ("ul", "ol"):
            if self.list_depth > 0:
                self.start_line()
            else:
                self.break_block()
            self.list_depth += 1
            self.ordered.append(1 if tag == "ol" else 0)
            self.children(n)
            self.ordered.pop()
            self.list_depth -= 1
            if self.list_depth == 0:
                self.break_block()
        elif tag == "li":
            self.start_line()
            marker = "- "
            if self.ordered and self.ordered[-1] > 0:
                marker = "%d. " % self.ordered[-1]
                self.ordered[-1] += 1
            self.write(self.prefix() + "  " * max(self.list_depth - 1, 0) + marker)
            self.children(n)
            self.start_line()
        elif tag == "blockquote":
            self.break_block()
            self.quote += 1
            self.children(n)
            self.quote -= 1
            self.break_block()
        elif tag == "table":
            self.break_block()
            self.children(n)
            self.break_block()
        elif tag == "tr":
            self.start_line()
            cells = [one_line(plain_text(c), 200) for c in n.children if c.tag in ("td", "th")]
            if "".join(cells):
                self.write(self.prefix() + " | ".join(cells) + "\n")
        elif tag in ("thead", "tbody", "tfoot"):
            self.children(n)
        elif tag in BLOCKS:
            self.break_block()
            self.children(n)
            self.break_block()
        else:
            self.children(n)

    def result(self):
        out, blank = [], 0
        for line in self.s.split("\n"):
            line = line.rstrip(" \t")
            if not line:
                blank += 1
                if blank > 1:
                    continue
            else:
                blank = 0
            out.append(line)
        return "\n".join(out).strip()


def extract(page, base):
    """The readable part of an HTML page as markdown: headings, paragraphs, lists, links,
    code, quotes and simple tables; menus, scripts, forms and footers are dropped.
    Returns (title, markdown)."""
    builder = TreeBuilder()
    try:
        builder.feed(page)
        builder.close()
    except Exception:
        return "", ""
    doc = builder.root
    title = page_title(doc)
    prune(doc)
    root = pick_root(doc)
    md = Markdown(base)
    md.node(root)
    if not title:
        h1 = next(iter(find_all(root, lambda x: x.tag == "h1", [])), None)
        title = one_line(plain_text(h1), 200) if h1 else ""
    return title, md.result()


# ---- the server ----

class Handler(BaseHTTPRequestHandler):
    server_version = "unire-web-search"
    config = None  # set by serve()
    guard = None

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, text):
        body = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/healthz":
            self._send(200, "ok")
        else:
            self._send(404, "not found")

    def do_POST(self):
        if self.path not in ("/search", "/fetch"):
            self._send(404, "not found")
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > 65536:
                raise ValueError("too long")
            data = json.loads(self.rfile.read(length) or b"{}")
            args = str(data.get("args", ""))
        except (ValueError, AttributeError):
            self._send(400, "send JSON like {\"tool\": \"search\", \"args\": \"words\"}")
            return
        try:
            if self.path == "/search":
                answer = do_search(args, self.config)
            else:
                answer = do_fetch(args, self.config, self.guard)
        except Exception as err:  # an unexpected failure must not end the server
            self._send(500, "unire: the engine failed: %s: %s" % (type(err).__name__, err))
            return
        self._send(200, answer)


def serve(config=None, host="0.0.0.0", port=8000, guard=None):
    handler = type("BoundHandler", (Handler,), {"config": config or Config(), "guard": guard})
    return ThreadingHTTPServer((host, port), handler)


if __name__ == "__main__":
    cfg = Config()
    print("web search engine: search %s, fetch %s" % (",".join(cfg.search_order) or "none", ",".join(cfg.fetch_order) or "none"), flush=True)
    serve(cfg, port=int(os.environ.get("PORT", "8000"))).serve_forever()
