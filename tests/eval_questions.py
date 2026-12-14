"""Paraphrase evaluation set: citizen questions worded differently from the stored examples.

Used by tools/eval_matching.py to compare keyword matching with keyword + embeddings.
Each case: (question, set of acceptable answer_guide values). An empty set means the
chatbot should NOT answer (off-topic or something we have no answer for).

DEV is used while tuning thresholds. TEST is held out: only measured at the end, never
tuned on, so the reported numbers are honest. Do not move cases between the two.
"""

# Answers that are equally right for the same question.
WET = {"iec:category:wet", "faq:iec_004", "faq:wet_waste_examples", "faq:iec_005", "iec:item:leftover_food"}
DRY = {"iec:category:dry_recyclable", "iec:category:dry_other", "faq:iec_006"}
SANITARY = {"iec:category:sanitary", "faq:iec_008", "faq:iec_009", "faq:iec_010", "iec:item:sanitary_pad"}
SPECIAL = {"faq:iec_012", "faq:iec_013", "iec:category:domestic_hazardous"}
SEGREGATE = {"iec:segregation", "faq:iec_001", "faq:iec_002", "faq:iec_019"}
COMPOST_START = {"faq:pot_composting_steps", "faq:iec_026", "faq:wet_waste_at_home_options",
                 "faq:compost_small_flat", "faq:what_is_composting"}
VEHICLES = {"garbage_vehicles", "garbage_vehicles_nearest"}
COMPLAIN = {"register_complaint", "report_problem"}
STATUS = {"complaint_status", "complaint_latest", "complaint_pending", "complaint_resolved"}
TOILETS = {"toilets_list", "toilets_nearest"}
DONORS = {"blood_donors_all", "blood_donors_group"}
NONE: set = set()
# Advice with no single FAQ entry ("keep my area clean"): asking back with FAQ questions is right.
ADVICE_ASK = {"faq:did_you_mean", "faq:iec_057", "faq:iec_062"}

