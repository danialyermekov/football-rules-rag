"""Print remaining misses: question, missing evidence and the ranks of chunks holding it."""

from lab import LANGS, PAGES, pack, positions_of, score
from search import RECORDS


def show(order, corpus, l, budget=2800):
    for r in RECORDS:
        docs = [corpus[l][i] for i in order[r["scenario_id"], l]]
        packed = pack(docs, budget)
        m = score(packed, r)
        if m["cer"]:
            continue
        print(f"\n{r['scenario_id']} n={len(packed)} {r['question']}")
        for info, u, vals in zip(r["required_evidence"], r["gold"], m["units"]):
            for (key, gold), v in zip(u, vals):
                ranks = [
                    (
                        n,
                        round(
                            len(gold & positions_of(d).get(key, set())) / len(gold), 2
                        ),
                    )
                    for n, d in enumerate(docs, 1)
                    if gold & positions_of(d).get(key, set())
                ]
                text = PAGES[key]["text"][min(gold) : max(gold) + 1]
                print(
                    f"   {info['id']} p{key[1]} got={v:.2f} ranks={ranks[:4]} :: {text[:230]}"
                )


if __name__ == "__main__":
    from e33_rerank import first_stage
    from search import build, with_heading_text

    c = build(1000)
    l = LANGS[0]
    show(first_stage(c, l), {l: with_heading_text(c[l])}, l)
