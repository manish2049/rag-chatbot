import io
import shutil
import unittest

import pymupdf
from fastapi import HTTPException
from PIL import Image

from ingest import CHUNK_SIZE, chunk_blocks, extract
from tests.corpus import REPORT, pdf


def text_of(chunks):
    return "\n".join(c["text"] for c in chunks)


def one_page(draw, **options):
    with pymupdf.open() as document:
        draw(document.new_page())
        return document.tobytes(**options)


class IngestTest(unittest.TestCase):
    def test_ruled_table_keeps_rows_pages_and_signs(self):
        chunks, pages = extract(pdf(REPORT), "report.pdf")
        self.assertEqual(pages, 6)
        table = next(c for c in chunks if "Regional revenue" in c["text"])
        self.assertEqual(table["page"], 2)
        self.assertIn("| Region | FY2024 (USD m) | FY2025 (USD m) | Growth |", table["text"])
        self.assertIn("| South | 123.20 | 118.00 | -4.22% |", table["text"])
        self.assertEqual(text_of(chunks).count("118.00"), 1, "table text must not be extracted twice")

    def test_borderless_table_keeps_each_row_together(self):
        def draw(page):
            for row, cells in enumerate([("Item", "Qty", "Price"), ("Bolt", "12", "0.75"), ("Nut", "40", "0.10")]):
                for column, cell in enumerate(cells):
                    page.insert_text((60 + column * 150, 80 + row * 18), cell)
        text = text_of(extract(one_page(draw), "a.pdf")[0])
        self.assertIn("Bolt | 12 | 0.75", text)
        self.assertIn("Nut | 40 | 0.10", text)

    def test_superscripts_and_subscripts_do_not_merge_into_numbers(self):
        def draw(page):
            def write(x, y, value, size=12):
                page.insert_text((x, y), value, fontsize=size)
                return x + pymupdf.get_text_length(value, fontsize=size)
            end = write(write(50, 80, "Avogadro is 6.022 x 10"), 75, "23", 8)
            write(end, 80, " per mole of H")
            end = write(50, 120, "Water is H")
            end = write(end, 123, "2", 8)
            write(end, 120, "O and x")
        text = text_of(extract(one_page(draw), "a.pdf")[0])
        self.assertIn("10^23", text)
        self.assertNotIn("1023", text)
        self.assertIn("H_2O", text)

    def test_two_column_prose_is_not_interleaved(self):
        def draw(page):
            for row in range(8):
                page.insert_text((40, 80 + row * 14), f"left column sentence number {row} continues right here", fontsize=10)
                page.insert_text((320, 80 + row * 14), f"right column sentence number {row} continues right here", fontsize=10)
        text = text_of(extract(one_page(draw), "a.pdf")[0])
        self.assertLess(text.index("left column sentence number 7"), text.index("right column sentence number 0"))

    def test_large_table_repeats_header_and_never_splits_a_row(self):
        rows = [f"| item-{i} | {i * 1000.25:.2f} |" for i in range(200)]
        blocks = [{"kind": "text", "text": "Table 9: Costs"}, {"kind": "table", "text": "\n".join(["| Item | Cost |", *rows])}]
        chunks = chunk_blocks(blocks, 7)
        self.assertGreater(len(chunks), 2)
        for chunk in chunks[1:]:
            self.assertIn("| Item | Cost |", chunk["text"])
            self.assertIn("Table 9: Costs", chunk["text"])
            self.assertEqual(chunk["page"], 7)
            self.assertLessEqual(len(chunk["text"]), CHUNK_SIZE + 60)
        for row in rows:
            self.assertTrue(any(row in c["text"] for c in chunks), row)

    def test_long_prose_never_cuts_a_number(self):
        numbers = [f"{i}.{i:03d}" for i in range(100, 500)]
        chunks = chunk_blocks([{"kind": "text", "text": " ".join(numbers)}], 1)
        self.assertGreater(len(chunks), 1)
        found = {token for c in chunks for token in c["text"].split()}
        self.assertEqual(found, set(numbers))

    @unittest.skipUnless(shutil.which("tesseract"), "tesseract not installed")
    def test_scanned_page_is_ocred_with_table_rows(self):
        with pymupdf.open() as source:
            page = source.new_page()
            page.insert_text((60, 80), "Scanned laboratory results", fontsize=16)
            for row, cells in enumerate([("Sample", "Mass", "Yield"), ("Alpha", "12.50", "83.4%"), ("Beta", "9.75", "-2.1%")]):
                for column, cell in enumerate(cells):
                    page.insert_text((60 + column * 170, 130 + row * 30), cell, fontsize=14)
            image = page.get_pixmap(dpi=200).tobytes("png")
        scanned = one_page(lambda page: page.insert_image(page.rect, stream=image))
        chunks, _ = extract(scanned, "scan.pdf")
        text = text_of(chunks)
        self.assertIn("Alpha | 12.50 | 83.4%", text)
        self.assertIn("Beta | 9.75 | -2.1%", text)
        jpeg = io.BytesIO()
        Image.open(io.BytesIO(image)).convert("RGB").save(jpeg, "JPEG")
        self.assertIn("83.4%", text_of(extract(jpeg.getvalue(), "photo.jpg")[0]))

    def test_invalid_uploads_are_rejected_clearly(self):
        locked = one_page(lambda p: p.insert_text((50, 50), "secret"), encryption=pymupdf.PDF_ENCRYPT_AES_256,
                          user_pw="x", owner_pw="y")
        for data, message in [(b"%PDF-1.7 broken", "could not read"), (b"hello", "could not read"),
                              (locked, "password"), (one_page(lambda p: None), "no readable text")]:
            with self.subTest(message=message), self.assertRaises(HTTPException) as caught:
                extract(data, "bad.pdf")
            self.assertIn(message, caught.exception.detail)
