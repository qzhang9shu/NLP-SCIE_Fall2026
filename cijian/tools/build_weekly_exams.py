"""Index locally supplied PDFs for private practice, with reference answer provenance."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import re
import tempfile
import unicodedata
from urllib.request import urlopen
from zipfile import ZipFile

from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
DEYIDEYI = "https://english.deyideyi.com"
REV = "ce0e9ac7c48e74738ffaeb04ff7033e69ea314c9"
REPO = "https://github.com/LIziak112/structured-kaoyan-english"
ARCHIVE = f"{REPO}/blob/{REV}/data"
ARCHIVE_ZIP = f"https://codeload.github.com/LIziak112/structured-kaoyan-english/zip/{REV}"
KEYS_2026 = {
    "eng1": ("ADBCBCADADDDCABCCBBA", "CDABB", "DABCA", "AACBD", "DCBDC", "BEAGD"),
    "eng2": ("CBACADBDCABDADCADBCB", "DCAAC", "BACDA", "BACDB", "DCCBB", "EAGCD"),
}
KEY_URL_2026 = {
    "eng1": "https://static.kaoyan.cn/file/question/2025/12/27/4644ae5c80a12b9a2135e54dc56c0724.pdf#page=25",
    "eng2": "https://static.kaoyan.cn/file/question/2025/12/27/73ddc93ef0849e1c5809476a040e9eec.pdf#page=23",
}
TRANSLATIONS_2026 = {
    "eng1": [
        "回顾这一术语的历史，可以看出科学素养的定义随着时代不断变化，使科学教育目标的确定变得更复杂。",
        "当今社会似乎迫切需要回到那种科学素养观：多教科学是什么、如何运作，少让学生死记科学事实。",
        "教育工作者主张让高中生完成细致的实验操作，因为他们认为这样做主要有助于培养逻辑推理和观察能力。",
        "直到二十世纪四十年代出现「科学素养」一词，科学界才有了足以引起公众关注的有力口号，并将改进科学教育确立为重要的国家目标。",
        "美国最初高度重视科学素养，源于科学技术在二战中发挥的重要作用，也源于人们所察觉的美国士兵的不足。",
    ],
    "eng2": [
        "穿戴与心理的关系指的是衣着会如何影响我们的思想、感受和行为。特定服装能唤起某些情绪，例如舒适的休闲装让人感到自在，而正式着装可能使人更专注。服装也会影响自信心。衣着令人舒适而自信时，自尊和整体心情都可能好转。文化和社会因素同样影响我们的穿衣选择，不同文化关于着装的规范和预期，会影响人们穿什么，以及他们如何理解这些服装。"
    ],
}


def compact(text):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKC", text).casefold())


def clean(value):
    if not isinstance(value, str):
        return ""
    value = re.sub(r"</?(?:u|ins|b|em)>", "", value)
    return value.replace("**", "").strip()


def passage(group):
    parts = group.get("passage") or []
    return "\n\n".join(filter(None, map(clean, [parts] if isinstance(parts, str) else parts)))


def options(values):
    return [{"id": key, "label": clean(value)} for key, value in (values or {}).items() if clean(value)]


def source_page(pages, raw_pieces):
    pieces = [compact(v) for v in raw_pieces if v]
    anchors = [piece[:60] for piece in pieces if len(piece) >= 40]
    hits = [i for i, body in enumerate(pages) if any(anchor in body for anchor in anchors)]
    return hits[0] + 1 if hits else None


def compatible(pdf, text):
    text = compact(text)
    if text in pdf:
        return True
    if len(text) < 14:
        return False
    step = max(8, len(text) // 10)
    blocks = [text[i:i+step] for i in range(0, len(text) - step + 1, step)]
    return sum(block in pdf for block in blocks) / len(blocks) >= .78


def metadata(root, path, year, scope, section, label, page, key_url):
    exam = {"eng1": "英语一", "eng2": "英语二", "unified": "统考英语"}[scope]
    if year >= 2011 and scope != "unified" and section != "text5":
        analysis = f"{DEYIDEYI}/papers/{year}-{scope}/{section}/"
        analysis_label = "得意英语原题解析"
    else:
        analysis = key_url
        analysis_label = "真题档案参考答案"
    paper = f"{year}-{scope}"
    return {"id": f"{paper}-{section}", "paper_id": paper, "year": year, "scope": scope,
            "section": section, "title": f"{year} {exam} · {label}", "label": label,
            "page": page, "pdf": path.relative_to(root).as_posix(), "analysis_url": analysis,
            "analysis_label": analysis_label, "answer_url": key_url}


def archive_groups(root, path, year, scope, archive, pdf_pages):
    normalized_pages = [compact(page) for page in pdf_pages]
    pdf = "".join(normalized_pages)
    code = str(year) if scope == "unified" else f"{year}-{scope[-1]}"
    key_url = f"{ARCHIVE}/{code}/{code}.md"
    for section in archive["sections"]:
        for group in section.get("groups", []):
            kind = group.get("type") or ("reading" if group.get("title", "").startswith("Text") else "")
            if kind not in {"cloze","reading","ordering","gap_fill","matching","heading_matching",
                            "translation","translation_sentences","translation_full"} or group.get("images"):
                continue
            items = []
            material = passage(group)
            shared = options(group.get("options"))
            qs = group.get("questions") or []
            if not qs:
                continue
            first = str(qs[0].get("number", ""))
            if kind == "reading":
                number = re.search(r"\d+", group.get("title", ""))
                passage_number = int(number[0]) if number else ((int(first) - 21) // 5 + 1 if int(first or 0) >= 21 else 0)
                if not 1 <= passage_number <= 5:
                    continue
                slug, label = f"text{passage_number}", f"Text {passage_number}"
            elif kind in {"cloze","translation","translation_sentences","translation_full"}:
                slug, label = ("cloze","完形填空") if kind=="cloze" else ("translation","翻译")
            else:
                slug, label = "partb", {"ordering":"段落排序", "gap_fill":"七选五",
                                        "matching":"信息匹配", "heading_matching":"小标题匹配"}[kind]
            if shared and not all(compatible(pdf, o["label"]) for o in shared):
                continue
            if material and not compatible(pdf, material):
                continue
            directions = clean(section.get("instructions"))
            for q in qs:
                n = str(q.get("number") or "")
                answer = clean(q.get("answer"))
                stem = clean(q.get("stem"))
                local_options = options(q.get("options"))
                if not re.fullmatch(r"\d{1,2}", n) or not answer:
                    break
                if slug == "translation":
                    if stem and not compatible(pdf, stem):
                        break
                    if not stem and not material:
                        break
                    items.append({"number":n,"type":"translation","prompt":stem or "将上方全文译成中文",
                                  "options":[],"reference":answer})
                    continue
                available = local_options or shared
                if (answer.upper() not in {o["id"] for o in available}
                        or any(not compatible(pdf, o["label"]) for o in local_options)
                        or stem and len(stem.split()) >= 4 and not compatible(pdf, stem)):
                    break
                items.append({"number":n,"type":"choice","prompt":stem or f"第 {n} 空",
                              "options": local_options or [{"id":opt["id"],"label":""} for opt in shared],
                              "correct":answer.upper()})
            if len(items) != len(qs) or len({q["number"] for q in items}) != len(qs):
                continue
            order = group.get("order")
            if order and isinstance(order,list) and all(isinstance(part,dict) for part in order):
                chain = " → ".join(str(part.get("given") or f"[{part.get('number')}]") for part in order)
                material = (material + "\n\n" + chain).strip()
            material = re.sub(r"\{\{\s*(\d+)\s*\}\}", r"___(\1)___", material)
            if not material and not shared:
                continue
            page = source_page(normalized_pages, [
                *(re.split(r"\n\s*\n", material)[:4]), *(o["label"] for o in shared[:3]),
                *(q["prompt"] for q in items[:2])])
            if not page:
                continue
            yield {**metadata(root,path,year,scope,slug,label,page,key_url),
                   "material":material, "directions":directions, "shared":shared, "items":items}


def clean_layout(page):
    return "\n".join(line.rstrip() for line in page.splitlines()
                     if not re.search(r"https?://|^\s*\d+\s*$", line))


def paragraphs(text):
    parts = re.split(r"\n\s*\n", text.strip())
    return "\n\n".join(" ".join(part.split()) for part in parts if part.strip())


def span(text, begin, end=None):
    text = re.split(begin, text, maxsplit=1, flags=re.M)[-1]
    return re.split(end, text, maxsplit=1, flags=re.M)[0] if end else text


def read_questions(text, numbers, key):
    split = re.split(r"(?m)^\s*(\d{1,2})\.\s+", text)
    found = {int(split[i]): split[i+1] for i in range(1,len(split),2)}
    for number, answer in zip(numbers,key,strict=True):
        part = found.get(number,"")
        blocks = re.split(r"(?<!\S)([A-D])\.\s*", part)
        if blocks[1::2] != list("ABCD"):
            return []
        yield {"number":str(number), "type":"choice", "prompt":" ".join(blocks[0].split()) or f"第 {number} 空",
               "options":[{"id":blocks[i],"label":" ".join(blocks[i+1].split())} for i in range(1,len(blocks),2)],
               "correct":answer}


def more_recent(root, path, scope, pages):
    if len(pages) < 14:
        return
    pages = [clean_layout(page) for page in pages]
    keys = KEYS_2026[scope]
    for index,key in enumerate(keys[:5]):
        first = 1 if index==0 else 21+5*(index-1)
        section = "cloze" if index==0 else f"text{index}"
        label = "完形填空" if index==0 else f"Text {index}"
        next_section = r"^\s*Section\s+II\b" if index==0 else None
        items = list(read_questions(span(pages[2*index+1], r"(?!)", next_section), range(first,first+len(key)),key))
        if len(items) != len(key):
            continue
        material = span(pages[2*index], r"^\s*Text\s+\d+\s*$" if index else r"ANSWER SHEET\.\s*\(10 points\)")
        if index==0:
            material = re.sub(r" {2,}(\d{1,2}) {2,}", r" ___(\1)___ ", material)
        key_source = f"{DEYIDEYI}/papers/2026-eng1/text4/" if scope=="eng1" and index==4 else KEY_URL_2026[scope]
        yield {**metadata(root,path,2026,scope,section,label,2*index+1,key_source),
               "material":paragraphs(material),"directions":"","shared":[],"items":items}
    part = span(pages[10]+"\n"+pages[11], r"\(10 points\)", r"^\s*Part\s+C\s*$")
    if scope == "eng1":
        blocks = re.split(r"(?m)^\s*([A-H])\.\s+", part)
        shared = [{"id":blocks[i],"label":" ".join(blocks[i+1].split()).split("F →")[0].strip()}
                  for i in range(1,len(blocks),2)]
        if len(shared) == 8:
            yield {**metadata(root,path,2026,scope,"partb","段落排序",11,KEY_URL_2026[scope]),
                   "material":"F → [41] → [42] → H → [43] → C → [44] → [45]", "shared":shared,
                   "directions":"按原卷要求为每个空位选择一个段落。",
                   "items":[{"number":str(n),"type":"choice","prompt":f"第 {n} 空","correct":answer,
                             "options":[{"id":x["id"],"label":""} for x in shared if x["id"] not in "FHC"]}
                            for n,answer in enumerate(keys[5],41)]}
    else:
        sep = re.search(r"(?m)^\s+A\.\s+",part)
        if sep:
            table = part[sep.start():]
            choice_text = re.sub(r"(?m)^\s*4[1-5]\.\s+.+? {2,}(?=[A-G]\.)", "",table)
            blocks = re.split(r"(?m)^\s*([A-G])\.\s+",choice_text)
            shared = [{"id":blocks[i],"label":" ".join(blocks[i+1].split())} for i in range(1,len(blocks),2)]
            names = [" ".join(name.split()) for name in
                     re.findall(r"(?m)^\s*4[1-5]\.\s+(.+?) {2,}(?=[A-G]\.)",table)]
            if len(shared)==7 and len(names)==5:
                yield {**metadata(root,path,2026,scope,"partb","信息匹配",11,KEY_URL_2026[scope]),
                       "material":paragraphs(part[:sep.start()]),"shared":shared,"directions":"",
                       "items":[{"number":str(n),"type":"choice","prompt":name,"correct":answer,
                                 "options":[{"id":x["id"],"label":""} for x in shared]}
                                for n,(name,answer) in enumerate(zip(names,keys[5],strict=True),41)]}
    page = pages[12]
    material = span(page, r"\(15\s+points\)") if scope=="eng2" else page
    stems = [paragraphs(material)] if scope=="eng2" else [
        " ".join(chunk.split()).split(". ",1)[0].rstrip(".")+"." for chunk in re.split(r"\((?:46|47|48|49|50)\)",material)[1:]]
    if len(stems)==len(TRANSLATIONS_2026[scope]):
        yield {**metadata(root,path,2026,scope,"translation","翻译",13,KEY_URL_2026[scope]),
               "material":paragraphs(material),"directions":"","shared":[],
               "items":[{"number":str(n),"type":"translation",
                         "prompt":stem if scope=="eng1" else "将上方全文译成中文",
                         "options":[],"reference":reference}
                        for n,(stem,reference) in enumerate(zip(stems,TRANSLATIONS_2026[scope],strict=True),46)]}


def import_paper(task):
    root,path,year,scope,source = task
    try:
        pages = [page.extract_text(extraction_mode="layout") or "" for page in PdfReader(path).pages]
        groups = more_recent(root,path,scope,pages) if year==2026 else archive_groups(root,path,year,scope,source,pages)
        return path.name, list(groups), None
    except Exception as error:
        return path.name, [], str(error)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cache = Path(tempfile.gettempdir()) / f"cijian-structured-{REV[:8]}.zip"
    parser.add_argument("--archive", type=Path, default=cache)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.download and not args.archive.is_file():
        with urlopen(ARCHIVE_ZIP, timeout=30) as source:
            args.archive.write_bytes(source.read())
    task_list = []
    with ZipFile(args.archive) as sources:
        documents = {}
        for name in sources.namelist():
            if match := re.search(r"/data/(\d{4}(?:-[12])?)/\1\.json$", name):
                documents[match[1]] = json.loads(sources.read(name))
        for path in sorted(ROOT.glob("考研英语*真题*/*.pdf")):
            year = int(path.name[:4])
            scope = "unified" if year < 2010 else "eng2" if "英语二" in path.name else "eng1"
            code = str(year) if scope=="unified" else f"{year}-{scope[-1]}"
            if code in documents or year==2026:
                task_list.append((ROOT,path,year,scope,documents.get(code)))
    bank = {}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for name,groups,error in pool.map(import_paper,task_list):
            print(f"{name}: {len(groups)} 篇" + (f" ({error})" if error else ""),flush=True)
            for group in groups:
                bank.setdefault(group["id"], group)
    if not bank:
        raise SystemExit("没有找到可作答的真题")
    output = ROOT / "data/weekly_exams.local.json"
    staged = output.with_suffix(".tmp")
    staged.write_text(json.dumps(list(bank.values()),ensure_ascii=False,indent=2),encoding="utf-8")
    staged.replace(output)
    print(f"{len(task_list)} 份本地试卷，{len(bank)} 篇可作答真题")


if __name__ == "__main__":
    main()