DEV = [
    # garbage vehicles
    ("when will the kachra truck reach my lane", VEHICLES),
    ("has the rubbish lorry left yet", VEHICLES),
    ("i want to see where the waste pickup van is on the map", VEHICLES),
    ("garbage wala kab aayega", VEHICLES),
    ("is the municipality truck coming to my area today", VEHICLES),
    # complaints
    ("the bin outside my house is full since 3 days", COMPLAIN),
    ("nobody came to take the trash this week", COMPLAIN),
    ("there is a heap of rubbish at the corner of my road", COMPLAIN),
    ("drain water is coming onto the road", COMPLAIN),
    ("the streetlamp near my house is dead", COMPLAIN),
    ("i need to lodge a grievance", COMPLAIN),
    ("how can i file a complaint with the municipality", COMPLAIN),
    ("my road has not been swept for a week", COMPLAIN),
    # complaint status
    ("what happened to the complaint i made", STATUS),
    ("any update on my grievance", STATUS),
    ("did they fix the problem i reported", STATUS),
    ("is my issue still open", STATUS),
    # complaint types
    ("what sorts of problems can i report", {"complaint_types", "cleanliness_issues"}),
    ("list of grievance categories", {"complaint_types", "cleanliness_issues"}),
    # toilets
    ("is there a washroom nearby", TOILETS),
    ("i need a loo", TOILETS),
    ("public bathroom kahan hai", TOILETS),
    ("where can i pee around here", TOILETS),
    # blood
    ("someone needs b positive blood urgently", DONORS),
    ("list of people who donate blood", DONORS),
    ("i want to give blood", {"blood_donor_register"}),
    ("how do i become a donor", {"blood_donor_register"}),
    # city, places, areas
    ("tell me something about this town", {"city_info"}),
    ("what is the route to the city centre", {"how_to_reach"}),
    ("which districts does the app work in", {"districts"}),
    ("show the wards or zones", {"zones"}),
    # collection history
    ("did they collect waste from my home today", {"collection_latest", "collection_history"}),
    ("past pickups at my house", {"collection_history", "collection_latest"}),
    # account and others
    ("how do i create an account", {"app_account"}),
    ("where do i pay the water bill", {"payments"}),
    ("do i have any messages from the app", {"notifications"}),
    ("what is my household id", {"citizen_details"}),
    ("i have a suggestion to improve the city", {"city_idea"}),
    # waste categories
    ("which bin does food go in", WET),
    ("what is kitchen waste", WET),
    ("what counts as recyclable waste", DRY),
    ("how should i throw used pads", SANITARY),
    ("what is hazardous household waste", SPECIAL),
    ("how do i separate my rubbish properly", SEGREGATE),
    ("how many dustbins should a house keep", SEGREGATE),
    # items
    ("where should i put chicken leftovers", {"iec:item:meat_bones", "faq:compost_meat_dairy"} | WET),
    ("how to get rid of an old mobile", {"iec:item:mobile_phone", "faq:iec_038", "iec:category:e_waste"}),
    ("what to do with dead batteries", {"iec:item:battery", "faq:iec_037"}),
    ("where do expired tablets go", {"iec:item:expired_medicine", "faq:iec_040", "iec:category:home_medical"}),
    ("how to throw a broken mirror", {"iec:item:broken_glass", "faq:iec_085"}),
    ("where do old newspapers go", {"iec:item:newspaper"} | DRY),
    ("how to dispose of a used nappy", {"iec:item:diaper", "faq:iec_086"} | SANITARY),
    ("what about old torn clothes", {"iec:item:old_clothes", "faq:iec_087"}),
    # composting
    ("how do i turn food scraps into manure", COMPOST_START),
    ("my compost pit stinks", {"faq:compost_smell"}),
    ("small worms are crawling in my compost", {"faq:compost_maggots"}),
    ("compost is very soggy", {"faq:compost_too_wet"}),
    ("can earthworms make compost", {"faq:vermicomposting_basics"}),
    ("how to know manure is ready to use", {"faq:compost_ready"}),
    # rules and awareness
    ("is burning leaves allowed", {"faq:iec_041"}),
    ("will i get a penalty for throwing garbage on the road", {"faq:iec_043", "faq:iec_042"}),
    ("are thin polythene bags banned", {"faq:plastic_carry_bag_thickness", "faq:plastic_banned_items"}),
    ("how can i use less plastic", {"faq:iec_032"}),
    ("what are the 5 r", {"faq:iec_020"}),
    ("can i earn money from scrap", {"faq:iec_024"}),
    ("how does garbage harm health", {"faq:iec_089"}),
    ("why separate waste when the truck mixes it", {"faq:iec_079"} | SEGREGATE),
    ("must i pay for garbage collection", {"faq:iec_051"}),
    ("what to do with puja flowers", {"faq:iec_084", "iec:item:puja_flowers"}),
    # advice about cleanliness: the waste FAQ, never the complaint lists (2026-12-09)
    ("how can i improve the cleanliness in my area?", ADVICE_ASK),
    ("tips to keep my neighbourhood clean", ADVICE_ASK),
    ("during large gatherings how do i maintain cleanliness", {"faq:iec_049"}),
    ("How are large gatherings kept clean", {"faq:iec_049"}),
    ("how to keep a big event clean", {"faq:iec_049"}),
    # off-topic or no answer: must NOT answer
    ("what is the weather tomorrow", NONE),
    ("who won the cricket match", NONE),
    ("book a train ticket to delhi", NONE | {"bookings"}),
    ("recommend a good movie", NONE),
    ("what is the price of gold", NONE),
    ("how do i recycle solar panels", NONE),
    ("my neighbour is noisy", NONE),
    ("tell me a recipe for biryani", NONE),
    ("how to apply for a passport", NONE),
    ("what is the capital of france", NONE),
]

