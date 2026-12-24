import re


def review(rows):
    flags = []
    for i, r in enumerate(rows):
        en = r["en"].lower()
        z = r["zh"]
        missing = [
            k
            for k, v in {
                "dendrite": "树突",
                "soma": "胞体",
                "neuron": "神经元",
                "gradient": "梯度",
                "threshold": "阈值",
                "learning rate": "学习率",
            }.items()
            if re.search(r"\b" + k + r"s?\b", en) and v not in z
        ]
        if (
            missing
            or not z
            or len(z) < len(en.split()) * 0.65
            or len(en.split()) > 6 * (r["end"] - r["start"]) + 1
        ):
            flags.append(f"{stamp(r['start'])} 核对原文或术语 {' '.join(missing)}  {r['en']} / {z}")
    return flags


def stamp(t):
    s, ms = divmod(round(t * 1000), 1000)
    m, s = divmod(s, 60)
    return f"{m // 60:02}:{m % 60:02}:{s:02},{ms:03}"
