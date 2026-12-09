"""A scripted stand-in for Gemini that answers generation, marking and chat requests."""
import itertools
import json
import re

counter = itertools.count(1)


def question(kind: str) -> dict:
    n = next(counter)
    base = {"topic": ["Kinetic energy", "Momentum", "Revenue"][n % 3], "source": 1}
    if kind == "mcq":
        return {**base, "question": f"Item {n}: which expression gives $E = \\frac{{1}}{{2}}mv^2$ for m_1 at {n} m/s?",
                "options": [f"$\\frac{{1}}{{2}} m v^2$ #{n}", "$mv$", "$m^2 v$", "12.5% of $v_0$"], "correct": 0,
                "explanation": "Kinetic energy is $\\sqrt{x}$-free: $0.5 \\times m \\times v^2$."}
    if kind == "numerical":
        return {**base, "question": f"A trolley of mass {n}.5 kg moves at 4 m/s. Find its kinetic energy.",
                "expression": f"0.5 * {n}.5 * 4**2", "unit": "J", "explanation": "1. Use E = 0.5 m v^2.\n2. Substitute."}
    return {**base, "question": f"Item {n}: explain why momentum is conserved in a closed system number {n}.",
            "answer": "No external force acts, so total momentum is constant.", "explanation": "Newton's laws."}


def respond(body: dict) -> dict:
    system, user = body["messages"][0]["content"], body["messages"][-1]["content"]
    if system.startswith("You write exam questions"):
        slots = []
        for slot, count, kind in re.findall(r"slot (\d+): (\d+) (\w+) question", user):
            items = [question(kind) for _ in range(int(count))]
            # Invalid items that the server must reject.
            items.insert(0, {"question": "bad", "options": ["a"], "correct": 9, "expression": "__import__('os')"})
            items.append({**question("numerical"), "expression": "987654 * 3"} if kind == "numerical" else {})
            slots.append({"slot": int(slot), "questions": items})
        content = json.dumps({"slots": slots})
    elif system.startswith("You mark exam answers"):
        content = json.dumps({"marks": [{"id": i["id"], "score": 99 if i["type"] == "numerical" else 3,
                                         "correct": "Named the idea.", "missed": "External forces.", "incorrect": "",
                                         "improve": "State the condition."} for i in json.loads(user)]})
    else:
        content = "Kinetic energy is $E = \\frac{1}{2}mv^2$ [S1]."
    return {"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}]}
