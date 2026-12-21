"""lint の誤検出の回帰テスト(2026-10 の修正)。生成AI以前の人間の文書で多く出ていた誤検出の型を、短い例で固定する。

    uv run --with sudachipy --with sudachidict-core python dev/test_lint_precision.py
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/natural-japanese/scripts"))

from lint import run_lint, run_reading_load  # noqa: E402
from textcore import mask_markdown_structure  # noqa: E402


def cats(text, reading_load=False):
    findings, _ = run_reading_load(text) if reading_load else run_lint(text)
    return [f.category for f in findings]


class MaskTests(unittest.TestCase):
    def test_image_url_html_and_non_japanese_lines_are_masked(self):
        text = "\n".join([
            "![image.png](https://example.com/a.png)",
            "https://example.com/path/to/page",
            "<details><summary>設定の例</summary>",
            "This is an English quotation that is not Japanese prose.",
            "本文は残る。",
        ])
        masked = mask_markdown_structure(text).split("\n")
        self.assertEqual(len(masked), 5)              # 行番号は保つ
        self.assertEqual(masked[0].strip(), "")
        self.assertEqual(masked[1].strip(), "")
        self.assertNotIn("<details>", masked[2])
        self.assertIn("設定の例", masked[2])          # タグの中の日本語は残す
        self.assertEqual(masked[3].strip(), "")
        self.assertEqual(masked[4], "本文は残る。")

    def test_link_text_is_kept(self):
        masked = mask_markdown_structure("詳しくは[公式の説明](https://example.com)を読む。")
        self.assertIn("公式の説明", masked)
        self.assertNotIn("example.com", masked)


class LeadRepetitionTests(unittest.TestCase):
    def test_image_lines_do_not_count_as_sentence_leads(self):
        text = "\n\n".join(f"![image.png](https://example.com/{i}.png)\n手順{i}の画面です。" for i in range(8))
        self.assertNotIn("repeated_sentence_lead", cats(text))

    def test_proper_noun_and_date_leads_are_not_counted(self):
        text = "".join(f"2019年{i}月に会議を開いた。" for i in range(1, 9))
        text += "".join(f"Amazonの機能{i}を使った。" for i in range(8))
        self.assertNotIn("repeated_sentence_lead", cats(text))

    def test_repeated_conjunction_lead_is_one_finding(self):
        text = "".join(f"また、項目{i}を確認した。" for i in range(8))
        self.assertEqual(cats(text).count("repeated_sentence_lead"), 1)


class ForbiddenPhraseTests(unittest.TestCase):
    def test_part_of_a_longer_word_is_not_matched(self):
        self.assertNotIn("forbidden_phrase", cats("クラスターエンドポイントは更新も参照もできる。"))
        self.assertNotIn("forbidden_phrase", cats("日英包括的経済連携協定が発効した。"))

    def test_standalone_phrase_is_matched_every_time(self):
        found = cats("ポイントは二つある。もう一つのポイントは速さだ。")
        self.assertEqual(found.count("forbidden_phrase"), 2)


class KotoGaDekiruTests(unittest.TestCase):
    def test_suru_koto_ga_dekiru_is_reading_load_not_ai_smell(self):
        text = "設定を変更することができる。"
        self.assertNotIn("translationese", cats(text))
        self.assertNotIn("translationese_morph", cats(text))
        self.assertIn("translationese_morph", cats(text, reading_load=True))


class NegationCleftRevealTests(unittest.TestCase):
    def test_negation_then_cleft_reveal_is_matched(self):
        for text in [
            "世帯年収はほとんど変わっていない。増えたのは低金利で銀行が貸せる額だ。",
            "金利は下がっていない。上がったのは保険料だった。",
            "まだ決まっていない。選ぶのは部長だ。",
            "まだ決まっていない。決めるのはみんなだ。",
            "売上は伸びていません。伸びたのは広告費だけです。",
            "売上は伸びていませんでした。増えたのは広告費でした。",
            "売上は伸びていない。増えたのは広告費である。",
        ]:
            self.assertIn("negation_cleft_reveal", cats(text), text)

    def test_similar_but_plain_sentences_are_not_matched(self):
        for text in [
            "この方法しかない。使うのは標準ライブラリだけだ。",
            "時間がない。今から始めるのは難しいです。",
            "事故は少ない。多いのは追突だ。",
            "参加するしかないのです。出るのは私です。",
            "申請するしかありません。申請するのは本人です。",
            "時間がない。今から行くのは危険です。",
            "申請は不要かもしれません。必要なのは本人確認だけです。",
            "まだ分からない。次に多いのは、設定の誤りだ。",
            "それではやりきれない。というのは誰もが経験ずみのことだ。",
            "設定は変えていない。ログを見ると、エラーは起動時に出ている。",
        ]:
            self.assertNotIn("negation_cleft_reveal", cats(text), text)

    def test_pairs_across_a_heading_or_blank_line_are_not_matched(self):
        self.assertNotIn("negation_cleft_reveal", cats("売上は伸びていない。\n\n## 費用\n\n伸びたのは広告費だ。"))
        self.assertNotIn("negation_cleft_reveal", cats("売上は伸びていない。\n\n伸びたのは広告費だ。"))

    def test_finding_carries_both_lines_and_a_hint(self):
        findings, _ = run_lint("売上は伸びていない。\n伸びたのは広告費だ。")
        f = [x for x in findings if x.category == "negation_cleft_reveal"][0]
        self.assertEqual(f.related_lines, [1, 2])
        self.assertIn("伸びたのは広告費", f.excerpt)
        self.assertTrue(f.hint)


class ConditionalPairTests(unittest.TestCase):
    def cats_exp(self, text):
        findings, _ = run_lint(text, experimental=True)
        return [f.category for f in findings]

    def test_two_conditional_openings_are_matched_only_in_experimental(self):
        text = "月に払える額が同じなら、金利が下がった分は土地の値段に乗る。金利が戻れば、その値段で借りた人が取り残される。"
        self.assertIn("conditional_pair", self.cats_exp(text))
        self.assertNotIn("conditional_pair", cats(text))
        self.assertIn("conditional_pair", self.cats_exp("雨が降ったら、試合は中止する。晴れたら、予定どおり行う。"))

    def test_past_events_reports_and_single_conditionals_are_not_matched(self):
        for text in [
            "窓を開けたら、鳥がいた。外に出たら、雨が降っていた。",
            "報道によれば、雪だそうだ。予報によれば、明日も雪だ。",
            "金利が戻れば、借りた人が困る。その前に借り換える人もいる。",
            "雨なら、延期する。\n\n## 費用\n\n必要なら、申請する。",
        ]:
            self.assertNotIn("conditional_pair", self.cats_exp(text), text)


if __name__ == "__main__":
    unittest.main()
