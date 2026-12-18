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
# Exact quotes checked against the PDF of the SWM Rules, 2026 (replace its page references).
SWM26_QUOTES = ROOT / "data" / "iec" / "swm26_quotes.json"

# Records written for IEC teams, municipalities or policy makers, or built on
# international or city-specific cases: kept in the file, not answered in the chat.
OFFICIAL = {"011", "027", "035", "044", "046", "047", "054", "056", "058", "059", "063", "066", "067", "068",
            "069", "070", "071", "072", "073", "074", "075", "076", "077", "078", "088", "090",
            # A city case study; plastic_carry_bag_thickness (faq_draft.json) answers it from the rules.
            "034",
            # How other cities ran volunteer campaigns: not about sorting waste.
            "057", "065"}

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
    "026": ["how do i begin composting", "start compost at home", "ghar pe compost shuru kaise karein",
            "खाद कैसे बनाएं", "khaad kaise banaye", "কম্পোস্ট কীভাবে বানাব"],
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
    # 049 is answered to citizens: they ask how to keep a crowd, festival or event clean (2026-12-09).
    "049": ["how to maintain cleanliness during large gatherings", "how to keep a big event clean",
            "keeping a festival or mela clean", "cleanliness at a puja pandal or wedding",
            "bhid me safai kaise rakhein"],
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
    "084": ["what to do with puja flowers", "temple flowers disposal", "pooja ke phool kahan daalein", "পুজোর ফুল কোথায় ফেলব",
            "what to do with waste after a puja", "puja waste"],
    "085": ["how to throw broken glass", "broken glass disposal", "tuta kaanch kaise phenke", "ভাঙা কাচ কীভাবে ফেলব"],
    "086": ["do diapers go in wet waste", "baby diaper disposal", "diaper kahan phenke", "ডায়াপার কোথায় ফেলব"],
    "087": ["what to do with old clothes", "are old clothes waste", "purane kapde ka kya karein", "পুরোনো জামাকাপড় কী করব"],
    "089": ["how does garbage affect health", "health effects of waste", "how does waste affect the river"],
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


# Answers corrected against the SWM Rules, 2026 (2026-12-09): the dataset's text contradicted
# Rule 3(1)(zx), which lists expired medicines and household waste batteries as special care
# waste. Written for citizens; bins from this project's 4-bin scheme (red: hazardous, yellow:
# medical, as in data/iec/waste_items.json). Quotes in data/iec/swm26_quotes.json.
CORRECTED = {
    "012": "Special care waste is household waste that needs careful handling. The Solid Waste Management "
           "Rules, 2026 list: old paint drums, pesticide cans or bottles, CFL bulbs, tube lights, expired "
           "medicines, broken mercury thermometers and used batteries - these go in the red bin. Used needles, "
           "syringes and soiled gauze are also special care waste; put them in the yellow bin. Keep all of "
           "them separate from wet and dry waste.",
    "037": "Used household batteries are special care waste under the Solid Waste Management Rules, 2026. "
           "Do not put them in wet or dry waste: put them in the red bin and hand them over when your local "
           "body collects special care waste, or at a special care waste deposition centre. The Rules also "
           "say battery waste is covered by separate rules, so follow your local body's instructions.",
    "040": "Expired medicines are special care waste under the Solid Waste Management Rules, 2026. Keep "
           "them separate from wet and dry waste: put them in the red bin and hand them over when your local "
           "body collects special care waste, or at a special care waste deposition centre.",
}

# Answers replaced by the department's approved chatbot guidance
# (IEC/Waste_Segregation_Chatbot_Guidance_Revised.docx): its FAQ (section 7), household setup
# (section 6.1) and safe-handling table (section 5). Where the dataset disagreed with it
# (a separate sanitary bin, the Swachhata App, other cities' fine amounts), the guidance wins.
# These records lose the dataset's Citizen_Action and cite the guidance only.
GUIDANCE = "GUIDANCE"
GUIDANCE_DOC = {"title": "Waste Segregation Guidance: Revised Chatbot Content (department)",
                "file": "IEC/Waste_Segregation_Chatbot_Guidance_Revised.docx"}
