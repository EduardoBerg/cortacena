"""Seleção local (heurística semântica em PT-BR) de trechos de 30–60 s.

Nenhum dado sai do computador. Para análise por LLM seria necessário uma API paga
e autorização explícita para enviar a transcrição (não implementado por padrão).
"""
import re
import numpy as np

MIN_D, MAX_D = 30.0, 60.0
HUMOR_MIN_D, HUMOR_MAX_D = 6.0, 15.0  # cortes de humor: piada curta e direta
CATS = {
    "suspense": r"\b(cuidado|silêncio|escuta|ouviu|segredo|perigo|morte|morrer|matar|sangue|medo|fuja|corre|socorro|desapareceu|mentira|verdade|ninguém|nunca)\b",
    "conflito": r"\b(odeio|raiva|cala|mentiroso|traidor|culpa|idiota|maldito|saia|fora|nunca mais|como ousa|chega|basta|ameaço|vou te)\b",
    "reviravolta": r"\b(na verdade|descobri|era você|então foi|não pode ser|impossível|o tempo todo|finalmente|revelar|surpresa|você sabia)\b",
    "humor": r"\b(haha|kkk|engraçado|piada|ridículo|palhaço|sério|que isso|meu deus|bobo|louco)\b",
    "emoção": r"\b(amo|te amo|saudade|perdão|desculpa|chorar|coração|prometo|obrigad[oa]|sinto muito|adeus)\b",
}


HUMOR_RX = (r"\b(haha+|kkk+|rs+|risos?|piada|engraçad[oa]|ridícul[oa]|palhaç[oa]|sério|que isso|"
            r"meu deus|bobo|bobão|louc[oa]|idiota|burro|gordo|feio|esquisito|estranho|vergonha|"
            r"imagina|tá brincando|brincadeira|fala sério|aff|nossa|caramba|uau|ué|hã|socorro|"
            r"pelado|bêbad[oa]|cerveja|pizza|dinheiro|mãe|pai|vizinho|cachorro)\b")


def laugh_gaps(segments, energy):
    """Lista de (inicio, fim) de pausas entre falas com energia alta (risada/claque/efeito)."""
    if not energy:
        return []
    rms, st = np.array(energy["rms"]), energy["step"]
    base = float(np.percentile(rms, 75)) or 1e-6
    out = []
    for a, b in zip(segments, segments[1:]):
        g0, g1 = a["end"] + 0.1, b["start"] - 0.1
        if g1 - g0 < 0.6:
            continue
        w = rms[int(g0 / st):int(g1 / st) + 1]
        if len(w) and float(np.mean(w)) > 0.7 * base and float(np.mean(w)) > 0.02:
            out.append((g0, g1))
    return out


def _score_humor(segs, laughs):
    text = " ".join(s["text"] for s in segs).lower()
    a, b = segs[0]["start"], segs[-1]["end"]
    dur = b - a
    score, why = 0.0, []
    n = len(re.findall(HUMOR_RX, text))
    if n:
        score += min(n, 6) * 1.2
        why.append(f"vocabulário de piada/reação ({n})")
    inside = [g for g in laughs if a < g[0] < b]
    if inside:
        score += min(len(inside), 5) * 3
        why.append(f"{len(inside)} pausas com risada/claque")
    if any(abs(g[0] - b) < 1.5 for g in laughs):
        score += 3
        why.append("termina na punchline (risada logo após)")
    rate = len(segs) / dur
    if rate > 0.25:
        score += 2
        why.append("troca rápida de falas (ritmo de comédia)")
    q = text.count("?") + text.count("!")
    if q:
        score += min(q, 8) * 0.5
        why.append(f"{q} perguntas/exclamações")
    return score, why


def _score(segs):
    text = " ".join(s["text"] for s in segs).lower()
    dur = segs[-1]["end"] - segs[0]["start"]
    reasons, score = [], 0.0
    for cat, rx in CATS.items():
        n = len(re.findall(rx, text))
        if n:
            score += min(n, 4) * 1.5
            reasons.append(f"{cat} ({n} indícios)")
    ex = text.count("!") + text.count("?")
    if ex:
        score += min(ex, 8) * 0.6
        reasons.append(f"{ex} exclamações/perguntas (tom intenso)")
    wps = len(text.split()) / max(dur, 1)
    if 1.8 <= wps <= 4.5:
        score += 2
        reasons.append("diálogo denso e contínuo")
    if segs[0]["text"].rstrip()[-1:] in ("?", "!"):
        score += 1
    if segs[-1]["text"].rstrip()[-1:] in (".", "!", "?"):
        score += 1
    return score, reasons


def candidates(segments, profile="geral", energy=None):
    laughs = laugh_gaps(segments, energy) if profile == "humor" else []
    lo, hi = (HUMOR_MIN_D, HUMOR_MAX_D) if profile == "humor" else (MIN_D, MAX_D)
    out = []
    n = len(segments)
    for i in range(n):
        for j in range(i, n):
            d = segments[j]["end"] - segments[i]["start"]
            if d > hi:
                break
            if d >= lo:
                if any(segments[k + 1]["start"] - segments[k]["end"] > 3 for k in range(i, j)):
                    continue
                sc, why = (_score_humor(segments[i:j + 1], laughs) if profile == "humor"
                           else _score(segments[i:j + 1]))
                out.append({"start": segments[i]["start"], "end": segments[j]["end"],
                            "score": round(sc, 2), "reasons": why})
    return out


def _overlaps(c, lst):
    return any(c["start"] < k["end"] and c["end"] > k["start"] for k in lst)


def select(segments, min_clips=5, max_clips=10, min_score=3.0, profile="geral", energy=None):
    """Retorna (clips, needs_manual, pool_de_candidatos)."""
    cands = sorted(candidates(segments, profile, energy), key=lambda c: -c["score"])
    chosen = []
    for c in cands:
        if len(chosen) >= max_clips:
            break
        if c["score"] >= min_score and not _overlaps(c, chosen):
            chosen.append(c)
    chosen.sort(key=lambda c: c["start"])
    pool = []
    for c in cands:
        if not _overlaps(c, pool):
            pool.append(c)
        if len(pool) >= 15:
            break
    pool.sort(key=lambda c: c["start"])
    return chosen, len(chosen) < min_clips, pool
