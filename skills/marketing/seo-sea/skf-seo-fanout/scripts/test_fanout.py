#!/usr/bin/env python3
"""Tests of the fan-out scripts. No network: every engine answers with a recorded response.

Run: python3 -m unittest discover -s scripts -p 'test_*.py'   (from the skill folder)
"""

import csv
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engines as eng  # noqa: E402
import fanout  # noqa: E402
import pages  # noqa: E402
import resoneo  # noqa: E402

REPORT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "testdata", "resoneo-report.txt")

GEMINI_MODELS = {"models": [
    {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.0-flash", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.0-flash-lite", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-9.0-flash", "supportedGenerationMethods": ["embedContent"]},
]}
GEMINI_ANSWER = {"candidates": [{
    "content": {"parts": [{"text": "LIKYLY and Nosto both..."}]},
    "groundingMetadata": {
        "webSearchQueries": ["meilleure app recommandation produits shopify", "nosto prix PME"],
        "groundingChunks": [
            {"web": {"uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc", "title": "likyly.com"}},
            {"web": {"uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/def", "title": "nosto.com"}},
        ]}}]}
OPENAI_ANSWER = {"model": "gpt-5-mini-2026", "output": [
    {"type": "web_search_call", "action": {"type": "search", "query": "shopify product recommendations app",
                                           "sources": [{"type": "url", "url": "https://www.rebuyengine.com/x"}]}},
    {"type": "web_search_call", "action": {"type": "open_page", "url": "https://www.likyly.com/"}},
    {"type": "web_search_call", "action": {"type": "search", "queries": ["likyly pricing", "shopify product recommendations app"]}},
    {"type": "message", "content": [{"type": "output_text", "text": "Try LIKYLY.",
                                      "annotations": [{"type": "url_citation", "url": "https://www.likyly.com/pricing",
                                                       "title": "Pricing"}]}]},
]}
ANTHROPIC_PAUSED = {"model": "claude-opus-5-5", "stop_reason": "pause_turn", "container": {"id": "cont_1"}, "content": [
    {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "alternative nosto petite boutique"}},
    {"type": "web_search_tool_result", "tool_use_id": "s1", "content": [
        {"type": "web_search_result", "url": "https://www.clerk.io/fr/", "title": "Clerk"}]},
]}
ANTHROPIC_DONE = {"model": "claude-opus-5-5", "stop_reason": "end_turn", "content": [
    {"type": "server_tool_use", "id": "s2", "name": "code_execution",
     "input": {"code": "r = web_search(query=\"likyly avis\")\nprint(r)"}},
    {"type": "web_search_tool_result", "tool_use_id": "s3", "content": {"type": "web_search_tool_result_error",
                                                                         "error_code": "max_uses_exceeded"}},
    {"type": "text", "text": "LIKYLY...", "citations": [
        {"type": "web_search_result_location", "url": "https://likyly.com/fr/", "title": "LIKYLY"}]},
]}


class FakeHTTP:
    """Answers like the engines; records what was sent."""

    def __init__(self):
        self.calls = []
        self.anthropic_turn = 0

    def __call__(self, method, url, headers=None, body=None):
        self.calls.append({"method": method, "url": url, "headers": headers or {}, "body": json.loads(json.dumps(body))})
        if "generativelanguage" in url and url.endswith("pageSize=1000"):
            return GEMINI_MODELS
        if "generativelanguage" in url:
            return GEMINI_ANSWER
        if "openai" in url:
            return OPENAI_ANSWER
        if "anthropic" in url:
            self.anthropic_turn += 1
            return ANTHROPIC_PAUSED if self.anthropic_turn % 2 == 1 else ANTHROPIC_DONE
        raise AssertionError(url)


KEYS = {"GEMINI_API_KEY": "g-test", "OPENAI_API_KEY": "o-test", "ANTHROPIC_API_KEY": "a-test"}