APPROVED = {
    "001": ("Segregation at source ensures wet waste becomes compost, clean dry waste gets recycled, and hazardous "
            "items are treated safely, keeping garbage out of landfills and protecting sanitation workers.", "7"),
    "002": ("Keep two daily bins, Green for wet waste and Blue for dry waste, plus separate closed containers or "
            "boxes for Red (hazardous waste and e-waste) and Yellow (household medical waste). Wrapped sanitary "
            "waste goes with dry waste, handed over separately. Construction rubble goes in no household bin: "
            "book a municipal C&D pickup.", "2, section 7"),
    "003": ("Follow the municipality's four-stream system (Green, Blue, Red, Yellow) so hazardous and medical "
            "items never mix with recyclable dry waste.", "7"),
    "007": ("A quick rinse or wipe to remove food and liquids is enough. Food residue ruins paper and cardboard "
            "recyclables.", "7"),
    "008": ("Sanitary waste is used diapers, sanitary pads, tampons and condoms. Wrap it securely and hand it over "
            "separately with dry waste (Blue). Never flush it or throw it in a drain.", "3"),
    "009": ("Wrap it securely right after use in the original pouch or in newspaper, mark it with a red dot or "
            "cross if possible, and hand it over separately with dry waste. Never flush it or throw it in a "
            "drain.", "3, section 5"),
    "010": ("Unwrapped sanitary waste exposes sanitation workers to infections and clogs drains. Wrapping it and "
            "handing it over separately ensures safe incineration.", "7"),
    "013": ("Keep Red (hazardous waste and e-waste) and Yellow (household medical waste) in separate closed "
            "containers, out of children's reach, and hand them over separately to the waste collector or at "
            "the municipality's collection centre. Ask your waste collector or the municipality for the collection "
            "day.", "6.1, section 8"),
    "014": ("Mixed waste cannot be composted or recycled properly and ends up in dumpsites, polluting soil, air "
            "and water. Hidden glass, needles and sanitary waste also injure and infect workers.", "7"),
    "015": ("Under municipal bye-laws, collectors are instructed not to accept unsegregated waste. Separate it "
            "into the correct categories and hand it over on the next round.", "7"),
    "016": ("Empty it and wipe it clean, then put it in the Blue dry-waste bin, never in wet waste.", "5"),
    "017": ("Everyone who generates waste is responsible. Share the task across all family members and explain "
            "the bin rules clearly to domestic helpers.", "7"),
    "019": ("Keep separate containers for Green (wet) and Blue (dry) waste every day, plus safe closed "
            "containers for Red (hazardous and e-waste) and Yellow (medical) waste, out of children's reach. "
            "Put the Green bin near the kitchen sink, use a lidded bin for wrapped sanitary waste, and teach "
            "everyone at home, including domestic staff, the colour codes.", "6.1"),
    "038": ("Old phones, chargers, cables, earphones, computers and small appliances are e-waste. Keep them "
            "separate from wet and dry waste and put them in the Red bin, or hand them to an authorised e-waste "
            "collector. Never break devices open or burn cables to recover metal.", "3, section 5"),
    "039": ("Keep CFL bulbs and tube lights unbroken in their original cardboard sleeve or wrapped in newspaper, "
            "and hand them over separately with Red-bin hazardous waste, so no mercury escapes.", "5"),
    "041": ("No. Open burning of leaves or trash is illegal, causes severe air pollution, and attracts municipal "
            "fines.", "7"),
    "043": ("Littering, burning waste and failing to segregate at source attract spot fines and penalties "
            "under municipal solid waste bye-laws. The amounts are set in your municipality's bye-laws.", "7"),
    "045": ("No. Dumping waste in drains, canals or water bodies is strictly prohibited: it causes waterlogging "
            "and breeds disease-carrying mosquitoes.", "7"),
    "048": ("Yes. Events of more than 100 people at unlicensed venues must notify the municipality at least three "
            "working days in advance and provide separate wet and dry bins.", "6.1"),
    "053": ("If the collector skips collection or mixes your segregated waste, lodge a complaint on the Citizen "
            "App rather than dumping waste outside.", "6.1"),
    "079": ("Collection vehicles have separate compartments or bags for segregated streams. If you see staff "
            "mixing segregated waste, report the vehicle number on the Citizen App, and continue "
            "segregating.", "7"),
    "081": ("No. Most non-woven bags are polypropylene plastic, and certified bioplastics rarely break down in "
            "home composters. Put them in the Blue bin unless your municipality runs an industrial composting "
            "plant.", "5"),
    "083": ("Small twigs and leaves go in the Green bin or a home compost pit. Keep large branches stacked neatly "
            "on your premises for municipal garden-waste pickup. Never burn them.", "5"),
    "084": ("Put flowers and leaves in the Green bin, and plastic bags, foil and synthetic thread in the Blue "
            "bin. Never dump offerings in rivers, ponds or drains.", "5"),
    "085": ("Wrap it securely in thick layers of newspaper or put it in a cardboard box, label it 'Broken Glass / "
            "Sharp', and hand it over separately with dry waste.", "5"),
    "086": ("No. Diapers contain plastic and absorbent gels that do not compost. Empty solids into the toilet, "
            "wrap the diaper tightly in newspaper, and put it with wrapped sanitary waste.", "7"),
    "087": ("Donate clean, wearable clothes and usable shoes. Torn, unwearable cloth goes in the Blue dry-waste "
            "bin.", "5"),
    "091": ("Never bury mixed waste or plastic. You may bury only wet kitchen and garden waste in a covered home "
            "compost pit on your own property.", "7"),
    "092": ("Collectors are instructed not to accept unsegregated waste, and failing to segregate at source "
            "attracts spot fines and penalties under municipal solid waste bye-laws. Separate your waste into "
            "the correct categories and hand it over on the next round.", "7"),
}


