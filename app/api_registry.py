BASE_URLS = {
    "reward": "https://wbrewardapi.ictsbmwb.com",
    "grievance": "https://wbgrievanceapi.ictsbmwb.com",
}

APIS = {
    # API doc section 3. AppId goes in the query here, so (per the doc's integration
    # note) no AppId header. "data" holds the vehicles with their live coordinates; the
    # doc's captured response was empty (no vehicle out at the time), so the exact field
    # names are pending. The chatbot accepts latitude/longitude, lat/lng and similar.
    "garbage_vehicles": {
        "method": "GET",
        "path": "/api/Citizen/Get/AllCurrentUser",
        "params": {"AppId": 1},
        "headers": None,
    },
    "grievance_types": {
        "method": "GET",
        "path": "/api/ULB/GetGrievanceTypeListNew",
        "params": None,
        "headers": None,
    },
    # API doc section 4.3. Caller must pass {"mobileNo": <logged-in citizen's mobile>}.
    # Sent as a HEADER: the live server ignores the query string the document shows
    # ("The mobileNo field is required"; checked 2026-12-04). Live response:
    # data: [{complaintNo, complaintDate, complaintType, complaintTypeMar, status, remarks, ...}]
    "grievance_status": {
        "method": "GET",
        "path": "/api/Grievance/checkGrievanceStatusByMobileNo",
        "params": None,
        "headers": None,
        "header_params": ["mobileNo"],
    },
    "toilets": {
        "method": "GET",
        "path": "/api/SmartCitizen/GetToiletLocationDetails",
        "params": None,
        "headers": {"AppId": "1"},
    },
    "blood_donors": {
        "method": "GET",
        "path": "/api/SmartCitizen/GetBloodDonorDetails",
        "params": None,
        "headers": {"AppId": "1"},
    },
    "city_info": {
        "method": "GET",
        "path": "/api/KnowYourCity/GetCityInfo",
        "params": None,
        "headers": {"AppId": "1"},
    },
    "how_to_reach": {
        "method": "GET",
        "path": "/api/KnowYourCity/GetHowToReach",
        "params": None,
        "headers": {"AppId": "1"},
    },
    # --- Additional documented read-only APIs (API doc sections 4.1 A, B, D, E) ---
    # Grievance API host. The document lists no headers for these.
    "district_list": {
        "method": "GET",
        "path": "/api/ULB/GetDistrictList",
        "params": None,
        "headers": None,
    },
    # Caller must pass {"disid": <district id>}. Sent as a header: in the query string
    # the live server returns an empty list (checked 2026-12-04).
    "ulb_list": {
        "method": "GET",
        "path": "/api/ULB/GetULBList",
        "params": None,
        "headers": None,
        "header_params": ["disid"],
    },
    # AppId as a header: ?appid=1 gives "Invalid AppId" (checked 2026-12-04).
    "zone_list": {
        "method": "GET",
        "path": "/api/ULB/GetZoneList",
        "params": None,
        "headers": {"AppId": "1"},
    },
    # Reward API host. Caller must pass {"Id": <citizen id>}.
    # AppId header per the document's integration note for Reward API GET endpoints.
    # The server reads Id from a HEADER, not the query string the document shows
    # (checked live 2026-12-04: ?Id=5 gives "Please provide a valid citizen Id").
    "citizen_details": {
        "method": "GET",
        "path": "/api/Account/GetCitizenById",
        "params": None,
        "headers": {"AppId": "1"},
        "header_params": ["Id"],
    },
    # NOT in the API document: a placeholder for "when was my garbage collected?". path is
    # None until the backend team provides the real house-scan / collection-history
    # endpoint; until then the chatbot replies that it is not available and calls nothing.
    # --- Submit APIs (API doc 4.2 and 6.1). Used only by the registration flows in
    # app/flows.py, after the citizen confirms. Never cached, never retried.
    # multipart/form-data with an optional imageFile.
    "grievance_submit": {
        "method": "POST",
        "path": "/api/Grievance/submit",
        "params": None,
        "headers": None,
    },
    # JSON body; Reward API, so the AppId header.
    "blood_donor_registration": {
        "method": "POST",
        "path": "/api/SmartCitizen/BloodDonorRegistration",
        "params": None,
        "headers": {"AppId": "1"},
    },
    # API doc section 5 ("Successfully tested"). JSON body: Address, Category, EmailId,
    # MobileNo, Name, Remark. Used by the My City - My Idea flow (app/flows.py).
    "city_idea_submit": {
        "method": "POST",
        "path": "/api/SmartCitizen/MyCityMyIdea",
        "params": None,
        "headers": {"AppId": "1"},
    },
    # API doc section 8 ("Successfully tested"). JSON body: Feedback ("Good" in the doc's
    # example), ToiletId, WalletId. Used by the toilet feedback flow.
    "toilet_feedback_submit": {
        "method": "POST",
        "path": "/api/SmartCitizen/ToiletFeedback",
        "params": None,
        "headers": {"AppId": "1"},
    },
    "collection_history": {
        "method": "GET",
        "path": None,
        "params": None,
        "headers": None,
    },
}
