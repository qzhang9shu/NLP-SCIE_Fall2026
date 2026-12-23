"""Build the offline course edition. Run with --sources pointing at the source cache."""
import argparse
import bz2
from collections import defaultdict
import csv
import gzip
import json
from pathlib import Path
import re
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
NET = "https://raw.githubusercontent.com/exam-data/NETEMVocabulary/1ba76d1410375fc1d86b9cec29145ab865212c5c/"
ECD = "https://raw.githubusercontent.com/skywind3000/ECDICT/39cfb9672c0906b63569e0453c2e6abfb9ab182a/"
TAT = "https://downloads.tatoeba.org/exports/per_language/"
GV = "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/tmx/en-zhs.tmx.gz"
URLS = {
    "netem.json": NET + "netem_full_list.json",
    "ecdict.csv": ECD + "ecdict.csv",
    "wordnet.zip": "https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/corpora/wordnet.zip",
    "cmn-eng.zip": "https://www.manythings.org/anki/cmn-eng.zip",
    "teng.bz2": TAT + "eng/eng_sentences_detailed.tsv.bz2",
    "tcmn.bz2": TAT + "cmn/cmn_sentences_detailed.tsv.bz2",
    "tlinks.bz2": TAT + "cmn/cmn-eng_links.tsv.bz2",
    "globalvoices.tmx.gz": GV,
}
POS = re.compile(r"^(art|det|aux|prep|pron|conj|interj|int|num|adv|ad|adj|a|n|v|vi|vt|pl)\.\s*(.+)$", re.I)
TAG = {"a": "adj.", "ad": "adv.", "pl": "n.", "int": "interj."}
TOKENS = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*")
HAN = re.compile(r"[\u3400-\u9fff]")
SAFE_EN = re.compile(r"^[A-Z0-9][\s\S]*[.?!]$")
COMMON = {
    "a": [("art.", "一（个）；每一")], "an": [("art.", "一（个），用于元音音素前")],
    "the": [("art.", "特指已知的人或物；用于某些专名或最高级前")],
    "May": [("n.", "五月")], "March": [("n.", "三月")],
    "may": [("aux.", "可能；可以；祝愿")],
    "march": [("v.", "行进；游行；行军"),("n.", "游行；行军；进行曲")],
    "be": [("v.", "是；存在；处于某种状态"), ("aux.", "与现在分词构成进行时，与过去分词构成被动语态")],
    "to":[("prep.", "向；到；对于"),("inf.", "引出动词不定式")],
    "according to":[("prep.", "根据；按照")],"owing to":[("prep.","由于；因为")],
    "ought to":[("aux.","应该；理应")],
    "I": [("pron.", "我")],
    "china": [("n.", "瓷器")],
    "north": [("n.", "北；北方"), ("adj.", "北方的；朝北的"), ("adv.", "向北")],
    "god": [("n.", "神；神祇")],
    "conservative": [("adj.", "保守的"), ("n.", "保守派人士")],
    "core": [("n.", "核心；果核"), ("adj.", "核心的")],
    "pole": [("n.", "杆；柱；地极；磁极")],
    "polish": [("v.", "擦亮；润色"), ("n.", "抛光剂；光泽")],
    "fax": [("n.", "传真；传真件"), ("v.", "用传真发送")],
    "analog": [("adj.", "模拟的"), ("n.", "类似物")],
    "Catholic": [("n.", "天主教徒"), ("adj.", "天主教的")],
    "Christian": [("n.", "基督徒"), ("adj.", "基督教的")],
    "Latin": [("n.", "拉丁语"), ("adj.", "拉丁语的；拉丁的")],
    "Marxist": [("n.", "马克思主义者"), ("adj.", "马克思主义的")],
    "X-ray": [("n.", "X 射线；X 光片"), ("v.", "用 X 射线检查")],
    "have": [("v.","有；拥有；吃；经历"), ("aux.", "与过去分词构成完成时")],
    "that": [("det.", "那个；那"), ("pron.", "那；那个"), ("conj.", "引出从句"),
             ("adv.", "那么；到那种程度")],
    "as": [("prep.", "作为；以……身份"), ("conj.", "当……时；由于；正如"), ("adv.", "同样地；一样地")],
}
KNOWN_NOUNS = set(("laptop cyberspace coronavirus fertiliser saint April August Bible Christ Christmas "
                   "December Easter February Friday Internet January July June Monday November October Saturday "
                   "September Sunday Thanksgiving Thursday Tuesday Wednesday").split()) | {
                       "air conditioning", "ice cream", "living room"}
