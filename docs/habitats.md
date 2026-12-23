# 六物種的多步訓練與驗收

[資料清單](benchmarks/v081/manifest.json)來自 Minecraft Java 26.4 的七個本機隔離世界，使用 v0.7.15 與既有模型 1797769274401。每個世界各有一名村民、一頭牛、一隻狼、一隻殭屍、一隻史萊姆與一隻蝙蝠。每個物種在同一世界沿用同一 UUID，不同世界不共用身分。TEST 模式只接管標記的 NPC，無玩家、無轉生、無背景推論。每場 320 刻，分八段檢查遊戲時間。未錄入原版技能期間的動作。

| 用途 | 世界種子 | 場次 | JEP2 筆數 |
|---|---|---:|---:|
| 訓練 | 38101–38103 | 39 | 13,683 |
| 選擇訓練輪次 | 38104–38105 | 26 | 9,092 |
| 凍結候選後評估 | 38106–38107 | 26 | 9,117 |
| 保留 | 38108 | 0 | 0 |

每個世界的第一場直接在自然生成的地表放置六個個體。之後在高空分隔的石室測三種配置，分別為平地、牆與階梯、溪流與木橋。每種配置重建四次，同一世界同一地形的朝向與初始位置固定，飢餓和環境刺激按試驗目的設定。野外同場可能互相影響，受控房間用來分離變數。

| 場景 | 場次 | 筆數 | 標有受傷的轉移 | 介入 |
|---|---:|---:|---:|---|
| 自然地表 wild | 7 | 2,152 | 5 | 起始需求歸零，停用自然生成及隨機刻 |
| 探索 explore | 21 | 6,928 | 0 | 無食物或傷害介入 |
| 飢餓 food | 21 | 7,592 | 0 | 飢餓 85%，四種食物方塊，狼與殭屍房間另有未接管的靜止獵物 |
| 接觸 hazard | 21 | 7,306 | 227 | 第 40 刻換入岩漿方塊，第 80 刻移除，由原版判定接觸 |
| 人工傷害 pulse | 21 | 7,914 | 871 | 每 40 刻施加 0.1 傷害，共 7 次 |

每筆標籤只表示該次轉移血量減少或受傷訊號增加，不能把重疊的多步視窗當作獨立受傷事件。飢餓場次提供觀察與動作樣本，獵物未接管，不能用來證明捕食成功。野外仍有實驗限制，不能推估長期自然存活率。

### 錄製中斷

38107 首次野外錄製結束時缺少狼，原始檔有六種來源，狼有 45 筆，含兩筆受傷。該次未讀取死亡計數，原因無法確認。[中斷紀錄](benchmarks/v081/wild-interrupted.json)保留 292 筆的統計、記錄檔與日誌雜湊，整次排除。重跑相同種子時六種個體均存活，死亡計數為零。沒有用保留世界替換這次試驗。

前六個世界使用中斷紀錄所列的採集程式。此後只新增結束時的轉生統計查詢與核對，未更改出生、介入、刻數或切分。清單的 collector 為匯出驗證時版本。只在每個新世界第一場野外容許已計數的死亡，必須仍有六種來源，其他場次一律核對六名個體的身分、狀態與人數。清單僅包含統計與雜湊，原始 JEP2 和候選模型留在本機。

## 怎麼判斷模型是否改善

[訓練程式](../training/multistep.py)從同一份共享權重開始，使用紀錄中的動作連續推演 1、3、5 步。只在同物種、同世界、同場次內建立視窗，相鄰觀察須逐位相符。每步沿用上次預測的隱向量。每個視窗以最後一步的受傷與前方距離為目標，沒有把未來觀察輸入預測器。另用同一批資料訓練原本的單步流程，作為比較。兩種流程的讀出層訓練方式也不同，差異不能全部歸因於推演長度。

只用驗證世界選擇訓練輪次。先檢查隱向量品質，再把三個步數等權平均，取兩倍受傷 Brier 分數加正規化前方距離絕對誤差最小者。輸出 NAN2 並重新載入後才對測試資料計算預測成績。Java 逐筆核對隱向量、風險與前方距離，最大絕對誤差須在 0.0001 內。

