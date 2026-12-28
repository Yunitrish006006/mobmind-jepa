# MobMind JEPA

Minecraft Java 26.4 · Fabric 伺服器端模組 · v1.0.0-alpha.1 遊戲端開發版

村民遇到殭屍會逃跑，牛會在吃草和休息之間選擇，狼可以追獵或跟隨主人。MobMind JEPA 讓生物依據需求、視線、個性和受傷經驗選擇目標，再用一份 15,618 參數的世界模型比較可行動作。碰撞、傷害、死亡與專屬任務沿用 Minecraft 原生機制。

**[下載穩定版 v0.6.1](https://github.com/Yunitrish006006/mobmind-jepa/raw/main/dist/mobmind-jepa-v0.6.1-mc26.4.zip)**

**[安裝與打包手冊](../README.md)** · [測試結果](../RESULTS.md) · [架構與效能圖表](../docs/inference.pdf)

[v1.0.0-alpha.1 生態試驗](../docs/ecology.md)讓六種生物從實際進食取得營養。牛和野狼能在安全、吃飽且有合適同伴時繁殖。子代繼承雙親個性，建立自己的世系。以開發版原始碼建置後，在 `-jar` 前加入 `-Djepa.ecology=on` 啟用，預設關閉。

v0.9.0 可讓牛記住經常見面的同伴。伺服器啟動時在 `-jar` 前加上 `-Djepa.social=familiar`，牛在群聚時會優先靠近看得見的熟牛。改用 `-Djepa.social=alarm`，還可依熟牛親眼看見野狼時的逃生方向短暫避險。預設 `off`。[牛群試驗](../docs/herd.md)中，警報組 16 場都在第一刻逃跑。持續追擊下三組每場都有牛受傷和死亡。雙狼限時追擊時，警報組在 16 場中分別少受傷、少走散各一場。兩種社交模式都超過成本門檻。詳見[限時暴露](../docs/herd-window.md)、[重啟與轉生](../docs/social-life.md)及[負載測試](../docs/social-cost.md)。

v0.8.4 修正狼完成求偶後可能重複生出幼狼的問題。[跨場景試驗](../docs/wolf-transfer.md)中，狼的首次任務完成數由 40/48 升至 48/48，只用碰撞射線也得到相同成績。試驗預先讓雙親進入求偶狀態。現行模型在[遮擋後的追獵搜尋](../docs/hunt-search.md)中由 23/24 降至 22/24。兩項實驗開關預設關閉。

v0.8.3 的[延遲接觸試驗](../docs/exposure.md)在 144 組中通過 87 組，29 組樣本不足，28 組未過。接觸場的漏報減少，誤報增加。伺服器沿用共享模型 1797769274401。千隻測試中，現行與候選各為 14.34、14.88 TPS。兩者都未達 20 TPS，候選超過[相對耗時門檻](../docs/benchmarks/v084/cost.json)。

v0.8.2 更新了[溪岸接觸資料採集](../docs/banks.md)與[離線訓練](../docs/bank-training.md)，評估受控接觸與同布局無傷害對照。自然地表的證據來自上一輪。新候選未達離線更新門檻，遊戲端沿用 v0.8.1 JAR 與共享模型 1797769274401。

v0.8.1 使用[七個世界的六物種紀錄](../docs/habitats.md)驗證多步預測。候選模型尚未達到更新門檻，預設保留現行權重。另可在開發版試用[牛和史萊姆覓食轉向](../docs/food-search.md)與[狼的技能選擇](../docs/wolf-trial.md)，兩項預設關閉。

v0.7.15 減少牛與村民在平地上重複查找支撐方塊與接觸空氣的成本。每條視線各自縮小遮擋後的檢查範圍。互推與碰撞可試用共用區段名單，尋路可試用鄰格分類重用。兩項快取都預設關閉。[六物種新模型](../docs/species-training.md)仍有預測退步，開發版繼續使用現行權重。

v0.7.11 在多模組環境檢查碰撞相關的改寫，通過後抽樣核對牛與村民的平地位移。用 `/jepa performance floor` 查看狀態，另見[測試結果](../RESULTS.md)與[六物種錄製規格](../docs/species-dataset.md)。

v0.7.9.1 可用 `/jepa performance search on` 減少尋路時重複的方塊分類，縮小村民查找工作站時需要讀取的區段範圍。千隻負載的慢刻仍不穩定，預設關閉。[查看效能對照](../RESULTS.md)。

v0.7.9 讓啟用 ADAPTIVE 記憶的牛在看清舊草地已消失後，短暫搜尋周圍地面。新的危險解除測試隔開等待區與受傷地點，單獨驗證安全通過後的記憶變化。預設仍關閉地點記憶。[查看測試與限制](../RESULTS.md)。

v0.7.8 新增六物種配對測試。每場只給一種主要動機，在相同條件下比較純規則和現行 JEPA 評分，另測目標起初不可見的搜尋任務。[查看測試與限制](../RESULTS.md)。

v0.7.7 讓步行生物保留固定目的地，並用原版尋路繞過障礙。導航測試先隔離飢餓、疲勞和威脅，再獨立驗證緊急中斷。詳見[實機對照](../RESULTS.md)。

v0.7.6 新增共用地形分類和局部避障。從原始碼建置後，管理員可用 `/jepa performance navigation on` 試用，預設關閉。步行生物在平地遇到石柱時可先試走側路，定點導航期間停用側繞。詳見[實機對照](../RESULTS.md)。

v0.7.5 可用 `/jepa performance spatial` 檢查及切換實驗性共用空間快取。快取預設關閉。同一刻查詢同一區段的生物可以共用候選名單，各自判斷視線與遮擋。六種生物皆可試用視線距離分層。因千隻生物測試的慢刻增加，預設關閉這項實驗。開發版新增牛的[長期地點記憶](../docs/memory-v07.md)，預設關閉。從原始碼建置後可用 `/jepa memory places` 或 `/jepa memory adaptive` 試用。上方 v0.6.1 安裝包不含這項功能。

## 安裝

已有 Minecraft Java 26.4 獨立伺服器時，請使用 JDK 25、Fabric Loader 0.20.1 與 Fabric API 0.169.4+26.4。玩家端可以使用原版客戶端。

1. 正常關服並備份世界、設定與模型。
2. 從 v0.3 至 v0.8.4 升級時只替換 `mods/nano.jar`，保留整個 `jepa/`。全新安裝請解壓安裝包，將 `mods/` 與 `jepa/` 放入伺服器根目錄。
3. 重新啟動後，以管理員身分執行 `/jepa stats`，確認模型版本與推論統計。

**預設會接管六種生物**，包括村民、牛、狼、殭屍、史萊姆和蝙蝠。符合條件的死亡有 30% 機率進入同物種轉生佇列。轉生保留個性與學到的危險偏好，前世的受傷地點記憶會淡化。

初次試用建議使用獨立測試世界。只想控制手動生成的測試生物時，可依序執行下列指令。

```mcfunction
/jepa mode test
/jepa spawn cow
/jepa inspect
/jepa performance
```

使用 `/jepa clear` 清除已載入的測試生物，`/jepa mode full` 恢復六物種接管。模組保留 MC-JEPA Nano 的識別碼 `mc_jepa_nano` 和 `/jepa` 指令，舊存檔可沿用。

## 生物怎麼做決定

![主執行緒與 JEPA 背景推論的分工](inference.png)

一般決策可在背景執行。主執行緒負責讀取世界、檢查結果和實際動作。受傷與戰鬥優先處理。調整背景執行緒數可用 `/jepa performance workers auto`，改成 `0` 會切回同步模式。

<details>
<summary>查看 1,000 隻生物的 TPS 測試</summary>

![1,000 隻生物的實測 TPS 與耗時分布](tps.png)

測試使用兩個可用處理器，牛和村民各半，沒有玩家或戰鬥。短期測試兩種模式平均都約 20 TPS，重複加速測試的耗時有波動。請參考[測試條件及限制](../RESULTS.md)與[原始量測資料](../docs/benchmarks/v061/)。

</details>

## 開發

[開發計畫與驗收方式](../README.md#開發順序)涵蓋 v0.7 的行為基準與個體記憶，以及後續的多物種訓練、群體合作與生態循環。

Linux x86_64 環境需要 JDK 25、Bash、curl、unzip。設定 `JAVA_HOME` 後，在專案根目錄執行 `./setup.sh`。執行模型測試還需要 Python 3.12 與 uv，使用以下指令準備環境。

```bash
./setup.sh --training
./test.sh
```

首次啟動前請閱讀 [Minecraft EULA](https://www.minecraft.net/eula)，同意後才將 `server/eula.txt` 設定為 `eula=true`，執行 `./start.sh`。預設僅綁定本機。

| 目錄 | 內容 |
|---|---|
| [src](../src/) | Fabric 模組、物種規則、世界模型推論與排程 |
| [training](../training/) | PyTorch 離線訓練、評估與模型更新 |
| [tests](../tests/) | 模型一致性、記憶、需求和執行緒測試 |
| [tools](../tools/) | Minecraft 整合測試、效能量測及打包工具 |
| [server/jepa](../server/jepa/) | 預設設定、模型與六份純 NPC 訓練資料 |

訓練資料來自六段村民模擬記錄，共 133,115 筆。模型沿用村民訓練權重，物種差異也由規則與個體狀態決定。請勿提交正式伺服器的記錄、存檔或玩家資料。