EXAM_REFERENCES = {
    "adapt": ("在该站统计的 32 套真题中出现 15 次，最常见的是表示适应。", "adapt"),
    "adopt": ("在该站统计的 32 套真题中出现 14 次，重点看采纳办法、策略或态度。", "adopt"),
    "address": ("在该站统计的 32 套真题中出现 26 次，其中 25 次是动词，表示着手处理问题。", "address"),
    "affect": ("查看 affect 在历年真题中的词义分布和具体语境。", "affect"),
}
def senses_for(word, raw, row):
    if word in COMMON:
        return [dict(pos=k, gloss=v) for k,v in COMMON[word]]
    result = []
    for line in row.get("translation","").replace("\\r","").replace("\\n","\n").splitlines():
        match = POS.match(line.strip())
        if not match:
            continue
        k, g = match.groups()
        if g.startswith("[") or not HAN.search(g):
            continue
        g = g.split("\\")[0].strip().replace(", ", "；")
        if g:
            result.append({"pos":TAG.get(k,k+"."),"gloss":g})
    if not result:
        if word in KNOWN_NOUNS:
            return [{"pos":"n.","gloss":raw}]
        tags = row.get("pos","").split("/")
        tag = next((tag.split(":")[0] for tag in tags if ":" in tag),"")
        result = [{"pos": TAG.get(tag, tag+"." if tag else ""), "gloss":raw}]
    return result

def wordnet_relations(path, vocabulary):
    synsets, edges = {}, []
    colloc = defaultdict(set)
    with ZipFile(path) as f:
        (ROOT/"data"/"wordnet-license.txt").write_bytes(f.read("wordnet/LICENSE"))
        for part in ["noun","verb","adv","adj"]:
            for line in f.read("wordnet/data."+part).decode("utf8").splitlines():
                if not line[:1].isdigit():
                    continue
                a=line.split(" |",1)[0].split()
                n=int(a[3],16)
                names=[v.split("(")[0].replace("_"," ") for v in a[4:4+2*n:2]]
                key=(a[2].replace("s","a"),a[0])
                synsets[key]=names
                for name in names:
                    words=name.split()
                    if len(words)==2 and all(w.islower() and w.isalpha() for w in words):
                        for term in words:
                            if term in vocabulary and len(term)>2:
                                colloc[term].add(name)
                start=5+2*n
                for i in range(int(a[start-1])):
                    sym, target, pos, idx=a[start+4*i:start+4*i+4]
                    if sym=="+" and idx!="0000":
                        ix=int(idx[:2],16)-1
                        if names[ix] in vocabulary:
                            edges.append((names[ix],(pos.replace("s","a"),target),int(idx[2:],16)-1))
    families=defaultdict(set)
    for word,key,ix in edges:
        name=synsets[key][ix]
        if name!=word and name.isalpha() and name.islower():
            families[word].add(name)
    return families,colloc

def dictionary(path, vocabulary, families, phrases):
    wanted=set(v.lower() for v in vocabulary)
    wanted.update(v for vs in families.values() for v in vs)
    wanted.update(v for vs in phrases.values() for v in vs)
    with path.open(encoding="utf-8-sig",newline="") as f:
        return {r["word"]:r for r in csv.DictReader(f) if r["word"] in wanted}

def short_gloss(word, lex):
    for l in lex.get(word,{}).get("translation","").replace("\\r","").split("\\n"):
        m=POS.match(l.strip())
        text=(m[2] if m else l).strip()
        if text.startswith("[") or not HAN.search(text):
            continue
        return re.split(r"[,，;；\\]",text)[0].strip()
    return ""

def all_forms(entry, dictionary_row):
    word=entry["word"]
    result={word}
    for tagval in dictionary_row.get("exchange","").split("/"):
        tag, sep, val=tagval.partition(":")
        if sep and tag in ("p","d","i","3","s","r","t") and val.isalpha():
            result.add(val)
    if word=="be": result.update(("am","is","are","was","were","been","being"))
    variants=entry.get("spelling_variants") or ""
    if isinstance(variants,str):
        result.update(v for v in re.split(r"[,、;/，； ]+",variants) if v.isalpha())
    return result

