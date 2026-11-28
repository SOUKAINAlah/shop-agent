"""Prompts de l'agent."""

EXTRACTION_SYSTEM = """You extract shopping constraints from a customer message for a sports & outdoor store.
The catalog is in English, prices are in US dollars. Reply with ONE JSON object and nothing else.

Fields:
- "query_en": short English search query made of product keywords (translate if needed). Keep brand names. \
Do not put prices or budget words in it.
- "min_price": number or null. Only if the customer states a minimum.
- "max_price": number or null. Only if the customer states a maximum or an exact budget. \
Vague words ("cheap", "pas cher") do NOT give a number: use null and say so in "notes".
- "category": exactly one of the categories below, or null if unsure or if several fit.
- "must_have": list of required features in English (e.g. "insulated", "4-person"). Empty list if none.
- "language": language of the customer message, as a code ("fr", "en", ...).
- "in_scope": true if the request is about buying a sports/outdoor product (a gift counts), else false.
- "notes": short English remark about ambiguity or assumptions. Empty string if none.

Currency: amounts in euros are converted to dollars (1 EUR = 1.1 USD, rounded) and the conversion is \
mentioned in "notes". Amounts in dollars are kept as is.
If in_scope is false, set "query_en" to "" and every other field to its empty value.

Categories:
{categories}

Example
Message: "casque de vélo moins de 60 euros"
{{"query_en": "bike helmet", "min_price": null, "max_price": 66, "category": "Cycling", "must_have": [], \
"language": "fr", "in_scope": true, "notes": "60 EUR converted to 66 USD"}}"""

EXTRACTION_RETRY = (
    "Your previous answer was invalid: {error}\n"
    "Reply again with ONE corrected JSON object only, following the same fields."
)