# Citizen answers reworded so that no source is named (no rules, ministries, agencies or
# reports: citizens see plain advice; the sources stay in "sources" for review). Facts are
# kept, and follow the approved guidance where it says more (bins, no fine amounts, bulk
# generators by the notified threshold). (answer, citizen_action or None to keep the dataset's).
REWORDED = {
    "004": ("Wet waste is organic, biodegradable waste: kitchen waste, food waste and vegetable waste. It can be "
            "composted or used to make biogas.", None),
    "006": ("Dry waste is waste that is not wet, sanitary or hazardous. Most of it is recyclable material such as "
            "plastic, paper, glass and metal.", None),
    "012": ("Special care waste is household waste that needs careful handling. Old paint drums, pesticide cans or "
            "bottles, CFL bulbs, tube lights, expired medicines, broken mercury thermometers and used batteries go "
            "in the red bin. Used needles, syringes and soiled gauze go in the yellow bin. Keep all of them separate "
            "from wet and dry waste.", "Store these separately in a safe, closed container and hand them over "
            "separately to the waste collector or at your municipality's collection centre."),
    "018": ("No, it is everyone's responsibility. Household waste work often falls mainly on women. Sharing "
            "segregation tasks among all family members makes the habit stronger and fairer.", None),
    "020": ("The five Rs are: Rethink (is it really waste?), Refuse (say no to single-use items), Reduce (avoid "
            "creating waste in the first place), Reuse (use items again) and Recycle (turn materials into new "
            "products).", None),
    "021": ("The most effective way is not to create it in the first place. Refuse single-use items, buy only what "
            "you need, avoid food waste, and choose reusable products. Prevention comes first, recycling last.", None),
    "022": ("Reuse saves energy, resources and money: for example, turn old jeans into a bag. Indian cities have run "
            "reuse campaigns: Bhopal's Bartan Bank (utensil bank) and Kitaab Ghar (book sharing), and Panaji "
            "promoted cloth bags and steel plates.", None),
    "023": ("Recycling recovers materials and saves landfill space: aluminium cans can become new cans, and plastic "
            "bottles can become raw material for t-shirts. Recycling only works when dry waste is segregated and "
            "clean.", None),
    "024": ("Yes. Clean dry waste with market value, such as newspaper, cardboard, metal and plastic bottles, can be "
            "sold to the raddiwala. Some cities also run exchange schemes: Panaji's 'Shop with Your Waste' let "
            "residents exchange clean recyclables for notebooks, pens or erasers.", None),
    "025": ("Plan what you cook and buy, store food properly, and compost what cannot be eaten. Food waste can "
            "become compost and biogas.", None),
    "026": ("Composting turns food waste into manure. Start with a bin, pot or pit, add only wet waste (peels, food "
            "scraps, leaves), mix in dry material such as dry leaves or coco peat, and keep it covered and aerated. "
            "Ask your municipality about composting training or compost bins.",
            "Set up a small compost unit, add only wet waste, and ask your municipality about training or compost "
            "bins."),
    "028": ("Composting at source reduces what has to be transported and processed, and produces useful manure. "
            "Households, communities and institutions should compost wet waste where it is made whenever possible. "
            "In Alappuzha, about 9,000 households make their own fertiliser.", None),
    "029": ("If it is a bulk waste generator, yes. Housing societies and institutions above the notified daily waste "
            "threshold must segregate at source, register on the central online portal and process wet and garden "
            "waste on-site, for example by composting.",
            "Ask your municipality whether your society is a bulk waste generator; if it is, register on the portal "
            "and set up on-site composting."),
    "030": ("Yes. Schools can set up a composting area in the garden, managed by students. Taliparamba involved "
            "around 15 schools in its Thelima project.", None),
    "031": ("Some can, but many are hard to recycle. Plastic-lined packaging is hard to separate, and multi-layered "
            "wrappers (chips packets, foil pouches) have low recycling value. Put clean, dry wrappers in the blue "
            "dry-waste bin so they can be sent for energy recovery, and buy less heavily packaged products.", None),
    "032": ("Refuse single-use items such as plastic cutlery, plates and straws, carry your own bag and bottle, and "
            "choose reusable alternatives. Bhopal ran a 'Carry Your Own Bottle' campaign, and Panaji promoted cloth "
            "bags and steel plates.", None),
    "033": ("No. People often mistake non-woven bags for cloth bags, but they are usually made of plastic "
            "(polypropylene). Choose genuine cloth or jute bags you can reuse many times.", None),
    "036": ("Shops can stop giving thin bags, encourage customers to bring their own bags, and keep two bins for "
            "customers. In Bobbili, shops were given two bins and shop owners were made responsible for their "
            "customers' waste.", "Avoid thin bags and ask customers to bring their own."),
    "037": ("Do not put used batteries in wet or dry waste. Keep them in a dry, closed box and put them in the red "
            "bin, handed over separately to the waste collector or at your municipality's collection centre.",
            "Store used batteries in a closed box and hand them over separately."),
    "040": ("Keep expired medicines in their original strips or bottles, separate from wet and dry waste, and put "
            "them in the red bin, handed over separately to the waste collector or at your municipality's "
            "collection centre.", "Store them separately and hand them over with red-bin waste."),
    "042": ("Throwing, burning or burying waste on streets or open public spaces, or dumping it in drains or "
            "water bodies, is prohibited, and it attracts spot fines under municipal bye-laws.", None),
    "049": ("Big gatherings stay clean when there are enough bins and regular collection: at the Prayagraj Kumbh in "
            "2019, 20,000 dustbins, 120 tipper vehicles and 40 compactors removed 10,000 tonnes of waste over 50 "
            "days.", None),
    "050": ("Your municipality collects segregated waste door to door. Hand over each stream separately at the "
            "collection time, with sanitary waste wrapped, and red and yellow waste kept apart.", None),
    "051": ("Waste generators must pay the user fee set in the municipality's bye-laws; the amount is set by your "
            "municipality. Regular, reliable collection is what the fee pays for.", "Pay the user fee as notified by your municipality."),
    "052": ("Waste pickers and sanitation workers (SafaiMitras) recover recyclables and earn their livelihood from "
            "them, and municipalities must include them in the waste system. Segregating your waste and wrapping "
            "sanitary waste protects their health and safety.", None),
    "055": ("Societies can hold meetings to agree on segregation, appoint volunteers or Swachhata Champions, set up "
            "on-site composting, run a reuse or sharing corner, and track progress. Indore awarded zero-waste tags "
            "to colonies that did this.", None),
    "057": ("Many cities rely on volunteers: Vengurla's Swachhata Doots trained residents door to door, and Panaji's "
            "student volunteers demonstrated segregation. Contact your municipality or ward office to join.",
            "Register with your municipality or a local NGO as a volunteer."),
    "060": ("Markets are bulk waste generators and must segregate at source. Vendors can compost organic waste "
            "on-site: Mysuru's vegetable vendors compost in drums with coco peat.", None),
    "061": ("They are bulk waste generators. They must segregate at source, register on the central online portal, "
            "arrange collection of dry, sanitary and hazardous waste, and process wet and garden waste on-site "
            "through composting, biomethanation or another approved method.", None),
    "062": ("Children can segregate at home, remind family members, avoid littering, join school competitions and "
            "clean-ups, and make eco-bricks or recycled art. Children often influence their parents: in Kakinada, "
            "students carried the message home to their families.", None),
    "080": ("No. Everyone who generates waste has duties: segregate it into the four bins, wrap sanitary waste, "
            "never litter or burn waste, and pay the user fee. Keeping the city clean is everyone's business.", None),
    "082": ("Small amounts add up. Uncollected waste ends up on our land, in drains and in rivers, and some plastics "
            "take hundreds of years to decompose. What each person does also shows others what is normal.", None),
    "089": ("Poor waste handling breeds mosquitoes and flies and pollutes water. In Alappuzha, dumped waste spread "
            "mosquitoes linked to dengue and chikungunya; in Ambikapur, diarrhoea cases fell by half after waste "
            "management improved.", None),
}