TEST = [
    # garbage vehicles
    ("track the trash truck", VEHICLES),
    ("where's the dustcart right now", VEHICLES),
    ("kachra gaadi abhi kahan pahunchi", VEHICLES),
    ("what time does the waste lorry pass by", VEHICLES),
    # complaints
    ("rubbish has been lying here for days, nobody cleans", COMPLAIN),
    ("the sewer is overflowing on my street", COMPLAIN),
    ("big pothole in front of my gate", COMPLAIN),
    ("i want to raise an issue with the corporation", COMPLAIN),
    ("trash collector skipped my building", COMPLAIN),
    ("dead dog lying on the road", COMPLAIN),
    # status
    ("what is going on with my grievance", STATUS),
    ("was my complaint solved", STATUS),
    ("show complaints i filed", STATUS),
    # toilets
    ("closest restroom", TOILETS),
    ("any public lavatory near me", TOILETS),
    ("sulabh shauchalay kahan hai", TOILETS),
    # blood
    ("need o negative donor", DONORS),
    ("who can donate blood in my city", DONORS),
    ("sign me up to donate blood", {"blood_donor_register"}),
    # city and app
    ("info about my city", {"city_info"}),
    ("how to travel to the city", {"how_to_reach"}),
    ("list the districts", {"districts"}),
    ("how do i log in to the app", {"app_account"}),
    ("pay house tax", {"payments"}),
    ("show my alerts", {"notifications"}),
    ("show my details", {"citizen_details"}),
    ("when was waste last taken from my house", {"collection_latest", "collection_history"}),
    # waste categories
    ("what goes in the green bin", WET | {"iec:bin:green"}),
    ("what is biodegradable", WET),
    ("which waste is dry", DRY),
    ("how to dispose of sanitary napkins", SANITARY),
    ("what is e-waste", {"iec:category:e_waste", "faq:iec_038"}),
    ("how to sort waste at home", SEGREGATE),
    ("why should i separate garbage", SEGREGATE),
    # items
    ("where does a used tea bag go", {"iec:item:tea_leaves"} | WET),
    ("throwing away an old laptop", {"iec:item:computer", "faq:iec_038", "iec:category:e_waste"}),
    ("disposal of a fused tube light", {"iec:item:tube_light", "faq:iec_039", "iec:item:cfl_bulb"}),
    ("where to put plastic milk pouches", {"iec:item:milk_packet"} | DRY),
    ("how to throw an injection needle", {"iec:item:syringe", "iec:category:home_medical"}),
    ("where do fish scales go", {"iec:item:fish_bones"} | WET),
    ("bones from mutton curry", {"iec:item:meat_bones", "faq:compost_meat_dairy"} | WET),
    ("how do i throw away paint", {"iec:item:paint_can"} | SPECIAL),
    # composting
    ("making fertiliser from kitchen waste", COMPOST_START),
    ("composting in a small apartment", {"faq:compost_small_flat", "faq:drum_composting_apartments"} | COMPOST_START),
    ("bad odour from compost bin", {"faq:compost_smell"}),
    ("white fungus growing in compost", {"faq:compost_fungus"}),
    ("tiny flies around compost", {"faq:compost_fruit_flies"}),
    ("can lemon peels be composted", {"faq:compost_citrus"}),
    ("black liquid coming out of compost bin", {"faq:compost_leachate"}),
    # rules and awareness
    ("is it legal to burn garbage", {"faq:iec_041"}),
    ("fine for littering", {"faq:iec_043", "faq:iec_042"}),
    ("which plastic items are not allowed", {"faq:plastic_banned_items"}),
    ("can i throw garbage in the nala", {"faq:iec_045"}),
    ("how to reduce food wastage", {"faq:iec_025"}),
    ("is cleaning the city only the government's job", {"faq:iec_080"}),
    ("what can kids do for a clean neighbourhood", {"faq:iec_062"}),
    ("what are ecobricks", {"faq:iec_064"}),
    # off-topic or no answer
    ("what time is it", NONE),
    ("play some music", NONE),
    ("how to lose weight", NONE),
    ("stock market news", NONE),
    ("who is the chief minister", NONE),
    ("how to dispose of a car", NONE),
    ("translate hello to french", NONE),
    ("is it going to rain", NONE),
]
