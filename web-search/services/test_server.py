"""Tests for server.py. Run: python3 -m unittest -v   (in this folder; standard library only)."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import server as s


def fake(handler_fn):
    """A local HTTP server whose handler is handler_fn(method, path, headers, body) -> (status, headers, body)."""
    calls = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _do(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n else b""
            calls.append((self.command, self.path, dict(self.headers), body))
            status, headers, out = handler_fn(self.command, self.path, dict(self.headers), body)
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        do_GET = do_POST = _do

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    srv.calls = calls
    srv.url = "http://127.0.0.1:%d" % srv.server_address[1]
    stop = srv.shutdown

    def shutdown_and_close():
        stop()
        srv.server_close()
    srv.shutdown = shutdown_and_close
    return srv


def searxng_answer(title):
    body = json.dumps({"results": [{"title": title, "url": "https://example.com/" + title.replace(" ", "-"), "content": "about " + title}]}).encode()
    return 200, {"Content-Type": "application/json"}, body


ARTICLE = """<!doctype html><html><head><title>Echo Studio - Specs | Shop</title>
<meta property="og:title" content="Echo Studio specifications">
<style>body{color:red}</style><script>var tracking = "do not show";</script></head>
<body>
<header><a href="/">Shop</a> <a href="/cart">Cart</a></header>
<nav><ul><li><a href="/a">Speakers</a></li><li><a href="/b">Displays</a></li><li><a href="/c">Cameras</a></li></ul></nav>
<main>
<article>
<h1>Echo Studio</h1>
<p>The Echo Studio is <strong>206 mm</strong> wide and weighs 3.5 kg. See the <a href="/manual#top">manual</a> or
<a href="https://example.org/ext">the review</a>. <a href="javascript:void(0)">Share</a></p>
<h2>Ports</h2>
<ul><li>Power: <code>DC jack</code> at the back</li><li>Audio in: 3.5 mm</li><li>Nested<ul><li>inner item</li></ul></li></ul>
<ol><li>First</li><li>Second</li></ol>
<blockquote><p>A quoted sentence.</p></blockquote>
<pre>line one
  line two</pre>
