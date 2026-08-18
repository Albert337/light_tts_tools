import ast
import html
import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app.py"
SOURCE = APP.read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def get_function(name, extra=None):
    for node in TREE.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            module = ast.Module(body=[node], type_ignores=[])
            ns = {"re": re, "html": html}
            if extra:
                ns.update(extra)
            exec(compile(module, str(APP), "exec"), ns)
            return ns[name]
    raise KeyError(name)


class TestPureFunctions(unittest.TestCase):
    def test_syntax(self):
        self.assertIsNotNone(TREE)

    def test_clamp(self):
        clamp = get_function("clamp")
        self.assertEqual(clamp(10, -5, 5), 5)
        self.assertEqual(clamp(-10, -5, 5), -5)
        self.assertEqual(clamp(2, -5, 5), 2)

    def test_detect_language(self):
        fn = get_function("detect_primary_language")
        self.assertEqual(fn("你好，这是中文文本。"), "zh")
        self.assertEqual(fn("Hello, this is English."), "en")

    def test_split_sentences(self):
        fn = get_function("split_sentences")
        self.assertEqual(fn("第一句。第二句！第三句？"), ["第一句。", "第二句！", "第三句？"])
        self.assertEqual(fn("Hello world. Next sentence!"), ["Hello world.", "Next sentence!"])

    def test_decode_text_bytes(self):
        fn = get_function("decode_text_bytes")
        text, encoding = fn("你好 UTF-8".encode("utf-8"))
        self.assertEqual(text, "你好 UTF-8")
        self.assertIn(encoding, {"utf-8-sig", "utf-8"})

        gbk_raw = "中文文件".encode("gb18030")
        text, encoding = fn(gbk_raw)
        self.assertEqual(text, "中文文件")
        self.assertIn(encoding, {"gb18030", "gbk"})

    def test_markdown_to_plain_text(self):
        fn = get_function("markdown_to_plain_text")
        source = "# 标题\n\n这是 **重点**，访问 [官网](https://example.com)。\n\n- 第一项\n- 第二项"
        value = fn(source)
        self.assertNotIn("#", value)
        self.assertNotIn("**", value)
        self.assertNotIn("https://", value)
        self.assertIn("标题", value)
        self.assertIn("重点", value)
        self.assertIn("官网", value)
        self.assertIn("第一项", value)

    def test_alignment_by_index(self):
        fn = get_function("align_prefetched_translation")
        cues = [
            {"text": "第一句。", "start": 0, "end": 1},
            {"text": "第二句。", "start": 1, "end": 2},
        ]
        values, ok = fn(["第一句。", "第二句。"], ["First.", "Second."], cues)
        self.assertTrue(ok)
        self.assertEqual(values, ["First.", "Second."])

    def test_parse_pronunciation_rules(self):
        fn = get_function("parse_pronunciation_rules")
        rules = fn("# comment\n六安=陆安\n银行行长=>银行航长")
        self.assertEqual(rules["六安"], "陆安")
        self.assertEqual(rules["银行行长"], "银行航长")
        with self.assertRaises(ValueError):
            fn("错误格式")

    def test_pronunciation_apply_and_restore(self):
        apply_fn = get_function("apply_pronunciation_rules")
        restore_fn = get_function("restore_pronunciation_aliases")
        source = "六安的银行行长来到长安。"
        rules = {"银行行长": "银行航长", "六安": "陆安", "长安": "常安"}
        spoken, applied = apply_fn(source, rules)
        self.assertEqual(spoken, "陆安的银行航长来到常安。")
        self.assertEqual(restore_fn(spoken, applied), source)
        self.assertEqual(sum(int(x["count"]) for x in applied), 3)

    def test_pronunciation_longest_match(self):
        apply_fn = get_function("apply_pronunciation_rules")
        spoken, applied = apply_fn(
            "银行行长",
            {"行长": "航长", "银行行长": "银行航长"},
        )
        self.assertEqual(spoken, "银行航长")
        self.assertEqual(len(applied), 1)
        self.assertEqual(applied[0]["source"], "银行行长")

    def test_translation_batch_markers(self):
        pack = get_function("_pack_translation_segments")
        unpack = get_function(
            "_unpack_translation_segments",
            {"_BATCH_MARKER_RE": re.compile(r"⟦(\d{4})⟧")},
        )
        packed = pack(["第一句。", "第二句。"] )
        self.assertIn("⟦0000⟧", packed)
        self.assertEqual(unpack(packed, 2), ["第一句。", "第二句。"])

    def test_group_segments(self):
        fn = get_function("_group_segments_to_count")
        self.assertEqual(fn(["一。", "二。"], 2), ["一。", "二。"] )
        self.assertEqual(fn(["一。", "二。", "三。", "四。"], 2), ["一。二。", "三。四。"])

    def test_melotts_speed_mapping(self):
        fn = get_function("_melotts_speed")
        self.assertAlmostEqual(fn(0), 1.0)
        self.assertGreater(fn(20), 1.0)
        self.assertLess(fn(-20), 1.0)

    def test_melotts_estimated_boundaries(self):
        fn = get_function("_estimated_boundaries_from_duration")
        cues = fn(["第一句。", "这是更长的第二句话。"], 6.0)
        self.assertEqual(len(cues), 2)
        self.assertAlmostEqual(cues[0]["start"], 0.0)
        self.assertAlmostEqual(cues[-1]["end"], 6.0)
        self.assertLess(cues[0]["end"], cues[1]["end"])

    def test_synthesize_is_async_generator(self):
        node = next(
            n for n in TREE.body
            if isinstance(n, ast.AsyncFunctionDef) and n.name == "synthesize"
        )
        self.assertTrue(any(isinstance(x, ast.Yield) for x in ast.walk(node)))


if __name__ == "__main__":
    unittest.main()