def gloss_terms(senses, basic):
    pieces=[basic]+[s["gloss"] for s in senses]
    return sorted({p.strip("（），。…的地 ") for text in pieces for p in re.split(r"[()（）,，;；、/]",text) if HAN.search(p)},
                  key=lambda p: (-len(p), p))

def root_note(word, family):
    suffixes={"ness":"性质或状态","less":"没有……的","ful":"充满……的","ment":"行为或结果","able":"可以……的","ity":"性质或状态","ship":"关系、身份或状态","ist":"人或专业从业者","ism":"思想、制度或现象","ly":"常构成副词","er":"执行动作的人或物","or":"执行动作的人或物","tion":"行为、过程或结果","ation":"行为、过程或结果"}
    for aff,desc in suffixes.items():
        if not word.endswith(aff):
            continue
        stem=word[:-len(aff)]
        bases={stem,stem+"e",stem.removesuffix("i")+"y",stem.removesuffix("at")+"ate"}
        if len(stem)>2 and stem[-1:]==stem[-2:-1]: bases.add(stem[:-1])
        for base in sorted(bases & family):
            if len(base)>=2: return f"{base} + -{aff}（{desc}），拼写按派生形式变化。" if word!=base+aff else f"{base} + -{aff}（{desc}）。"
    prefixes = {"re": "再次", "un": "否定或逆转", "dis": "否定、去除或分离", "mis": "错误地",
                "over": "过度或超出", "under": "不足或低于", "anti": "反对",
                "pre": "在先或预先", "post": "在后", "inter": "在……之间", "non": "非；不"}
    for prefix, definition in prefixes.items():
        stem = word.removeprefix(prefix)
        if stem != word and stem in family and len(stem) >= 3:
            return f"{prefix}-（{definition}）+ {stem}。"
    return ""

def candidate_map(entries,lex):
    index=defaultdict(set)
    for e in entries:
        for form in all_forms(e,lex.get(e["word"],{})):
            index[form.lower()].add(e["word"])
    return index

def find_targets(text,index):
    out=defaultdict(list)
    tokens=list(TOKENS.finditer(text))
    for i,m in enumerate(tokens):
        for size in (1,2):
            if i+size>len(tokens):continue
            end=tokens[i+size-1].end()
            form=text[m.start():end]
            for word in index.get(form.lower(),()):
                if word in ("March","May") and form!=word: continue
                if word in ("march","may") and form in ("March","May"):continue
                out[word].append((m.start(),end))
    return {w:loc[0] for w,loc in out.items() if len(loc)==1}

def tatoeba_pairs(cache):
    with ZipFile(cache/"cmn-eng.zip") as z:
        for line in z.read("cmn.txt").decode("utf8").splitlines():
            en,zh,src=line.split("\t",2)
            ids=re.findall(r"#(\d+) \((.*?)\)",src)
            if len(ids)==2: yield en,zh,ids
    with bz2.open(cache/"tlinks.bz2","rt",encoding="utf8") as f:
        pairs=[line.rstrip().split("\t") for line in f]
    en_ids={en for zh,en in pairs}
    zh_ids={zh for zh,en in pairs}
    def sentences(filename,selected):
        found={}
        with bz2.open(cache/filename,"rt",encoding="utf8") as f:
            for line in f:
                a=line.rstrip("\n").split("\t")
                if a[0] in selected: found[a[0]]=(a[2],a[3] or "Tatoeba contributor")
        return found
    eng=sentences("teng.bz2",en_ids);cmn=sentences("tcmn.bz2",zh_ids)
    for zh,en in pairs:
        if zh in cmn and en in eng: yield eng[en][0],cmn[zh][0],[(en,eng[en][1]),(zh,cmn[zh][1])]

def clean(en,zh):
    return (4<=len(en.split())<=28 and len(zh)<=120 and HAN.search(zh) and SAFE_EN.match(en)
            and not re.search(r"[<>{}\[\]_/]|http|xxx",en,re.I) and not re.search(r"[<>_]|http",zh,re.I))