<table><tr><th>Size</th><th>Value</th></tr><tr><td>Width</td><td>206 mm</td></tr></table>
<img src="x.png" alt="photo">
<p style="display:none" hidden>hidden text</p>
<p>This paragraph has enough words so that the article is clearly the real content of the page and not a stub, which is what the picker checks for before it prefers an article over the whole body of the page. Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor incididunt ut labore et dolore magna aliqua.</p>
</article>
</main>
<aside><p>Related: buy more things</p></aside>
<footer><p>Copyright Shop</p></footer>
<form><input name="q"><button>Search</button></form>
</body></html>"""


def cfg(**env):
    base = {"SEARCH_ORDER": "searxng", "FETCH_ORDER": "builtin", "TIMEOUT": "5"}
    base.update(env)
    return s.Config(base)


class ConfigTests(unittest.TestCase):
    def test_parse_order(self):
        opts = {"a": 1, "b": 1, "c": 1}
        self.assertEqual(s.parse_order("a,b,c", opts), ["a", "b", "c"])
        self.assertEqual(s.parse_order("c, !a ,b", opts), ["c", "b"])
        self.assertEqual(s.parse_order("!a,!b,!c", opts), [])
        self.assertEqual(s.parse_order("a,a,zzz,b", opts), ["a", "b"])
        self.assertEqual(s.parse_order("", opts), [])

    def test_defaults_and_limits(self):
        c = s.Config({})
        self.assertEqual((c.count, c.safe, c.timeout, c.max_chars), (5, True, 15, 20000))
        self.assertEqual(c.search_order, ["builtin", "searxng", "google", "ollama"])
        self.assertEqual(c.fetch_order, ["jina", "builtin"])
        c = s.Config({"COUNT": "99", "TIMEOUT": "1", "MAX_CHARS": "5", "SAFE_SEARCH": "false"})
        self.assertEqual((c.count, c.timeout, c.max_chars, c.safe), (10, 3, 500, False))
        self.assertEqual(s.Config({"COUNT": "many"}).count, 5)


class GuardTests(unittest.TestCase):
    def check(self, guard, host, ip, port=80):
        import ipaddress
        return guard.check(host, ipaddress.ip_address(ip), port)

    def test_private_addresses_are_refused_unless_allowed(self):
        g = s.Guard()
        for ip in ["10.1.2.3", "192.168.4.30", "172.16.0.5", "100.64.1.1", "fd00::1", "::ffff:10.0.0.1"]:
            self.assertIn("private", self.check(g, "x", ip) or "", ip)
        for ip in ["8.8.8.8", "93.184.216.34", "2606:4700:4700::1111"]:
            self.assertIsNone(self.check(g, "x", ip), ip)

    def test_never_allowed_addresses(self):
        g = s.Guard(s.parse_allowed("127.0.0.1, 169.254.169.254, 0.0.0.0, 127.0.0.0/8, 169.254.0.0/16, ::1"))
        for ip in ["127.0.0.1", "169.254.169.254", "0.0.0.0", "::1", "224.0.0.1", "fe80::1"]:
            self.assertIn("never allowed", self.check(g, "x", ip) or "", ip)

    def test_allowed_entries_open_exactly_what_they_name(self):
        g = s.Guard(s.parse_allowed("192.168.4.30:8080, nas.local, 10.0.0.0/24, [fd00::5]:443"))
        self.assertIsNone(self.check(g, "x", "192.168.4.30", 8080))
        self.assertIsNotNone(self.check(g, "x", "192.168.4.30", 9090))  # another port
        self.assertIsNotNone(self.check(g, "x", "192.168.4.31", 8080))
        self.assertIsNone(self.check(g, "NAS.local", "192.168.9.9", 80))  # a host name entry
        self.assertIsNone(self.check(g, "x", "10.0.0.77"))
        self.assertIsNotNone(self.check(g, "x", "10.0.1.1"))
        self.assertIsNone(self.check(g, "x", "fd00::5", 443))

    def test_blocked_connection_names_the_reason(self):
        with self.assertRaises(s.Blocked) as cm:
            s.Guard().connect("127.0.0.1", 80, 2)
        self.assertIn("blocked 127.0.0.1:80", str(cm.exception))


class ResultTests(unittest.TestCase):
    def test_check_url(self):
        for ok in ["https://example.com/a?b=1", "http://192.168.1.5:8080/x"]:
            s.check_url(ok)
        for bad in ["", "example.com", "file:///etc/passwd", "ftp://x/y", "https://", "https://user:pw@example.com/", "javascript:1"]:
            with self.assertRaises(ValueError, msg=bad):
                s.check_url(bad)

    def test_clean_drops_bad_and_duplicates_and_caps(self):
        raw = [{"title": "no address"}, {"url": "ftp://x/y"}, {"url": "javascript:alert(1)"}]
        raw += [{"title": "T", "url": "https://example.com/%d" % i, "snippet": "word " * 200} for i in range(20)]
        raw += [{"title": "dup", "url": "https://example.com/0"}]
        out = s.clean(raw, 3)
        self.assertEqual(len(out), 3)
        self.assertLessEqual(len(out[0]["snippet"]), s.MAX_SNIPPET)
        self.assertEqual(s.clean([{"url": "https://a.test/"}], 5)[0]["title"], "https://a.test/")

    def test_formatting(self):
        text = s.format_results("echo studio", "SearXNG", [{"title": "Echo", "url": "https://e.test/", "snippet": "165 mm"}, {"title": "Two", "url": "https://t.test/", "snippet": ""}])
        for want in ['"echo studio" (from SearXNG)', "1. Echo", "https://e.test/", "165 mm", "2. Two", "unire fetch"]:
            self.assertIn(want, text)
        page = s.format_page({"title": "T", "url": "https://x.test/", "markdown": "a" * 800}, "Jina", 500)
        self.assertIn("# T", page)
        self.assertIn("via Jina", page)
        self.assertIn("300 more characters", page)
        self.assertNotIn("Cut here", s.format_page({"url": "u", "markdown": "short"}, "x", 500))


class ExtractTests(unittest.TestCase):
    def setUp(self):
        self.title, self.md = s.extract(ARTICLE, "https://shop.test/products/echo")

    def test_keeps_the_article(self):
        self.assertEqual(self.title, "Echo Studio specifications")
        for want in ["# Echo Studio", "**206 mm**", "[manual](https://shop.test/manual)", "[the review](https://example.org/ext).",
                     "## Ports", "- Power: `DC jack` at the back", "- Audio in: 3.5 mm", "- Nested\n  - inner item",
                     "1. First", "2. Second", "> A quoted sentence.", "```\nline one\n  line two\n```", "Size | Value", "Width | 206 mm"]:
            self.assertIn(want, self.md)

    def test_drops_the_furniture(self):
        for gone in ["tracking", "color:red", "Speakers", "Cart", "Copyright", "Related", "hidden text", "photo", "javascript", "#top"]:
            self.assertNotIn(gone, self.md)
        self.assertNotIn("\n\n\n", self.md)

    def test_body_fallback_and_title_from_h1(self):
        title, md = s.extract('<html><body><h1>Plain page</h1><p>Some <em>plain</em> text.</p><div><a href="/x">Home</a> <a href="/y">About</a></div></body></html>', "https://p.test/")
        self.assertEqual(title, "Plain page")
        self.assertIn("Some *plain* text.", md)
        self.assertNotIn("Home", md)
        self.assertEqual(s.extract("", "https://p.test/")[1], "")
        self.assertEqual(s.extract("<html><body><script>x</script></body></html>", "https://p.test/")[1], "")

    def test_messy_html_does_not_fail(self):
        # unclosed tags, stray end tags, very deep nesting
        _, md = s.extract("<p>one<p>two</b></i><ul><li>a<li>b</ul>" + "<div>" * 3000 + "deep", "https://p.test/")
        self.assertIn("one", md)
        self.assertIn("- a", md)
        self.assertIn("- b", md)


class ProviderTests(unittest.TestCase):
    def test_searxng(self):
        srv = fake(lambda m, p, h, b: searxng_answer("Echo Studio specs"))
        self.addCleanup(srv.shutdown)
        out = s.do_search('"echo studio"', cfg(SEARXNG_URL=srv.url + "/", SAFE_SEARCH="true", LANGUAGE="en"))
        self.assertIn("from SearXNG (your server)", out)
        self.assertIn("about Echo Studio specs", out)
        path = srv.calls[0][1]
        for want in ["q=echo+studio", "format=json", "safesearch=2", "language=en"]:
            self.assertIn(want, path)

    def test_searxng_says_when_json_is_off(self):
        srv = fake(lambda m, p, h, b: (403, {}, b"forbidden"))
        self.addCleanup(srv.shutdown)
        self.assertIn("search.formats", s.do_search("q", cfg(SEARXNG_URL=srv.url)))

    def test_google(self):
        def handler(m, p, h, b):
            if "key=bad" in p:
                return 403, {}, b'{"error":{"message":"API key not valid"}}'
            return 200, {}, b'{"items":[{"title":"G","link":"https://g.test/","snippet":"about g"}]}'
        srv = fake(handler)
        self.addCleanup(srv.shutdown)
        ok = s.do_search("q", cfg(SEARCH_ORDER="google", GOOGLE_KEY="k1", GOOGLE_CX="engine", GOOGLE_BASE=srv.url, COUNT="25", LANGUAGE="de-AT"))
        self.assertIn("https://g.test/", ok)
        path = srv.calls[0][1]
        for want in ["key=k1", "cx=engine", "num=10", "safe=active", "lr=lang_de"]:
            self.assertIn(want, path)
        bad = s.do_search("q", cfg(SEARCH_ORDER="google", GOOGLE_KEY="bad", GOOGLE_CX="e", GOOGLE_BASE=srv.url))
        self.assertIn("API key not valid", bad)

    def test_google_errors_do_not_show_the_key(self):
        out = s.do_search("q", cfg(SEARCH_ORDER="google", GOOGLE_KEY="sekrit-key", GOOGLE_CX="e", GOOGLE_BASE="http://127.0.0.1:1"))
        self.assertNotIn("sekrit-key", out)
        self.assertIn("found nothing", out)

    def test_ollama(self):
        seen = {}

        def handler(m, p, h, b):
            seen["auth"], seen["body"], seen["path"] = h.get("Authorization"), json.loads(b), p
            if h.get("Authorization") != "Bearer good":
                return 401, {}, b'{"error":"Unauthorized"}'
            return 200, {}, b'{"results":[{"title":"O","url":"https://o.test/","content":"from ollama"}]}'
        srv = fake(handler)
        self.addCleanup(srv.shutdown)
        out = s.do_search("q", cfg(SEARCH_ORDER="ollama", OLLAMA_KEY="good", OLLAMA_BASE=srv.url, COUNT="3"))
        self.assertIn("from ollama", out)
        self.assertEqual((seen["auth"], seen["path"], seen["body"]), ("Bearer good", "/api/web_search", {"query": "q", "max_results": 3}))
        self.assertIn("401", s.do_search("q", cfg(SEARCH_ORDER="ollama", OLLAMA_KEY="wrong", OLLAMA_BASE=srv.url)))


class SearchOrderTests(unittest.TestCase):
    def test_order_fallback_and_reasons(self):
        good = fake(lambda m, p, h, b: searxng_answer("good"))
        never = fake(lambda m, p, h, b: searxng_answer("never"))
        self.addCleanup(good.shutdown)
        self.addCleanup(never.shutdown)
        env = dict(SEARCH_ORDER="google,builtin,searxng,ollama", MODE="external", SEARXNG_URL=good.url, BUILTIN_SEARXNG_URL=never.url, OLLAMA_KEY="k", OLLAMA_BASE=never.url)
        out = s.do_search("q", cfg(**env))
        self.assertIn("from SearXNG (your server)", out)  # google and built-in are skipped, the next works
        self.assertEqual(never.calls, [])

    def test_all_failing_explains_each(self):
        out = s.do_search("q", cfg(SEARCH_ORDER="google,builtin,ollama", MODE="external"))
        self.assertIn("found nothing", out)
        self.assertIn("- Google Programmable Search: not set up: needs an API key", out)
        self.assertIn("- SearXNG (built-in): not set up: the built-in SearXNG is off", out)
        self.assertIn("- Ollama hosted search: not set up: needs an ollama.com API key", out)

    def test_empty_answer_falls_through_and_off_providers_are_skipped(self):
        empty = fake(lambda m, p, h, b: (200, {}, b'{"results":[]}'))
        good = fake(lambda m, p, h, b: searxng_answer("good"))
        self.addCleanup(empty.shutdown)
        self.addCleanup(good.shutdown)
        out = s.do_search("q", cfg(SEARCH_ORDER="builtin,searxng", SEARXNG_URL=good.url, BUILTIN_SEARXNG_URL=empty.url))
        self.assertIn("from SearXNG (your server)", out)  # the first answered with nothing
        off = s.do_search("q", cfg(SEARCH_ORDER="builtin,!searxng", SEARXNG_URL=good.url, BUILTIN_SEARXNG_URL=empty.url))
        self.assertNotIn("from SearXNG", off)  # one that is off is never asked
        self.assertEqual(len(good.calls), 1)
        self.assertIn("no results", s.do_search("q", cfg(SEARCH_ORDER="builtin", BUILTIN_SEARXNG_URL=empty.url)))
        self.assertIn("no search provider", s.do_search("q", cfg(SEARCH_ORDER="!builtin,!searxng")))
        self.assertEqual(s.do_search("  ", cfg()), "unire: the search is empty")


class FetchTests(unittest.TestCase):
    def setUp(self):
        def handler(m, p, h, b):
            if p == "/page":
                return 200, {"Content-Type": "text/html; charset=utf-8"}, ARTICLE.encode()
            if p == "/old":
                return 302, {"Location": "/page"}, b""
            if p == "/loop":
                return 302, {"Location": "/loop"}, b""
            if p == "/notes.txt":
                return 200, {"Content-Type": "text/plain"}, b"plain notes\n"
            if p == "/file.pdf":
                return 200, {"Content-Type": "application/pdf"}, b"%PDF"
            if p == "/big":
                return 200, {"Content-Type": "text/html"}, b"x" * (4 << 20)
            return 404, {}, b"nope"
        self.srv = fake(handler)
        self.addCleanup(self.srv.shutdown)
        self.open = s.Guard(allow_all=True)  # the test server is on loopback, which the real guard never allows

    def fetch(self, path, **env):
        return s.do_fetch(self.srv.url + path, cfg(**env), self.open)

    def test_reads_a_page_and_follows_redirects(self):
        out = self.fetch("/old")
        self.assertIn("# Echo Studio specifications", out)
        self.assertIn("via Built-in reader", out)
        self.assertIn("**206 mm**", out)
        self.assertIn("Source: " + self.srv.url + "/page", out)

    def test_other_content_types_and_errors(self):
        self.assertIn("plain notes", self.fetch("/notes.txt"))
        self.assertIn("application/pdf", self.fetch("/file.pdf"))
        self.assertIn("404", self.fetch("/missing"))
        self.assertIn("3 MB", self.fetch("/big"))
        self.assertIn("too many redirects", self.fetch("/loop"))

    def test_page_text_is_cut_at_the_limit(self):
        self.assertIn("Cut here", self.fetch("/page", MAX_CHARS="500"))

    def test_the_real_guard_refuses_private_addresses(self):
        out = s.do_fetch(self.srv.url + "/page", cfg(), None)  # None: the guard built from the config
        self.assertIn("never allowed", out)  # loopback can never be allowed
        self.assertNotIn("Echo Studio", out)

    def test_bad_addresses(self):
        for bad in ["", "not a url", "file:///etc/passwd", "https://user:pw@example.com/"]:
            self.assertTrue(s.do_fetch(bad, cfg(), self.open).startswith("unire: "), bad)

    def test_jina_first_then_builtin(self):
        up = {"v": True}
        seen = {}

        def jina(m, p, h, b):
            if not up["v"]:
                return 502, {}, b"down"
            seen["req"] = (p, h.get("X-Return-Format"))
            return 200, {}, b"Title: From Jina\n\nURL Source: x\n\nMarkdown Content:\n# Jina text\n"
        srv = fake(jina)
        self.addCleanup(srv.shutdown)
        env = dict(FETCH_ORDER="jina,builtin", JINA_URL=srv.url)
        out = self.fetch("/page", **env)
        self.assertIn("Jina text", out)
        self.assertIn("via Jina reader", out)
        self.assertEqual(seen["req"], ("/" + self.srv.url + "/page", "markdown"))
        up["v"] = False
        self.assertIn("via Built-in reader", self.fetch("/page", **env))  # fell through
        self.assertIn("not set up", s.do_fetch("https://example.com/", cfg(FETCH_ORDER="jina"), self.open))


@unittest.skipUnless(shutil.which("openssl"), "needs the openssl command to make a test certificate")
class HTTPSTests(unittest.TestCase):
    """The guarded connection also does TLS: SNI, and the certificate is checked."""

    def test_https_page_through_the_guard(self):
        import ssl
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        cert, key = os.path.join(tmp, "cert.pem"), os.path.join(tmp, "key.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=localhost",
                        "-addext", "subjectAltName=DNS:localhost", "-keyout", key, "-out", cert], check=True, capture_output=True)
        seen = {}

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                seen["host"] = self.headers.get("Host")
                body = b"<html><body><h1>Secure page</h1><p>read over TLS</p></body></html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        srv.socket = context.wrap_socket(srv.socket, server_side=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        url = "https://localhost:%d/" % srv.server_address[1]
        guard = s.Guard(allow_all=True)  # loopback, which the real guard never allows

        # The certificate is not trusted: the page is refused, not read.
        os.environ.pop("SSL_CERT_FILE", None)
        out = s.do_fetch(url, cfg(), guard)
        self.assertIn("found nothing", out)
        self.assertNotIn("Secure page", out)

        # Trusted: it is read, and the real name was sent as the Host and SNI name.
        os.environ["SSL_CERT_FILE"] = cert
        self.addCleanup(os.environ.pop, "SSL_CERT_FILE", None)
        out = s.do_fetch(url, cfg(), guard)
        self.assertIn("Secure page", out)
        self.assertIn("read over TLS", out)
        self.assertEqual(seen["host"], "localhost:%d" % srv.server_address[1])


class ServerTests(unittest.TestCase):
    def test_endpoints(self):
        engine = fake(lambda m, p, h, b: searxng_answer("Served"))
        self.addCleanup(engine.shutdown)
        srv = s.serve(cfg(SEARXNG_URL=engine.url), host="127.0.0.1", port=0, guard=s.Guard(allow_all=True))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base = "http://127.0.0.1:%d" % srv.server_address[1]

        def call(path, body=None, raw=None):
            data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
            req = urllib.request.Request(base + path, data=data, method="POST" if data is not None else "GET", headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, r.read().decode()
            except urllib.error.HTTPError as err:
                return err.code, err.read().decode()

        self.assertEqual(call("/healthz"), (200, "ok"))
        code, text = call("/search", {"tool": "search", "args": "echo studio"})
        self.assertEqual(code, 200)
        self.assertIn("about Served", text)
        code, text = call("/fetch", {"tool": "fetch", "args": "not a url"})
        self.assertEqual((code, text.startswith("unire: ")), (200, True))
        self.assertEqual(call("/search", raw=b"not json")[0], 400)
        self.assertEqual(call("/nothing", {"args": "x"})[0], 404)


if __name__ == "__main__":
    unittest.main()