# The approved guidance's own wording of its FAQ (section 7), added as example questions.
GUIDANCE_QUESTIONS = {
    "001": ["Why should I segregate my waste?"],
    "002": ["How many bins do I need?", "how many dustbins should i keep at home"],
    "003": ["I have seen posters with two or three bins. Which is right?"],
    "007": ["Do I need to wash packaging before putting it in the blue bin?", "should i rinse packaging"],
    "010": ["Why can't sanitary pads go with other waste unwrapped?"],
    "013": ["which day is collection for hazardous waste", "when is hazardous waste collected",
            "when do they collect red bin waste"],
    "014": ["What happens if waste is mixed?"],
    "015": ["Why did the collector refuse my waste?", "collector refused to take my garbage"],
    "017": ["Whose job is segregation at home?"],
    "026": ["can I get a free compost bin", "where can I get compost bins"],
    "041": ["Can I burn garbage or leaves?", "is it allowed to burn waste"],
    "043": ["Can I be fined for not segregating?", "is there a fine for not segregating waste"],
    "045": ["Can I throw waste in a drain or nallah?"],
    "048": ["Do I need to inform the municipality before a big event?", "event of more than 100 people waste"],
    "053": ["What if the garbage collector does not come?", "collector skipped my house"],
    "079": ["The collection vehicle mixes everything anyway. Why should I bother?",
            "the garbage vehicle mixes segregated waste", "why segregate if the vehicle mixes it",
            "the collector mixes my segregated waste", "how to report a collector mixing waste",
            "collector mixes wet and dry waste"],
    "081": ["Can I put eco-friendly bags in wet waste?", "can compostable bags go in the green bin"],
    "086": ["Do diapers go in the green bin because they contain human waste?"],
    "091": ["Can I bury waste in my backyard?"],
}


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


