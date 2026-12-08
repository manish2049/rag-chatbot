"""Small two-file study corpus with tables, decimals, formulas and look-alike distractors."""
import pymupdf


def pdf(pages) -> bytes:
    """Each page is a list of paragraphs; a list of lists is drawn as a ruled table."""
    with pymupdf.open() as document:
        for blocks in pages:
            page, y = document.new_page(), 50
            for block in blocks:
                if isinstance(block, str):
                    page.insert_textbox(pymupdf.Rect(50, y, 545, y + 90), block, fontsize=11)
                    y += 70
                else:
                    width = 480 / len(block[0])
                    for row in block:
                        for column, cell in enumerate(row):
                            box = pymupdf.Rect(50 + column * width, y, 50 + (column + 1) * width, y + 22)
                            page.draw_rect(box)
                            page.insert_text((box.x0 + 4, box.y0 + 15), cell, fontsize=10)
                        y += 22
                    y += 20
        return document.tobytes()


REPORT = [
    ["Company overview. Zephyr Foods sells packaged snacks across four regions and employs 1,240 people."],
    ["Table 2: Regional revenue",
     [["Region", "FY2024 (USD m)", "FY2025 (USD m)", "Growth"],
      ["North", "205.40", "230.50", "12.22%"],
      ["South", "123.20", "118.00", "-4.22%"],
      ["East", "88.75", "97.10", "9.41%"]]],
    ["Gross margin is defined as revenue minus cost of goods sold, divided by revenue.",
     "In FY2025 the cost of goods sold was USD 267.36 million."],
    ["Risk review. Supplier concentration remains the main concern. Error code ZX-4471 marks a failed "
     "cold-chain shipment."],
    ["Outlook. Management expects steady demand and will keep investing in logistics."],
    ["Dividends. The board declared a dividend of USD 0.35 per share, payable in June."],
]

PHYSICS = [
    ["Kinetic energy is the energy of motion, given by E = 0.5 * m * v^2 where m is mass and v is speed."],
    ["The Avogadro constant is 6.02214076 x 10^23 per mole."],
    ["A trolley of mass 4.5 kg moves at 3.2 m/s along a frictionless track."],
    ["Momentum is the product of mass and velocity and is conserved in closed systems."],
    ["Photosynthesis converts light energy into chemical energy stored in glucose."],
    ["The boiling point of liquid nitrogen is -195.8 degrees Celsius at standard pressure."],
]

# (category, question, file, page that holds the answer, value that must reach the model)
QUESTIONS = [
    ("simple fact", "How many people does Zephyr Foods employ?", "report.pdf", 1, "1,240"),
    ("semantic", "What is the biggest worry for the business?", "report.pdf", 4, "Supplier concentration"),
    ("exact keyword", "What does ZX-4471 mean?", "report.pdf", 4, "cold-chain"),
    ("numerical", "What is the boiling point of liquid nitrogen?", "physics.pdf", 6, "-195.8"),
    ("calculation", "Calculate the kinetic energy of the trolley.", "physics.pdf", 3, "4.5 kg"),
    ("table", "What was South region revenue in FY2025?", "report.pdf", 2, "| South | 123.20 | 118.00 | -4.22% |"),
    ("percent/decimal", "Which region had growth of 9.41%?", "report.pdf", 2, "| East | 88.75 | 97.10 | 9.41% |"),
    ("definition", "Define gross margin", "report.pdf", 3, "revenue minus cost of goods sold"),
    ("formula", "What is the formula for kinetic energy?", "physics.pdf", 1, "0.5 * m * v^2"),
]
