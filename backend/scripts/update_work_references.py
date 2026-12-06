"""Fetch public statutory text for the two additional employment scenarios."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.request import urlopen

from update_analysis_references import Page

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://www.consultant.ru"
NUMBERS = {"9", "57", "72", "74", "78", "80", "81", "84.1", "91", "99", "101", "152", "153", "154", "180", "193", "391"}
COMMON = {"tk-16", "tk-19.1", "tk-62", "tk-352", "tk-356", "tk-392"}


def read(url):
    with urlopen(url, timeout=30) as response: raw = response.read(2_000_001)
    if len(raw) > 2_000_000: raise ValueError("Page too large")
    try: return raw.decode("utf-8"), sha256(raw).hexdigest()
    except UnicodeDecodeError: return raw.decode("cp1251"), sha256(raw).hexdigest()


class Links(HTMLParser):
    def __init__(self): super().__init__(); self.href = None; self.parts = []; self.articles = {}
    def handle_starttag(self, tag, attrs):
        if tag == "a": self.href = dict(attrs).get("href"); self.parts = []
    def handle_data(self, data):
        if self.href is not None: self.parts.append(data)
    def handle_endtag(self, tag):
        if tag != "a" or self.href is None: return
        text = "".join(self.parts).strip()
        match = re.fullmatch(r"Статья (\d+(?:\.\d+)?)\. (.+)", text)
        if match and match[1] in NUMBERS: self.articles[match[1]] = (match[2], BASE + self.href.split("#")[0])
        self.href = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--through", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    if args.through != date.today() or args.through.year != 2026: raise ValueError("Fetch the current 2026 edition; historical/future coverage needs review")
    links = Links(); links.feed(read(BASE + "/document/cons_doc_LAW_34683/")[0])
    if set(links.articles) != NUMBERS: raise ValueError("Some statutory links are missing")
    def fetch(number):
        title, url = links.articles[number]
        raw, raw_hash = read(url)
        # Plain <p> elements are the statutory body; classed editorial blocks,
        # navigation, guides, notes about amendments and future editions are omitted.
        page = Page(); page.feed("".join("<p>" + p + "</p>" for p in re.findall(r"<p>(.*?)</p>", raw, re.S)))
        paragraphs = [p.strip() for p in page.paragraphs if p.strip()]
        if len(paragraphs) < 2 or not paragraphs[0].startswith("ТК РФ Статья " + number + "."): raise ValueError("Unexpected statutory body")
        if any(p.startswith(("Путеводитель", "КонсультантПлюс", "Образец:", "Готовое решение")) for p in paragraphs): raise ValueError("Editorial block in statutory text")
        body = "\n\n".join(paragraphs)
        if len(body) > 80000: raise ValueError("Unexpected article size")
        return {"id": "tk-" + number, "citation": "ТК РФ, ст. " + number, "title": title, "source_url": url,
                "publisher": "КонсультантПлюс — публикация нормативного текста", "edition": "Действующий текст на " + args.through.isoformat(),
                "checked_on": args.through.isoformat(), "source_type": "normative", "sha256": sha256(body.encode()).hexdigest(),
                "file": "texts/tk-" + number + ".txt", "keywords": title.lower().split()}, body, raw_hash
    with ThreadPoolExecutor(max_workers=4) as pool: fetched = list(pool.map(fetch, sorted(NUMBERS)))
    reference_path = ROOT / "app/domain/rules/work_reference.json"
    previous = json.loads(reference_path.read_text(encoding="utf-8")) if reference_path.exists() else None
    manifest_path = ROOT / "knowledge/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    by_id = {item["id"]: item for item in manifest["documents"]}
    for item, body, raw_hash in fetched:
        if previous and item["sha256"] != previous["norms"][item["id"]]["sha256"]: raise ValueError("Norm changed: review rules before updating " + item["id"])
    norms = {key: {"sha256": by_id[key]["sha256"], "source_url": by_id[key]["source_url"]} for key in COMMON}
    for item, body, raw_hash in fetched:
        (ROOT / "knowledge" / item["file"]).write_text(body + "\n", encoding="utf-8")
        by_id[item["id"]] = item
        norms[item["id"]] = {"sha256": item["sha256"], "source_url": item["source_url"], "page_sha256": raw_hash}
    manifest.update(version="employment-" + args.through.isoformat() + ".1", checked_on=args.through.isoformat(),
                    scope="Выплаты, споры об увольнении, условия труда и рабочее время", documents=list(by_id.values()))
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    reference_path.write_text(json.dumps({"version": "work-rules-v1", "valid_from": "2026-09-01", "checked_through": args.through.isoformat(), "norms": norms}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"added_or_checked": len(fetched), "total_documents": len(by_id), "checked_through": args.through.isoformat()}))


if __name__ == "__main__": main()