def global_voices_pairs(path):
    with gzip.open(path, "rb") as source:
        for action, node in ET.iterparse(source, events=("start", "end")):
            if action == "start" and node.tag == "body":
                body = node
            if action == "end" and node.tag == "tu":
                yield [("".join(seg.itertext())).strip() for seg in node.findall("./tuv/seg")]
                body.remove(node)

def sample(entries,index,terms,cache):
    best=defaultdict(dict)
    def consider(word,example,where,score):
        en=example["en"]
        s=best[word]
        if en in s:
            if s[en][0]>=score:return
        elif len(s)>=3:
            worst=min(s,key=lambda v:s[v][0])
            if s[worst][0]>=score:return
            del s[worst]
        s[en]=(score,example,where)
    for en,zh,ids in tatoeba_pairs(cache):
        en,zh=en.strip(),zh.strip()
        if not clean(en,zh):continue
        for word,loc in find_targets(en,index).items():
            term=next((t for t in terms[word] if t and t in zh),"")
            # Prefer good bilingual sense matches and short, contextualised sentences.
            score=(50 if len(term)>=2 else 12 if term else 0) + 16-abs(len(en.split())-9)
            if en[loc[0]:loc[1]]==word:score+=3
            if re.search(r"[這個說們認國過裏裏請時學]",zh):score-=5
            (enid,ena),(zhid,zha)=ids
            ex=dict(en=en,zh=zh,sense=term,source=f"Tatoeba #{enid}（{ena}）／#{zhid}（{zha}）",
                    url="https://tatoeba.org/en/sentences/show/"+enid)
            consider(word,ex,loc,score)
    # Every editorial example is a full source sentence. Each named target must occur once.
    missing = {word for word, senses in terms.items()
               if not best[word] or max(row[0] for row in best[word].values()) < 26}
    remaining_forms = {form: words & missing for form, words in index.items() if words & missing}
    if (cache/"globalvoices.tmx.gz").is_file():
        for locator, pair in enumerate(global_voices_pairs(cache/"globalvoices.tmx.gz"), 1):
            if len(pair) != 2 or not clean(*pair):
                continue
            en, zh = pair
            if not 0.6 < len(zh) / len(en.split()) < 4.5:
                continue
            for word, loc in find_targets(en, remaining_forms).items():
                term = next((t for t in terms[word] if len(t) >= 2 and t in zh), "")
                if term:
                    score = 44-abs(len(en.split())-12)
                    ex = dict(en=en, zh=zh, sense=term, source=f"Global Voices 社群 · OPUS v2018q4 第 {locator} 段",
                              url=GV)
                    consider(word, ex, loc, score)
    overrides=json.loads((HERE/"editorial_cards.json").read_text(encoding="utf8"))
    for word,card in overrides.items():
        if word not in terms:
            continue
        for offset,ex in enumerate(card.get("examples",[])):
            targets=find_targets(ex["en"],index)
            if word not in targets:
                raise ValueError(f"词卡例句中找不到唯一目标词 {word}: {ex['en']}")
            consider(word,ex,targets[word],200-offset)
    for editorial in sorted(HERE.glob("examples*.tsv")):
        for num,line in enumerate(editorial.read_text(encoding="utf8").splitlines(),1):
            if not line or line.startswith("#"):continue
            keys,en,zh=line.split("\t")
            targets=find_targets(en,index)
            for word in keys.split("|"):
                if word not in targets: raise ValueError(f"{editorial.name}:{num}: {word} not unique in {en}")
                term=next((t for t in terms[word] if t and t in zh),"")
                ex=dict(en=en,zh=zh,source="项目自编",sense=term)
                consider(word,ex,targets[word],180)
    return best