# What other cities did (Bhopal, Panaji, the Kumbh) and other text a citizen here has no use for,
# cut from the dataset's answers: (text cut, text put in its place).
TRIMMED = {
    "018": (' Household waste work often falls mainly on women.',
            ''),
    "022": (" Indian cities have run reuse campaigns: Bhopal's Bartan Bank (utensil bank) and Kitaab Ghar (book sharing), and Panaji promoted cloth bags and steel plates.",
            ''),
    "024": (" Some cities also run exchange schemes: Panaji's 'Shop with Your Waste' let residents exchange clean recyclables for notebooks, pens or erasers.",
            ''),
    "028": (' In Alappuzha, about 9,000 households make their own fertiliser.',
            ''),
    "030": (' Taliparamba involved around 15 schools in its Thelima project.',
            ''),
    "032": (" Bhopal ran a 'Carry Your Own Bottle' campaign, and Panaji promoted cloth bags and steel plates.",
            ''),
    "036": ("giving thin bags, encourage customers to bring their own bags, and keep two bins for customers. In Bobbili, shops were given two bins and shop owners were made responsible for their customers' waste.",
            'giving thin bags and encourage customers to bring their own bags.'),
    "049": (': at the Prayagraj Kumbh in 2019, 20,000 dustbins, 120 tipper vehicles and 40 compactors removed 10,000 tonnes of waste over 50 days.',
            '.'),
    "055": (' Indore awarded zero-waste tags to colonies that did this.',
            ''),
    "060": (" on-site: Mysuru's vegetable vendors compost in drums with coco peat.",
            ' on-site.'),
    "062": (' Children often influence their parents: in Kakinada, students carried the message home to their families.',
            ''),
    "064": (' Jamshedpur promoted them in schools and societies, and Kakinada ran eco-brick training.',
            ''),
    "089": (' In Alappuzha, dumped waste spread mosquitoes linked to dengue and chikungunya; in Ambikapur, diarrhoea cases fell by half after waste management improved.',
            ''),
}


