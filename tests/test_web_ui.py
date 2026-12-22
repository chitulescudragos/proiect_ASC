"""End-to-end HTTP API and UI tests for `src/web_ui.py`."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

from src.web_ui import ROOT_DIR, create_server


class TestWebUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = create_server(host="127.0.0.1", port=0, quiet=True)
        cls.port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3.0)

    def _request(
        self,
        method: str,
        path: str,
        body: bytes | dict[str, object] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        url = f"{self.base_url}{path}"
        headers: dict[str, str] = {}
        data: bytes | None = None
        if isinstance(body, dict):
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        elif isinstance(body, bytes):
            data = body
            headers["Content-Type"] = "application/json; charset=utf-8"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, dict(resp.headers.items()), resp.read()
        except urllib.error.HTTPError as err:
            try:
                return err.code, dict(err.headers.items()), err.read()
            finally:
                err.close()

    def _request_json(
        self,
        method: str,
        path: str,
        body: bytes | dict[str, object] | None = None,
    ) -> tuple[int, dict[str, object]]:
        status, headers, raw = self._request(method, path, body)
        ctype = next((v for k, v in headers.items() if k.lower() == "content-type"), "")
        self.assertIn("application/json", ctype)
        return status, json.loads(raw.decode("utf-8"))

    def test_index_page_served_and_offline_self_contained(self) -> None:
        status, headers, raw = self._request("GET", "/")
        self.assertEqual(status, 200)
        ctype = next((v for k, v in headers.items() if k.lower() == "content-type"), "")
        self.assertIn("text/html", ctype)

        html = raw.decode("utf-8")
        self.assertIn("Proiectul 0x00", html)
        self.assertIn("X86C v3", html)
        self.assertIn("Codifică", html)
        self.assertIn("Decodează", html)
        self.assertIn("Explorator 90 Programe", html)
        self.assertIn("Defalcare pe biți", html)
        self.assertIn("--preserve-labels", html)
        self.assertIn("Trimite .x86c la Decoder", html)
        for label in (
            "Opcode-uri .text",
            "Șiruri .rodata",
            "Date & .bss",
            "Constante imediate",
            "Registre",
            "Memorie & stivă",
            "Simboluri & salturi",
            "Antet & flush",
        ):
            self.assertIn(label, html)

        # Must be 100% offline-ready with zero external CDN links
        self.assertNotIn("https://", html)
        self.assertNotIn("http://", html)
        self.assertNotIn("cdn.", html.lower())

    def test_get_samples_lists_90_official_and_16_hidden_sorted(self) -> None:
        status, data = self._request_json("GET", "/api/samples")
        self.assertEqual(status, 200)

        official = data["official"]
        hidden = data["hidden"]
        self.assertIsInstance(official, list)
        self.assertIsInstance(hidden, list)
        self.assertEqual(len(official), 90)
        self.assertEqual(len(hidden), 16)
        self.assertEqual(data["total"], 106)

        official_names = [item["name"] for item in official]
        self.assertEqual(official_names[0], "1.asm")
        self.assertEqual(official_names[1], "2.asm")
        self.assertLess(official_names.index("2.asm"), official_names.index("10.asm"))
        self.assertEqual(official_names[-1], "105.asm")

        hidden_names = [item["name"] for item in hidden]
        self.assertEqual(hidden_names[0], "h01.asm")
        self.assertEqual(hidden_names[-1], "h16.asm")

    def test_get_sample_valid_and_path_traversal_rejected(self) -> None:
        status, data = self._request_json("GET", "/api/sample?path=tests/asm/10.asm")
        self.assertEqual(status, 200)
        self.assertEqual(data["filename"], "10.asm")
        self.assertEqual(data["path"], "tests/asm/10.asm")
        self.assertTrue(isinstance(data["asm_text"], str) and len(data["asm_text"]) > 10)

        status_h, data_h = self._request_json("GET", "/api/sample?path=tests/synthetic_hidden/h01.asm")
        self.assertEqual(status_h, 200)
        self.assertEqual(data_h["filename"], "h01.asm")

        forbidden_paths = [
            "../README.md",
            "tests/asm/../../README.md",
            "tests/asm/../../src/web_ui.py",
            "src/web_ui.py",
            "/etc/passwd",
            "README.md",
            "tests\\asm\\10.asm",
        ]
        for bad in forbidden_paths:
            with self.subTest(bad_path=bad):
                q = urllib.parse.quote(bad, safe="")
                st, err = self._request_json("GET", f"/api/sample?path={q}")
                self.assertIn(st, (400, 403))
                self.assertTrue(err.get("error"))

        st_missing, err_missing = self._request_json("GET", "/api/sample")
        self.assertEqual(st_missing, 400)
        self.assertTrue(err_missing.get("error"))

        st_404, err_404 = self._request_json("GET", "/api/sample?path=tests/asm/nonexistent_9999.asm")
        self.assertEqual(st_404, 404)
        self.assertTrue(err_404.get("error"))

    def test_post_encode_canonical_and_preserve_labels(self) -> None:
        sample_path = ROOT_DIR / "tests" / "asm" / "10.asm"
        asm_text = sample_path.read_text(encoding="utf-8")

        # 1. Canonical X86C v2 mode (default)
        status, data = self._request_json(
            "POST",
            "/api/encode",
            {"filename": "10.asm", "asm_text": asm_text, "preserve_labels": False},
        )
        self.assertEqual(status, 200)
        self.assertIsNone(data["error"])
        self.assertTrue(data["roundtrip_ok"])
        self.assertGreater(data["asm_bytes"], 0)
        self.assertGreater(data["std_text_bytes"], 0)
        self.assertGreaterEqual(data["std_total_bytes"], data["std_text_bytes"])
        self.assertGreater(data["elf_bytes"], 52)
        self.assertGreater(data["x86c_bytes"], 0)
        self.assertGreater(data["instructions"], 0)
        self.assertGreater(data["std_over_x86c"], 0.0)
        self.assertGreater(data["asm_over_x86c"], 0.0)
        self.assertGreater(data["bits_per_insn_std"], 0.0)
        self.assertGreater(data["bits_per_insn_x86c"], 0.0)

        x86c_raw = base64.b64decode(data["x86c_b64"])
        std_bin_raw = base64.b64decode(data["std_bin_b64"])
        elf_raw = base64.b64decode(data["elf_b64"])
        self.assertEqual(len(x86c_raw), data["x86c_bytes"])
        self.assertEqual(len(std_bin_raw), data["std_text_bytes"])
        self.assertTrue(elf_raw.startswith(b"\x7fELF"))
        self.assertIn("Disassembly of section .text:", data["std_hex_listing"])
        self.assertTrue(len(data["x86c_hex_dump"]) > 0)
        self.assertTrue(len(data["decoded_asm"]) > 0)

        # Verify bit_breakdown schema & sum invariants (X86C v3)
        bb = data["bit_breakdown"]
        self.assertIsInstance(bb, dict)
        categories = (
            "text_ops",
            "rodata_strings",
            "data_bss",
            "immediates",
            "registers",
            "memory_stack",
            "symbols_branches",
            "header_flush",
        )
        cat_bits_sum = 0.0
        for cat in categories:
            self.assertIn(cat, bb)
            entry = bb[cat]
            self.assertIn("bits", entry)
            self.assertIn("bytes", entry)
            self.assertIn("pct", entry)
            self.assertGreaterEqual(entry["bits"], 0.0)
            cat_bits_sum += float(entry["bits"])
        self.assertEqual(bb["total_bytes"], data["x86c_bytes"])
        self.assertEqual(bb["total_bits"], data["x86c_bytes"] * 8)
        self.assertAlmostEqual(cat_bits_sum, float(bb["total_bits"]), delta=0.25)
        self.assertIn("v2_bytes", bb)
        self.assertIn("v3_bytes", bb)
        self.assertLessEqual(data["x86c_bytes"], min(bb["v2_bytes"], bb["v3_bytes"]))

        # 2. Label-preserving mode (`preserve_labels=True`)
        custom_asm = (
            ".text\n"
            ".global main\n"
            "main:\n"
            "    jmp my_unique_local_lbl\n"
            "my_unique_local_lbl:\n"
            "    xorl %eax, %eax\n"
            "    ret\n"
        )
        st_p, data_p = self._request_json(
            "POST",
            "/api/encode",
            {"filename": "custom.asm", "asm_text": custom_asm, "preserve_labels": True},
        )
        self.assertEqual(st_p, 200)
        self.assertTrue(data_p["roundtrip_ok"])
        self.assertTrue(data_p["preserve_labels"])
        self.assertTrue(str(data_p["mode_name"]).startswith("preserve-"))
        self.assertIn("my_unique_local_lbl:", data_p["decoded_asm"])
        self.assertIsInstance(data_p["bit_breakdown"], dict)
        self.assertEqual(data_p["bit_breakdown"]["total_bytes"], data_p["x86c_bytes"])

    def test_post_encode_malformed_asm_and_bad_json(self) -> None:
        bad_syntax = ".text\nmain:\n    movl %eax, (%ebx\n"
        st1, err1 = self._request_json(
            "POST",
            "/api/encode",
            {"filename": "broken.asm", "asm_text": bad_syntax},
        )
        self.assertEqual(st1, 400)
        self.assertIn("linia 3", str(err1["error"]))
        self.assertEqual(err1.get("line_no"), 3)

        bad_mnem = ".text\nmain:\n    unknown_op_xyz %eax\n"
        st2, err2 = self._request_json(
            "POST",
            "/api/encode",
            {"filename": "unknown.asm", "asm_text": bad_mnem},
        )
        self.assertEqual(st2, 400)
        self.assertTrue(err2.get("error"))

        st3, err3 = self._request_json("POST", "/api/encode", b"{invalid-json")
        self.assertEqual(st3, 400)
        self.assertTrue(err3.get("error"))

    def test_post_decode_roundtrip_and_invalid_payloads(self) -> None:
        sample_path = ROOT_DIR / "tests" / "asm" / "10.asm"
        orig_asm = sample_path.read_text(encoding="utf-8")

        st_enc, enc_data = self._request_json(
            "POST",
            "/api/encode",
            {"filename": "10.asm", "asm_text": orig_asm},
        )
        self.assertEqual(st_enc, 200)

        # Decode WITH matching original reference -> matches_original=True
        st_dec, dec_data = self._request_json(
            "POST",
            "/api/decode",
            {
                "filename": "10.x86c",
                "x86c_b64": enc_data["x86c_b64"],
                "original_asm_text": orig_asm,
            },
        )
        self.assertEqual(st_dec, 200)
        self.assertIsNone(dec_data["error"])
        self.assertTrue(dec_data["matches_original"])
        self.assertEqual(dec_data["x86c_bytes"], enc_data["x86c_bytes"])
        self.assertEqual(dec_data["mode_name"], enc_data["mode_name"])
        self.assertEqual(dec_data["std_text_bytes"], enc_data["std_text_bytes"])
        self.assertEqual(dec_data["std_total_bytes"], enc_data["std_total_bytes"])
        self.assertTrue(base64.b64decode(dec_data["elf_b64"]).startswith(b"\x7fELF"))
        self.assertIn("Disassembly of section .text:", dec_data["std_hex_listing"])

        # Decode WITHOUT original reference -> matches_original=None
        st_no_ref, dec_no_ref = self._request_json(
            "POST",
            "/api/decode",
            {"filename": "10.x86c", "x86c_b64": enc_data["x86c_b64"]},
        )
        self.assertEqual(st_no_ref, 200)
        self.assertIsNone(dec_no_ref["matches_original"])

        # Decode WITH mismatched original reference -> matches_original=False
        st_diff, dec_diff = self._request_json(
            "POST",
            "/api/decode",
            {
                "filename": "10.x86c",
                "x86c_b64": enc_data["x86c_b64"],
                "original_asm_text": ".text\n.global main\nmain:\n    ret\n",
            },
        )
        self.assertEqual(st_diff, 200)
        self.assertFalse(dec_diff["matches_original"])

        # Invalid X86C header byte (0xC3 is in reserved 0xC0..0xC7, neither range-v2/v3/v4 nor V1/V2/V3 magic)
        bad_hdr_b64 = base64.b64encode(b"\xc3\xde\xad\xbe\xef").decode("ascii")
        st_bad, err_bad = self._request_json(
            "POST",
            "/api/decode",
            {"filename": "corrupt.x86c", "x86c_b64": bad_hdr_b64},
        )
        self.assertEqual(st_bad, 400)
        self.assertTrue(err_bad.get("error"))

        # Invalid Base64
        st_b64, err_b64 = self._request_json(
            "POST",
            "/api/decode",
            {"filename": "bad.x86c", "x86c_b64": "!!!not_valid_base64!!!"},
        )
        self.assertEqual(st_b64, 400)
        self.assertTrue(err_b64.get("error"))

    def test_get_benchmark_returns_all_90_files_and_caches(self) -> None:
        status, data = self._request_json("GET", "/api/benchmark")
        self.assertEqual(status, 200)

        summary = data["summary"]
        files = data["files"]
        self.assertEqual(summary["total_files"], 90)
        self.assertEqual(len(files), 90)
        self.assertTrue(summary["all_roundtrip_ok"])
        self.assertGreater(summary["total_std_bytes"], summary["total_x86c_bytes"])
        self.assertGreater(summary["std_over_x86c"], 2.0)

        # Second call should hit cache and be near-instant
        t0 = time.monotonic()
        status2, data2 = self._request_json("GET", "/api/benchmark")
        elapsed = time.monotonic() - t0
        self.assertEqual(status2, 200)
        self.assertEqual(data2["summary"], summary)
        self.assertLess(elapsed, 0.5)

    def test_unknown_routes_return_404(self) -> None:
        st_g, err_g = self._request_json("GET", "/api/unknown-route")
        self.assertEqual(st_g, 404)
        self.assertTrue(err_g.get("error"))

        st_p, err_p = self._request_json("POST", "/api/unknown-route", {})
        self.assertEqual(st_p, 404)
        self.assertTrue(err_p.get("error"))


if __name__ == "__main__":
    unittest.main()