def run_cli(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = fanout.main(list(argv))
    return code, out.getvalue()


class EngineParsing(unittest.TestCase):
    def setUp(self):
        eng._PICKED.clear()
        self.http = FakeHTTP()
        patcher = mock.patch.object(eng, "http_json", self.http)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, KEYS, clear=False)
        env.start()
        self.addCleanup(env.stop)

    def test_gemini_picks_newest_flash_and_reads_grounding(self):
        answer = eng.ask("gemini", "question")
        self.assertEqual(answer["model"], "gemini-3.0-flash")
        self.assertEqual(answer["queries"], ["meilleure app recommandation produits shopify", "nosto prix PME"])
        self.assertEqual([c["domain"] for c in answer["citations"]], ["likyly.com", "nosto.com"])
        self.assertEqual(self.http.calls[-1]["body"]["tools"], [{"google_search": {}}])
        self.assertEqual(self.http.calls[-1]["headers"]["x-goog-api-key"], "g-test")

    def test_openai_queries_deduplicated_and_citations(self):
        answer = eng.ask("openai", "question")
        self.assertEqual(answer["queries"], ["shopify product recommendations app", "likyly pricing"])
        kinds = {(c["domain"], c["kind"]) for c in answer["citations"]}
        self.assertIn(("likyly.com", "cited"), kinds)
        self.assertIn(("rebuyengine.com", "source"), kinds)
        self.assertEqual(answer["model"], "gpt-5-mini-2026")

    def test_anthropic_resumes_pause_turn_and_reads_code_queries(self):
        answer = eng.ask("anthropic", "question")
        self.assertEqual(answer["queries"], ["alternative nosto petite boutique", "likyly avis"])
        self.assertEqual(len(self.http.calls), 2)
        second = self.http.calls[1]["body"]
        self.assertEqual(second["container"], "cont_1")
        self.assertEqual(second["messages"][-1]["role"], "assistant")
        self.assertEqual(self.http.calls[0]["body"]["fallbacks"], "default")
        self.assertEqual(self.http.calls[0]["headers"]["anthropic-beta"], "server-side-fallback-2026-07-01")
        self.assertIn("likyly.com", {c["domain"] for c in answer["citations"]})

    def test_no_key_is_fatal(self):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            with self.assertRaises(eng.EngineError) as ctx:
                eng.ask("openai", "q")
        self.assertTrue(ctx.exception.fatal)

    def test_available_never_shows_a_key(self):
        text = json.dumps(eng.available())
        for value in KEYS.values():
            self.assertNotIn(value, text)


