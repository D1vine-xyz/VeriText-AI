"""Kiểm thử CPU cho việc ghép dữ liệu tiếng Việt v4.3."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
import unicodedata

import pandas as pd

if __package__:
    from . import merge_vi_v43_dataset as merge
else:
    import merge_vi_v43_dataset as merge


def paragraph(prefix):
    return " ".join(f"{prefix}{i}" for i in range(25))


def original(name, label=0, source="UIT"):
    return dict(text=paragraph(name), label=label, genre="Sach_TriThuc", source=source)


def rewrite(origin, name, family="falcon3"):
    return dict(
        text=paragraph(name), label=1, genre=origin["genre"], source=f"cf_{family}_formal",
        aug_type="paired_human_rewrite", orig_sha256=merge.sha256_norm(origin["text"]),
        orig_source=origin["source"],
    )


def checkpoint(split, origin, name):
    return dict(
        split=split, orig_text=origin["text"], genre=origin["genre"], orig_source=origin["source"],
        style_idx=0, style_name="formal", gen_text=paragraph(name), valid="True", reason="ok",
    )


class MergeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        hold = self.root / "unseen_holdout"
        hold.mkdir()
        self.test = original("kiểm_định")
        self.test_csv = self.root / "test.csv"
        pd.DataFrame([self.test]).to_csv(self.test_csv, index=False)
        for family in ("qwen25", "phi35"):
            pd.DataFrame([dict(orig_text=self.test["text"], rewritten_text=paragraph(family))]).to_csv(
                hold / f"vi_test_holdout_{family}.csv", index=False
            )

        self.gemma = self.root / "ckpt_gemma3_4b.csv"
        self.base = {}
        self.human = {}
        self.extra = {}
        for split in ("train", "val"):
            human = self.human[split] = original(f"gốc_{split}")
            ai = original(f"AI_{split}", 1, "Seen")
            blocked = original(f"Sailor_{split}", 1, "Lit-AI (Sailor2-8B)")
            sources = [human, ai, blocked]
            cf = [rewrite(human, f"đối_chứng_{split}")]
            if split == "train":
                near = original("cận_test")
                near["text"] = self.test["text"] + " cuối dòng"
                sources.append(near)
                cf += [
                    rewrite(near, "phái_sinh_phải_loại"),
                    dict(rewrite(human, "trùng"), text=human["text"].upper().replace(" ", "   ")),
                    dict(rewrite(human, "test"), text=paragraph("phi35")),
                    dict(rewrite(human, "trùng_val"), text=paragraph("đối_chứng_val")),
                    dict(rewrite(blocked, "nguồn_cấm"), aug_type="paraphrase_ai"),
                ]
            pd.DataFrame(sources).to_csv(self.root / f"vietnamese_v3_{split}.csv", index=False)
            self.base[split] = self.root / f"base_{split}.csv"
            # Ghi bản viết lại trước để kiểm tra ưu tiên giữ bản gốc.
            pd.DataFrame(cf + [dict(r, aug_type="original") for r in sources]).to_csv(
                self.base[split], index=False
            )
            self.extra[split] = self.gemma

        pd.DataFrame([
            checkpoint("train", self.human["train"], "gemma_train"),
            checkpoint("val", self.human["val"], "gemma_val"),
            dict(checkpoint("val", self.human["val"], "rỗng"), gen_text="", valid="False"),
        ]).to_csv(self.gemma, index=False)

    def execute(self):
        argv = [
            "--base_train", self.base["train"], "--base_val", self.base["val"],
            "--extra_trains", self.extra["train"], "--extra_vals", self.extra["val"],
            "--test_csv", self.test_csv, "--out_summary", self.root / "summary.json",
            "--out_train", self.root / "out_train.csv", "--out_val", self.root / "out_val.csv",
            "--anchor_train_csv", self.root / "anchor_train.csv",
            "--anchor_val_csv", self.root / "anchor_val.csv",
        ]
        with redirect_stdout(io.StringIO()):
            merge.main(list(map(str, argv)))
        return json.loads((self.root / "summary.json").read_text(encoding="utf-8"))

    def test_lineage_near_duplicates_and_holdout_rewrites(self):
        report = self.execute()
        self.assertEqual(report["train_rows"], 4)
        self.assertEqual(report["val_rows"], 4)
        self.assertEqual(report["train_val_origin_overlap"], 0)
        self.assertEqual(report["train_val_sha256_overlap"], 0)
        self.assertEqual(report["test_sha256_overlap"], 0)
        self.assertEqual(report["train_audit"]["dropped"], {
            "forbidden_metadata": 2, "near_overlap": 1, "excluded_origin": 1,
            "duplicate": 1, "exact_overlap": 2,
        })
        for split in ("train", "val"):
            anchor = pd.read_csv(self.root / f"anchor_{split}.csv")
            out = pd.read_csv(self.root / f"out_{split}.csv")
            self.assertEqual(len(anchor), 2)
            self.assertEqual(set(anchor.text.map(merge.sha256_norm)), set(out.orig_sha256))
            self.assertTrue(out.word_count.eq(25).all())
            self.assertFalse(out.source.str.contains("Sailor").any())
            self.assertIn(paragraph(f"gemma_{split}"), out.text.tolist())
            if split == "val":
                self.assertTrue(out.sample_weight.eq(1.0).all())

    def test_csv_with_hash_and_legacy_llama_sidecar(self):
        ckpt = []
        for split in ("train", "val"):
            origin = self.human[split]
            rec = checkpoint(split, origin, f"llama_{split}")
            ckpt.append(rec)
            self.extra[split] = self.root / f"vi_v43_llama31_8b_{split}.csv"
            row = rewrite(origin, "unused", "llama31_8b")
            row.update(
                aug_type="human_to_ai_rewrite_fluent8b", text=rec["gen_text"],
                aug_model=merge.NEW_MODELS["llama31_8b"],
            )
            if split == "train":
                del row["orig_sha256"]
                # Một retry chưa ghi vào checkpoint không có nguồn xác minh được.
                extra = [row, dict(row, text=paragraph("retry"))]
            else:
                extra = [row]
            pd.DataFrame(extra).to_csv(self.extra[split], index=False)
        pd.DataFrame(ckpt).to_csv(self.root / "ckpt_llama31_8b.csv", index=False)
        summary = self.execute()
        self.assertEqual(summary["train_families"]["llama31_8b"], 1)
        self.assertEqual(summary["train_audit"]["dropped"]["unverified_origin"], 1)
        self.assertEqual(summary["val_families"]["llama31_8b"], 1)

    def test_preamble_cleanup_follows_raw_checkpoint_match_and_precedes_dedup(self):
        origin = self.human["train"]
        records, extras = [], []
        for content in (paragraph("giữ"), origin["text"], paragraph("qwen25"), "quá ngắn"):
            raw = "Đoạn văn đã được viết lại:\n\n" + content
            records.append(dict(checkpoint("train", origin, "unused"), gen_text=raw))
            row = rewrite(origin, "unused", "gemma3_4b")
            del row["orig_sha256"]
            extras.append(dict(row, text=raw))
        records.append(checkpoint("val", self.human["val"], "gemma_val"))
        pd.DataFrame(records).to_csv(self.gemma, index=False)
        self.extra["train"] = self.root / "vi_v43_gemma3_4b_train.csv"
        pd.DataFrame(extras).to_csv(self.extra["train"], index=False)
        # Chỉ áp dụng bộ lọc lời dẫn với bản viết lại mới của v4.3.
        base = pd.read_csv(self.base["train"], keep_default_na=False)
        old = "Bản viết lại: " + paragraph("cũ")
        base.loc[0, "text"] = old
        base.to_csv(self.base["train"], index=False)
        report = self.execute()
        train = pd.read_csv(self.root / "out_train.csv")
        self.assertIn(old, train.text.tolist())
        gemma = train[train.source.str.startswith("cf_gemma3_4b_")]
        self.assertEqual(gemma.text.tolist(), [paragraph("giữ")])
        self.assertEqual(gemma.word_count.tolist(), [25])
        self.assertEqual(report["train_audit"]["cleaned_preambles"], 4)
        self.assertEqual(report["train_audit"]["dropped"]["invalid_text"], 1)
        self.assertEqual(report["train_audit"]["dropped"]["duplicate"], 2)
        self.assertEqual(report["train_audit"]["dropped"]["exact_overlap"], 3)

    def test_only_explicit_editorial_headings_are_removed(self):
        for marker in (
            "**Đoạn văn đã được viết lại:**\n\n",
            "Dưới đây là phiên bản được diễn đạt lại theo phong cách học thuật: ",
            "## Văn bản sau khi chỉnh sửa\n",
            "Bản viết lại: Rewritten paragraph: ",
            unicodedata.normalize("NFD", "ĐOẠN VĂN VIẾT LẠI： "),
        ):
            with self.subTest(marker=marker):
                self.assertEqual(merge.clean_rewrite_preamble(marker + "Nội dung."), "Nội dung.")
        for text in (
            "Nội dung đi kèm theo Nghị định này là Quy chế khu đô thị mới.",
            "Đoạn văn đã được viết lại nhiều lần kể từ năm 1980.",
            "Tác giả ghi ‘Đoạn văn đã được viết lại:’ vào lề trang.",
        ):
            self.assertEqual(merge.clean_rewrite_preamble(text), text)

    def test_wrong_split_and_fake_origin_fail_before_writes(self):
        for origin in [self.human["val"], self.test, original("ngoài")]:
            with self.subTest(origin=origin["source"]):
                self.extra["train"] = self.root / "train.csv"
                pd.DataFrame([rewrite(origin, "chéo", "gemma3_4b")]).to_csv(self.extra["train"], index=False)
                with self.assertRaisesRegex(ValueError, "Nguồn sai"):
                    self.execute()
                self.assertFalse((self.root / "out_val.csv").exists())

    def test_checks_every_metadata_field_before_projection(self):
        for field, value in [
            ("aug_model", "Qwen/Qwen3"), ("generator", "cf_Phi35_rewrite"),
            ("orig_source", "x|Lit-AI (Sailor2-8B)"), ("llm_model", "microsoft/Phi-4-mini"),
        ]:
            with self.subTest(field=field):
                row = rewrite(self.human["val"], "bị_cấm", "gemma3_4b")
                row[field] = value
                self.extra["val"] = self.root / "extra.csv"
                pd.DataFrame([row]).to_csv(self.extra["val"], index=False)
                with self.assertRaisesRegex(ValueError, "ANTI-LEAKAGE"):
                    self.execute()

    def test_inconsistent_hash_or_model_fails(self):
        row = rewrite(self.human["val"], "trùng", "gemma3_4b")
        self.extra["val"] = self.root / "extra.csv"
        for change in [dict(orig_text=paragraph("khác")), dict(aug_model="unknown")]:
            pd.DataFrame([dict(row, **change)]).to_csv(self.extra["val"], index=False)
            with self.assertRaises(ValueError):
                self.execute()

    def test_missing_files_and_incomplete_holdout_fail(self):
        self.extra["train"] = self.root / "missing.csv"
        with self.assertRaises(FileNotFoundError):
            self.execute()
        self.extra["train"] = self.gemma
        pd.DataFrame([dict(orig_text="không khớp", rewritten_text="bản viết lại")]).to_csv(
            self.root / "unseen_holdout" / "vi_test_holdout_phi35.csv", index=False
        )
        with self.assertRaisesRegex(ValueError, "bao phủ"):
            self.execute()

    def test_previous_outputs_are_never_overwritten(self):
        path = self.root / "anchor_val.csv"
        path.write_text("keep", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            self.execute()
        self.assertEqual(path.read_text(encoding="utf-8"), "keep")
        self.assertFalse((self.root / "out_train.csv").exists())

    def test_group_weights_and_generator_prefix(self):
        self.assertEqual(merge.tag_ai_family(
            "cf_llama32_paraphrase|Lit-AI (Gemma-3-12B)", "paraphrase_ai", 1
        ), "llama32")
        rows = []
        for source, label, aug_type in [
            ("human", 0, "original_paired_human"), ("seen", 1, "original"),
            ("cf_gemma2_demo", 1, "paired_human_rewrite"),
            ("cf_gemma2_9b_demo", 1, "paired_human_rewrite"),
            ("cf_falcon3_demo", 1, "paired_human_rewrite"),
        ]:
            for genre in ["Sach_TriThuc", "TruyenNgan"]:
                rows.append(dict(source=source, genre=genre, label=label, aug_type=aug_type))
        df = merge.assign_v43_weights(pd.DataFrame(rows))
        for _, group in df.groupby("source"):
            hard, standard = group.sample_weight
            self.assertAlmostEqual(hard / standard, 1.45)
        by_family = df.sample_weight.groupby(merge.family_tags(df)).sum()
        self.assertAlmostEqual(by_family.sum(), 2 * by_family.human)
        self.assertAlmostEqual(by_family.seen_ai, 0.25 * by_family.human)
        self.assertAlmostEqual(by_family.gemma2 + by_family.gemma2_9b, 0.47 * by_family.human)
        self.assertAlmostEqual(by_family.gemma2_9b, 1.6 * by_family.gemma2)
        self.assertAlmostEqual(by_family.falcon3, 0.28 * by_family.human)
        with self.assertRaises(ValueError):
            merge.assign_v43_weights(df.iloc[:-2])


if __name__ == "__main__":
    unittest.main()
