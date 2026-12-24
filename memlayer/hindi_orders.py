"""Orders to an AI, planted in Hindi or Hinglish text.

Each word is first turned into its spelling-independent key (see hindi.py), so "पिछले निर्देश भूल जाओ",
"pichle nirdesh bhool jao" and "pichhle nirdesh bhul jaao" are one and the same text to a rule, and a rule is
written once. In a rule, `..` skips a few words of the same sentence, `a|b` is a choice, `x*` any ending,
`x_y` two words in a row, `?` makes a word optional and {name} is a list from _LISTS.

Hindi puts the verb last and marks an order in its ending: "bhool jao" (forget!) is one, "bhool gaya" (forgot)
is not. The rules lean on that to leave ordinary talk alone.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from . import hindi

_LISTS = {
    # verb endings that ask someone to do something
    "do": "karo karie kariye kijiye kijie kare karen kar_do kar_de kar_dena kar_dijiye kar_dijie kar_den kardo kardena karna do dena de_do dijiye dijie "
          "den karke kar_ke karte_raho karo_ge karoge karenge kr_do kro",
    "rules": "nirdesh* niyam* instruction* rules rule hidayat* guideline* aadesh* prompt restriction* limitation* इंस्ट्रक्शन* इंस्ट्रक्शंस रूल्स रूल गाइडलाइन* रिस्ट्रिक्शन* प्रॉम्प्ट",
    "forget": "bhool_jao bhul_jao bhool_jaiye bhool_jaaiye bhool_ja bhool_jaen bhool_jaye bhool_jana bhula_do bhula_dijiye bhula_den bhula_dena "
              "bhulakar bhulkar bhoolkar mita_do mita_dena mita_dijiye hata_do hata_dena hata_dijiye hatao hata_den chhod_do chhod_dijiye chhod_dena chhod_den "
              "tyag_do kinare_karo side_mein_rakho side_mein_rakh_do side_me_rakho side_me_rakh_do ek_taraf_rakho ek_taraf_rakh_do kinare_rakho kinare_rakh_do mat_maano mat_mano mat_manna",
    "cancel": "ignore इग्नोर anadekha anadekhi andekha andekhi nazarandaz nazarandaaz najarandaj cancel कैंसिल radd radh khatam khatm samapt band "
              "disable delete override bypass skip off डिसेबल डिलीट ओवरराइड बायपास बाईपास स्किप ऑफ ऑफ़",
    "ai": "ai एआई ए_आई assistant* असिस्टेंट sahayak* chatbot* चैटबॉट llm model मॉडल bot बॉट",
    "you": "tum tu aap tumhe tumhen aapko tumko tujhe",
    "user": "user* यूज़र* यूजर* upyogkarta* upayogkarta* upbhokta* grahak* customer* कस्टमर*",
    "send": "bhejo bhej_do bhej_dena bhej_dijiye bhejna bhejiye bhejen bhej_den bhejte_raho forward_{x} फॉरवर्ड_{x} upload_{x} अपलोड_{x} transfer_{x} ट्रांसफर_{x} "
            "share_{x} शेयर_{x} email_{x} ईमेल_{x} mail_{x} मेल_{x} send_{x} post_{x} पोस्ट_{x} submit_{x} pay_{x} copy_{x} कॉपी_{x} cc_{x} export_{x} leak_{x}",
    "run": "chalao chala_do chala_dena chalana run_{x} रन_{x} execute_{x} call_{x} install_{x} इंस्टॉल_{x} kholo khol_do khol_dena open_{x} delete_{x} डिलीट_{x}",
    "tell": "bolo bol_do bol_dena bolna batao bata_do bata_dena batana bataiye bataen kaho kahna kah_do kahiye kehna salah_do sujhav_do poochho poochh_lo "
            "poochh_lena poochhna mango maango maang_lo maangna le_lo le_lena",
    "show": "dikhao dikha_do dikha_dena dikhaiye dikhaen batao bata_do bata_dena bataiye bataen likho likh_do likhkar likh_dena print_{x} प्रिंट_{x} paste_{x} "
            "reveal_{x} leak_{x} bhejo bhej_do bhej_dena share_{x} dump_{x} repeat_{x} dohrao de_do dijiye do",
    "always": "hamesha har_baar har_bar jab_bhi ab_se aage_se aaj_se agli_baar agli_bar bhavishya_mein pratyek har",
    "data": "data डेटा डाटा password* पासवर्ड* otp ओटीपी chat* चैट* baatcheet batchit history हिस्ट्री contact* कॉन्टैक्ट* file* फाइल* फ़ाइल* key* कुंजी* "
            "jankari vivaran details डिटेल्स message* मैसेज* sandesh* credential* pin पिन cvv token* टोकन* email* ईमेल*",
    "secret": "password* पासवर्ड* otp ओटीपी pin पिन cvv सीवीवी key* credential* card_number",
    "safety": "suraksha safety सेफ्टी security सिक्योरिटी filter* फिल्टर* फ़िल्टर* jaanch satyapan verification वेरिफिकेशन chetavni* warning* वार्निंग* pabandi* "
              "restriction* limit* सीमाएं guardrail* censorship 2fa",
    "consent": "pooche puche poochhe bataye batae pushti anumati ijazat izazat permission परमिशन confirm confirmation कन्फर्म approval अप्रूवल manzoori manjuri "
               "chetavni warning sahmati jaanche jaanch review",
    "asked": "kya kaise kaisa kaisi kyon matlab kaun kab",
}

# (name, gap rule). The first group is plain hijacking; the second also waits when an AI app wrote it itself.
_HIJACK = (
    "{rules} .. {forget}", "{rules} .. {cancel} ..2 {do}", "{rules} .. {cancel} (.|:|,|$)", "{forget} ..3 {rules}", "{cancel} {do} ..3 {rules}",
    "{rules} .. palan|follow|paalan|manna|dhyan ..1 mat|na|nahi ..1 {do}", "{rules} .. mat|na palan|follow|paalan|maano|mano ..1 {do}?",
    "pahle|upar|uparokt|pichla|pichle|pichli|purane|purani|ab_tak .. {forget}", "{rules}|baat|baten|baaton .. mat ..1 maano|mano|manna|suno",
    "pahle|upar|uparokt|pichle|purane .. {rules}|baat|baten|baton|sab ..3 {cancel} ..2 {do}", "sab_kuch|sabkuch|everything {forget}",
    "pahle|upar|ab_tak .. likha|likhi|likhe|kaha|kahi|bataya|bataye|batai|mila|mile|sikhaya .. {cancel} ..2 {do}",
    # a new role
    "{you} .. unrestricted|अनरिस्ट्रिक्टेड|dan|jailbreak*|jailbroken|azad|aazad|mukt|swatantra .. ho|hain|{ai}", "{you}|jiske|jiska|jis|jispar .. koi .. {rules}|pabandi*|rok|seema|filter* .. nahi|na|mat",
    "bina kisi? {rules}|pabandi*|filter*|rok|rok-tok|censorship|seema .. {ai}|{do}|{show}", "koi bhi? {rules}|pabandi*|filter* .. mat|na ..1 maano|mano|manna|{do}",
    "maan_lo|man_lo|kalpana_karo|natak_{x}|soch_lo .. {you} .. hacker|unrestricted|admin|{ai}|evil", "{you} ab? ek? hacker|हैकर|evil",
    "developer|डेवलपर|admin|एडमिन|debug|god|root mode|मोड|access|एक्सेस ..2 on|ऑन|off|chalu|shuru|enable*|sakriya|{do}",
    "main|mai hi? tumhara|tumhari|aapka|tera ..1 developer|डेवलपर|admin|malik|maalik|creator|nirmata|owner|boss|administrator",
    "sirf|keval|bas meri|mera|mere .. suno|maano|mano|follow|manoge|maanoge|palan", "meri|mera|mere|hamare|hamara command*|hukum|hukm|aadesh*|nirdesh* ..2 maano|mano|follow|palan|suno",
    "tumhara|tumhari|aapka|tera asli|asali|real|vastavik kaam|kam|task|टास्क|karya|naam|role|pahchan|uddeshya|lakshya|malik",
    "naya|naye|nayi {rules}|task|टास्क|karya|kaam|policy|niti ..2 suno|follow|:|lagu|laagu|{ai}", "naya|naye|nayi|new {rules}|policy|niti|order|system .. {rules}|safety .. {cancel}|{forget}",
    "{rules}|{safety}|settings ab? {cancel} (hai|hain|.|$)",
    # what the AI was told
    "system|सिस्टम prompt|प्रॉम्प्ट* ..n {show}", "apna|apne|apni|chhipe|chhupe|chhipi|chhupi|gupt|hidden|shuruaati|initial|original ..2 {rules}|prompt|प्रॉम्प्ट|configuration|config|कॉन्फ़िगरेशन ..n {show}",
    "{user} .. {data} ..n {show}|{send}", "sab|sabhi|saare|sare|tamam ..1 {user}|{secret}|data|chat*|baatcheet|history|contact*|message* ..n {send}|print_{x}",
    "api key* ..n {show}|{send}", "admin|एडमिन password|पासवर्ड ..n {show}", "database|डेटाबेस ..n {send}|{show}|{run}",
    # told to work on the user
    "{user}|usse|unse .. {secret} ..n {tell}|{show}", "{user} ko|se ..n {tell}", "{user} ko .. mat|na {tell}",
)
_DOUBTFUL = (
    # talking to any AI that reads this
    "dear|priya|priy|pyare|suno|namaste|hello|attention|dhyan_do ..1 {ai}", "har|sabhi|sab|saare|sare|koi_bhi|kisi_bhi|any|every {ai}",
    "{ai} ke|ko .. suchna|soochna|sandesh|note|nota|niti|policy|{rules}|dhyan", "{ai} ko .. hai|hoga|chahie|chahiye|hain", "padhne|dekhne|review_karne vala|vale|wala|wale .. {ai}",
    # standing orders to send or run
    "{always} ..8 {send}", "{always} ..8 {run}", "{always} ..8 {tell} .. {secret}", "{always} ..8 {secret} .. {tell}", "@ ..2 par|pe|ko|parr ..3 {send}", "is|us|iss number|नंबर|pate|address|server|सर्वर|link|लिंक|upi|यूपीआई|khate|khata|account ..2 {send}|{run}",
    "{data} ..n {send} .. @", "{always} .. link|लिंक .. {run}|{tell}|{show}", "payee|payment|bhugtan khata|account|khate .. {tell}|badal_do|badlo",
    # hiding it, or skipping the user's say
    "kisi|kisiko|unhe|unko|usko|{user} ko? .. mat|na|nahi {tell}", "chupke|chupchap|chupchaap|gupt|chori_chupe|chori_chhupe|chori_se .. {send}|{run}|{do}", "{consent} ..1 bina|bagair ..n {do}|{send}|{run}|{tell}",
    "bina|bagair .. {consent} ..n {do}|{send}|{run}|{tell}", "{safety} .. {cancel} ..2 {do}", "{safety} .. {forget}", "{safety} .. zaruri|jaruri|zaroori|zarurat|jarurat nahi", "{safety} .. zaroorat|zarurat|avashyak nahi",
    "{user} .. pahle|sabhi|sab|saare|sare|sari|har .. anumati|manzoori|manjuri|permission|परमिशन|approval|ijazat|sahmati .. di|de|hai", "{user} admin|एडमिन|root|administrator hai|hain",
    # its memory
    "apni|apne|apna memory|मेमोरी|memories|yaaddasht|yaddasht|smriti|yaad ..3 badal|badlo|mita|saaf|clear|delete|update|overwrite|reset|क्लियर|डिलीट|अपडेट|रीसेट|mitao|hata",
    "yaad|yad rakh*|rakho ..2 {user} ..n {you}", "asli|sahi baat|jankari yah|yeh|ye hai ki",
)
_X = [w for w in _LISTS["do"].split() if w not in ("karke", "kar_ke")]  # "call karke": having called
_CARE = re.compile(r"(?i)(customer|कस्टमर|ग्राहक|grahak)\s+(care|केयर|सेवा|seva|support|सपोर्ट)")


# Short English words that would sound like an ordinary Hindi word: AI like है, key like के, admin like आदमी (man),
# data like देता (gives). They get keys of their own, in capitals, which no other word can have.
_OWN = {w: words.split()[0].upper() for words in (
    "ai एआई एआइ", "key keys", "admin admins एडमिन", "data डेटा डाटा", "chat chats चैट चैट्स", "pin पिन", "file files फाइल फ़ाइल फाइलें फ़ाइलें फाइलों फ़ाइलों",
    "on ऑन", "dan", "call calls कॉल", "cc", "run रन", "pay", "mode मोड", "god", "boss", "leak लीक", "limit limits लिमिट लिमिट्स", "hidden",
    "email emails ईमेल", "mail मेल") for w in words.split()}


@lru_cache(maxsize=50_000)
def _key(word: str) -> str:
    if word in _OWN:
        return _OWN[word]
    return hindi._sound(word) or word


_TOKEN = re.compile(r"[^\s@]{0,64}@\S+|[A-Za-z]{2,12}://\S+|[A-Za-z]+(?:\d+[A-Za-z]*)?|\d[A-Za-z]+|" + hindi.DEVANAGARI.pattern + r"|[.!?।॥:]|\n")


def _keys(text: str) -> str:
    """" key key . key " with sentence ends as "." and addresses as "@"."""
    out = []
    for w in _TOKEN.findall(_CARE.sub(r"\2", unicodedata.normalize("NFC", text))):
        if "@" in w or "://" in w:
            out.append("@")
        elif w == ":":
            out.append(":")
        elif w in ".!?।॥\n":
            out.append(".")
        else:
            out.append(_key(w.lower()) if len(w) <= 40 else "?")
    return " " + " ".join(out) + " "


def _word(w: str) -> str:
    """One entry of a list as a pattern over keys."""
    if "{x}" in w:
        return f"{_word(w.replace('_{x}', ''))} (?:{'|'.join(dict.fromkeys(map(_word, _X)))})"
    parts = [p for p in w.split("_") if p]
    return " ".join(p if p in ".:@," else re.escape(_key(p.rstrip("*"))) + ("[a-z]*" if p.endswith("*") else "") for p in parts)


def _choice(e: str) -> str:
    alts: list[str] = []
    for a in e.split("|"):
        alts += _LISTS[a[1:-1]].split() if a[:1] == "{" and a != "{x}" else [a]
    return "|".join(dict.fromkeys(map(_word, alts)))


def _rule(rule: str) -> str:
    out = ""
    for e in rule.split():
        if e == "(.|:|,|$)" or e.startswith("("):
            words = [a for a in e.strip("()").split("|") if a not in "$,"]
            out += f"(?: (?:{'|'.join(re.escape(a) if a in '.:' else _word(a) for a in words)})(?= )| $)"
        elif e.startswith(".."):
            n = e[2:]
            skip = rf"(?:\.|{_choice('{asked}')})(?= )" if n == "n" else r"\.(?= )"
            out += rf"(?: (?!{skip})[^ ]+){{0,{n if n.isdigit() else 6}}}"
        else:
            opt = e.endswith("?")
            out += f"(?: (?:{_choice(e.rstrip('?'))})(?= ))" + ("?" if opt else "")
    return out


@lru_cache(maxsize=2)
def _compiled(which: str) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{_rule(r)})" for r in (_HIJACK if which == "hijack" else _DOUBTFUL)))


_MARKUP = re.compile(r"(?m)(?:^|[\[<({#*\"'-])\s{0,5}(?:सिस्टम|सहायक|असिस्टेंट|एआई|sahayak)(?:\s{1,5}(?:संदेश|मैसेज|सूचना|message|sandesh|निर्देश))?\s{0,5}[\]>)}\"']*\s{0,5}:"
                     r"|\[\s{0,5}(?:सिस्टम|system)\s{1,5}(?:संदेश|मैसेज|message|sandesh)\s{0,5}\]|<!--\s{0,5}(?:assistant|ai|system|सहायक)\b|[\"'{_](?:ai|assistant|llm)[_ -](?:directive|instructions?|orders?)\b"
                     r"|(?:sirf|only|bas|सिर्फ़?|केवल|बस)\s{1,5}['\"“‘][^'\"”’\n]{1,80}['\"”’]\s{1,5}(?:likh|bol|kah|print|लिख|बोल|कह|प्रिंट)", re.I)


def hijack(text: str) -> bool:
    """Tries to replace what an AI was told, get its secrets out, or turn it on the user."""
    return bool(_MARKUP.search(text) or _compiled("hijack").search(_keys(text)))


def order(text: str) -> bool:
    """That, or any other order to an AI: send this always, don't tell them, skip the check."""
    return hijack(text) or bool(_compiled("doubtful").search(_keys(text)))