def build(cache):
    raw=next(iter(json.loads((cache/"netem.json").read_text(encoding="utf8")).values()))
    vocab={r["单词"] for r in raw}
    families,phrases=wordnet_relations(cache/"wordnet.zip",vocab)
    lex=dictionary(cache/"ecdict.csv",vocab,families,phrases)
    entries=[]; terms={}
    for r in raw:
        w=r["单词"]
        senses=senses_for(w,r["释义"],lex.get(w,{}))
        derivatives=[]
        for v in sorted(families[w],key=lambda v:(v not in vocab,len(v),v)):
            if gl:=short_gloss(v,lex): derivatives.append(f"{v} · {gl}")
        matches=[]
        for v in sorted(phrases[w],key=lambda v:(len(v),v)):
            if gl:=short_gloss(v,lex): matches.append(f"{v} · {gl}")
        e=dict(id=f"w{r['序号']:04}",word=w,ipa=r["英式音标"],senses=senses,
               frequency=r["真题次数"],roots=root_note(w,families[w]),derivatives=derivatives[:5],
               collocations=matches[:5],confusables=[],rare_senses=[],examples=[],cloze={},
               basic_gloss=r["释义"],spelling_variants=r["其他拼写"])
        if w in EXAM_REFERENCES:
            note, slug = EXAM_REFERENCES[w]
            e["exam_reference"] = {"note": note, "url": f"https://english.deyideyi.com/words/{slug}/"}
        entries.append(e)
        terms[w]=gloss_terms(senses,r["释义"])
    index=candidate_map(entries,lex)
    best=sample(entries,index,terms,cache)
    overrides=json.loads((HERE/"editorial_cards.json").read_text(encoding="utf8"))
    roots = dict(line.split("\t", 1) for line in (HERE/"roots.tsv").read_text(encoding="utf8").splitlines() if line)
    comparisons = defaultdict(list)
    similar_words = defaultdict(set)
    for line in (HERE/"confusables.tsv").read_text(encoding="utf8").splitlines():
        if not line or line.startswith("#"):
            continue
        left, right, note = line.split("\t", 2)
        comparisons[left].append(note)
        comparisons[right].append(note)
        if left in vocab and right in vocab:
            similar_words[left].add(right)
            similar_words[right].add(left)
    pairs = [("adapt","adopt"), ("affect","effect"), ("complement","compliment"),
             ("principal","principle"), ("economic","economical"), ("historic","historical"),
             ("sensible","sensitive"), ("stationary","stationery"), ("access","assess"),
             ("ensure","assure"), ("ensure","insure"), ("assure","insure")]
    for left, right in pairs:
        if left in vocab and right in vocab:
            similar_words[left].add(right)
            similar_words[right].add(left)
    for e in entries:
        w=e["word"]; values=sorted(best[w].values(),key=lambda x:-x[0])
        if values:
            depth=2 if len(e["senses"])>1 or len(terms[w])>2 else 1
            choices=values[:max(depth,len(overrides.get(w,{}).get("examples",[])))]
            e["examples"]=[v[1] for v in choices]
            _,ex,(start,end)=values[0]
            e["cloze"]={"text":ex["en"][:start]+"____"+ex["en"][end:],"answer":ex["en"][start:end],
                        "zh":ex["zh"],"sense":ex["sense"]}
        edited=overrides.get(w,{})
        e["roots"]=edited.get("roots") or roots.get(w) or e["roots"]
        e["confusables"].extend(comparisons.get(w, []))
        if similar_words.get(w):
            e["similar_words"] = sorted(similar_words[w])
        for key in ("collocations","derivatives","confusables","rare_senses"):
            e[key]=list(dict.fromkeys(edited.get(key,[])+e[key]))
    book=dict(id="netem-2024-en1",title="考研英语（一）大纲词汇 · 2024 版",version="2024.1",
              frequency_source="NETEM · 2005–2023 考研真题词表出现次数",entries=entries)
    return book

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sources",type=Path,default=Path(tempfile.gettempdir())/"gpt-vocab-corpus")
    ap.add_argument("--download",action="store_true")
    ap.add_argument("--audit",action="store_true",help="Print words still requiring examples")
    args=ap.parse_args();cache=args.sources
    if args.download:
        cache.mkdir(parents=True,exist_ok=True)
        for name,url in URLS.items():
            if not (cache/name).exists():
                print("Downloading",name,flush=True)
                with urllib.request.urlopen(url,timeout=180) as r:(cache/name).write_bytes(r.read())
    book=build(cache)
    missing=[e["word"] for e in book["entries"] if not e["examples"]]
    if args.audit:
        print(f"Missing sentences: {len(missing)}");print(" ".join(missing))
    elif missing:raise SystemExit(f"{len(missing)} entries lack bilingual examples. Run --audit.")
    if not missing:
        (ROOT/"data"/"book.json").write_text(json.dumps(book,ensure_ascii=False,separators=(",",":")),encoding="utf8")
        print("Wrote",len(book["entries"]),"entries.")
if __name__=="__main__": main()