def trimmed(num: str, answer: str) -> str:
    if num not in TRIMMED:
        return answer
    cut, instead = TRIMMED[num]
    if answer.count(cut) != 1:
        raise SystemExit(f"IEC-{num}: the text to cut is not in the answer any more")
    return answer.replace(cut, instead)


def with_quotes(num: str, sources: list[dict], quotes: dict) -> list[dict]:
    """The record's SWM Rules 2026 page reference replaced by its checked quotes, if any."""
    checked = quotes["records"].get(num)
    if not checked:
        return sources
    out = []
    for src in sources:
        out += [{"doc": "SWM26", **q} for q in checked] if src["doc"] == "SWM26" else [src]
    return out


def verification(sources: list[dict]) -> str:
    quoted = [bool(s["quotes"]) for s in sources]
    return "quoted" if quoted and all(quoted) else "partly_quoted" if any(quoted) else "page_reference"


def main() -> None:
    data = json.loads(SRC.read_text(encoding="utf-8"))
    quotes = json.loads(SWM26_QUOTES.read_text(encoding="utf-8"))
    docs = {k: {"title": v["title"], "url": v.get("url", "")} for k, v in data["sources"].items()}
    if "SWM26" in docs:
        docs["SWM26"]["file"] = quotes["file"]
    docs[GUIDANCE] = GUIDANCE_DOC
    titles = {k: v["title"] for k, v in docs.items()}
    entries = []
    for r in data["records"]:
        num = r["Record_ID"].split("-")[1]
        entry = {
            "id": f"iec_{num}",
            "record_id": r["Record_ID"],
            "topic": TOPICS.get(r["Main_Category"], "other"),
            "audience": "official" if num in OFFICIAL else "citizen",
            "questions": [r["Question"]] + [q for q in EXTRA.get(num, []) + GUIDANCE_QUESTIONS.get(num, [])
                                            if q != r["Question"]],
            "answer": {"en": trimmed(num, APPROVED[num][0] if num in APPROVED else REWORDED[num][0] if num in REWORDED
                                     else CORRECTED.get(num, r["Answer"]))},
            "answer_note": ("From the department's approved chatbot guidance." if num in APPROVED else
                            "Corrected against the SWM Rules, 2026 (2026-12-09); the dataset's answer "
                            "contradicted Rule 3(1)(zx).") if num in APPROVED or num in CORRECTED else None,
            "citizen_action": ({"en": REWORDED[num][1]} if num in REWORDED and REWORDED[num][1] else
                               {"en": r["Citizen_Action"]} if r.get("Citizen_Action") and num not in APPROVED else None),
            "waste_category": WASTE_CATEGORY.get(num),
            "example": r.get("Practical_Examples") or None,
            "evidence_type": r["Evidence_Type"],
            "dataset_verification": r["Verification_Status"],
            "sources": ([{"doc": GUIDANCE, "pages": "section " + APPROVED[num][1], "quotes": []}] if num in APPROVED
                        else with_quotes(num, sources(r, set(docs), titles), quotes)),
            "status": "approved" if num in APPROVED else "draft",
        }
        entry["verification"] = verification(entry["sources"])
        entries.append({k: v for k, v in entry.items() if v is not None})
    out = {
        "_about": ("Converted from Datasets/IEC_Knowledge_Dataset.json (v" + str(data.get("version")) + ", "
                   + str(data.get("generated")) + ") by tools/convert_iec_dataset.py. Question, Answer and "
                   "Citizen_Action are the dataset's own text, except answers with an answer_note (corrected against the SWM Rules 2026). Sources have page references; SWM Rules 2026 sources "
                   "have exact quotes from data/iec/swm26_quotes.json (verification: quoted or partly_quoted). "
                   "They must be checked and approved before citizens see them. "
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