[完整結果](benchmarks/v081/training.json)分開列出驗證與測試。每組都要至少 5 筆受傷和 5 筆未受傷，Brier 與前方距離平均絕對誤差都須不高於現行模型，且優於訓練集常數預測。每個切分的主要評估共 72 組，含 54 組受控地形（每種地形彙合四個條件）與 18 組自然地表。另列無傷害介入、接觸及人工傷害的細項，不能重複加總。自然地表的判定獨立，人工傷害無法補足其缺少的證據。行為、成本和回復結果見[實測紀錄](../RESULTS.md)。

## 哪些結果仍需改善

多步候選選到第 13 輪，單步對照選到第 45 輪。驗證與測試都通過隱向量檢查，各有 51/54 組受控地形合格。測試的 54 組距離誤差都優於單步對照，風險有 49 組優於單步對照。訓練與測試雖按世界分開，仍有 729 筆測試起始觀察與訓練集相同，含 528 筆完整相同的轉移。比例按逐位相同計算，忽略世界與物種。固定房間會重複出現相同輸入，應另看自然地表。

兩個切分未通過的受控地形都集中在村民過溪。驗證時第 1 步的風險輸給常數，第 3、5 步的距離誤差高於舊模型。測試時三個步數的兩項誤差都優於舊模型，但風險仍輸給常數。

| 村民溪流測試 | 視窗 | 受傷 | 現行 Brier | 候選 Brier | 常數 Brier | 現行 → 候選距離誤差（格） |
|---|---:|---:|---:|---:|---:|---:|
| 1 步 | 428 | 15 | 0.03503 | 0.03461 | 0.03382 | 2.401 → 2.188 |
| 3 步 | 392 | 15 | 0.03826 | 0.03742 | 0.03682 | 2.978 → 2.655 |
| 5 步 | 360 | 15 | 0.04166 | 0.04053 | 0.03998 | 3.166 → 2.980 |

這 15 筆中有 14 筆來自人工定時傷害，岩漿方塊接觸只有 1 筆。單看接觸場次，六物種的測試合計僅 21/54 組有足夠事件，這 21 組通過。其餘 33 組證據不足。自然地表驗證沒有受傷，測試只有 3 筆，兩個切分各 18 組都不足。自然地表測試有 11 組風險誤差和 1 組距離誤差高於舊模型。下一輪應增加不同溪岸位置與實際接觸機會，保留無傷害對照，使用新的測試世界。

## 重現流程

在已完成設定、建置並同意 Minecraft EULA 的本機測試環境執行。採集時會複製專案內的伺服器模組和權重。原始試驗使用 v0.7.15 採集，再用 v0.8.1 測行為與成本。重錄的世界時序、事件和雜湊可能不同，請保留新清單，勿覆寫歷史報告。

```bash
set -eu
export TMPDIR="$PWD/build" OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
labs=()
for seed in {38101..38107}; do
  labs+=("$(python3 -B tools/habitats.py "$seed" --port 25574)")
done
dataset=$(python3 -B tools/habitat_export.py "${labs[@]}")
out="$dataset/training"
.venv/bin/python -B -m training.habitats "$dataset" "$out" --manifest "$dataset/manifest.json"
tools/jdk/bin/javac -d "$out/java" src/nano/Model.java tests/{Parity,RolloutParity}.java
tools/jdk/bin/java -ea -cp "$out/java" nano.Parity "$out/candidate.bin" "$out/candidate.parity"
tools/jdk/bin/java -ea -cp "$out/java" nano.RolloutParity "$out/candidate.bin" "$out/rollout.parity"
for mode in off on; do
  JAVA_TOOL_OPTIONS=-XX:TieredStopAtLevel=1 python3 -B tools/compare_species.py \
    --candidate "$out/candidate.bin" --jar build/nano.jar --seeds 38111 38112 38113 \
    --food-search "$mode" --output "$out/comparison-$mode.json"
done
python3 -B tools/food_report.py "$out"/comparison-{off,on}.json
python3 -B tools/scale_test.py --profile auto --workers 1 --memory off --large --realtime 20 --label current081 --jar build/nano.jar
python3 -B tools/scale_test.py --profile auto --workers 1 --memory off --large --realtime 20 --label multi081 --jar build/nano.jar --offline-candidate "$out/candidate.bin"
python3 -B tools/scale_compare.py build/v061/benchmark-{current081,multi081}.json --model-gate
```
