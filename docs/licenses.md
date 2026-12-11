# 模型與授權選擇（2026-12-11）

ThriftOn 要以公開作品參賽，執行時下載的模型權重也必須有清楚、允許商用的授權。這份文件記錄本輪查過哪些衣服分割模型、為什麼都沒採用，以及最後用的是什麼。

## 結論

預設去背引擎是 **rembg 的 `u2net`**（`GARMENT_REMOVER=u2net`），再加上 `backend/app/imaging/integrity.py` 的完整性檢查。本輪沒有找到「權重授權清楚允許商用」的衣服語意分割模型，所以依任務指示退回 u2net。`cloth_seg` 已從預設移除；設定檔若還寫 `GARMENT_REMOVER=cloth_seg`，後端會拒絕啟動並說明原因，不會默默換成別的引擎。

| 元件 | 用途 | 授權 | 來源 |
| --- | --- | --- | --- |
| rembg 2.0.x | 去背推論框架、下載與快取模型 | MIT | <https://github.com/danielgatis/rembg> |
| U²-Net（`u2net.onnx`） | 主體去背，輸出柔邊 alpha | Apache-2.0 | <https://github.com/xuebinqin/U-2-Net> |
| MediaPipe Pose Landmarker | 人物照檢查 | Apache-2.0 | <https://github.com/google-ai-edge/mediapipe> |

`u2net.onnx` 由 rembg 第一次使用時從 rembg 的 GitHub release 下載到 `REMBG_HOME/models/u2net/`，不進 repo。U²-Net 原始專案以 Apache-2.0 釋出程式與預訓練權重；它的訓練資料是 DUTS 顯著物件資料集，本輪沒有另外查證 DUTS 的使用條款，這點在正式商用前仍需要主人確認。

## 查過但沒有採用的衣服分割模型

| 模型 | 權重授權 | 沒採用的原因 |
| --- | --- | --- |
| `u2net_cloth_seg`（rembg 內建，來自 levindabhi/cloth-segmentation） | 程式 MIT；**權重沒有標授權** | 原專案（已封存）沒有說明權重能不能商用；權重用 Kaggle「iMaterialist (Fashion) 2019 at FGVC6」訓練，競賽資料條款通常限制非商業或競賽用途，本輪無法確認 |
| `mattmdjaga/segformer_b2_clothes`（Hugging Face） | 模型卡標 MIT | 底層是 NVIDIA SegFormer（MiT backbone），SegFormer 原始程式與權重採 NVIDIA Source Code License，第 3.3 條只允許非商業的研究或評估用途；微調後的權重仍是衍生作品，模型卡上的 MIT 不能覆蓋上游限制 |
| `sayeed99/segformer-b3-fashion`、`sayeed99/segformer_b3_clothes` | 模型卡標 MIT 或未標 | 同上，SegFormer 衍生，另外訓練資料（ATR、Fashionpedia 等）的商用條款不明 |
| `fashn-ai/fashn-human-parser` | 模型自己的條款 | 同樣以 SegFormer 為基礎，上游 NVIDIA 授權限制非商用 |
| `nvidia/mit-b0` 至 `mit-b5`、`nvidia/segformer-*` | NVIDIA Source Code License | 明文限制非商業用途 |
| BiRefNet | MIT | 授權乾淨，但它是通用主體分割，不是衣服語意模型，換過去對「只切衣服」沒有幫助；訓練資料（DIS5K 等）的條款也沒有寫清楚。本輪沒有評估它在 15 張上的結果 |

所以「找權重授權清楚允許商用的衣服分割模型」這一步的結果是：**找不到**。Hugging Face 上常見的 MIT／Apache-2.0「clothes SegFormer」都卡在上游 SegFormer 的非商用授權，或訓練資料條款不明。

## 換回 u2net 後失去什麼、怎麼補

cloth_seg 的好處是能區分「衣服」和「衣架、窗簾、道具」。u2net 只知道「畫面主體」，所以把關改成只看一張遮罩的形狀與信心（細節見 [pivot-results.md](pivot-results.md#第二輪u2net--完整性檢查不花額度)）：

- **輪廓信心**：u2net 的 alpha 有大量中間值，代表模型分不清衣服和背景，常見於低光、窗簾或床單背景、皺成一團的衣服。
- **衣架橫過衣服**：遮罩中細長的部分落在衣服凸包內。
- **道具**：衣服以外、本身不細長、夠大的物件。

如果之後找到授權乾淨的衣服分割模型，只要實作 `GarmentSegmenter` 協定（`backend/app/imaging/background.py`）就能換上，但要先在 `tests/test_ab_gate.py` 的 15 張和新照片上重新驗證。

## 其他第三方元件

字型、MediaPipe 與套件的授權仍列在 README 的「第三方授權」。此文件不取代各套件自帶的 LICENSE／NOTICE。
