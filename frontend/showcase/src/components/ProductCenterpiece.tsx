import { memo } from "react";
import { ArrowUpRight } from "lucide-react";
import { ContentDict, Lang } from "../data/content";

interface ProductCenterpieceProps {
  t: ContentDict;
  activePreviewLang: Lang;
  onChangePreviewLang: (lang: Lang) => void;
}

export const ProductCenterpiece = memo(function ProductCenterpiece({
  t,
  activePreviewLang,
  onChangePreviewLang,
}: ProductCenterpieceProps) {
  return (
    <div
      id="product-expand-frame"
      className="relative overflow-hidden rounded-[22px] border border-[#111111]/14 bg-[#EAE8E1] shadow-[0_28px_80px_rgba(17,17,17,0.08)] will-change-[clip-path,transform]"
    >
      {/* Window Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#111111]/10 bg-[#F5F4F0] px-6 py-4">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1.5" aria-hidden="true">
            <span className="h-2.5 w-2.5 rounded-full bg-[#111111]/20" />
            <span className="h-2.5 w-2.5 rounded-full bg-[#111111]/20" />
            <span className="h-2.5 w-2.5 rounded-full bg-[#007A4D]" />
          </div>
          <span className="font-mono-hud text-xs font-semibold text-[#111111]">
            {t.preview.docTitle}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div
            className="flex items-center rounded-full border border-[#111111]/15 bg-[#EAE8E1] p-0.5"
            role="group"
            aria-label="Preview model language"
          >
            <button
              type="button"
              aria-pressed={activePreviewLang === "vi"}
              onClick={() => onChangePreviewLang("vi")}
              className={`font-mono-hud px-2.5 py-1 text-[10px] font-semibold rounded-full transition-colors cursor-pointer ${
                activePreviewLang === "vi"
                  ? "bg-[#111111] text-[#F5F4F0]"
                  : "text-[#666660] hover:text-[#111111]"
              }`}
            >
              PHOBERT V2 (VI)
            </button>
            <button
              type="button"
              aria-pressed={activePreviewLang === "en"}
              onClick={() => onChangePreviewLang("en")}
              className={`font-mono-hud px-2.5 py-1 text-[10px] font-semibold rounded-full transition-colors cursor-pointer ${
                activePreviewLang === "en"
                  ? "bg-[#111111] text-[#F5F4F0]"
                  : "text-[#666660] hover:text-[#111111]"
              }`}
            >
              ENSEMBLE 3 PLMS (EN)
            </button>
          </div>

          <a
            href={`/workspace?lang=${activePreviewLang}`}
            className="font-mono-hud inline-flex items-center gap-1 rounded-full bg-[#111111] px-3 py-1 text-[10px] font-semibold uppercase tracking-wider text-[#F5F4F0] hover:bg-[#007A4D] transition-colors"
          >
            <span>{t.preview.testLive}</span>
            <ArrowUpRight className="h-3 w-3" />
          </a>
        </div>
      </div>

      {/* XAI Product Body */}
      <div className="grid gap-8 p-6 md:grid-cols-12 md:p-10">
        <div className="md:col-span-4 flex flex-col justify-between border-b border-[#111111]/10 pb-6 md:border-b-0 md:border-r md:pb-0 md:pr-8">
          <div>
            <p className="font-mono-hud text-[11px] uppercase tracking-[0.14em] text-[#666660]">
              {t.preview.verdictLabel}
            </p>
            <p className="mt-3 text-2xl font-extrabold tracking-tight text-[#D92D20]">
              {t.preview.verdictValue}
            </p>
            <p className="font-mono-hud mt-3 inline-block rounded-md border border-[#111111]/12 bg-[#F5F4F0] px-2.5 py-1 text-[10px] text-[#666660]">
              {t.preview.routeBadge}
            </p>
          </div>

          <div className="mt-8 space-y-3">
            <div className="flex justify-between font-mono-hud text-xs">
              <span className="text-[#007A4D] font-semibold">
                {t.preview.humanProb}
              </span>
              <span className="text-[#D92D20] font-semibold">
                {t.preview.aiProb}
              </span>
            </div>
            <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-[#111111]/10">
              <div className="h-full bg-[#007A4D]" style={{ width: "15.4%" }} />
              <div className="h-full bg-[#D92D20]" style={{ width: "84.6%" }} />
            </div>
          </div>
        </div>

        <div className="md:col-span-8 space-y-4">
          {t.preview.sentences.map((s, idx) => (
            <div
              key={idx}
              className={`rounded-xl border p-4 transition-colors ${
                s.type === "human"
                  ? "border-[#007A4D]/25 bg-[#007A4D]/[0.06]"
                  : "border-[#D92D20]/25 bg-[#D92D20]/[0.06]"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                <span
                  className={`font-mono-hud text-[11px] font-semibold uppercase tracking-wider ${
                    s.type === "human" ? "text-[#007A4D]" : "text-[#D92D20]"
                  }`}
                >
                  {s.score}
                </span>
                <span className="font-mono-hud text-[11px] text-[#666660]">
                  {s.note}
                </span>
              </div>
              <p className="text-sm md:text-base leading-relaxed text-[#111111]">
                {s.text}
              </p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
});
