# 虛構測試人物照說明（Gemini Nano Banana 3）

本專案於真實 Clothsy 試穿煙霧測試中使用的虛構人物照，皆由 **Gemini Nano Banana 3**（`gemini-nano-banana-3`）生成的**完全虛構成年人**，未以任何真人為參考，也未使用專案主人的照片。

- 圖片檔僅保存於 repo 外的私人資料夾（標準化為直式 3:4、1200×1600 JPEG、4 MB 以下），**不納入 Git，也不放置於 `docs/`**。
- 原先曾依初版要求生成 1 張純淺灰背景人物照，隨後依主人更新要求改為自然真實場景（淺景深虛化、無人、無文字或 logo）；該張純色背景照已棄用，未送去 Clothsy 試穿，也未保存至測試素材資料夾。
- 改採自然場景後共成功生成 2 張不同性別、體型與場景的虛構成年人全身照；嘗試生成第 3 張時遇到 `gemini-nano-banana-3` 配額上限（`HTTP 429 RESOURCE_EXHAUSTED`，需約 4 小時 57 分鐘重置），依規範不重試。實測時第 1 張人物照即通過 Clothsy 審核並完成兩次試穿。

## 人物 1（實際送測並通過 Clothsy 審核）

- **生成時間**：2026-12-11 06:47:59 UTC（2026-12-11 14:47:59 +08:00）
- **生成模型**：Gemini Nano Banana 3（`gemini-nano-banana-3`）
- **成圖規格**：原圖 864×1152（3:4），轉存為 1200×1600 JPEG（約 277.7 KB）
- **提示詞**：

```text
Generate ONE photorealistic full-body portrait photograph (vertical 3:4 aspect ratio) of a completely fictional adult person (no reference to any real person):
- Subject: Fictional 32-year-old East Asian man, average-slim build, short neat black hair, clean-shaven, calm neutral expression, clearly over 25 years old.
- Framing & pose: Full-body head-to-toe shot with generous margin above the head and clear space below the shoes on the floor. Standing straight facing directly forward toward the camera, feet shoulder-width apart, both arms hanging naturally straight down at his sides slightly away from the torso, hands relaxed and open (not in pockets, not blocking the torso). Single person only.
- Clothing: Fitted plain solid light-gray crewneck short-sleeve cotton t-shirt, fitted dark navy chino long trousers, and plain clean white low-top sneakers. Absolutely NO bag, jacket, coat, hat, glasses, watch, jewelry, text, patterns, or logos.
- Setting & lighting: Bright, minimalist modern living room with light oak wooden floor, clean neutral off-white wall and a softly blurred sofa and houseplant well in the background (uncluttered, natural shallow depth of field / soft bokeh so the person's full silhouette is crisp and clearly separated). Even, soft natural daylight coming from a large off-camera window. Shot on a 50mm f/2.0 lens, natural skin texture, authentic candid-editorial realism.
Aspect ratio: 3:4 portrait.
```

## 人物 2（備用，本次未送測）

- **生成時間**：2026-12-11 06:48:48 UTC（2026-12-11 14:48:48 +08:00）
- **生成模型**：Gemini Nano Banana 3（`gemini-nano-banana-3`）
- **成圖規格**：原圖 864×1152（3:4），轉存為 1200×1600 JPEG（約 398.1 KB）
- **提示詞**：

```text
Generate ONE photorealistic full-body portrait photograph (vertical 3:4 aspect ratio) of a completely fictional adult person (no reference to any real person):
- Subject: Fictional 35-year-old Caucasian woman, medium-curvy build, shoulder-length brown hair neatly tucked behind her shoulders (not covering face or torso), gentle natural expression, clearly over 25 years old.
- Framing & pose: Full-body head-to-toe shot with generous margin above the head and clear space below the shoes on the pathway. Standing straight facing directly forward toward the camera, feet comfortably apart, both arms hanging naturally straight down at her sides slightly away from the torso, hands relaxed and open (not in pockets, not blocking the torso). Single person only.
- Clothing: Fitted plain solid soft-white crewneck short-sleeve cotton t-shirt, fitted dark charcoal straight-leg long trousers, and plain neutral flat shoes. Absolutely NO bag, jacket, cardigan, hat, glasses, scarf, jewelry, text, patterns, or logos.
- Setting & lighting: Clean, quiet urban park walkway with light stone paving; open lawn and green trees far in the background rendered with soft shallow depth of field (creamy bokeh, uncluttered, no signs, no benches blocking her, zero other people). Even, soft diffused natural daylight (bright overcast day, no harsh shadows across face or clothing). Shot on a 50mm f/2.0 lens, natural skin texture, authentic realism.
Aspect ratio: 3:4 portrait.
```

## 人物 3（未生成）

- **嘗試時間**：2026-12-11 06:49:15 UTC（2026-12-11 14:49:15 +08:00）
- **狀態**：因 `gemini-nano-banana-3` 配額上限（`HTTP 429 RESOURCE_EXHAUSTED`，重置時間約 4 小時 57 分鐘）未生成。因人物 1 已通過試穿，本次未再等待重試。
