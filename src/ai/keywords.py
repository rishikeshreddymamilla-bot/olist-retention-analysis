"""Transparent keyword rules for Portuguese review comments.

Used three ways:
  1. `--backend keyword` in review_ai.py: runs the whole AI step in seconds with no
     model download (handy for testing the pipeline).
  2. A simple baseline the AI models are compared against in the validation step.
     If the transformer can't beat a regex, that's worth knowing.
  3. Fallback labels for the statistics step if the AI step has not been run.
"""
from __future__ import annotations

import re
import unicodedata


def normalize(text: str) -> str:
    """Lowercase and strip accents, so 'não' matches 'nao' and 'Péssimo' matches 'pessimo'."""
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text.lower()).strip()


# Checked in this order; the first rule that matches wins.
COMPLAINT_RULES: list[tuple[str, list[str]]] = [
    ("damaged_wrong_item", [
        r"quebrad", r"danificad", r"defeito", r"avariad", r"amassad", r"rasgad", r"riscad",
        r"nao funciona", r"parou de funcionar", r"produto errado", r"errad[oa]", r"diferente d",
        r"outro produto", r"cor diferente", r"tamanho errado", r"trocad[oa]", r"falsificad", r"original",
    ]),
    ("missing_item", [
        r"faltou", r"faltando", r"falta (uma|um|o|a|de)", r"incomplet", r"veio (apenas|so|somente)",
        r"recebi (apenas|so|somente)", r"apenas um", r"so (um|uma) ", r"so veio", r"nao veio",
        r"menos itens", r"parte do pedido", r"metade",
    ]),
    ("seller_communication", [
        r"nao respond", r"sem resposta", r"sem retorno", r"nenhum retorno", r"ninguem respond",
        r"atendimento", r"\bsac\b", r"contato", r"e-?mail", r"descaso", r"nao da retorno", r"vendedor nao",
        r"loja nao", r"mensage",
    ]),
    ("late_delivery", [
        r"atras", r"demor", r"prazo", r"nao cheg", r"ainda nao", r"nao receb", r"aguardando",
        r"esperando", r"lent[oa]", r"entrega", r"previsao",
    ]),
]

NEGATIVE_WORDS = [
    r"ruim", r"pessim", r"horrivel", r"terrivel", r"nao recomendo", r"decepcion", r"problema",
    r"nunca mais", r"insatisfeit", r"absurdo", r"lixo", r"enganad", r"golpe", r"arrependid",
    r"nao gostei", r"devolv", r"reembolso", r"cancel",
]
POSITIVE_WORDS = [
    r"otim", r"excelente", r"(?<!nao )recomendo", r"perfeit", r"\bbom\b", r"\bboa\b", r"adorei", r"amei",
    r"(?<!in)satisfeit", r"rapid", r"antes do prazo", r"parabens", r"maravilh", r"top\b", r"show\b",
    r"conforme anunciado", r"tudo certo", r"obrigad",
]


def keyword_label(text: str) -> str:
    """Return one complaint type, or 'other' if no rule matches."""
    t = normalize(text)
    for label, patterns in COMPLAINT_RULES:
        if any(re.search(p, t) for p in patterns):
            return label
    return "other"


def keyword_sentiment(text: str) -> tuple[str, dict[str, float]]:
    """Very rough lexicon sentiment. Returns (label, pseudo-probabilities)."""
    t = normalize(text)
    neg = sum(bool(re.search(p, t)) for p in NEGATIVE_WORDS)
    neg += sum(bool(re.search(p, t)) for _, pats in COMPLAINT_RULES[:3] for p in pats)
    pos = sum(bool(re.search(p, t)) for p in POSITIVE_WORDS)
    if neg > pos:
        return "negative", {"negative": 0.8, "neutral": 0.15, "positive": 0.05}
    if pos > neg:
        return "positive", {"negative": 0.05, "neutral": 0.15, "positive": 0.8}
    return "neutral", {"negative": 0.25, "neutral": 0.5, "positive": 0.25}