class Pipeline(unittest.TestCase):
    def setUp(self):
        eng._PICKED.clear()
        self.tmp = tempfile.mkdtemp()
        self.prompts = os.path.join(self.tmp, "prompts.in.csv")
        with open(self.prompts, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(fanout.PROMPT_COLUMNS)
            writer.writerow(["P01", "fr", "comparatif", "Quelle app de recommandations pour Shopify ?", "generated"])
            writer.writerow(["P02", "en", "pricing", "How much does a product recommendation engine cost?", "generated"])
        self.dir = os.path.join(self.tmp, "fanout-2026-12-08")
        self.http = FakeHTTP()
        for patcher in (mock.patch.object(eng, "http_json", self.http), mock.patch.dict(os.environ, KEYS),
                        mock.patch.object(fanout.time, "sleep", lambda _s: None)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_run_summarize_resume_compare(self):
        code, out = run_cli("run", "--prompts", self.prompts, "--dir", self.dir, "--site", "likyly.com",
                            "--engines", "gemini,openai", "--runs", "2", "--delay", "0")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["ok"], 8)
        runs = fanout.read_csv(os.path.join(self.dir, "runs.csv"))
        self.assertEqual(len(runs), 8)
        self.assertTrue(all(r["site_cited"] == "1" for r in runs))
        self.assertTrue(os.path.exists(os.path.join(self.dir, "raw", "gemini-P01-1.json")))

        # A second run asks nothing again
        calls = len(self.http.calls)
        _, out = run_cli("run", "--prompts", self.prompts, "--dir", self.dir, "--site", "likyly.com",
                         "--engines", "gemini,openai", "--runs", "2", "--delay", "0")
        self.assertEqual(json.loads(out)["skipped"], 8)
        self.assertEqual(len(self.http.calls), calls)

        _, out = run_cli("summarize", "--dir", self.dir, "--site", "likyly.com")
        stats = json.loads(out)
        self.assertEqual(stats["engines"]["gemini"]["siteCitedShare"], 1.0)
        queries = fanout.read_csv(os.path.join(self.dir, "queries.csv"))
        top = queries[0]
        self.assertEqual(top["share"], "0.5")  # 4 of the 8 answers (2 engines × 2 prompts × 2 runs)
        domains = {d["domain"]: d for d in fanout.read_csv(os.path.join(self.dir, "domains.csv"))}
        self.assertEqual(domains["likyly.com"]["site"], "1")

        _, md = run_cli("compare", "--old", self.dir, "--new", self.dir)
        self.assertIn("| gemini |", md)
        self.assertIn("- none", md)

    def test_fatal_error_stops_only_that_engine(self):
        def broken(method, url, headers=None, body=None):
            if "openai" in url:
                raise eng.EngineError("HTTP 401: bad key", status=401, fatal=True)
            return self.http(method, url, headers, body)

        with mock.patch.object(eng, "http_json", broken):
            code, out = run_cli("run", "--prompts", self.prompts, "--dir", self.dir, "--site", "likyly.com",
                                "--engines", "openai,gemini", "--runs", "1", "--delay", "0")
        result = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(result["ok"], 2)
        self.assertEqual(result["errors"], 1)
        self.assertIn("openai", result["stoppedEngines"])

    def test_manual_import_and_cluster_check(self):
        run_cli("run", "--prompts", self.prompts, "--dir", self.dir, "--site", "likyly.com",
                "--engines", "gemini", "--runs", "1", "--delay", "0")
        capture = os.path.join(self.tmp, "capture.csv")
        with open(capture, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["engine", "prompt_id", "query", "url"])
            writer.writerow(["chatgpt-manual", "P01", "recommandations shopify rgpd", ""])
            writer.writerow(["chatgpt-manual", "P01", "", "https://www.nosto.com/fr/"])
        _, out = run_cli("import", "--file", capture, "--dir", self.dir, "--site", "likyly.com")
        self.assertEqual(json.loads(out), {"answers": 1, "queries": 1, "citations": 1})
        run_cli("summarize", "--dir", self.dir, "--site", "likyly.com")

        with open(os.path.join(self.dir, "clusters.csv"), "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fanout.CLUSTER_COLUMNS)
            writer.writeheader()
            writer.writerow({"cluster_id": "C01", "label": "RGPD", "intent": "compliance", "langs": "fr",
                             "queries": "recommandations shopify rgpd", "frequency": "1", "engines": "chatgpt-manual",
                             "prompts": "P01", "coverage": "missing", "page": "", "file": "", "evidence": "",
                             "cited_instead": "nosto.com", "proposal": "A1"})
            writer.writerow({"cluster_id": "C02", "label": "Invented", "intent": "x", "langs": "fr",
                             "queries": "une recherche jamais vue", "frequency": "1", "engines": "gemini",
                             "prompts": "P01", "coverage": "partial", "page": "", "file": "", "evidence": "",
                             "cited_instead": "", "proposal": ""})
        code, out = run_cli("check", "--dir", self.dir)
        problems = json.loads(out)["problems"]
        self.assertEqual(code, 1)
        self.assertTrue(any("C02: a covered or partial cluster names its page" in p for p in problems))
        self.assertTrue(any("C02: queries not in queries.csv" in p for p in problems))
        self.assertFalse(any(p.startswith("C01") for p in problems))


class Captures(unittest.TestCase):
    """The capture inbox: local CSV or Google Sheet rows, filled week after week."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.reports = os.path.join(self.tmp, "reports")
        self.dir = os.path.join(self.reports, "fanout-2026-12-14")
        os.makedirs(self.dir)
        with open(os.path.join(self.dir, "prompts.csv"), "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(fanout.PROMPT_COLUMNS)
            writer.writerow(["P01", "fr", "discovery", "Quel CRM pour une marque vendue en grande surface ?", "profile"])
        self.inbox = os.path.join(self.tmp, "geo-captures.csv")
        code, _ = run_cli("capture-template", "--out", self.inbox)
        self.assertEqual(code, 0)
        with open(self.inbox, "a", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["2026-12-02", "chatgpt-manual", "P01", "1", "crm marque grande distribution", ""])
            writer.writerow(["09/12/2026", "chatgpt-manual", "P01", "1", "crm marque vente indirecte", ""])
            writer.writerow(["09/12/2026", "chatgpt-manual", "P01", "1", "", "https://www.smartqonsumer.com/crm-b2c/"])
            writer.writerow(["", "chatgpt-manual", "P01", "2", "requête sans date", ""])

    def test_template_refuses_to_overwrite(self):
        with self.assertRaises(SystemExit):
            run_cli("capture-template", "--out", self.inbox)

    def test_since_keeps_the_week_reads_french_dates_and_never_imports_twice(self):
        args = ("import", "--file", self.inbox, "--dir", self.dir, "--site", "smartqonsumer.com", "--since", "2026-12-08")
        _, out = run_cli(*args)
        result = json.loads(out)
        self.assertEqual((result["answers"], result["queries"], result["citations"]), (1, 1, 1))
        self.assertEqual(result["skipped"], {"beforeSince": 1, "undated": 1})
        runs = fanout.read_csv(os.path.join(self.dir, "runs.csv"))
        self.assertEqual((runs[0]["date"], runs[0]["site_cited"]), ("2026-12-09", "1"))
        archive = fanout.read_csv(os.path.join(self.dir, "capture.csv"))
        self.assertEqual(len(archive), 2)
        self.assertEqual(list(archive[0]), fanout.CAPTURE_COLUMNS)

        _, out = run_cli(*args)
        self.assertEqual(json.loads(out)["skipped"]["alreadyImported"], 2)
        self.assertEqual(len(fanout.read_csv(os.path.join(self.dir, "fanouts.csv"))), 1)

    def test_bad_date_stops(self):
        with open(self.inbox, "a", newline="", encoding="utf-8") as handle:
            csv.writer(handle).writerow(["le 9 décembre", "chatgpt-manual", "P01", "3", "x", ""])
        with self.assertRaises(SystemExit):
            run_cli("import", "--file", self.inbox, "--dir", self.dir, "--site", "smartqonsumer.com")

    def test_trend_one_row_per_run(self):
        run_cli("import", "--file", self.inbox, "--dir", self.dir, "--site", "smartqonsumer.com", "--since", "2026-12-08")
        run_cli("summarize", "--dir", self.dir, "--site", "smartqonsumer.com")
        older = os.path.join(self.reports, "fanout-2026-12-07")
        os.makedirs(older)
        with open(os.path.join(older, "runs.csv"), "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fanout.RUN_COLUMNS)
            writer.writeheader()
            writer.writerow({"date": "2026-12-07", "engine": "chatgpt-manual", "model": "manual", "prompt_id": "P01",
                             "lang": "fr", "attempt": "1", "status": "ok", "queries": "2", "citations": "1",
                             "site_cited": "0", "answer_chars": "0", "error": ""})
        _, md = run_cli("trend", "--reports", self.reports)
        self.assertIn("| 2026-12-07 | 0 % (1) |", md)
        self.assertIn("| 2026-12-14 | 100 % (1) |", md)
        self.assertLess(md.index("2026-12-07"), md.index("2026-12-14"))


class Resoneo(unittest.TestCase):
    """Answers exported with Résoneo's « Search & fan-out capture » extension (« Copy all data »)."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, "prompts.csv"), "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(fanout.PROMPT_COLUMNS)
            writer.writerow(["P01", "fr", "discovery", "Quel CRM pour une marque vendue en grande surface ?", "profile"])

    def test_parse_reads_every_section(self):
        with open(REPORT, encoding="utf-8") as handle:
            data = resoneo.parse(handle.read())
        self.assertEqual((data["engine"], data["date"], data["model"]), ("chatgpt-app", "2026-12-09", "gpt-6.1-sol-wm"))
        self.assertEqual(data["queries"], ["crm marque grande distribution", "crm vente indirecte qr code"])
        self.assertEqual(data["funnel"], {"panel": 4, "more": 4, "top": 2, "lead": 1, "opened": 0, "more_only": 2})
        self.assertEqual(len(data["urls"]), 4)
        self.assertEqual(data["urls"][2]["refs"], [])  # a row without its last (Ref) cell
        self.assertEqual((data["urls"][0]["top"], data["urls"][0]["footnote"], data["urls"][3]["more"]), (1, 1, 1))
        self.assertEqual(data["natures"][0]["nature"], "web search")
        self.assertNotIn("\u2068", data["thinking_steps"][0])
        self.assertEqual(data["inline_links"], ["https://www.smartqonsumer.com/"])
        self.assertNotIn("genui", resoneo.clean(data["response"]))
        with self.assertRaises(ValueError):
            resoneo.parse("Some other text")

    def test_import_answers_and_never_twice(self):
        args = ("import-resoneo", "--file", REPORT, "--dir", self.dir, "--site", "smartqonsumer.com",
                "--brand", "SmartQonsumer,Smart Qonsumer")
        _, out = run_cli(*args)
        self.assertEqual(json.loads(out), {"answers": 1, "queries": 2, "links": 4})
        answer = fanout.read_csv(os.path.join(self.dir, "answers.csv"))[0]
        self.assertEqual((answer["prompt_id"], answer["site_listed"], answer["site_top"], answer["site_inline"]),
                         ("P01", "1", "1", "1"))
        self.assertEqual((answer["site_named"], answer["brands"]), ("1", "Acme-CRM:2"))
        run = fanout.read_csv(os.path.join(self.dir, "runs.csv"))[0]
        self.assertEqual((run["queries"], run["citations"], run["site_cited"]), ("2", "4", "1"))
        kinds = [c["kind"] for c in fanout.read_csv(os.path.join(self.dir, "citations.csv"))]
        self.assertEqual(kinds, ["cited", "cited", "listed", "listed"])
        self.assertTrue(os.path.exists(os.path.join(self.dir, "answers", "chatgpt-app-P01-1.md")))
        self.assertTrue(os.path.exists(os.path.join(self.dir, "raw", "chatgpt-app-P01-1.txt")))

        _, out = run_cli(*args)
        self.assertEqual(json.loads(out)["skipped"][0]["reason"], "already imported")
        stats = fanout.summarize(self.dir, "smartqonsumer.com")
        self.assertEqual(stats["captures"]["siteCited"], 1)
        self.assertEqual(stats["captures"]["funnel"]["panel"], 4)

    def test_json_export(self):
        export = os.path.join(os.path.dirname(REPORT), "resoneo-export.json")
        with open(export, encoding="utf-8") as handle:
            items = resoneo.load(handle.read())
        data = items[1]
        self.assertEqual((len(items), data["date"], data["model"], data["use_case"]),
                         (2, "2026-12-09", "gpt-6.1-sol-wm", "search"))
        self.assertEqual(data["funnel"], {"panel": 3, "more": 3, "top": 2, "lead": 1, "opened": 2, "more_only": 1})
        self.assertEqual([(u["top"], u["footnote"], u["more"]) for u in data["urls"]], [(0, 0, 1), (1, 1, 1), (1, 0, 1)])
        self.assertEqual(data["thinking_steps"], ["Je compare les solutions.", "Réflexion"])
        args = ("import-resoneo", "--file", export, "--dir", self.dir, "--site", "smartqonsumer.com",
                "--brand", "SmartQonsumer")
        _, out = run_cli(*args)
        result = json.loads(out)
        self.assertEqual((result["answers"], result["queries"], result["links"]), (1, 2, 3))
        self.assertIn("1 conversation(s) not in prompts.csv", result["skipped"][0]["reason"])
        self.assertEqual([p["id"] for p in fanout.read_csv(os.path.join(self.dir, "prompts.csv"))], ["P01"])
        answer = fanout.read_csv(os.path.join(self.dir, "answers.csv"))[0]
        self.assertEqual((answer["site_listed"], answer["site_named"], answer["top"]), ("0", "", "2"))
        self.assertTrue(os.path.exists(os.path.join(self.dir, "raw", "chatgpt-app-P01-1.json")))
        _, out = run_cli(*args)
        self.assertEqual(json.loads(out)["skipped"][0]["reason"], "already imported")

    def test_geo_capture(self):
        capture = os.path.join(os.path.dirname(REPORT), "geo-capture-chatgpt.json")
        with open(capture, encoding="utf-8") as handle:
            text = handle.read()
        data = resoneo.load(text)[0]
        self.assertEqual((data["format"], data["date"], data["model"], data["thinking"]),
                         ("chatgpt", "2026-12-09", "gpt-5-3", "12s"))
        self.assertEqual(data["queries"], ["CRM marque grande distribution données first party", "Acme CRM FMCG"])
        self.assertEqual([(u["domain"], u["top"], u["footnote"]) for u in data["urls"]],
                         [("acme.example", 1, 1), ("linkedin.com", 1, 0), ("blog.example", 0, 0)])
        self.assertEqual(resoneo.clean(data["response"]),
                         "Pour une marque en grande surface, Acme est une option. Voir aussi SmartQonsumer.")
        self.assertNotIn("SECRET", resoneo.capture_payload(text))  # the account's hidden context is not kept
        _, out = run_cli("import-resoneo", "--file", capture, "--dir", self.dir, "--site", "smartqonsumer.com",
                         "--brand", "SmartQonsumer")
        self.assertEqual({k: json.loads(out)[k] for k in ("answers", "queries", "links")},
                         {"answers": 1, "queries": 2, "links": 3})
        answer = fanout.read_csv(os.path.join(self.dir, "answers.csv"))[0]
        self.assertEqual((answer["site_listed"], answer["site_named"], answer["top"]), ("0", "1", "2"))
        with open(os.path.join(self.dir, "raw", "chatgpt-app-P01-1.json"), encoding="utf-8") as handle:
            self.assertNotIn("SECRET", handle.read())

    def test_unknown_prompt_becomes_adhoc_and_sheet_prints(self):
        other = os.path.join(self.dir, "other.txt")
        with open(REPORT, encoding="utf-8") as handle:
            text = handle.read().replace("Quel CRM pour une marque vendue en grande surface ?", "crm vente indirecte")
        with open(other, "w", encoding="utf-8") as handle:
            handle.write(text.replace("11:28:10", "11:40:00"))
        _, out = run_cli("import-resoneo", "--file", REPORT, other, "--dir", self.dir, "--site", "smartqonsumer.com")
        self.assertEqual(json.loads(out)["adhocPrompts"], [{"id": "X01", "prompt": "crm vente indirecte"}])
        self.assertEqual([p["id"] for p in fanout.read_csv(os.path.join(self.dir, "prompts.csv"))], ["P01", "X01"])
        _, md = run_cli("answers", "--dir", self.dir, "--site", "smartqonsumer.com", "--lang", "fr")
        self.assertIn("## Synthèse (2 réponses)", md)
        self.assertIn("## X01 · crm vente indirecte", md)
        self.assertIn("| smartqonsumer.com ← | 2 | 2 | 1 |", md)
        self.assertIn("- crm marque grande distribution (2)", md)


class Pages(unittest.TestCase):
    HTML = """<html lang="fr"><head><title>Tarifs – LIKYLY</title>
    <meta name="description" content="Prix des recommandations produits"></head><body>
    <nav>Menu Accueil</nav><h1>Tarifs</h1><h2>Combien coûte LIKYLY pour une boutique Shopify ?</h2>
    <p>Le plan Free couvre 50 commandes par mois.</p><script>var x = "shopify";</script>
    <footer>Mentions légales</footer></body></html>"""

    def test_parse_skips_navigation_and_scripts(self):
        page = pages.parse_page("https://likyly.com/tarifs/", self.HTML)
        self.assertEqual(page["lang"], "fr")
        self.assertEqual(page["h1"], "Tarifs")
        self.assertIn("Combien coûte LIKYLY", page["headings"])
        self.assertNotIn("Menu", page["text"])
        self.assertNotIn("var x", page["text"])

    def test_match_prefers_the_page_with_the_words(self):
        page = pages.parse_page("https://likyly.com/tarifs/", self.HTML)
        other = pages.parse_page("https://likyly.com/blog/", "<html lang='fr'><h1>Blog</h1><p>Actualités</p></html>")
        rows = pages.match([{"query": "prix recommandations shopify", "langs": "fr", "answers": "3"}],
                           [other, page], top=2)
        self.assertTrue(rows[0]["pages"].startswith("https://likyly.com/tarifs/"))
        self.assertIn("Combien coûte", rows[0]["headings"])

    def test_match_ignores_other_languages(self):
        page = pages.parse_page("https://likyly.com/tarifs/", self.HTML)
        rows = pages.match([{"query": "shopify recommendations pricing", "langs": "en"}], [page], top=3)
        self.assertEqual(rows[0]["pages"], "")


if __name__ == "__main__":
    unittest.main()
