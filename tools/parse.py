#!/usr/bin/env python3
"""解析 CDA LEVEL1 模拟题 PDF -> questions.js"""
import pymupdf, re, json, sys, os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

QSTART = re.compile(r'^(\d{1,3})[、.．]\s*(.*)$')
QSTART_SP = re.compile(r'^(\d{1,3})\s+(\S.*)$')  # "4 表格结构数据..." 缺顿号
ANOM = re.compile(r'^(\d{1,3})、\s*([A-F])\s*、(.*)$')  # "9、A、xxx" PDF 编号错位
OPT = re.compile(r'^([A-F])\s*[、.．]\s*(.*)$')
ANS = re.compile(r'^答案[：:]\s*(.*)$')
EXP = re.compile(r'^解析[：:]\s*(.*)$')


def complete(q):
    return q is not None and q.get("answer") and sorted(q["options"]) == ["A", "B", "C", "D"]


def parse_paper(path, paper_id):
    doc = pymupdf.open(path)
    text = "\n".join(p.get_text() for p in doc)
    lines = text.split("\n")

    questions = []
    cur = None
    mode = "q"
    qtype = "single"
    last_num = 0

    def flush():
        nonlocal cur
        if cur is not None:
            questions.append(cur)
        cur = None

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line == "单选题":
            qtype = "single"; continue
        if line == "多选题":
            qtype = "multi"; continue

        # PDF 编号错位：如 "9、A、企业提供决策支持"，去掉数字前缀当选项处理
        am0 = ANOM.match(line)
        if am0 and not complete(cur):
            line = f"{am0.group(2)}、{am0.group(3)}"

        m = QSTART.match(line)
        if not m:
            m2 = QSTART_SP.match(line)
            # 无顿号的题号行：仅当上一题完整且文本像新题干时才认
            if m2 and complete(cur) and ("？" in m2.group(2) or "（" in m2.group(2)):
                m = m2
        if m:
            num = int(m.group(1))
            rest = m.group(2).strip()
            is_new = cur is None or complete(cur)
            if is_new:
                flush()
                om = OPT.match(rest)
                cur = {"paper": paper_id, "num": num, "type": qtype,
                       "question": "" if om else rest, "options": {},
                       "answer": "", "explanation": ""}
                last_num = num
                if om:
                    cur["options"][om.group(1)] = om.group(2)
                    mode = "opt"
                else:
                    mode = "q"
                continue
            elif not ANOM.match(line):
                # 上一题未完整却出现题号行 -> 当续行处理
                pass

        if cur is None:
            continue

        om = OPT.match(line)
        am = ANS.match(line)
        em = EXP.match(line)
        if am:
            # 兜底：选项字母前缀缺失时（如 SQL 题），用答案前的裸行补齐
            pending = cur.get("_pending", [])
            if len(cur["options"]) < 4 and pending:
                need = 4 - len(cur["options"])
                if len(pending) >= need:
                    tail = pending[-need:]
                    cur["_pending"] = pending[:-need]
                    slots = [c for c in "ABCDEF" if c not in cur["options"]][:len(tail)]
                    for c, t in zip(slots, tail):
                        cur["options"][c] = t
            cur["answer"] = am.group(1).strip(); mode = "ans"
        elif em:
            cur["explanation"] = em.group(1).strip(); mode = "exp"
        elif om and mode in ("q", "opt"):
            cur["options"][om.group(1)] = om.group(2); mode = "opt"
            cur["_pending"] = []
        elif mode == "q":
            cur["question"] += line
            cur.setdefault("_pending", []).append(line)
        elif mode == "opt":
            last = max(cur["options"], key=lambda k: "ABCDEF".index(k))
            cur["options"][last] += line
            cur.setdefault("_pending", []).append(line)
        elif mode == "ans":
            cur["answer"] += line
        elif mode == "exp":
            cur["explanation"] += line
    flush()
    return questions


def validate(questions):
    bad = []
    for q in questions:
        letters = sorted(q["options"].keys())
        problems = []
        if letters != ["A", "B", "C", "D"]:
            problems.append(f"options={letters}")
        if not q["question"]:
            problems.append("no question text")
        if not q["answer"]:
            problems.append("no answer")
        if problems:
            bad.append((q, problems))
    return bad


def main():
    all_q = []
    for pid, fname in [(1, "CDA LEVEL1 模拟题1.pdf"),
                       (2, "CDA LEVEL1 模拟题2.pdf"),
                       (3, "CDA LEVEL1 模拟题3.pdf")]:
        qs = parse_paper(os.path.join(BASE, fname), pid)
        print(f"paper {pid}: {len(qs)} questions", file=sys.stderr)
        all_q.extend(qs)

    bad = validate(all_q)
    print(f"total: {len(all_q)}, invalid: {len(bad)}", file=sys.stderr)
    for q, probs in bad:
        print(f"  paper{q['paper']} #{q['num']} ({q['type']}): {probs}", file=sys.stderr)
        print(f"    Q: {q['question'][:80]}", file=sys.stderr)

    # 手动修复：模拟题1 #123 选项无字母前缀且解析有粘连
    for q in all_q:
        if q["paper"] == 1 and q["num"] == 123:
            q["question"] = ("表t1 中有id，name，salary 三列，如果t1 是一个论坛的发帖信息表，"
                             "id 是发帖人的编号，name 是帖子的标题，salary 是每次发帖论坛奖励的分数。"
                             "（3）显示每个会员发了几个帖子的语句是（）")
            q["options"] = {
                "A": "select id ，count（name）from t1 group by id;",
                "B": "select id ，count（name）from t1 group by id having count（name）>5;",
                "C": "select id ，count（name）from t1 group by id having count（name）>5 order by count（name）;",
                "D": "select id ，count（name）from t1 where id > 100 group by id;",
            }

    # normalize answers to letter lists
    for q in all_q:
        q["answer"] = sorted(set(re.findall(r'[A-F]', q["answer"].upper())))

    out = os.path.join(BASE, "questions.js")
    with open(out, "w", encoding="utf-8") as f:
        f.write("window.QUESTIONS = ")
        json.dump(all_q, f, ensure_ascii=False)
        f.write(";\n")
    print(f"wrote {out} ({os.path.getsize(out)} bytes)", file=sys.stderr)


if __name__ == "__main__":
    main()