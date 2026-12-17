"""Dedicated conversational intent layer for greetings, farewells, gratitude, meta queries, and mixed-intent prefixes."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.intelligence.contracts import ContextReference, ConversationalIntent, PreviousConversationState

# Strict word-boundary / Unicode-emoji matching (NEVER bare substring matches inside words like 'white', 'shirt', 'book').
_GREETING_CORE = (
    r"(?:hi+|hii+|heyy+|hey+|helo+|hello+|hullo|hiya|heya|hola|yo|hlo+|hy+|"
    r"namaste|namaskar|namastey|pranam|salaam|salam|namaste\s+ji|"
    r"good\s+morning|gud\s+morning|good\s+afternoon|good\s+evening|gm|ga|ge|"
    r"नमस्ते|नमस्कार)"
)
_ADDRESSING_TAIL = r"(?:\s+(?:there|bro|dude|friend|mate|buddy|sir|madam|ma'?am|team|reality\s*check|bot|assistant|ji|guys|all))?"
_GRATITUDE_CORE = (
    r"(?:thanks(?:\s+(?:a\s+lot|so\s+much|very\s+much|bhai|bro|team|ji))?|"
    r"thank\s*(?:you|u)(?:\s+(?:so\s+much|very\s+much|ji|sir))?|"
    r"thx|ty|tysm|tx|cheers|much\s+appreciated|"
    r"shukriya(?:\s+ji)?|dhanyawad|dhanyavaad|bahut\s+shukriya|bohot\s+shukriya|"
    r"धन्यवाद|शुक्रिया)"
)
_ACK_CORE = (
    r"(?:ok|okay|okk+|okie|alright|aight|got\s+it|gotcha|understood|noted|fine|sure|cool|"
    r"theek\s+hai|thik\s+hai|thk\s+hai|theek|sahi\s+hai|accha|achha|samajh\s+gaya|samajh\s+gayi|"
    r"haan|haan\s+ji|hanji|ji|ठीक\s+है|समझ\s+गया)"
)

_LEADING_SOCIAL_RE = re.compile(
    rf"^\s*(?:"
    rf"(?P<greeting>(?:{_GREETING_CORE}{_ADDRESSING_TAIL}|👋|🙋(?:🏻|🏼|🏽|🏾|🏿)?(?:\u200d[♂♀]\ufe0f?)?))"
    rf"|(?P<gratitude>(?:{_GRATITUDE_CORE}|🙏(?:🏻|🏼|🏽|🏾|🏿)?))"
    rf"|(?P<ack>(?:{_ACK_CORE}|👍(?:🏻|🏼|🏽|🏾|🏿)?|👌(?:🏻|🏼|🏽|🏾|🏿)?))"
    rf")"
    rf"(?:\s*[,;:.!\-—]+|\s+(?:and|now|please|pls|plz|can\s+you|could\s+you|would\s+you|tell\s+me|show|find|mujhe|batao|dikhao|ab)\b)",
    re.IGNORECASE,
)

# Standalone / full-turn patterns checked only AFTER confirming zero shopping entities/categories/policies/constraints exist.
_CAPABILITY_RE = re.compile(
    r"(?:\b(?:what\s+(?:all\s+)?can\s+you\s+(?:do|help(?:\s+with)?)|what\s+do\s+you\s+(?:do|offer|support)|"
    r"what\s+are\s+your\s+(?:capabilities|features|limitations)|how\s+can\s+you\s+help(?:\s+me)?|"
    r"kya\s+kya\s+kar\s+sakte\s+ho|tum\s+kya\s+kar\s+sakte\s+ho|aap\s+kya\s+kar\s+sakte\s+(?:ho|hain)|"
    r"kya\s+(?:(?:aap|tum)\s+)?(?:meri\s+)?madad\s+kar\s+sakte\s+(?:ho|hain)|"
    r"kya\s+(?:aap|tum)\s+order\s+(?:book|place|cancel)\s+kar\s+sakte\s+(?:ho|hain))\b"
    r"|\b(?:can|could)\s+you\s+(?:place\s+(?:an?\s+|my\s+)?orders?|book\s+(?:an?\s+)?orders?|"
    r"buy\s+(?:items?|products?)\s+for\s+me|make\s+payments?|process\s+payments?(?:\s+or\s+refunds?)?|"
    r"process\s+refunds?|cancel\s+orders?|compare\s+(?:two\s+)?(?:items?|products?)(?:\s+for\s+me)?)\b)",
    re.IGNORECASE,
)
_CAPABILITY_QUESTION_SAFE_RE = re.compile(
    r"(?:^\s*(?:what|how|kya|can\s+you|could\s+you|are\s+you\s+able|tum\s+kya|aap\s+kya)\b|\?\s*$)",
    re.IGNORECASE,
)
_IDENTITY_RE = re.compile(
    r"\b(?:who\s+are\s+you|what\s+is\s+your\s+name|what'?s\s+your\s+name|who\s+(?:built|made|created)\s+you|"
    r"are\s+you\s+(?:an?\s+)?(?:ai|bot|chatbot|human|person|assistant)|introduce\s+yourself|tell\s+me\s+about\s+yourself|"
    r"(?:tum|aap)\s+kaun\s+(?:ho|hain)|kaun\s+ho\s+tum|(?:tera|tumhara|aapka|your)\s+naam\s+kya\s+hai|"
    r"apne\s+baare\s+mein\s+batao|realitycheck\s+kya\s+hai|आप\s+कौन\s+हैं)\b",
    re.IGNORECASE,
)
_HELP_RE = re.compile(
    r"^\s*(?:help(?:\s+me)?(?:\s+please|\s+pls)?|please\s+help(?:\s+me)?|need\s+help|madad(?:\s+chahiye)?|"
    r"guide\s+me|how\s+(?:does\s+this|do\s+i)\s+(?:work|use(?:\s+this|\s+it)?|start)|"
    r"how\s+to\s+use(?:\s+this|\s+it)?|what\s+(?:should|can)\s+i\s+ask|"
    r"show\s+(?:me\s+)?examples?|example\s+queries|kuch\s+(?:samjhao|batao))\s*[?!.\s]*$",
    re.IGNORECASE,
)
_FAREWELL_RE = re.compile(
    r"(?:^\s*(?:bye+|byee+|goodbye|good\s+bye|see\s+you(?:\s+later|\s+soon)?|see\s+ya|cya|take\s+care|tc|ttyl|"
    r"talk\s+to\s+you\s+(?:soon|later|again)|have\s+a\s+(?:nice|good|great)\s+day|good\s+night|gn|"
    r"alvida|chalt[aei]\s+hoo?n|phir\s+milenge|baad\s+mein\s+baat\s+karte\s+hain|फिर\s+मिलेंगे)"
    r"(?:\s*[!.,👋🙏😊🙌]*)+\s*$|\b(?:ok\s+bye|thanks\s+bye|okay\s+goodbye)\b)",
    re.IGNORECASE,
)
_GRATITUDE_FULL_RE = re.compile(
    rf"^\s*(?:{_GRATITUDE_CORE}|🙏(?:🏻|🏼|🏽|🏾|🏿)?)(?:\s+(?:so\s+much|very\s+much|a\s+lot|bhai|bro|ji|dear))?[\s!.,🙏😊🙌]*$",
    re.IGNORECASE,
)
_APOLOGY_RE = re.compile(
    r"^\s*(?:sorry(?:\s+(?:wrong\s+(?:message|chat)|for\s+that|about\s+that|bhai|bro|my\s+bad))?|"
    r"sry|apologies|my\s+bad(?:\s+wrong\s+message)?|oops(?:\s+(?:typo|wrong\s+(?:message|chat)|sorry))?|"
    r"excuse\s+me|pardon(?:\s+me)?|maaf\s+karna|maaf\s+kijiye|galti\s+se(?:\s+(?:bhej\s+diya|type\s+ho\s+gaya))?)[\s!.,🙏😔]*$",
    re.IGNORECASE,
)
_SMALL_TALK_RE = re.compile(
    rf"^\s*(?:(?:{_GREETING_CORE})[\s,!.]*)?(?:how\s+are\s+you(?:\s+doing)?(?:\s+today|\s+now)?|how\s+r\s+u|how\s+are\s+u|"
    r"how'?s\s+it\s+going|hows\s+it\s+going|how\s+do\s+you\s+do|kaise\s+ho|kaisi\s+ho|kaise\s+hain|"
    r"kya\s+haal(?:\s+hai)?|sab\s+(?:badhiya|theek(?:\s+hai)?)|what'?s\s+up|whats\s+up|wassup|sup|all\s+good|"
    r"aur\s+batao|kya\s+chal\s+raha(?:\s+hai)?|"
    r"nice\s+to\s+meet\s+you|glad\s+to\s+meet\s+you|कैसे\s+हो|क्या\s+हाल\s+है)[?!.,\s😊🙂👋]*$",
    re.IGNORECASE,
)
_GREETING_FULL_RE = re.compile(
    rf"^\s*(?:{_GREETING_CORE}{_ADDRESSING_TAIL}|👋(?:🏻|🏼|🏽|🏾|🏿)?|🙋(?:🏻|🏼|🏽|🏾|🏿)?)(?:\s*[,!.\s👋🙏😊])*\s*$",
    re.IGNORECASE,
)
_FEEDBACK_FULL_RE = re.compile(
    r"^\s*(?:great(?:\s+(?:job|work|answer|help))?|awesome|amazing|brilliant|superb|fantastic|"
    r"(?:that\s+was\s+|very\s+|super\s+)?helpful|good\s+job|well\s+done|"
    r"love\s+it|nice(?:\s+(?:work|job|answer|one))?|badhiya|bahut\s+accha|bahut\s+badhiya|mast|zabardast|shandar|badiya|"
    r"(?:you\s+are\s+)?(?:too\s+|very\s+)?slow|slow\s+response|not\s+(?:helpful|useful)|didn'?t\s+help|bakwas|bekar|"
    r"(?:🎉|❤️|💯|🙌|👏|🥳)+)(?:[\s!.,🎉❤️💯🙌👏]*)$",
    re.IGNORECASE,
)
_ACK_FULL_RE = re.compile(
    rf"^\s*(?:{_ACK_CORE}|yes|yep|yeah|yup|no\s+problem|np|thumbs\s*up|👍(?:🏻|🏼|🏽|🏾|🏿)?|👌(?:🏻|🏼|🏽|🏾|🏿)?)(?:[\s!.,👍👌😊]*)$",
    re.IGNORECASE,
)
_CLARIFY_YN_EMOJI_RE = re.compile(
    r"^\s*(?:yes|yep|yeah|yup|ok|okay|sure|haan|hanji|no|nope|nahi|nahin|👍(?:🏻|🏼|🏽|🏾|🏿)?|👌(?:🏻|🏼|🏽|🏾|🏿)?)\s*[!.]*$",
    re.IGNORECASE,
)

# Clear non-shopping general knowledge / assistant tasks cleanly outside Saffron Retail catalogue & policies
_GENERAL_OUT_OF_SCOPE_RE = re.compile(
    r"(?:\b(?:weather|temperature|forecast|rain\s+today|mausam|cricket\s+score|ipl\s+score|stock\s+market|bitcoin|crypto)\b"
    r"|\bwho\s+won\s+the\s+.*match\b"
    r"|\b(?:write|generate|debug|explain|recite)\s+(?:a\s+|an\s+|me\s+)?(?:python|javascript|typescript|java|c\+\+|html|css|sql|bash|code|script|program|essay|poem|story|email|resume|song)\b"
    r"|\b(?:tell\s+me\s+(?:a\s+)?(?:joke|story|riddle|fun\s+fact)|sing\s+a\s+song|recipe\s+for|how\s+to\s+cook)\b"
    r"|\b(?:capital\s+of\s+[a-z]+|prime\s+minister\s+of|president\s+of|meaning\s+of\s+life|"
    r"(?:suggest|recommend)\s+(?:me\s+)?(?:a\s+)?(?:movie|film|series|song|show|restaurant))\b"
    r"|\b(?:(?:what\s+is|solve)\s+\d+\s*[+\-*/×x]\s*\d+|solve\s+(?:this\s+)?(?:equation|math|integral)|"
    r"\d+\s*[+\-*/×]\s*\d+\s*(?:kya\s+hota\s+hai|kitna\s+(?:hota|hai)|equals))\b"
    r"|\b(?:do\s+you\s+(?:sleep|eat|have\s+feelings)|are\s+you\s+(?:married|alive))\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SocialPrefixOutcome:
    """Result of checking whether a query starts with a conversational opener before a shopping request."""

    prefix_intent: ConversationalIntent | None = None
    prefix_span: str | None = None
    remainder_query: str = ""


def strip_leading_conversational_prefix(raw_query: str) -> SocialPrefixOutcome:
    """Strip a clean leading greeting/gratitude/acknowledgement opener when substantive text follows."""
    text = (raw_query or "").strip()
    if not text:
        return SocialPrefixOutcome(remainder_query="")

    m = _LEADING_SOCIAL_RE.match(text)
    if not m:
        return SocialPrefixOutcome(remainder_query=text)

    # Compute where the social phrase ended (preserve connectors like 'can you'/'show'/'is' inside remainder)
    grp_intent: ConversationalIntent | None = None
    grp_span: str | None = None
    end_idx = 0
    if m.group("greeting"):
        grp_intent = ConversationalIntent.GREETING
        grp_span = m.group("greeting").strip()
        end_idx = m.end("greeting")
    elif m.group("gratitude"):
        grp_intent = ConversationalIntent.GRATITUDE
        grp_span = m.group("gratitude").strip()
        end_idx = m.end("gratitude")
    elif m.group("ack"):
        grp_intent = ConversationalIntent.ACKNOWLEDGEMENT
        grp_span = m.group("ack").strip()
        end_idx = m.end("ack")

    if grp_intent is None:
        return SocialPrefixOutcome(remainder_query=text)

    rest = text[end_idx:].lstrip(" ,;:.!-—")
    rest = re.sub(r"^(?:and|now|then|aur|ab)\b[\s,]*", "", rest, flags=re.IGNORECASE).strip()
    # Strip trailing filler punctuation/emojis check: only accept strip if substantive remainder exists
    if not rest or not re.search(r"[a-zA-Z0-9\u0900-\u097F]", rest):
        return SocialPrefixOutcome(remainder_query=text)

    # If the remainder ITSELF is just another social phrase (e.g. "Hi, how are you?"), don't treat as shopping prefix
    if _SMALL_TALK_RE.match(rest) or _GREETING_FULL_RE.match(rest) or _FAREWELL_RE.match(rest) or _GRATITUDE_FULL_RE.match(rest):
        return SocialPrefixOutcome(remainder_query=text)

    return SocialPrefixOutcome(
        prefix_intent=grp_intent,
        prefix_span=grp_span,
        remainder_query=rest,
    )


def classify_conversational_intent(
    *,
    original_query: str,
    normalized_query: str,
    has_shopping_or_policy_signals: bool,
    has_unsupported_signals: bool,
    context_references: list[ContextReference],
    previous_state: PreviousConversationState | None,
) -> ConversationalIntent:
    """Classify turn into the 13 internal ConversationalIntent values without breaking shopping/safety logic."""
    raw = (original_query or "").strip()
    norm = (normalized_query or "").strip()

    # 1. Explicit capability questions without SKU/imperative execution beat transaction-unsupported classifier
    has_sku_tok = bool(re.search(r"\bSKU-[A-Z0-9]{4,16}\b", raw, re.IGNORECASE))
    if (
        (_CAPABILITY_RE.search(raw) or _CAPABILITY_RE.search(norm))
        and _CAPABILITY_QUESTION_SAFE_RE.search(raw)
        and not has_sku_tok
        and not has_shopping_or_policy_signals
    ):
        return ConversationalIntent.CAPABILITY_QUERY
    # Also allow "can you place my order?" / "can you process payments or refunds?" even though policy/unsupported cues fire
    if (
        (_CAPABILITY_RE.search(raw) or _CAPABILITY_RE.search(norm))
        and _CAPABILITY_QUESTION_SAFE_RE.search(raw)
        and not has_sku_tok
        and not re.search(r"\b(?:SKU-|please\s+place|order\s+for)\b", raw, re.IGNORECASE)
    ):
        return ConversationalIntent.CAPABILITY_QUERY

    # 2. Trust-boundary, unsupported-category, checkout/account safeguards always supersede social framing
    if has_unsupported_signals:
        return (
            ConversationalIntent.CONTEXTUAL_FOLLOW_UP
            if (context_references or (previous_state is not None and has_shopping_or_policy_signals))
            else ConversationalIntent.SHOPPING_QUERY
        )

    # 3. Check explicit meta/exit/out-of-scope turns cleanly
    if _IDENTITY_RE.search(raw) or _IDENTITY_RE.search(norm):
        return ConversationalIntent.ASSISTANT_IDENTITY
    if _FAREWELL_RE.match(raw) or _FAREWELL_RE.match(norm):
        return ConversationalIntent.FAREWELL
    if (_HELP_RE.match(raw) or _HELP_RE.match(norm)) and not has_shopping_or_policy_signals:
        return ConversationalIntent.HELP_REQUEST
    if (_GENERAL_OUT_OF_SCOPE_RE.search(raw) or _GENERAL_OUT_OF_SCOPE_RE.search(norm)) and not has_sku_tok:
        return ConversationalIntent.GENERAL_OUT_OF_SCOPE

    # 3. Pending clarification replies ("yes", "no", "okay", "👍", "the first one", variants) -> CONTEXTUAL_FOLLOW_UP
    if previous_state is not None and previous_state.awaiting_clarification:
        if _HELP_RE.match(raw) or _HELP_RE.match(norm):
            return ConversationalIntent.HELP_REQUEST
        if _CLARIFY_YN_EMOJI_RE.match(raw) or _CLARIFY_YN_EMOJI_RE.match(norm) or context_references or has_shopping_or_policy_signals:
            return ConversationalIntent.CONTEXTUAL_FOLLOW_UP

    # 4. Any substantive shopping, policy, attribute, comparison, superlative, or context reference
    if has_shopping_or_policy_signals or context_references:
        if context_references or (previous_state is not None and not _GREETING_FULL_RE.match(raw)):
            # Distinguish brand-new search vs continuation: Context/Prior signals stay CONTEXTUAL_FOLLOW_UP only when relevant
            return (
                ConversationalIntent.CONTEXTUAL_FOLLOW_UP
                if context_references
                else ConversationalIntent.SHOPPING_QUERY
            )
        return ConversationalIntent.SHOPPING_QUERY

    # 5. Standalone conversational / social / meta intents (strict order, zero product retrieval required)
    if _HELP_RE.match(raw) or _HELP_RE.match(norm):
        return ConversationalIntent.HELP_REQUEST
    if _GRATITUDE_FULL_RE.match(raw) or _GRATITUDE_FULL_RE.match(norm):
        return ConversationalIntent.GRATITUDE
    if _APOLOGY_RE.match(raw) or _APOLOGY_RE.match(norm):
        return ConversationalIntent.APOLOGY
    if _SMALL_TALK_RE.match(raw) or _SMALL_TALK_RE.match(norm):
        return ConversationalIntent.SMALL_TALK
    if _GREETING_FULL_RE.match(raw) or _GREETING_FULL_RE.match(norm):
        return ConversationalIntent.GREETING
    if _FEEDBACK_FULL_RE.match(raw) or _FEEDBACK_FULL_RE.match(norm):
        return ConversationalIntent.USER_FEEDBACK
    if _ACK_FULL_RE.match(raw) or _ACK_FULL_RE.match(norm):
        return ConversationalIntent.ACKNOWLEDGEMENT
    if _GENERAL_OUT_OF_SCOPE_RE.search(raw) or _GENERAL_OUT_OF_SCOPE_RE.search(norm):
        return ConversationalIntent.GENERAL_OUT_OF_SCOPE

    return ConversationalIntent.SHOPPING_QUERY


PURE_CONVERSATIONAL_INTENTS: frozenset[ConversationalIntent] = frozenset(
    {
        ConversationalIntent.GREETING,
        ConversationalIntent.FAREWELL,
        ConversationalIntent.GRATITUDE,
        ConversationalIntent.ACKNOWLEDGEMENT,
        ConversationalIntent.SMALL_TALK,
        ConversationalIntent.ASSISTANT_IDENTITY,
        ConversationalIntent.CAPABILITY_QUERY,
        ConversationalIntent.HELP_REQUEST,
        ConversationalIntent.APOLOGY,
        ConversationalIntent.USER_FEEDBACK,
        ConversationalIntent.GENERAL_OUT_OF_SCOPE,
    }
)
