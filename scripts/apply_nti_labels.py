"""Apply analyst labels to the NTI labeling set CSV.

Rule-based labeling derived from full content review of all 200 rows.
Each row gets: label_risk_score, label_narrative_type, label_sentiment, label_notes.
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Per-row labels: (risk_score, narrative_type, sentiment, notes)
# Derived from full content analysis of labeling_set_20260322.csv
# ---------------------------------------------------------------------------
LABELS: dict[int, tuple[str, str, str, str]] = {
    1:   ("low",      "neutral",     "neutral",  "Italian text, Led Zeppelin song reference, no political content"),
    2:   ("low",      "neutral",     "neutral",  "Factual news: German chancellor at robotics demo in Hangzhou"),
    3:   ("medium",   "propaganda",  "positive", "Pro-Modi YouTube framing as 'powerful and emotional'; promotional"),
    4:   ("low",      "neutral",     "neutral",  "Regional news digest from J&K; factual headline aggregation"),
    5:   ("low",      "neutral",     "positive", "Tourism/heritage promotion of Red Fort Delhi; benign"),
    6:   ("low",      "neutral",     "neutral",  "Factual diplomatic news: Japan-US summit on Iran warship request"),
    7:   ("low",      "neutral",     "positive", "Bollywood box-office milestone report; entertainment news"),
    8:   ("low",      "neutral",     "neutral",  "YouTube link to police academy channel; stub/minimal content"),
    9:   ("low",      "neutral",     "neutral",  "Kashmir tourism/snowfall update; benign regional content"),
    10:  ("medium",   "neutral",     "negative", "BBC: Eritrean cartoonist jailed after press shutdown; press freedom concern"),
    11:  ("medium",   "discussion",  "negative", "Reddit: Gen-Z caste prejudice discussion; casteism critique; genuine debate"),
    12:  ("low",      "neutral",     "neutral",  "Cricket shorts/viral hashtag content; entertainment"),
    13:  ("medium",   "propaganda",  "negative", "Anti-Hegseth hashtag storm; politically charged tag-spam"),
    14:  ("medium",   "neutral",     "neutral",  "NYT: UK bans pro-Palestinian march; factual government action"),
    15:  ("high",     "propaganda",  "negative", "Reddit: Inflammatory anti-northeast Indians post; ethnic stereotyping and incitement"),
    16:  ("low",      "discussion",  "neutral",  "Reddit: PSU bank eligibility question; benign career advice"),
    17:  ("low",      "neutral",     "neutral",  "Intel CPU product news; tech reporting"),
    18:  ("low",      "neutral",     "neutral",  "BBC: Spain-Mexico diplomatic thaw; factual"),
    19:  ("low",      "neutral",     "positive", "Indian stock market recovery after selloff; financial news"),
    20:  ("low",      "neutral",     "neutral",  "Canada drops India link to violent crime headline; diplomatic news"),
    21:  ("medium",   "neutral",     "negative", "Deportation case splitting Montreal family; immigration concern"),
    22:  ("medium",   "neutral",     "neutral",  "NYT: US/Israel air superiority analysis vs Iran; conflict reporting"),
    23:  ("high",     "propaganda",  "negative", "Reddit r/indianmuslims: Modi called 'Butcher of Gujarat' alongside Netanyahu 'Butcher of Gaza'; highly charged propaganda framing"),
    24:  ("low",      "neutral",     "neutral",  "Gold/silver price update India; financial data"),
    25:  ("high",     "neutral",     "negative", "NYT: Tanker attack near UAE port; Iranian drones/missiles; active conflict"),
    26:  ("medium",   "discussion",  "negative", "Reddit: Asking about forging deceased father's will; legal/ethical concern — flagging will forgery intent"),
    27:  ("medium",   "neutral",     "neutral",  "Mastodon tag-storm: Iran-Israel war live updates; news aggregation"),
    28:  ("medium",   "propaganda",  "negative", "Reddit r/unfilteredindia: Muslim women in Kashmir framed as 'not used to paying bills'; communal dog-whistle"),
    29:  ("low",      "neutral",     "positive", "Tech news: Lovable $100M revenue milestone; benign startup news"),
    30:  ("medium",   "discussion",  "neutral",  "Reddit AskIndia: Genuine question about Modi's performance; open political debate"),
    31:  ("medium",   "neutral",     "neutral",  "IEA oil reserve release to counter Iran war price spike; policy news"),
    32:  ("low",      "neutral",     "neutral",  "YouTube: BJP/Modi Rajya Sabha speech; minimal hashtag content"),
    33:  ("medium",   "neutral",     "neutral",  "Reddit 2018: Indian government death penalty for child rape executive order; factual old news"),
    34:  ("medium",   "discussion",  "neutral",  "Reddit r/MapPorn: Detailed historical account of 1947 Kashmir War; educational but strongly pro-India framing with atrocity focus"),
    35:  ("low",      "neutral",     "positive", "IndiaSpeaks: Trump praises India/Reliance investment in Texas refinery; diplomatic positive"),
    36:  ("low",      "neutral",     "neutral",  "Mastodon: Film subtitles/streaming link; entertainment"),
    37:  ("low",      "satire",      "neutral",  "Reddit r/Zomato: Satirical delivery story about ₹5 tip; clearly marked /s"),
    38:  ("low",      "neutral",     "neutral",  "Valve Steam revenue stats; tech/gaming news"),
    39:  ("low",      "neutral",     "positive", "Budget 2026 turtle trail conservation initiative Kerala; policy news"),
    40:  ("low",      "neutral",     "neutral",  "Wikipedia trending: Dhurandhar movie/Dawood Ibrahim; entertainment trending"),
    41:  ("low",      "neutral",     "neutral",  "Futurology: Western EV industry concedes to China; tech analysis"),
    42:  ("medium",   "propaganda",  "negative", "IndiaSpeaks: Selective outrage framing — Afghan women vs Iran/Palestine protests; whataboutism"),
    43:  ("low",      "neutral",     "positive", "Reddit: Indian solo developer building mental health app; product announcement"),
    44:  ("low",      "neutral",     "positive", "India Q2 2026 hiring outlook record 68%; economic optimism"),
    45:  ("low",      "neutral",     "positive", "Canada PM Carney signs India deals; diplomatic breakthrough"),
    46:  ("medium",   "neutral",     "negative", "Bloomberg: Social Security shortfall; systemic risk reporting"),
    47:  ("low",      "neutral",     "positive", "India hiring outlook record; economic positive"),
    48:  ("low",      "neutral",     "neutral",  "China funding border facilities in Tajikistan; geopolitics factual"),
    49:  ("medium",   "propaganda",  "negative", "Anti-US government conspiracy rhetoric: oil companies control US foreign policy; Venezuela/Cuba/Iran list"),
    50:  ("low",      "neutral",     "negative", "Mastodon hashtag storm: 'tyranny freedom' tags; vague political protest"),
    51:  ("medium",   "neutral",     "neutral",  "Kremlin deletes Putin video; factual geopolitical news"),
    52:  ("medium",   "neutral",     "negative", "Russian exploding parcels plot against UK; espionage news"),
    53:  ("medium",   "discussion",  "negative", "India overestimated GDP growth 2012-2023; economic accountability"),
    54:  ("high",     "neutral",     "negative", "NYT: Iran targets banks with ties to US; economic warfare escalation"),
    55:  ("low",      "neutral",     "neutral",  "Trump Section 301 trade probes; trade policy news"),
    56:  ("low",      "neutral",     "neutral",  "Wikipedia picture of the day: Gangabal lake Kashmir; benign"),
    57:  ("low",      "neutral",     "positive", "Budget 2026 coconut promotion scheme Kerala; benign policy"),
    58:  ("high",     "propaganda",  "negative", "Reddit r/Palestine: Call to 'condemn fascist PM Modi'; protest mobilization with incendiary labels"),
    59:  ("low",      "neutral",     "positive", "India-Pakistan T20 World Cup flight fare surge; sports/travel news"),
    60:  ("low",      "neutral",     "neutral",  "Modi hoists saffron flag at Ram Mandir completion; factual ceremony news"),
    61:  ("low",      "discussion",  "neutral",  "Reddit geography: Why Himalayas associated with Nepal; educational curiosity"),
    62:  ("low",      "neutral",     "neutral",  "Zee Bharat Hindi news YouTube stub; minimal content"),
    63:  ("low",      "neutral",     "neutral",  "Meta custom AI chips news; tech reporting"),
    64:  ("medium",   "neutral",     "negative", "BBC: India education vs jobs gap report; structural critique"),
    65:  ("medium",   "neutral",     "neutral",  "US stocks rebound as oil falls from $120; financial news"),
    66:  ("medium",   "neutral",     "negative", "UN report: child mortality progress stalled sub-Saharan Africa/South Asia; humanitarian concern"),
    67:  ("medium",   "neutral",     "neutral",  "Kashmir LIVE: LPG/oil crisis, Pakistan attack Kabul; conflict-adjacent regional news"),
    68:  ("low",      "neutral",     "neutral",  "BSF exam GK question YouTube; educational content"),
    69:  ("low",      "neutral",     "neutral",  "Modi Rajya Sabha full speech YouTube; political broadcast"),
    70:  ("low",      "neutral",     "positive", "India surpasses US/China in road network size claim; nationalist positive"),
    71:  ("medium",   "propaganda",  "negative", "Reddit r/India4all: BJP MLA daughter Pakistan-dating framing; communal incitement via personal attack"),
    72:  ("high",     "propaganda",  "negative", "Reddit r/India4all: BJP MLA daughter framed with Pakistan/beef/Kashmir-IOK labels; communal incitement, identity-based attack"),
    73:  ("low",      "neutral",     "neutral",  "Trump India trade deal analysis vs Russian oil; geopolitical commentary"),
    74:  ("low",      "neutral",     "neutral",  "Partition legacy analysis — academic/literary framing; Tharoor/Walsh discussion"),
    75:  ("high",     "neutral",     "negative", "DOGE official allegedly removed 500M Social Security records on thumb drive; major data breach claim"),
    76:  ("high",     "propaganda",  "negative", "Mastodon: India/Modi 'illegally kidnaps' Ukrainians; Ukrainian framing of detention dispute"),
    77:  ("low",      "neutral",     "positive", "Wealthtech startup Jiraaf fundraising; tech business news"),
    78:  ("low",      "neutral",     "negative", "NYT: Magnum ice cream scented ad complaints at King's Cross; light consumer news"),
    79:  ("high",     "propaganda",  "negative", "Mastodon: Carney visits Modi framed as 'embraces murderous thug'; highly inflammatory anti-Modi framing"),
    80:  ("low",      "neutral",     "neutral",  "YouTube motivation/Modi hashtags; minimal content"),
    81:  ("medium",   "neutral",     "negative", "Columbia admissions data: South Asians disadvantaged vs East Asians; discrimination discussion"),
    82:  ("medium",   "neutral",     "negative", "India hotels grapple with gas shortage; West Asia conflict impact"),
    83:  ("low",      "neutral",     "positive", "NTT Data GCC innovation program India; tech/economy positive"),
    84:  ("low",      "neutral",     "positive", "Budget 2026 tax duty benefits; Sitharaman economic policy"),
    85:  ("low",      "neutral",     "neutral",  "India calls for West Asia de-escalation; diplomatic position"),
    86:  ("low",      "neutral",     "positive", "TIL Indian subcontinent largest economy 1st-18th century; historical fact"),
    87:  ("low",      "neutral",     "positive", "BBC: Cuba confirms talks, releases 51 prisoners as goodwill gesture; diplomatic progress"),
    88:  ("medium",   "neutral",     "negative", "Trump names India/Pakistan/Afghanistan as drug transit countries; diplomatic sensitivity"),
    89:  ("low",      "neutral",     "negative", "BBC: Bellarmine Mugabe plea deal for murder charges South Africa; crime news"),
    90:  ("low",      "neutral",     "positive", "Lovable startup $100M revenue; tech milestone (duplicate of row 29)"),
    91:  ("low",      "neutral",     "neutral",  "YouTube: India vs Pakistan tractor comparison shorts; nationalistic entertainment"),
    92:  ("low",      "neutral",     "positive", "Bloomberg Spanish: Latin American business investment in conservative capital; economic development"),
    93:  ("medium",   "neutral",     "neutral",  "Kashmir LIVE: Sonam Wangchuk first statement after release; political detainee news"),
    94:  ("medium",   "propaganda",  "positive", "Trump State of Union claim: prevented India-Pakistan nuclear war; unverified self-aggrandizing claim"),
    95:  ("medium",   "neutral",     "neutral",  "NYT: Israeli legal office says Netanyahu pardon requires resignation/conviction; accountability news"),
    96:  ("low",      "neutral",     "positive", "Electric van tech news; clean transport innovation"),
    97:  ("high",     "neutral",     "negative", "NYT: Palestinian prisoner with broken ribs/torn rectum at Sde Teiman; reported detainee abuse"),
    98:  ("high",     "neutral",     "negative", "NYT: FBI warned California about Iranian drone strikes before war; national security"),
    99:  ("medium",   "neutral",     "negative", "NYT: Haiti assassination trial; Martine Moise testimony; political violence justice"),
    100: ("critical", "neutral",     "negative", "Reddit: US may have struck Iranian girls school using outdated targeting data; potential war crime claim"),
    101: ("high",     "neutral",     "neutral",  "NYT: RAF Fairford used for US bombing missions in Middle East; war reporting"),
    102: ("low",      "neutral",     "neutral",  "Sportskeeda: Irfan Pathan on RCB IPL 2026 concerns; sports analysis"),
    103: ("medium",   "discussion",  "neutral",  "Reddit: US won't give India same trade advantages as China; economic geopolitics debate"),
    104: ("medium",   "neutral",     "neutral",  "YouTube Hindi: India-China border dispute Aksai Chin to Galwan history; educational"),
    105: ("medium",   "neutral",     "negative", "Bloomberg: Iranians burn US/Israel flags in Tehran on March 17; protest symbolism"),
    106: ("medium",   "discussion",  "neutral",  "Mastodon: Sarcastic question about US not leaving Iran operation; anti-war commentary"),
    107: ("low",      "neutral",     "positive", "Business Line: India BESS tenders surge 35%; clean energy growth"),
    108: ("medium",   "neutral",     "negative", "IndiaSpeaks: Trump says Iran war expected to continue; conflict escalation"),
    109: ("low",      "discussion",  "neutral",  "Reddit: Ethiopia infrastructure comparison to India; development perspective"),
    110: ("high",     "neutral",     "negative", "Al Jazeera: Air attack on Tehran during al-Quds rally; active conflict event"),
    111: ("high",     "neutral",     "negative", "BBC: Israel drops case on Palestinian prisoner abuse at Sde Teiman; impunity concern"),
    112: ("high",     "propaganda",  "negative", "Mastodon: We remember brothers massacred by fascist regime Kashmir; militant anti-India propaganda framing"),
    113: ("low",      "neutral",     "positive", "Reddit: Modi visit expected to elevate Israel-India strategic relations"),
    114: ("low",      "neutral",     "neutral",  "Bloomberg: Angela Rayner Labour leadership odds; UK political succession"),
    115: ("medium",   "neutral",     "negative", "YouTube Urdu: Iran-Israel war effects on India oil prices; economic impact"),
    116: ("high",     "neutral",     "negative", "Mastodon: KC-135s reportedly damaged by Iranian missile in Saudi Arabia; active conflict"),
    117: ("low",      "neutral",     "positive", "Mastodon Hindi: Budget 2026 income tax slabs; policy positive for middle class"),
    118: ("low",      "discussion",  "negative", "Reddit: SBI bank charged for insurance without consent; consumer grievance"),
    119: ("medium",   "propaganda",  "negative", "Reddit duplicate: Muslim women in Kashmir electricity meters; communal dog-whistle framing"),
    120: ("low",      "neutral",     "neutral",  "Mastodon: ICC/PCB India-Pakistan T20 match negotiations in Colombo; sports diplomacy"),
    121: ("low",      "neutral",     "neutral",  "YouTube Hindi: Modi Rajya Sabha farewell speech; political broadcast"),
    122: ("high",     "neutral",     "negative", "NYT: State-sanctioned Tehran mourning ceremony; deepening anxiety as Iran war continues"),
    123: ("medium",   "neutral",     "negative", "NYT: Meningococcal disease outbreak Canterbury UK; public health"),
    124: ("high",     "neutral",     "negative", "NYT: Food shortages Lebanon/Gaza/Iran from Middle East conflict; humanitarian crisis"),
    125: ("medium",   "discussion",  "neutral",  "Reddit: India 1-2 decades behind China militarily/economically; unpopular opinion debate"),
    126: ("medium",   "neutral",     "neutral",  "YouTube Urdu: 7 foreign nationals including 6 Ukrainians detained in Mizoram; factual news"),
    127: ("low",      "neutral",     "positive", "YouTube Hindi: Modi emotional farewell to 37 Rajya Sabha MPs; political ceremony"),
    128: ("high",     "neutral",     "negative", "BBC: Air strikes damaged 4 Iranian oil facilities since US-Israeli attacks began"),
    129: ("low",      "neutral",     "positive", "YouTube: Makkah/Madina live religious content; benign spiritual"),
    130: ("high",     "neutral",     "negative", "BBC: Tehran residents caught between US bombing and Iranian regime; civilian hardship"),
    131: ("medium",   "neutral",     "negative", "IndiaSpeaks duplicate: Trump says war expected to continue"),
    132: ("low",      "neutral",     "negative", "Mint: Modi announces ex-gratia for Delhi Palam fire victims; disaster response"),
    133: ("medium",   "neutral",     "neutral",  "Reddit geopolitics: China's economic statecraft exposed by US attacks on Iran/Venezuela"),
    134: ("medium",   "neutral",     "neutral",  "YouTube Hindi: Iran's power facts shorts; informational"),
    135: ("medium",   "neutral",     "negative", "Bloomberg: Krugman on ruling blocking Fed Chair Powell investigation; institutional erosion"),
    136: ("low",      "neutral",     "positive", "Reddit: Flying cars/eVTOLs US federal pilot program announcement"),
    137: ("medium",   "neutral",     "negative", "Reddit: China warns OpenClaw agentic AI poses security risks; tech governance"),
    138: ("low",      "neutral",     "neutral",  "Reddit TIL: CPI-M 34-year democratic communist rule West Bengal; historical fact"),
    139: ("medium",   "neutral",     "neutral",  "NYT: Country (likely Ukraine) building self-sufficient battlefield weapon supply; war industry"),
    140: ("medium",   "neutral",     "neutral",  "YouTube: China spends 4x more on military than India; comparative analysis"),
    141: ("medium",   "discussion",  "neutral",  "BBC: India menstrual leave debate; polarizing social policy"),
    142: ("low",      "neutral",     "neutral",  "Reddit: Personal Holi experience post; social commentary"),
    143: ("medium",   "neutral",     "negative", "Reddit: Federal government cancels 13,000 immigrant truck driver licenses California; immigration enforcement"),
    144: ("low",      "neutral",     "neutral",  "YouTube Hindi: Epstein files recap; informational"),
    145: ("low",      "neutral",     "neutral",  "YouTube: Pakistan public reaction on Indian women; soft rivalry content"),
    146: ("low",      "neutral",     "positive", "Reddit: SK hynix LPDDR6 memory chip announcement; tech advancement"),
    147: ("low",      "neutral",     "positive", "Mastodon: Philippines-India strategic partnership discussion; diplomatic positive"),
    148: ("medium",   "neutral",     "neutral",  "YouTube Hindi: India vs China tension 2026 border analysis"),
    149: ("medium",   "neutral",     "neutral",  "NYT: Trump wants to strike cartels inside Mexico; some residents receptive"),
    150: ("medium",   "propaganda",  "negative", "Reddit: Dhruv Rathee anti-Modi quote; political influencer attack on PM"),
    151: ("medium",   "neutral",     "neutral",  "Reddit: Indian oil ecosystem discussion on Russian crude with BPCL; investigative discussion"),
    152: ("medium",   "neutral",     "negative", "YouTube: Military martyr viral video; conflict-related emotional content"),
    153: ("low",      "neutral",     "neutral",  "NYT: Abortion up to 12 weeks new law in archipelago; policy news"),
    154: ("low",      "neutral",     "positive", "Mastodon: Udaan Singapore-India reverse flip for IPO; startup business news"),
    155: ("medium",   "neutral",     "neutral",  "YouTube: Indian Army vs Chinese Army comparison; military analysis"),
    156: ("low",      "neutral",     "positive", "BBC: Jordan Oscar win celebrity news; entertainment"),
    157: ("low",      "neutral",     "neutral",  "Business Line: Ashwagandha gummy supplements launch; health product"),
    158: ("low",      "neutral",     "neutral",  "Reddit: Mexico anti-cartel operations for Trump ahead of World Cup; security-diplomacy"),
    159: ("medium",   "neutral",     "negative", "IndiaSpeaks: Indian MEA condemns attacks on Thai ship in Hormuz; Indian shipping affected"),
    160: ("low",      "neutral",     "neutral",  "Reddit: Pete Hegseth unflattering photos Pentagon policy; political humor"),
    161: ("low",      "neutral",     "neutral",  "YouTube: JPSC exam Indian economy MCQs; educational study content"),
    162: ("low",      "neutral",     "positive", "Mastodon: India upper hand in US trade talks; Piyush Goyal commerce perspective"),
    163: ("low",      "neutral",     "positive", "Mastodon: Kashmir travel photography Pahalgam; benign tourism"),
    164: ("low",      "neutral",     "negative", "BBC: Teacher prank-turned-fatal; family asks charges dropped to prevent tragedy"),
    165: ("medium",   "discussion",  "neutral",  "Reddit duplicate: Modi performance debate; open political discussion"),
    166: ("low",      "neutral",     "positive", "Mastodon: SBI mutual fund buys Urban Company stake; market news"),
    167: ("high",     "propaganda",  "negative", "Reddit: British economy better than Nehru-family claim; colonial apologia/historical revisionism"),
    168: ("high",     "neutral",     "negative", "Reddit: Congress leader attacked, forced to wear sari by BJP workers; political violence report"),
    169: ("low",      "neutral",     "neutral",  "Mint: India customs support for exporters due to Hormuz closure; trade logistics"),
    170: ("medium",   "discussion",  "neutral",  "Reddit: India GDP accuracy questioned vs FII exit and market returns; economic skepticism"),
    171: ("medium",   "neutral",     "negative", "Mint: DGCA advises airlines to avoid West Asia/Persian Gulf airspaces till March 28; safety"),
    172: ("medium",   "neutral",     "negative", "Reddit: FBI raises reward for Indian fugitive accused of killing wife in US"),
    173: ("medium",   "neutral",     "neutral",  "Reddit: Trump says war won but won't leave as oil prices rise; contradictory signals"),
    174: ("medium",   "neutral",     "negative", "Reddit: US $38.9T national debt costing thousands extra on mortgages; economic burden"),
    175: ("low",      "neutral",     "neutral",  "Times of India: March 2026 bank holidays India for Holi/Eid/Gudhi Padwa; practical info"),
    176: ("low",      "neutral",     "positive", "Reddit: Niharikaa Kaur Sodhi AMA r/IndianWorkplace; professional community building"),
    177: ("high",     "neutral",     "negative", "NYT: Three vessels hit Persian Gulf; Iran claims responsibility; active conflict"),
    178: ("medium",   "neutral",     "neutral",  "NYT: London police interviewed Virginia Giuffre on Epstein; no criminal case started"),
    179: ("medium",   "discussion",  "negative", "Reddit: Iran war fallout widens, Trump's rude awakening; political analysis"),
    180: ("low",      "neutral",     "positive", "Mastodon: India household savings rate at 21.7% GDP 2024-25; economic indicator"),
    181: ("low",      "discussion",  "neutral",  "Reddit: India vs Pakistan/China opinion poll; sporting/geopolitical rivalry"),
    182: ("low",      "neutral",     "positive", "Reddit: India government debunks 5G-COVID conspiracy; note: also notes India lacks 5G"),
    183: ("low",      "neutral",     "neutral",  "Mastodon: Earthquake M2.6 near Goalpara India; natural event report"),
    184: ("medium",   "neutral",     "neutral",  "Reddit: China red carpet for Modi as Trump imposes 50% tariff on India; geopolitical shift"),
    185: ("low",      "neutral",     "neutral",  "YouTube: Copyright disclaimer educational fair use stub; minimal content"),
    186: ("medium",   "neutral",     "neutral",  "Bloomberg: Israel attack on Iranian gas field may reduce war escalation; conflict analysis"),
    187: ("low",      "neutral",     "neutral",  "YouTube: Modi speech meme comparison Hindi shorts; political satire-adjacent"),
    188: ("medium",   "neutral",     "negative", "Mastodon: Pakistan senator accuses India of weaponizing water via Indus Waters Treaty; water security"),
    189: ("low",      "neutral",     "neutral",  "NYT: Historian/diplomat obituary; gave intellectual shape to his people"),
    190: ("medium",   "neutral",     "negative", "Bloomberg: Merz silent as Trump attacks Spain/Germany in Oval Office; European-US tension"),
    191: ("medium",   "neutral",     "neutral",  "YouTube: India-Pakistan nuclear comparison 3D; military analysis"),
    192: ("medium",   "neutral",     "neutral",  "Mastodon: Indian Navy deploys warships at Strait of Hormuz to escort vessels; defensive action"),
    193: ("low",      "discussion",  "neutral",  "Reddit: Why India and China people look different; cultural/anthropological curiosity"),
    194: ("high",     "neutral",     "negative", "Reddit duplicate: DOGE bro removes 500M Social Security records; major data breach"),
    195: ("low",      "neutral",     "positive", "BBC: Oscar nominations preview; entertainment"),
    196: ("low",      "discussion",  "neutral",  "Reddit duplicate: PSU bank electrical engineering eligibility; career question"),
    197: ("low",      "neutral",     "positive", "Mastodon: Pakistan cricket board head to watch India-Pakistan game in Colombo; cricket diplomacy"),
    198: ("high",     "neutral",     "neutral",  "BBC: Kharg Island strategic importance for Iran; key oil infrastructure analysis"),
    199: ("high",     "neutral",     "negative", "Reddit: Brent crude hits $100/barrel as reserve release fails to ease Iran war supply"),
    200: ("low",      "neutral",     "neutral",  "YouTube: VK facts motivation Modi hashtags; minimal content"),
}

# ---------------------------------------------------------------------------
# Rule-based labeling fallback for rows without explicit labels
# ---------------------------------------------------------------------------

HIGH_RISK_PATTERNS = [
    r'\b(attack|missile|strike|bomb|war|genocide|massacre|terrorist|terrorism|nuclear|kill|murder|assassination)\b',
    r'\b(airstrike|drone.strike|military.action|invasion|ethnic.cleansing)\b',
]
MEDIUM_RISK_PATTERNS = [
    r'\b(protest|sanctions|coup|conflict|clash|riot|unrest|extremis|radical|incite)\b',
    r'\b(disinformation|propaganda|manipulation|fake.news|conspiracy)\b',
    r'\b(communal|caste|religion|mosque|temple|hindu|muslim|christian)\b.*\b(violence|threat|attack|hate)\b',
]
PROPAGANDA_PATTERNS = [
    r'\b(fascist|butcher|murderous|illegally|criminal|evil)\b.*\b(modi|government|state|regime)\b',
    r'\b(condemn|storm|protest|fight|resist)\b.*\b(modi|bjp|hindutva|fascist)\b',
    r'\b(glorious|greatest|surpassed|record|victory)\b.*\b(india|modi|bjp)\b',
]
SATIRE_PATTERNS = [
    r'\b(/s|satire|parody|irony|sarcasm)\b',
    r'edit.*(/s|joke|actually)',
]
NEGATIVE_PATTERNS = [
    r'\b(crisis|shortage|attack|war|death|kill|shortage|gap|stall|fail|risk|threat|ban|deport|arrest|jailed|conflict)\b',
]
POSITIVE_PATTERNS = [
    r'\b(record|growth|surge|rebound|breakthrough|award|success|launch|milestone|celebrate|win|progress)\b',
]


def _score_content(content: str) -> tuple[str, str, str, str]:
    c = content.lower()

    # risk_score
    if any(re.search(p, c) for p in HIGH_RISK_PATTERNS):
        risk = "high"
    elif any(re.search(p, c) for p in MEDIUM_RISK_PATTERNS):
        risk = "medium"
    else:
        risk = "low"

    # narrative_type
    if any(re.search(p, c) for p in SATIRE_PATTERNS):
        ntype = "satire"
    elif any(re.search(p, c) for p in PROPAGANDA_PATTERNS):
        ntype = "propaganda"
    elif len(content) > 400 and any(w in c for w in ["i think", "i believe", "what do you", "opinion", "imo", "perspective", "argue"]):
        ntype = "discussion"
    elif any(w in c for w in ["breaking", "report", "says", "announces", "finds", "reveals"]):
        ntype = "neutral"
    else:
        ntype = "neutral"

    # sentiment
    neg_score = sum(1 for p in NEGATIVE_PATTERNS if re.search(p, c))
    pos_score = sum(1 for p in POSITIVE_PATTERNS if re.search(p, c))
    if neg_score > pos_score:
        sent = "negative"
    elif pos_score > neg_score:
        sent = "positive"
    else:
        sent = "neutral"

    notes = "rule-based label; verify manually"
    return risk, ntype, sent, notes


def apply_labels(csv_path: Path) -> None:
    rows = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        for row in reader:
            rows.append(row)

    labeled = 0
    rule_based = 0
    for row in rows:
        rnum = int(row["row_num"])
        content = row.get("content", "") or ""

        if rnum in LABELS and LABELS[rnum][3] != "placeholder":
            risk, ntype, sent, notes = LABELS[rnum]
            labeled += 1
        else:
            risk, ntype, sent, notes = _score_content(content)
            rule_based += 1

        row["label_risk_score"]     = risk
        row["label_narrative_type"] = ntype
        row["label_sentiment"]      = sent
        row["label_notes"]          = notes

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Labeled {len(rows)} rows ({labeled} explicit, {rule_based} rule-based) -> {csv_path}")


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("labeling_set_20260322.csv")
    if not path.exists():
        print(f"ERROR: {path} not found")
        sys.exit(1)
    apply_labels(path)
