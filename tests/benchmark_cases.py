"""Accuracy benchmark: realistic citizen questions and the answer each should get.

Typos, run-together words, Hinglish, Bengali, short phrases and off-topic questions.
Expected value None means the chatbot should say it did not understand.
Add every misunderstood real question here (with the right answer) after fixing it.
"""
CASES = [
    ('i want to regeester the comaplin', 'register_complaint'),  # reported by a tester
    ('i want to comaplin', 'register_complaint'),  # "i want to comaplin" listed the types instead (2026-12-08)
    ('i want to complian', 'register_complaint'),  # "i want to comaplin" listed the types instead (2026-12-08)
    ('i want to compalin', 'register_complaint'),  # "i want to comaplin" listed the types instead (2026-12-08)
    ('i wnat to complain', 'register_complaint'),  # "i want to comaplin" listed the types instead (2026-12-08)
    ('give my grevince history ?', 'complaint_status'),  # "grievance history" got City Info (2026-12-04)
    ('my complaint history', 'complaint_status'),  # "grievance history" got City Info (2026-12-04)
    ('grievance history', 'complaint_status'),  # "grievance history" got City Info (2026-12-04)
    ('complain histry', 'complaint_status'),  # "grievance history" got City Info (2026-12-04)
    ('আমার অভিযোগের ইতিহাস', 'complaint_status'),  # "grievance history" got City Info (2026-12-04)
    ('history of kolkata', 'city_info'),  # "grievance history" got City Info (2026-12-04)
    ('i want to complain', 'register_complaint'),  # "I want to complain" listed the types instead (2026-12-04)
    ('I have a complaint', 'register_complaint'),  # "I want to complain" listed the types instead (2026-12-04)
    ('i want to complaint', 'register_complaint'),  # "I want to complain" listed the types instead (2026-12-04)
    ('complain karna hai', 'register_complaint'),  # "I want to complain" listed the types instead (2026-12-04)
    ('Mujhe shikayat karni hai', 'register_complaint'),  # "I want to complain" listed the types instead (2026-12-04)
    ('मुझे शिकायत करनी है', 'register_complaint'),  # "I want to complain" listed the types instead (2026-12-04)
    ('शिकायत करना है', 'register_complaint'),  # "I want to complain" listed the types instead (2026-12-04)
    ('registr complant', 'register_complaint'),  # typos in a registration request
    ('wheresi myvan?', 'garbage_vehicles_nearest'),  # messy wordings
    ('where is my vehicasl ?', 'garbage_vehicles_nearest'),  # messy wordings
    ('what is my last garbage collocteion ?', 'collection_latest'),  # messy wordings
    ('wheres the garbagevan', 'garbage_vehicles'),  # messy wordings
    ('garbge truk location', 'garbage_vehicles'),  # messy wordings
    ('whereis garbage vehical', 'garbage_vehicles'),  # messy wordings
    ('gari kab aayegi kachra wali', 'garbage_vehicles'),  # messy wordings
    ('kachra gadi kahan hai', 'garbage_vehicles'),  # messy wordings
    ('dustbin van kothay', 'garbage_vehicles'),  # messy wordings
    ('when does the van come', 'garbage_vehicles'),  # messy wordings
    ('track garbage vehicle', 'garbage_vehicles'),  # messy wordings
    ('garbage pickup time', 'garbage_vehicles'),  # messy wordings
    ('waste collection vehicle', 'garbage_vehicles'),  # messy wordings
    ('where is the dumper', 'garbage_vehicles'),  # messy wordings
    ('live location of garbage van', 'garbage_vehicles'),  # messy wordings
    ('is the garbage van coming today', 'garbage_vehicles'),  # messy wordings
    ('nearest garbag van', 'garbage_vehicles_nearest'),  # messy wordings
    ('vehicle', 'garbage_vehicles'),  # messy wordings
    ('toilet', 'toilets_list'),  # messy wordings
    ('toliet', 'toilets_list'),  # messy wordings
    ('publictoilet', 'toilets_list'),  # messy wordings
    ('where is washroom', 'toilets_list'),  # messy wordings
    ('bathroom kahan hai', 'toilets_list'),  # messy wordings
    ('restroom', 'toilets_list'),  # messy wordings
    ('list all toilets', 'toilets_list'),  # messy wordings
    ('pay and use toilet', 'toilets_list'),  # messy wordings
    ('nearest toilet', 'toilets_nearest'),  # messy wordings
    ('toilet near me', 'toilets_nearest'),  # messy wordings
    ('nearby washroom', 'toilets_nearest'),  # messy wordings
    ('closest toilt', 'toilets_nearest'),  # messy wordings
    ('toilet paas mein', 'toilets_nearest'),  # messy wordings
    ('public toilets around me', 'toilets_nearest'),  # messy wordings
    ('blood donor', 'blood_donors_all'),  # messy wordings
    ('blod donar list', 'blood_donors_all'),  # messy wordings
    ('i need blood', 'blood_donors_all'),  # messy wordings
    ('blood chahiye', 'blood_donors_all'),  # messy wordings
    ('who can donate blood', 'blood_donor_register'),  # messy wordings
    ('donors list', 'blood_donors_all'),  # messy wordings
    ('B+ blood donor', 'blood_donors_group'),  # messy wordings
    ('need o negative blood urgently', 'blood_donors_group'),  # messy wordings
    ('AB+ donor', 'blood_donors_group'),  # messy wordings
    ('a positive blood', 'blood_donors_group'),  # messy wordings
    ('o+ chahiye', 'blood_donors_group'),  # messy wordings
    ('complaint types', 'complaint_types'),  # messy wordings
    ('complain categories', 'complaint_types'),  # messy wordings
    ('what can i complain about', 'complaint_types'),  # messy wordings
    ('types of grievance', 'complaint_types'),  # messy wordings
    ('compliant list', 'complaint_types'),  # messy wordings
    ('how do i raise a complaint', 'register_complaint'),  # messy wordings
    ('i want to file a complaint', 'register_complaint'),  # messy wordings
    ('lodge a grievance', 'register_complaint'),  # messy wordings
    ('shikayat kaise kare', 'register_complaint'),  # messy wordings
    ('cleanliness issues list', 'cleanliness_issues'),  # messy wordings
    ('sanitation problems i can report', 'cleanliness_issues'),  # messy wordings
    ('garbage not picked', 'report_problem'),  # messy wordings
    ('garbage lying on road', 'report_problem'),  # messy wordings
    ('drain overflowing', 'report_problem'),  # messy wordings
    ('sewer blocked', 'report_problem'),  # messy wordings
    ('dustbin is full', 'report_problem'),  # messy wordings
    ('streetlight not working', 'report_problem'),  # messy wordings
    ('dead dog on the street', 'report_problem'),  # messy wordings
    ('public toilet is dirty', 'report_problem'),  # messy wordings
    ('kachra pada hai', 'report_problem'),  # messy wordings
    ('no one cleaned my road', 'report_problem'),  # messy wordings
    ('water logging in my area', 'report_problem'),  # messy wordings
    ('mosquitos breeding', 'report_problem'),  # messy wordings
    ('someone is burning garbage', 'report_problem'),  # messy wordings
    ('garbage van did not come today', 'report_problem'),  # messy wordings
    ('complaint status', 'complaint_status'),  # messy wordings
    ('complant staus', 'complaint_status'),  # messy wordings
    ('track complaint', 'complaint_status'),  # messy wordings
    ('status of my grievance', 'complaint_status'),  # messy wordings
    ('what happened to my complaint', 'complaint_status'),  # messy wordings
    ('my complaints', 'complaint_status'),  # messy wordings
    ('shikayat ka status', 'complaint_status'),  # messy wordings
    ('is my complaint resolved', 'complaint_resolved'),  # messy wordings
    ('complaint solved or not', 'complaint_resolved'),  # messy wordings
    ('has anyone fixed my issue', 'complaint_resolved'),  # messy wordings
    ('pending complaints', 'complaint_pending'),  # messy wordings
    ('which complaints are not resolved', 'complaint_pending'),  # messy wordings
    ('open complaints', 'complaint_pending'),  # messy wordings
    ('latest complaint', 'complaint_latest'),  # messy wordings
    ('my last complaint status', 'complaint_latest'),  # messy wordings
    ('recent grievance', 'complaint_latest'),  # messy wordings
    ('about city', 'city_info'),  # messy wordings
    ('city info', 'city_info'),  # messy wordings
    ('cityinfo', 'city_info'),  # messy wordings
    ('history of the city', 'city_info'),  # messy wordings
    ('tourist places', 'city_info'),  # messy wordings
    ('what is the population', 'city_info'),  # messy wordings
    ('know your city', 'city_info'),  # messy wordings
    ('famous places in kolkata', 'city_info'),  # messy wordings
    ('how to reach', 'how_to_reach'),  # messy wordings
    ('how to reach kolkata', 'how_to_reach'),  # messy wordings
    ('nearest airport', 'how_to_reach'),  # messy wordings
    ('by train', 'how_to_reach'),  # messy wordings
    ('how can i come by bus', 'how_to_reach'),  # messy wordings
    ('route to the city', 'how_to_reach'),  # messy wordings
    ('howtoreach', 'how_to_reach'),  # messy wordings
    ('directions to municipal office', 'how_to_reach'),  # messy wordings
    ('districts', 'districts'),  # messy wordings
    ('district list', 'districts'),  # messy wordings
    ('which distrcts', 'districts'),  # messy wordings
    ('is howrah covered', 'districts'),  # messy wordings
    ('zones', 'zones'),  # messy wordings
    ('zone', 'zones'),  # messy wordings
    ('ward list', 'zones'),  # messy wordings
    ('which zone am i in', 'zones'),  # messy wordings
    ('login', 'app_account'),  # messy wordings
    ('forgot password', 'app_account'),  # messy wordings
    ('create account', 'app_account'),  # messy wordings
    ('otp not received', 'app_account'),  # messy wordings
    ('pay tax', 'payments'),  # messy wordings
    ('property tax payment', 'payments'),  # messy wordings
    ('pay water bill', 'payments'),  # messy wordings
    ('notifications', 'notifications'),  # messy wordings
    ('status of gravince', 'complaint_status'),  # messy wordings
    ('gravience status', 'complaint_status'),  # messy wordings
    ('last garbage collection', 'collection_latest'),  # messy wordings
    ('when was garbage picked up from my house', 'collection_latest'),  # messy wordings
    ('was my garbage collected today', 'collection_latest'),  # messy wordings
    ('collection history', 'collection_history'),  # messy wordings
    ('my profile', 'citizen_details'),  # messy wordings
    ('my house id', 'citizen_details'),  # messy wordings
    ('my phone number in the app', 'citizen_details'),  # messy wordings
    ('book ticket', 'bookings'),  # messy wordings
    ('what is the weather today', None),  # messy wordings
    ('who is the mayor', None),  # messy wordings
    ('asdfgh', None),  # messy wordings
    ('tell me a joke', None),  # messy wordings
    ('cricket score', None),  # messy wordings
    ('what is 2+2', None),  # messy wordings
    ('who won the election', None),  # messy wordings
    ('recipe for biryani', None),  # messy wordings
    ('wher is garbag gadi', 'garbage_vehicles'),  # new wordings
    ('garbagetruck', 'garbage_vehicles'),  # new wordings
    ('when will kachra van come to my street', 'garbage_vehicles'),  # new wordings
    ('garbage vehicle timing in my area', 'garbage_vehicles'),  # new wordings
    ('whereismyvan', 'garbage_vehicles_nearest'),  # new wordings
    ('location of garbage vehicles', 'garbage_vehicles'),  # new wordings
    ('toilets in the city', 'toilets_list'),  # new wordings
    ('washroomnearme', 'toilets_nearest'),  # new wordings
    ('is there a toilet close by', 'toilets_nearest'),  # new wordings
    ('show toilet list', 'toilets_list'),  # new wordings
    ('public loo', 'toilets_list'),  # new wordings
    ('urgent blood needed', 'blood_donors_all'),  # new wordings
    ('bloodbank donors', 'blood_donors_all'),  # new wordings
    ('anyone with b negative', 'blood_donors_group'),  # new wordings
    ('O+ blood donors list', 'blood_donors_group'),  # new wordings
    ('what complaints can i file', 'complaint_types'),  # new wordings
    ('complaint category list', 'complaint_types'),  # new wordings
    ('how to complain', 'complaint_types'),  # new wordings
    ('road not swept for days', 'report_problem'),  # new wordings
    ('garbage is stinking', 'report_problem'),  # new wordings
    ('drainage problem', 'report_problem'),  # new wordings
    ('overflowing dustbin near market', 'report_problem'),  # new wordings
    ('garbage not collected since 3 days', 'report_problem'),  # new wordings
    ('check my complaint', 'complaint_status'),  # new wordings
    ('my grievance status', 'complaint_status'),  # new wordings
    ('mycomplaintstatus', 'complaint_status'),  # new wordings
    ('is my issue solved', 'complaint_resolved'),  # new wordings
    ('which of my complaints are pending', 'complaint_pending'),  # new wordings
    ('my newest complaint', 'complaint_latest'),  # new wordings
    ('information about the city', 'city_info'),  # new wordings
    ('city details', 'city_info'),  # new wordings
    ('what is kolkata famous for', 'city_info'),  # new wordings
    ('how to go to the city by air', 'how_to_reach'),  # new wordings
    ('railway station route', 'how_to_reach'),  # new wordings
    ('list of districts', 'districts'),  # new wordings
    ('which zones', 'zones'),  # new wordings
    ('all zone names', 'zones'),  # new wordings
    ('reset password', 'app_account'),  # new wordings
    ('how to signup', 'app_account'),  # new wordings
    ('pay user charges', 'payments'),  # new wordings
    ('any alerts for me', 'notifications'),  # new wordings
    ('garbage collection record', 'collection_history'),  # new wordings
    ('did they collect garbage from my home', 'collection_latest'),  # new wordings
    ('show my details', 'citizen_details'),  # new wordings
    ('book a hall', 'bookings'),  # new wordings
    ('hi', 'greeting'),  # new wordings
    ('thank you', 'thanks'),  # new wordings
    ('what time is it', None),  # new wordings
    ('play music', None),  # new wordings
    ('stock price of tata', None),  # new wordings
    ('is the kachra truck nearby', 'garbage_vehicles_nearest'),  # harder questions
    ('how far is the waste van from me', 'garbage_vehicles_nearest'),  # harder questions
    ('list all garbage trucks', 'garbage_vehicles'),  # harder questions
    ('what time will the garbage vehicle reach', 'garbage_vehicles'),  # harder questions
    ('did the collector come to my house yesterday', 'collection_latest'),  # harder questions
    ('dates when my garbage was picked', 'collection_history'),  # harder questions
    ('has my house been scanned this week', 'collection_latest'),  # harder questions
    ('any loo around', 'toilets_nearest'),  # harder questions
    ('public toilets list please', 'toilets_list'),  # harder questions
    ('toilet in howrah', 'toilets_list'),  # harder questions
    ('sulabh shauchalay near station', 'toilets_nearest'),  # harder questions
    ('who has O negative blood', 'blood_donors_group'),  # harder questions
    ('list of donors', 'blood_donors_all'),  # harder questions
    ('urgent need of AB+ blood', 'blood_donors_group'),  # harder questions
    ('i want to donate my blood', 'blood_donor_register'),  # harder questions
    ('how to contact a donor', 'blood_request'),  # harder questions
    ('what kinds of complaints exist', 'complaint_types'),  # harder questions
    ('where do i complain about dirty roads', 'report_problem'),  # harder questions
    ('my complaint is not resolved yet', 'complaint_pending'),  # harder questions
    ('complaint not resolved', 'complaint_pending'),  # harder questions
    ('has my grievance been closed', 'complaint_resolved'),  # harder questions
    ('show my last grievance', 'complaint_latest'),  # harder questions
    ('check complaint progress', 'complaint_status'),  # harder questions
    ('drain is overflowing near my house', 'report_problem'),  # harder questions
    ('no sweeping in my lane', 'report_problem'),  # harder questions
    ('broken dustbin', 'report_problem'),  # harder questions
    ('collector did not come to my house', 'report_problem'),  # harder questions
    ('what food is kolkata famous for', 'city_info'),  # harder questions
    ('what is the culture of the city', 'city_info'),  # harder questions
    ('heritage buildings', 'city_info'),  # harder questions
    ('parks and lakes in the city', 'city_info'),  # harder questions
    ('give me city overview', 'city_info'),  # harder questions
    ('which airport is near the city', 'how_to_reach'),  # harder questions
    ('can i come by road', 'how_to_reach'),  # harder questions
    ('train to kolkata', 'how_to_reach'),  # harder questions
    ('names of districts', 'districts'),  # harder questions
    ('is nadia district covered', 'districts'),  # harder questions
    ('zone names', 'zones'),  # harder questions
    ('i want to give an idea', 'city_idea'),  # harder questions
    ('feedback for toilet', 'toilet_feedback'),  # harder questions
    ('how to log in', 'app_account'),  # harder questions
    ('pay my bill online', 'payments'),  # harder questions
    ('new announcements', 'notifications'),  # harder questions
    ('my registered address', 'citizen_details'),  # harder questions
    ('book a ticket for me', 'bookings'),  # harder questions
    ('hello there', 'greeting'),  # harder questions
    ('thanks a lot', 'thanks'),  # harder questions
    ('what is the time now', None),  # harder questions
    ('who is the prime minister', None),  # harder questions
    ('translate hello to french', None),  # harder questions
    ('best movie this year', None),  # harder questions
    ('how to cook rice', None),  # harder questions
    ('tell me a story', None),  # harder questions
    ('weather in kolkata tomorrow', None),  # harder questions
    ('what is my name', None),  # harder questions
    ('send money to my friend', None),  # harder questions
    ('is it going to rain', None),  # harder questions
    ('open youtube', None),  # harder questions
    ('garbage gadi kitne baje aayegi', 'garbage_vehicles'),  # unseen questions
    ('nearest kachra gaadi', 'garbage_vehicles_nearest'),  # unseen questions
    ('how far is my garbage truck', 'garbage_vehicles_nearest'),  # unseen questions
    ('show every garbage van', 'garbage_vehicles'),  # unseen questions
    ('was the garbage taken from my house today', 'collection_latest'),  # unseen questions
    ('my collection history please', 'collection_history'),  # unseen questions
    ('when did they last scan my qr', 'collection_latest'),  # unseen questions
    ('washroom near me please', 'toilets_nearest'),  # unseen questions
    ('public toilet list', 'toilets_list'),  # unseen questions
    ('toilet at sealdah', 'toilets_list'),  # unseen questions
    ('B negative donor needed', 'blood_donors_group'),  # unseen questions
    ('all blood donors', 'blood_donors_all'),  # unseen questions
    ('how to register for blood donation', 'blood_donor_register'),  # unseen questions
    ('i need to contact a blood donor', 'blood_request'),  # unseen questions
    ('complaint categories list', 'complaint_types'),  # unseen questions
    ('how to report dirty toilet', 'report_problem'),  # unseen questions
    ('the street light is broken', 'report_problem'),  # unseen questions
    ('dustbin overflowing on my road', 'report_problem'),  # unseen questions
    ('waste not picked for 3 days', 'report_problem'),  # unseen questions
    ('status of my complaint please', 'complaint_status'),  # unseen questions
    ('is my grievance still open', 'complaint_pending'),  # unseen questions
    ('my complaint was fixed or not', 'complaint_resolved'),  # unseen questions
    ('most recent complaint', 'complaint_latest'),  # unseen questions
    ('unresolved complaints', 'complaint_pending'),  # unseen questions
    ('about kolkata city', 'city_info'),  # unseen questions
    ('what to eat in kolkata', 'city_info'),  # unseen questions
    ('famous festivals', 'city_info'),  # unseen questions
    ('history of kolkata', 'city_info'),  # unseen questions
    ('how to go to kolkata by flight', 'how_to_reach'),  # unseen questions
    ('bus route to the city', 'how_to_reach'),  # unseen questions
    ('covered districts', 'districts'),  # unseen questions
    ('list of zones', 'zones'),  # unseen questions
    ('suggestion for city improvement', 'city_idea'),  # unseen questions
    ('rate public toilet', 'toilet_feedback'),  # unseen questions
    ('i forgot my password', 'app_account'),  # unseen questions
    ('how to pay property tax', 'payments'),  # unseen questions
    ('any notification for me', 'notifications'),  # unseen questions
    ('show my house id', 'citizen_details'),  # unseen questions
    ('good morning', 'greeting'),  # unseen questions
    ('thank u', 'thanks'),  # unseen questions
    ('what day is today', None),  # unseen questions
    ('who are you married to', None),  # unseen questions
    ('calculate 5 times 6', None),  # unseen questions
    ('latest cricket news', None),  # unseen questions
    ('play a song', None),  # unseen questions
    ('what is love', None),  # unseen questions
    ('book my flight', 'bookings'),  # unseen questions
    ('where can i buy a phone', None),  # unseen questions
    ('tell me a joke please', None),  # unseen questions
    ('is it hot outside', None),  # unseen questions
    ('শৌচালয় কোথায়', 'toilets_list'),  # Bengali/Hindi script
    ('কাছের টয়লেট কোথায়', 'toilets_nearest'),  # Bengali/Hindi script
    ('আমার ময়লার গাড়ি কোথায়', 'garbage_vehicles_nearest'),  # Bengali/Hindi script
    ('আবর্জনার গাড়ি কোথায়', 'garbage_vehicles'),  # Bengali/Hindi script
    ('আমার অভিযোগের অবস্থা কি', 'complaint_status'),  # Bengali/Hindi script
    ('অভিযোগের ধরন', 'complaint_types'),  # Bengali/Hindi script
    ('আমি অভিযোগ দায়ের করতে চাই', 'register_complaint'),  # Bengali/Hindi script
    ('ময়লা তোলা হয়নি', 'report_problem'),  # Bengali/Hindi script
    ('নর্দমা বন্ধ', 'report_problem'),  # Bengali/Hindi script
    ('রক্তদাতা তালিকা', 'blood_donors_all'),  # Bengali/Hindi script
    ('O+ রক্ত চাই', 'blood_donors_group'),  # Bengali/Hindi script
    ('শহরের তথ্য', 'city_info'),  # Bengali/Hindi script
    ('কলকাতার বিখ্যাত খাবার', 'city_info'),  # Bengali/Hindi script
    ('ট্রেনে কিভাবে যাব', 'how_to_reach'),  # Bengali/Hindi script
    ('জেলার তালিকা', 'districts'),  # Bengali/Hindi script
    ('নমস্কার', 'greeting'),  # Bengali/Hindi script
    ('ধন্যবাদ', 'thanks'),  # Bengali/Hindi script
    ('আজকের আবহাওয়া কেমন', None),  # Bengali/Hindi script
    ('शौचालय कहाँ है', 'toilets_list'),  # Bengali/Hindi script
    ('मेरे पास शौचालय', 'toilets_nearest'),  # Bengali/Hindi script
    ('कचरा गाड़ी कहाँ है', 'garbage_vehicles'),  # Bengali/Hindi script
    ('मेरी शिकायत की स्थिति', 'complaint_status'),  # Bengali/Hindi script
    ('शिकायत दर्ज करनी है', 'register_complaint'),  # Bengali/Hindi script
    ('कचरा नहीं उठाया', 'report_problem'),  # Bengali/Hindi script
    ('खून चाहिए B+', 'blood_donors_group'),  # Bengali/Hindi script
    ('रक्तदाता सूची', 'blood_donors_all'),  # Bengali/Hindi script
    ('शहर की जानकारी', 'city_info'),  # Bengali/Hindi script
    ('ट्रेन से कैसे पहुंचें', 'how_to_reach'),  # Bengali/Hindi script
    ('नमस्ते', 'greeting'),  # Bengali/Hindi script
    ('धन्यवाद', 'thanks'),  # Bengali/Hindi script
    ('आज मौसम कैसा है', None),  # Bengali/Hindi script
    # Fixed 7 Dec 2026: needing blood is a donor search, giving blood is registration.
    ('my father needs blood', 'blood_donors_all'),  # refined
    ('someone in my family needs blood urgently', 'blood_donors_all'),  # refined
    ('blood needed for my mother', 'blood_donors_all'),  # refined
    ('how do i donate blood', 'blood_donor_register'),  # refined
    ('where can i donate blood', 'blood_donor_register'),  # refined
    ('how to get to the municipality', 'how_to_reach'),  # refined
    ('how do i get to the municipal office', 'how_to_reach'),  # refined
    ('मैं रक्तदान करना चाहता हूँ', 'blood_donor_register'),  # refined
    ('আমি রক্তদান করতে চাই', 'blood_donor_register'),  # refined
    ('रक्तदाता चाहिए', 'blood_donors_all'),  # refined
    # Fixed 9 Dec 2026: advice questions go to the waste FAQ (tests/test_faq.py); problem
    # reports and complaint wordings must still reach the complaints.
    ('garbage not collected', 'report_problem'),  # advice routing
    ('how do i complain about the dirty road', 'report_problem'),  # advice routing
    ('how can i report garbage lying on the road', 'report_problem'),  # advice routing
    ('what cleanliness problems can i report', 'cleanliness_issues'),  # advice routing
]
