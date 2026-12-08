"""Convert Datasets/IEC_Knowledge_Dataset.json into the chatbot's FAQ format.

Usage:  python tools/convert_iec_dataset.py
Writes: data/iec/faq_iec_dataset.json

The original Question, Answer and Citizen_Action texts are kept word for word. Added:
  - extra example questions (other wordings, Hinglish, Bengali) for matching,
  - "audience": citizen or official (official records are kept but not used by the chatbot),
  - sources split per document, with the page references the dataset gives.
These records have page references, not exact quotes: "verification": "page_reference"
until each answer is checked against its PDF page.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "Datasets" / "IEC_Knowledge_Dataset.json"
OUT = ROOT / "data" / "iec" / "faq_iec_dataset.json"

# Records written for IEC teams, municipalities or policy makers, or built on
# international or city-specific cases: kept in the file, not answered in the chat.
OFFICIAL = {"011", "027", "035", "044", "046", "047", "049", "054", "056", "058", "059", "063", "066", "067", "068",
            "069", "070", "071", "072", "073", "074", "075", "076", "077", "088", "090",
            # A city case study; plastic_carry_bag_thickness (faq_draft.json) answers it from the rules.
            "034"}

TOPICS = {
    "Waste Segregation at Source": "segregation", "Reduce, Reuse, Recycle": "reduce_reuse",
    "Home Composting and Biodegradable Waste": "composting", "Plastic Waste Reduction": "plastic",
    "E-waste and Battery Waste": "e_waste", "Responsible Disposal and Anti-Littering": "littering",
    "Door-to-Door Collection and Waste Collectors": "collection", "Community Participation and Institutions": "community",
    "Children, Students and Schools": "schools", "Behaviour Change and IEC Methods": "iec_methods",
    "Common Misconceptions and FAQs": "misconceptions",
}

# Other ways citizens ask the same question.
EXTRA = {
    "001": ["why segregate waste", "what is the benefit of separating garbage", "kachra alag kyun karna chahiye", "বর্জ্য আলাদা করব কেন"],
    "002": ["how many bins do i need", "how many types of waste to separate", "kitne dustbin chahiye", "কটা ডাস্টবিন লাগবে", "four stream segregation"],
    "003": ["two bins or three bins which is right", "2 bin or 3 bin or 4 bin", "earlier they said two dustbins"],
    "004": ["what is wet waste", "wet waste examples", "geela kachra kya hai", "ভেজা বর্জ্য কী"],
    "005": ["where to throw vegetable peels", "sabzi ke chilke kahan daalein", "সবজির খোসা কোথায় ফেলব"],
    "006": ["dry waste examples", "what goes in dry waste", "sukha kachra kya hai", "শুকনো বর্জ্য কী"],
    "007": ["should i wash milk packets before throwing", "clean packaging before dry waste", "dirty food packets dry waste"],
    "008": ["what counts as sanitary waste", "are diapers sanitary waste", "sanitary kachra kya hai"],
    "009": ["how to wrap sanitary pads", "how to dispose sanitary napkin", "pad kaise phenke", "স্যানিটারি প্যাড কীভাবে ফেলব"],
    "010": ["why keep sanitary pads separate", "can sanitary pads go with dry waste"],
    "012": ["what is special care waste", "special care waste examples", "special care kachra kya hai"],
    "013": ["where to give special care waste", "who collects special care waste", "special care waste kahan dein"],
    "014": ["what happens if i mix waste", "mixed garbage problem", "mila hua kachra dene se kya hota hai"],
    "015": ["collector did not take my mixed waste", "why collector refused garbage", "kachrawala mila hua kachra nahi le raha"],
    "016": ["not sure if wet or dry", "confusing packaging which bin", "pata nahi geela hai ya sukha"],
    "017": ["maid handles garbage who should segregate", "domestic help segregation responsibility", "kaamwali bai kachra alag kare ya hum"],
    "018": ["is segregation only women's work", "should men also segregate waste"],
    "019": ["how to arrange bins at home", "best way to keep dustbins at home", "ghar me dustbin kaise rakhein"],
    "020": ["what are 5rs", "5r of waste", "rethink refuse reduce reuse recycle"],
    "021": ["how to reduce waste at home", "kam kachra kaise karein", "কীভাবে বর্জ্য কমাব"],
    "022": ["how to reuse old things", "reuse ideas at home", "purani cheezon ka dobara use"],
    "023": ["why is recycling important", "benefit of recycling", "recycling kyun zaroori hai"],
    "024": ["can i sell newspapers and bottles", "sell dry waste to kabadiwala", "raddi bech sakte hain", "পুরোনো কাগজ বিক্রি"],
    "025": ["how to stop food waste", "avoid wasting food at home", "khana barbad kaise na karein"],
    "026": ["how do i begin composting", "start compost at home", "ghar pe compost shuru kaise karein"],
    "028": ["city already collects wet waste why compost", "why compost if municipality collects"],
    "029": ["is processing wet waste compulsory for housing societies", "apartment must process wet waste",
            "housing society wet waste rule"],
    "030": ["composting in school", "can a school make compost"],
    "031": ["are chips packets recyclable", "can wrappers be recycled", "chips ka packet recycle hota hai"],
    "032": ["how to avoid single use plastic", "reduce plastic use", "plastic kam kaise karein", "প্লাস্টিক কম ব্যবহার"],
    "033": ["non woven bag same as cloth bag", "is non-woven bag plastic"],
    "034": ["are polythene bags banned", "thin carry bags banned", "patli polythene ban hai"],
    "036": ["what can shopkeepers do about plastic", "shop plastic bag alternatives"],
    "037": ["how to dispose old batteries", "where to throw used cells", "purani battery kahan phenke", "পুরোনো ব্যাটারি কোথায় ফেলব"],
    "038": ["how to dispose old mobile", "where to give old charger", "e-waste disposal", "purana phone kahan dein", "পুরোনো মোবাইল কোথায় দেব"],
    "039": ["how to dispose fused cfl", "broken tube light disposal", "cfl bulb kahan phenke"],
    "040": ["how to dispose expired medicines", "old tablets disposal", "expired dawai kahan phenke", "মেয়াদ উত্তীর্ণ ওষুধ কোথায় ফেলব"],
    "041": ["can i burn garbage", "is burning leaves allowed", "kachra jalana mana hai", "আবর্জনা পোড়ানো যায়"],
    "042": ["is littering illegal", "throwing garbage on road rules", "sadak pe kachra phenkna mana hai"],
    "043": ["fine for littering", "penalty for not segregating", "kachra phenkne pe jurmana", "নোংরা ফেলার জরিমানা"],
    "045": ["can i throw garbage in drain", "throwing waste in nala", "nale me kachra daal sakte hain"],
    "048": ["do i need permission for a wedding event waste", "inform municipality before function", "big event waste rules"],
    "050": ["how to give waste to collector", "how to hand over garbage", "kachrawale ko kachra kaise dein"],
    "051": ["is there a user fee for garbage", "do i pay for garbage collection", "kachra uthane ka paisa"],
    "052": ["why respect waste pickers", "respect safai karmachari", "safaimitra ka samman"],
    "053": ["garbage collector not coming", "what if waste collector does not come", "kachrawala nahi aaya", "ময়লা নিতে আসেনি"],
    "055": ["how can our society reduce waste", "rwa waste reduction ideas"],
    "057": ["how to volunteer for cleanliness", "volunteer for swachh city", "safai abhiyan me kaise judein"],
    "060": ["how should markets manage waste", "vegetable market waste management"],
    "061": ["what must restaurants do with waste", "bulk waste generator rules", "hotel waste rules"],
    "062": ["what can kids do for cleanliness", "how can children help keep area clean"],
    "064": ["what is an eco brick", "how to make eco bricks"],
    "065": ["how can college students help with waste", "nss waste activities"],
    "078": ["is there an app for waste complaints", "swachhata app"],
    "079": ["truck mixes everything why segregate", "garbage van mixes waste anyway", "gadi sab mila deti hai to alag kyun karein"],
    "080": ["isn't waste the municipality's job", "why should citizens manage waste"],
    "081": ["eco friendly bag in wet waste", "biodegradable bag which bin", "compostable bag which bin"],
    "082": ["does my one wrapper matter", "one wrapper won't make a difference"],
    "083": ["what to do with garden waste", "garden trimmings disposal", "bagan ka kachra"],
    "084": ["what to do with puja flowers", "temple flowers disposal", "pooja ke phool kahan daalein", "পুজোর ফুল কোথায় ফেলব"],
    "085": ["how to throw broken glass", "broken glass disposal", "tuta kaanch kaise phenke", "ভাঙা কাচ কীভাবে ফেলব"],
    "086": ["do diapers go in wet waste", "baby diaper disposal", "diaper kahan phenke", "ডায়াপার কোথায় ফেলব"],
    "087": ["what to do with old clothes", "are old clothes waste", "purane kapde ka kya karein", "পুরোনো জামাকাপড় কী করব"],
    "089": ["how does garbage affect health", "health effects of waste"],
    "091": ["can i bury garbage", "bury waste in backyard"],
    "092": ["what if i don't segregate", "consequence of not segregating"],
}

PAGE_PART = re.compile(r"^\s*([A-Z0-9_]+)\s+(.*)$")


def sources(record: dict, keys: set[str], titles: dict[str, str]) -> list[dict]:
    """'NITI_BC p.32; WWC p.42' -> one source per document, with its page reference."""
    out: list[dict] = []
    for part in record["Page_Number"].split(";"):
        m = PAGE_PART.match(part)
        if m and m.group(1) in keys:
            doc, pages = m.group(1), m.group(2).strip()
        else:
            # One source only: the page reference has no document key.
            doc = next((k for k, t in titles.items() if t in record["Source_Document"]), None)
            pages = part.strip()
        if not doc:
            continue
        existing = next((s for s in out if s["doc"] == doc), None)
        if existing:
            existing["pages"] += "; " + pages
        else:
            out.append({"doc": doc, "pages": pages, "quotes": []})
    return out


# Which waste category (data/iec/waste_categories.json) a record is about, so its answer can
# name the bin of this project's 4-bin scheme. The dataset's own text names no bin colours.
WASTE_CATEGORY = {
    "004": "wet", "005": "wet", "084": "wet", "083": "garden",
    "006": "dry_recyclable", "007": "dry_recyclable", "016": "dry_other", "085": "dry_other", "087": "dry_other",
    "008": "sanitary", "009": "sanitary", "010": "sanitary", "086": "sanitary",
    "012": "domestic_hazardous", "013": "domestic_hazardous", "037": "domestic_hazardous",
    "039": "domestic_hazardous", "040": "domestic_hazardous",
    "038": "e_waste",
}


def main() -> None:
    data = json.loads(SRC.read_text(encoding="utf-8"))
    docs = {k: {"title": v["title"], "url": v.get("url", "")} for k, v in data["sources"].items()}
    titles = {k: v["title"] for k, v in docs.items()}
    entries = []
    for r in data["records"]:
        num = r["Record_ID"].split("-")[1]
        entry = {
            "id": f"iec_{num}",
            "record_id": r["Record_ID"],
            "topic": TOPICS.get(r["Main_Category"], "other"),
            "audience": "official" if num in OFFICIAL else "citizen",
            "questions": [r["Question"]] + [q for q in EXTRA.get(num, []) if q != r["Question"]],
            "answer": {"en": r["Answer"]},
            "citizen_action": {"en": r["Citizen_Action"]} if r.get("Citizen_Action") else None,
            "waste_category": WASTE_CATEGORY.get(num),
            "example": r.get("Practical_Examples") or None,
            "evidence_type": r["Evidence_Type"],
            "dataset_verification": r["Verification_Status"],
            "sources": sources(r, set(docs), titles),
            "verification": "page_reference",
            "status": "draft",
        }
        entries.append({k: v for k, v in entry.items() if v is not None})
    out = {
        "_about": ("Converted from Datasets/IEC_Knowledge_Dataset.json (v" + str(data.get("version")) + ", "
                   + str(data.get("generated")) + ") by tools/convert_iec_dataset.py. Question, Answer and "
                   "Citizen_Action are the dataset's own text. Records have page references, not exact quotes; "
                   "they must be checked against the PDFs and approved before citizens see them. "
                   "audience=official records are not used by the chatbot."),
        "status": "draft",
        "dataset_notes": data.get("notes", []),
        "documents": docs,
        "entries": entries,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    citizen = sum(e["audience"] == "citizen" for e in entries)
    print(f"{len(entries)} records -> {OUT.name}: {citizen} citizen, {len(entries) - citizen} official; "
          f"{sum(len(e['questions']) for e in entries if e['audience'] == 'citizen')} citizen example questions")
    missing = [e["id"] for e in entries if not e["sources"]]
    if missing:
        print("records without a parsed source:", missing)


if __name__ == "__main__":
    main()
