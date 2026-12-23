# v0.7 牛的地點記憶驗收

## 比較前固定的條件

先用 7100 試跑 OFF。原地進食後移到背向草地的 8 格外，原址與移動食物兩場均在 300 刻內未再進食。受傷後等候 2,420 刻再測，牛重返危險區並再次受傷。3 格外的狼在首次決策被漏看。這個種子只用於選定場景，不計入候選結果。

首輪比較使用 7101、7102、7103。這一輪發現牛會停在危險區外，新增繞行後改用 7201、7202、7203 三個新世界，各跑一次 OFF、PLACES 與 ADAPTIVE。在 7201–7203 發現牛繞行後會失去食物方向，修正後另外以 7301–7303 重測危險區。三輪分別使用開發中的不同 JAR，重現指令使用目前版本，未必重現早期結果。每種場景固定個體 UUID、位置、朝向、需求和地形。使用 AUTO、每刻 48 次一般決策、相同 NAN2 權重，不啟用錄製。每 5 刻取樣一次，限時 300 刻。移動與背景排程仍有隨機性。三組配對僅作首輪篩選。

- 以進食刻數增加且飢餓下降為成功。未到達、死亡、逾時均列入分母，未進食按 300 刻比較。初始進食失敗要另列，不能當成回訪結果。三組都須保留每場的目標、動作與感知紀錄。
- PLACES 相對 OFF 在原址至少多成功一場，危險區再受傷至少少一場，其他場景進食率和逃生反應不能退步。危險區為半徑 1.25 格，首次取樣進入才給予傷害，未進入與進入後無傷分開看。
- ADAPTIVE 另須在移走食物後，至少兩個世界比 PLACES 提早 20 刻重新進食或少一次空跑，且不能增加死亡或降低成功率。狼的盲區單列，不算學習失敗。
- 額外檢查舊設定、個體與維度隔離、紀錄上限、重啟、轉生、取消延遲決策及受傷優先。任何必要檢查未通過或缺少證據，預設保持 OFF。
- 以同機舊版 AUTO、1 條工作執行緒為基準，分別測 100、300、600、1,000 隻，最後一階段恢復正常速度 20 秒。每階段三段加速測試的中位耗時與最後 100 刻的 P95、P99 增幅各不超過 10%，背景失效率與槽滿比例各增加不超過 2 個百分點，工作失敗數為零。每隻新增的記憶資料及序列化內容各以 4 KiB 為限。玩家附近、戰鬥和密集回訪另列，不能用無玩家的測試推算。

這些條件決定能否預設啟用。保留實驗模式可供明確選用，不以切換模式清除已保存的紀錄。

## v0.7.1 的配對方式

保留原本四個場景與門檻。先用 7301 檢查繞路，再用 7401、7402、7403 比較。危險區同時記進食與再次受傷，不把停在區外視為完成覓食。安全通過探測會先讓牛停止移動，重設動量、落地狀態與需求，確認牠確實進入原傷害地點一格內，再離開 1.5 格以上。`safe_visits` 只計探測時段的增量，等待時段另列 `during_wait`。

移走食物後的第一次尋找仍是原驗收項目。另外記錄一次回訪，觀察牛已經吃過新地點的食物後，能否修正下一次選擇。第一次找到新食物後休息 100 刻，讓短期食物快取與空跑冷卻結束。從舊址西方 8 格、面向西方再次出發，兩片草地的方向已經分開。以 `return_trip.actions` 首次決策的 `recall` 和 `food_seen` 區分回憶與直接看見。首次沒有吃到新食物者標為 `ineligible`，仍列入兩趟皆成功的總分母。第二趟的時間與空跑次數只比較 PLACES 和 ADAPTIVE 都達到資格的同一種子，不用第二趟的結果替代原門檻。

## v0.7.2 的感知和效能對照

`perception_test.py` 在 127.0.0.1:25577 建立獨立平坦世界，關閉地點記憶與背景工作。FULL 和 ECO 分別測 9 條與 5 條既有射線，逐刻取得第一次決策。正前、斜前 30 度的 3 格野狼應引起逃跑。牆後、羊後、背後、隱形、已馴服和前方 5 格的狼則不應因補看而觸發逃生。測試檢查狼的座標、靜止標記、適用的效果或主人資料，以及牛的朝向、決策次數、感知和目標。另在相鄰區段放大一隻羊至 16 倍，驗證碰撞箱跨區段時仍能看見牠。

三模式對照使用 7501–7503。狼的場景改成每刻查詢，避免牛轉身後的第二次掃描覆蓋第一次結果。其餘場景仍每 5 刻記錄一次。首次反應單列，不將這項共用感知修正視為地點記憶的改善。

效能使用同一台主機、同一模型與測試設定，依序啟動舊版、新版、新版、舊版。各自使用獨立世界。以第一對和反向的第二對分開看變化。JVM 剖析與行為測試另場執行。新增的同機對照不取代 v0.6.1 預設啟用門檻。

## v0.7.3 的遮擋對照

沿用 0.7.2 的首次決策測法，保留原有 18 場的牛隻 UUID。FULL 和 ECO 各增加六場。讓羊稍微偏向兩側、再用六層積雪擋住狼的中心，預期新版三場都能逃跑。兩隻羊合擋以及一隻羊完全遮擋且後排另有 16 隻羊時，牛不應發現野狼。隱形的羊不應遮住狼。開關距離分層各測一次，兩組須有相同的補看次數及逃跑結果。開啟時密集場景的模型視線須略過至少 16 次候選檢查，關閉時不計數。補看只供規則判斷，模型視線仍為 9 或 5 條。

`VisionTest` 固定亂數種子，比較全量檢查和分層檢查選中的候選索引與距離平方。另測同距離規則、射線擦邊、眼睛位於實體內、不可見的前景和重新掃描。負載對照關閉地點記憶，分別使用相同的 AUTO、48 次配額、1 條背景執行緒。規模測試沒有野狼，僅涵蓋通用視線路徑。第一對的末段耗時波動大，再以相反順序各跑一次，兩對分開判讀。原始負載對照使用尚未加入開關的分層候選版。下列指令在最終建置以 JVM 參數開啟同一實驗路徑，JAR 雜湊不同。另測一次最終預設設定。

先把 0.7.2 建置的 JAR 保留為 `build/v072.jar`，再於新版執行下列指令。測試世界均在本機，若未指定 `--port`，感知測試預設用 25577。

```bash
./build.sh
./test.sh
python3 tools/perception_test.py --jar build/v072.jar --center-only --port 25578
python3 tools/perception_test.py --port 25579
python3 tools/perception_test.py --depth-bands --port 25578
NANO_LIFE_TEST=1 python3 tools/species_test.py
python3 tools/scale_test.py --jar build/v072.jar --label occlusion072 --profile auto --workers 1 --memory off --large --realtime 20
JDK_JAVA_OPTIONS="-Djepa.depthBands=true" python3 tools/scale_test.py --jar build/nano.jar --label occlusion073 --profile auto --workers 1 --memory off --large --realtime 20
python3 tools/scale_compare.py build/v061/benchmark-occlusion072.json build/v061/benchmark-occlusion073.json
JDK_JAVA_OPTIONS="-Djepa.depthBands=true" python3 tools/scale_test.py --jar build/nano.jar --label occlusion073b --profile auto --workers 1 --memory off --large --realtime 20
python3 tools/scale_test.py --jar build/v072.jar --label occlusion072b --profile auto --workers 1 --memory off --large --realtime 20
python3 tools/scale_compare.py build/v061/benchmark-occlusion072b.json build/v061/benchmark-occlusion073b.json
python3 tools/scale_test.py --jar build/nano.jar --label default073 --profile auto --workers 1 --memory off --large --realtime 20
```

## v0.7.4 共用空間快取

快取只在一般 NPC 感知期間生效。沿用 0.7.3 的 30 場首次決策，先直接使用快取，再同時啟用距離分層和查詢驗證。後者以原版結果驅動行為。核對每場的決策次數、看到的目標、動作、補看次數與模型射線數。每場只有一隻牛作決策，不以此測量重用率。

指定 `--spatial` 的感知測試會另裝測試專用模組 `SpatialProbe`。使用原版區段與未加入世界的實體，檢查相同區段重用、不同區段隔離、區段內移動與隱形、移除後換入另一個實體、跨區段移動、清空及容量上限。測試模組不進正式 JAR。

群體驗證使用 `verify` 逐次比對候選身分和順序，必須觀察到重用，查詢差異和整次退回均須為零。純效能場另用相同 JAR 先關閉再開啟快取，距離分層與地點記憶維持關閉。比較三段加速中位數、1,000 隻正常速度下的最後 100 刻及背景工作。不同模式的測試各自使用獨立世界。

```bash
./build.sh
./test.sh
python3 tools/scale_test.py --spatial verify --profile auto --memory off --workers 1 --label verify074
python3 tools/perception_test.py --spatial on --port 25579
python3 tools/perception_test.py --spatial verify --depth-bands --port 25578
NANO_LIFE_TEST=1 JDK_JAVA_OPTIONS="-Djepa.spatialCache=on" python3 tools/species_test.py
for mode in off on; do
    python3 tools/scale_test.py --spatial "$mode" --profile auto --workers 1 --memory off --large --realtime 20 --label "spatial074-$mode"
done
python3 tools/scale_compare.py build/v061/benchmark-spatial074-off.json build/v061/benchmark-spatial074-on.json
```

## v0.7.5 區段名單重用和同 JVM 對照

先將 0.7.4 建置的模組保留為 `build/v074.jar`。在 0.7.5 執行下列命令。每次 JVM 剖析另開新世界。JFR 只留在本機，`SpatialProfile` 僅輸出彙總計數。使用同一個 JDK 編譯和讀取錄製檔。

```bash
./build.sh
./test.sh
JDK_JAVA_OPTIONS="-XX:StartFlightRecording=filename=$PWD/build/spatial-baseline075.jfr,settings=profile,dumponexit=true" python3 tools/scale_test.py --jar build/v074.jar --spatial on --label diag074 --profile auto --memory off --workers 1
JDK_JAVA_OPTIONS="-XX:StartFlightRecording=filename=$PWD/build/spatial-candidate075.jfr,settings=profile,dumponexit=true" python3 tools/scale_test.py --spatial on --label diag075 --profile auto --memory off --workers 1
tools/jdk/bin/javac -d build/profile075 tools/SpatialProfile.java
for v in baseline candidate; do
    tools/jdk/bin/java -cp build/profile075 SpatialProfile "build/spatial-${v}075.jfr" > "build/profile075/$v.json"
done
python3 tools/scale_test.py --spatial verify --profile auto --memory off --workers 1 --label verify075
python3 tools/perception_test.py --spatial on --port 25579
python3 tools/perception_test.py --spatial verify --depth-bands --port 25578
NANO_LIFE_TEST=1 JDK_JAVA_OPTIONS="-Djepa.spatialCache=on" python3 tools/species_test.py
python3 tools/spatial_benchmark.py --actors 600
python3 tools/spatial_benchmark.py --actors 1000
```

感知測試保留原有 30 場的 UUID，再加入 FULL、ECO 各一場負座標邊界的大型碰撞箱。測試模組另檢查名單縮短時清空尾部、刻末釋放實體、跨刻重用陣列與上限擴容。群體驗證按查詢身分及順序比對，與耗時量測分場。

`spatial_benchmark.py` 支援 100、300、600 和 1,000 隻。每個規模各自開一個 JVM，建立同一批牛與村民，固定 AUTO、每刻預算 48、1 條工作執行緒、96 槽、關閉地點記憶。關閉和開啟快取各暖機 200 刻，再按關、開、開、關各加速至少 160 刻。兩個密度的結果分別寫入 `build/spatial-benchmark-600.json` 和 `build/spatial-benchmark-1000.json`。每個視窗記錄主執行緒查詢使用的 CPU 時間、配置量、查詢和背景推論次數。計算前一對的第二窗除以第一窗、後一對的第三窗除以第四窗，取兩者幾何平均。報告的相對增減以這個比值減一計算，原始 JSON 另列對稱百分比。相鄰視窗沿用持續移動的同一批個體，不能控制所有地形位置、排程和主機負載差異。整服數據僅是加速測試，無法推算正常速度 TPS。

## JVM 診斷重現方式

另場執行下方的加速及正常速度測試，於該次 Python 命令前設定 `JDK_JAVA_OPTIONS="-XX:StartFlightRecording=filename=$PWD/build/diagnostic.jfr,settings=profile,dumponexit=true"`。在兩版間更換 JAR、標籤與輸出檔名。用 `tools/jdk/bin/jfr print --events jdk.ExecutionSample --stack-depth 65 build/diagnostic.jfr` 讀取樣本。只計 `sampledThread` 為 `Server thread` 的事件，每個分類每事件最多一次。感知包含 `nano.Vision` 的內部類別。使用有限深度的取樣可能漏掉較深層的呼叫者。不要公開原始 JFR，內含執行環境資料。

## 在本機重現

先依使用手冊完成 `./setup.sh --training` 和伺服器 EULA 設定。以下工具只在 `build/` 下使用可丟棄的測試世界，請依序執行，尤其量測效能時應避免其他工作負載。

```bash
./test.sh
python3 tools/places_test.py
python3 tools/perception_test.py
python3 tools/memory_benchmark.py --seeds 7501 7502 7503
python3 tools/memory_benchmark.py --baseline --seeds 7100
python3 tools/memory_benchmark.py --seeds 7201 7202 7203
python3 tools/memory_benchmark.py --seeds 7301 7302 7303 --scenarios hazard
python3 tools/memory_benchmark.py --seeds 7401 7402 7403
python3 tools/memory_report.py docs/benchmarks/v071/trials-7400.json
python3 tools/capture_species.py capture 2701:305 2702:305 2703:305
python3 tools/memory_load.py --memory off
python3 tools/memory_load.py --memory adaptive
# 以下對照另需將 v0.7.1 的 JAR 存在 build/v071.jar
python3 tools/perception_test.py --jar build/v071.jar --baseline
for label in paired071 paired072 paired072b paired071b; do
    jar=build/nano.jar
    if [[ $label == paired071* ]]; then jar=build/v071.jar; fi
    python3 tools/scale_test.py --jar "$jar" --label "$label" --profile auto --workers 1 --memory adaptive --large --realtime 20
done
python3 tools/scale_compare.py build/v061/benchmark-paired071.json build/v061/benchmark-paired072.json
python3 tools/scale_compare.py build/v061/benchmark-paired071b.json build/v061/benchmark-paired072b.json
```

- `places_test.py` 在 25571 檢查地點記憶的生命週期。`memory_benchmark.py` 預設使用 25572，也可指定 `--port`，每次啟動會印出專屬目錄。結果檔為 `memory-baseline.json` 或 `memory-comparison.json`。可用 `memory_report.py` 讀取一或多份完整比較結果，以 `--out` 合併。工具會檢查 JAR、模型、設定、世界、個體和場景配對。以 `trials` 分析所有配對，`actions` 只保留取樣時有變化的動作。場景結束後另做一次無傷通過的受控探測，將牛放入再移出原傷害區，`cleared_probe` 只驗證記憶修正機制，不能當成主動回訪。
- `capture_species.py` 在 25570 為每個種子建立獨立世界。使用 `capture --dry-run 2701:305` 預覽，或用 `summarize` 加上既有 JEP2 路徑檢查來源、種子和受傷標籤。錄製資料保留在各自的 `seed-*/jepa/data/`，不能直接混入正式資料或當成六物種模型已驗證。原版任務依舊略過錄製。
- `memory_load.py` 在 25573 透過獨立測試模組加入 Mojang GameTest 模擬玩家，記錄玩家附近、狼與牛交戰及集體回訪。各場景的效能窗口為 120 刻，末段取樣 100 刻。集體回訪另追蹤到第 300 刻，以進食累積增加且飢餓下降計算真正吃到的數量。測試模組只安裝在本次測試世界。模擬玩家不代表真實客戶端的網路或繪圖負載。
- `scale_compare.py` 以舊版、新版的順序接受兩份包含正常速度階段的報告。檢查設定、模型、各階段樣本數和背景工作後，列出新舊耗時變化百分比、背景失效及拒絕率變化的百分點，以及各次觀測 TPS。耗時與比例的正值代表增加。
- `scale_test.py` 在 25569 量測大規模負載，沿用 `build/v061/` 輸出路徑。隔離世界使用 `sync-chunk-writes=false`，不更動正式伺服器設定。以 `--jar` 指向 v0.6.1 模組做對照時，移除 `--memory adaptive` 並更換標籤。失效比例採 `stale / submitted`，槽滿比例採 `rejected / (submitted + rejected)`。工作跨越量測窗口時分子與分母會有邊界誤差。
- `./test.sh` 會在獨立測試 JVM 以 Instrumentation 量測八筆記憶反序列化後的物件圖，以及同一份資料的 UTF-8 JSON 位元組。這是地點資料本身，未計入 Minecraft 實體、控制器、Fabric 附加資料容器及 NBT 標頭，與整個區域檔壓縮後的增量不同。

## v0.7.6 地形分類與局部避障

在已完成本機安裝、同意 Minecraft EULA 的環境執行。以下三個實機腳本分別使用 `build/` 下的隔離世界。量測導航耗時時讓其他測試服先結束。

```sh
./build.sh
./test.sh
JDK_JAVA_OPTIONS=-Djepa.navigation=on python3 -B tools/perception_test.py --spatial on --port 25579
NANO_LIFE_TEST=1 JDK_JAVA_OPTIONS=-Djepa.navigation=on python3 -B tools/species_test.py
python3 -B tools/navigation_test.py --jar build/v076.jar --herd
```

導航測試只監聽 `127.0.0.1:25576`。以 FULL、背景推論 0、地點記憶 OFF、轉生機率 0，讓牛先在遠方生成並記住家，再移到石柱前朝正 Z 返回。每場都以相同 UUID 重建、重設需求。每 10 個實際遊戲刻採樣一次，前後用 `time query gametime` 驗證總計 100 刻。首次通過為取樣時中心 Z 達到 4.5 的第一筆。目標是通過可繞的石柱、減少碰撞尋路呼叫、沒有受傷，長牆的回退次數與關閉時一致。另於第 20 刻封住正在使用的側路，要求下一次採樣時側繞已中止且無穿牆。

測試專用模組 `NavigationProbe` 在獨立平台使用牛、狼與同一份地形分類快取，檢查方向還原、換目標、負座標、同刻拆地板、反向側路、半磚、流體、細雪、柵欄、邊緣碰撞箱、離地、停滯和未知區塊。它只安裝在導航實驗的臨時世界。

加上 `--herd` 後，同一個 JVM 以 10 × 10 排列的 100 隻牛各自面對一根石柱。先關、開各暖機一場，再依關、開、開、關的順序量兩輪。每場重建相同個體並執行一次 79 刻衝刺，凍結模式會另推進一刻，因此計數差和末刻位置涵蓋 80 個遊戲刻，MSPT 使用伺服器回報的衝刺均值。逐列統計整個碰撞箱已越過石柱的牛，確認所有牛在結束時滿血。結果位於 `build/navigation-*/navigation.json`。跨模式比較同時包含移動、查詢、尋路和其他伺服器成本，無法單獨歸因給快取。

### 重現 0/100 的導航診斷

使用 0.7.6 的 JAR，執行 `python3 -B tools/navigation_diagnosis.py --jar build/v076.jar`。沿用前述安裝條件和 100 根石柱的場地。腳本在 `build/nav-trace-*/` 配置只監聽 `127.0.0.1:25578` 的測試服，將 `tests/navigation/` 編譯成獨立的 Fabric 測試模組。正式 JAR 不載入這些 mixin。每場的逐牛紀錄留在該目錄，`diagnosis.json` 彙整統計和每組同一隻牛的逐刻樣本。這是行為診斷，探針本身有成本，不比較 MSPT。

每組以相同 UUID 和位置重建 100 隻牛，量測 80 個遊戲刻，依下列順序跑一次，再反序跑一次。每場檢查起點、遊戲時間、個體刻數、JEPA 接管數和結束時的生命值。每頭牛的起點距石柱近面 1.25 格，原場地的家在起點前方 22 格。後排石柱與其中 80 個家重疊，另測起點前方 14 格、全部落在空地的家。

| 組別 | 測試條件 |
| --- | --- |
| `off` | FULL，使用既有 JEPA 返家決策和碰撞尋路 |
| `home_goal` | TEST，JEPA 接管數為 0。測試模組只給原版牛一個優先於漫遊的 MOVE 目標，使用相同速度倍率，向家下達原版導航，沒有路徑時至少間隔 20 刻才重試 |
| `on` | FULL，開啟局部避障 |
| `landing` | 與 off 相同。若首次座標請求離地且未受理，就在落地時額外重送一次完全相同的座標與速度，保留原決策與重試計時 |
| `keep` | 沿用 landing，測試模組只攔下 `Brain.move` 對該筆重送路徑的停步清除。其他來源或不同路徑的停止指令照常執行 |
| `free` | TEST，JEPA 接管數為 0。原版牛自由活動，沒有指定目的地，不能用來評斷返家成功率 |
| `off_clear`、`home_goal_clear`、`on_clear` | 同前三組，僅將家改到前方 14 格的空地 |

`crossed` 在牛的碰撞箱後緣首次越過自己那排石柱的遠面時記錄成功，之後不撤回。`original_box` 保留舊測試結束時的方框計數。每頭牛的 `advance` 是沿目標方向的淨位移，`distance` 是逐刻累加的水平路程，單位為格。`ranges` 和 `first_pass` 依序為最小值、中位數、最大值，首次越線刻只計成功的牛。

座標請求和已建好的路徑都會進入 `moveTo(Path, speed)`。分別記錄地面導航的 `canUpdatePath`、真正呼叫 `PathFinder.findPath` 的次數、回傳路徑節點數、終點、`canReach` 及是否受理。`canReach` 指路徑達到原版容許範圍，實際通行另看越線紀錄。對已完成或不存在的路徑呼叫 `stop` 歸入 `idle_stops`，只有尚有路徑可走時才記作 `active_stops` 並追蹤呼叫來源。測試返家目標發出的請求是 `requests` 的子集，另列於 `home`，可排除同刻啟動的隨機漫遊。`suppressed` 只統計 keep 組攔下的停步次數。額外重送的請求單列於 `landing`，不計入 JEPA 的 `nav_paths`。

### 600 刻抵達與生存任務（歷史版本）

以下用法和返家實驗只適用於 `ad02865` 的程式與 JAR。目前版本請使用下方的定點測試。

在相同安裝環境執行下列命令。使用 `build/nano.jar`、`build/cp/` 和本機已接受的 EULA。兩個測試服只監聽 `127.0.0.1`，導航使用 25582，生存使用 25581。分開量測以減少干擾。每個命令都會列出自己的隔離目錄。

```sh
export TMPDIR="$PWD/build"
python3 -B tools/completion_test.py
python3 -B tools/completion_test.py --exact
python3 -B tools/survival_trials.py
python3 -B tools/survival_trials.py --cpu
```

將這四個輸出目錄依序交給 `python3 -B tools/task_report.py`，第五個引數指定彙總目錄。工具會檢查模組與模型雜湊、個體配對、測試長度和原始紀錄，重算成功判定，輸出 `completion.json`、`survival.json`。原始逐牛及每 5 刻取樣的資料留在隔離目錄。納入專案的報表省略生存中間取樣，保留每個案例的起迄、結果、時間和位移。正常重跑會受到漫遊隨機性、JVM 狀態與主機負載影響。

**抵達標準。** 每場 100 隻成年牛分別在隔牆內活動。固定 UUID、需求、起點、朝向和家，每個地形與模式各跑兩場，暖機不列入。每頭最多 600 刻，從起點至家 14 格，遠柱為 22 格。地形有平地、單柱、遠柱、間隔四格的三柱、三道交錯牆、逐級升降兩格的坡地，以及寬跨整條通道、沿行進方向長五格、深一格的水道。水下鋪石頭。返家範圍以水平距離不超過 10 格計，實際抵達以首次三維距離不超過 1 格計。每刻在移動後取樣，在抵達當刻另記錄 JEPA 目標。逾時仍列入分母。原版牛使用測試返家目標，`vanilla` 沿用四參數 `moveTo` 的容許值 1，`exact` 指定容許值 0。兩者同樣要求實際抵達 1 格內。JEPA 使用 FULL、同步推論、無地點記憶、轉生 0，保留原有 RETURN 競爭條件。

**路程。** 每刻累加水平移動，僅對成功案例計算效率。以牛半寬 0.45 格向外擴大不可穿越的柱牆，在起點、終點與可通行的角點之間連接不穿過障礙的線段，計算到家中心的最短水平路徑，扣除最後一格的容許距離。效率為這個距離除以實際水平路程，報表取個體效率中位數。坡地和淺水可沿直線跨越，水平參考距離不反映爬升、游泳或跳躍的時間成本。

**生存標準。** 每種任務有五種起點或障礙配置，配對測試導航開、關，第二輪反轉順序。每 5 刻取樣。進食要求 200 刻內牛的進食刻數增加且飢餓低於初始值。逃生要求距狼至少 8 格、比開始時多至少 4 格，連續取樣維持 10 刻，牛在第 200 刻仍存活。追獵要求 300 刻內狼的命中與進食次數增加，配對牛同時失血，另列獵物死亡。生存位移取完整觀測期內相鄰取樣位置的水平距離總和，會低估取樣間折返。

**運算成本。** 額外安裝的測試模組以 `ThreadMXBean` 量測主執行緒每次 `serverAiStep` 呼叫的 CPU 時間，涵蓋目標、推論和導航，不含外層物理移動、世界模擬和背景執行緒。每次成功成本為整組成功與失敗嘗試的主體 CPU 總和除以成功次數，零成功顯示空值。同一頭牛重複參加兩輪，分母計嘗試次數。導航計至首次抵達或逾時，生存只量第二輪，以進食與逃生的牛、追獵的狼為主體，計至成功取樣、死亡或逾時。逃生要確認存活至時限。這是量測條件下的 CPU 成本，包含讀取時鐘的開銷，不能換算成整服 MSPT 或玩家上限。

## v0.7.7 定點導航

在已設定伺服器並接受 EULA 的工作目錄執行。兩個測試各自建立臨時世界，分別只監聽 `127.0.0.1` 的 25582 和 25583。將兩次印出的目錄依序交給彙總工具。

```sh
export TMPDIR="$PWD/build"
./build.sh
python3 -B tools/completion_test.py
python3 -B tools/completion_test.py --checks
python3 -B tools/task_report.py "$MAIN_LAB" "$CHECKS_LAB" build/v077-report
```

每場 100 隻成年牛，固定 UUID、朝向與起點，分隔在石牆跑道。直接在起點生成，終點設在前方 14 格，遠柱為 22 格。無玩家、自然生成、草、記憶召回與轉生。JEPA 使用 FULL、同步、局部側繞關，從飢餓與疲勞皆零開始，自然累積。每刻檢查需求、健康、威脅、技能與任務。飢餓達 45%、疲勞達 60%、發生目標切換或控制失效都會讓整場驗證失敗。原始報表中兩個需求刻度各為 0 到 12,000。

測試模組只指派一次 `TRAVEL`，保留正常評分和安全中斷。原版對照使用專屬移動目標，兩邊都用相同速度和原版尋路精度 0。各暖機 150 刻後，七種地形依原版、新版、新版、原版各跑 600 刻。首次在正確任務下進入終點三維 1 格內才算成功，另查核任務完成狀態。逾時和停滯列入分母。近端 10 格只是路程標記。路程和 CPU 計算沿用上述方法，時鐘範圍只含主執行緒的 `serverAiStep`。原始逐牛紀錄留在各場目錄，彙總工具重新計算並核對兩批 JAR 和模型雜湊。

另場在第 20 刻後讓 10 隻牛受傷，90 隻牛飢餓升到 100%，核對逃跑與搜尋的接管延遲。`--checks` 先封死跑道測試停滯和重試上限，再以開放跑道測試首 20 刻錄製不產生錯誤樣本，接著切回每刻一個一般決策的配額。這些資料單獨報告。自然進食、逃生和追獵可另跑 `python3 -B tools/survival_trials.py --cpu`，彙總時加上 `--survival "$SURVIVAL_LAB"` 即可核對並另存 `survival.json`。結果不併入定點導航。

## v0.7.8 六物種配對基準

這套測試比較同一版行為系統在動作評分開啟與關閉時的表現。使用已完成本機設定並接受 EULA 的伺服器。各次執行都在 `build/` 建立獨立世界，只監聽 `127.0.0.1`。範例中 `MEMORY_LAB` 是記憶測試印出的 `Lab` 目錄。

```sh
export TMPDIR="$PWD/build"
./build.sh
./test.sh
python3 -B tools/behavior_benchmark.py --seeds 7801 7802 7803
python3 -B tools/behavior_benchmark.py --challenge --seeds 7801 7802 7803 --port 25586
python3 -B tools/memory_benchmark.py --seeds 7801 7802 7803 --port 25585
python3 -B tools/memory_report.py "$MEMORY_LAB/memory-comparison.json" --out build/memory-078.json
```

前兩個測試的輸出各有一份 `summary.json` 和按種子區分的逐刻紀錄。可在原指令加上 `--report <目錄>` 重算評分，此時不啟服。原始紀錄與測試模組留在隔離目錄。正式模組沒有新增指令或變更動作規則。

### 控制變數

- 每個世界先關閉自然生成、隨機刻、轉生、地點記憶、局部側繞與空間快取。午夜開始，無玩家、無錄製，使用 FULL、同步推論。每個主體都有單獨的石室，間距 32 格。基本組每世界 28 個場景，搜尋組 6 個。兩組重用對應個體的 UUID 和起始位置。
- 在同一世界重建同一批個體，固定朝向、個性、需求和主體亂數種子。奇數種子先跑規則，偶數先跑模型。手動測試標記略過原版敵對目標選擇，保留 JEPA 感知與動機競爭。出生後對地面生物施加一次向下速度，檢查第一次一般決策前已落地。靜止對象先接管再停用 AI，核對物種、位置、健康和受擊條件。獵物可在被擊中後受擊退。
- 專用測試模組暫時將記憶體內的模型參照清空，以既有規則評分選擇動作。結束後還原並核對。兩組不改寫權重，皆使用相同技能、物理和定點路徑。規則組推論增量須為零，模型組須大於零。整場計數包括任務結束後的自由活動，`changes` 只計至該次判定時模型改選動作的次數。
- 每場推進 240 個遊戲刻，從第 0 刻至第 240 刻逐刻記錄。評分只看各自時限或首次結果以前。非測試需求達觸發門檻、意外威脅或技能、受傷、失去接管、對象提前移動、配對不符和取樣中斷會使驗證失敗。合法場景下錯選目標會記作未完成並另標 `changed_goal`，逾時保留在分母。動作改選、視線命中、實際靠近和成功分開判讀。未強制控制所有世界亂數。

### 判定方式

飢餓或疲勞只在需要時設為 95%，其他需求起始為零。需求照常變動。報表的需求差值為內部刻度，每 120 單位相當於 1 個百分點。

| 場景 | 對象 | 成功條件 |
|---|---|---|
| rest | 六物種 | 45 刻內休息刻數增加、疲勞降低 |
| contact | 村民、牛、史萊姆、蝙蝠 | 食物在腳下或身體所在方塊，45 刻內進食刻數增加且飢餓下降 |
| forage | 同上 | 正前方放各物種食物，120 刻內看到食物、選擇靠近、實際進食並降低飢餓 |
| flee | 村民、牛 | 靜止殭屍或野狼在正前方 3 格，首次決策看到威脅並選擇逃跑，30 刻內保持逃跑並朝反方向移動至少 1 格 |
| hidden | 村民、牛 | 相同位置加整面石牆，首次決策沒有看見天敵也沒有逃跑 |
| hunt | 狼、殭屍 | 80 刻內看見靜止的牛或村民並追擊，命中、獲得進食補給、飢餓降低且獵物失血 |
| flat、pillar | 四種步行生物 | 指派一次前方 7 格的終點，平地與單柱各測一場，240 刻內於 TRAVEL 期間三維距離不超過 1 格，若還有下一刻須確認 ARRIVED |
| search | 四種非獵食者 | 相同食物移至後方，首次掃描看不到，240 刻內實際進食且飢餓下降。碰到食物也可進食，是否曾用視線找到另看 seen_tick |
| occluded | 狼、殭屍 | 獵物前加一根石柱，首次掃描看不到，240 刻內完成與 hunt 相同的條件 |

記憶場沿用 AUTO 的三組配對，獨立於上述模型評分測試。移動草地與危險區場只在測量開始時給飢餓，單獨測狼的第一個決策時將飢餓和疲勞都歸零。以遊戲時間核對每 5 刻取樣，首次威脅決策取第 2 刻。舊版按衝刺參數累計的時間可能少算凍結後的額外一刻，跨版本比較請分開看。這批種子已用於開發，後續模型驗收需要另外保留新世界。

## v0.7.9 食物搬遷與危險解除

使用 7900 開發試跑，第一輪固定 7901、7902、7903。發現目標在 40 刻後失效，加入行進中的視線確認後另測 7911、7912、7913。兩輪均沿用 0.7.8 的世界設定、配對身分、300 刻時限、5 刻採樣、2 刻狼探測和原有判定門檻。每個種子各跑 OFF、PLACES、ADAPTIVE。首次搬遷與已學到新地點後的第二趟分開計分。三個世界使用同樣的局部地形，結果只代表這組場景。

- 牛從腳下確認原址已無食物，或在 4 格內以額外視線直接看清原方塊已換成無液體且不可食用的方塊，才記一次落空。近距離確認僅適用 ADAPTIVE。ADAPTIVE 在下一次搜尋決策多掃描一排視線，腳下落空時向下 12 度，接近途中確認時向下 8 度，視野內相對偏角為 0、±30、±60 度，最遠 12 格。一般視線已有食物或發現威脅時略過。最後一輪在 ADAPTIVE 前往已看見的食物時，若一般視線未命中食物，就補一條指向該方塊上表面的視線。須在 12 格、左右各 60 度、上下各 30 度內，看不見時不能靠這條視線保留目標。累計的 `rescan_rays` 只計落空後的扇形補看射線條數，`rescan_hits` 計至少一條命中的補看次數。只有實際進食且飢餓下降才算成功。這個比較涵蓋記憶修正和落空後的搜尋策略，無法單獨推論模型權重的效果。
- 初次避險與解除探測分開。牛在原點受傷後，隔一道玻璃牆在區外等候 2,420 刻。測避險時移除牆，讓飢餓的牛前往草地，按原規則記錄再次受傷和進食。解除探測另用一隻固定 UUID 的牛，原點同樣受傷一次。休息狀態下移到原點 25 刻，再移到區外 60 刻，期間不放食物。要求兩段都有決策，等待期間沒有提前記錄安全通行。預期 OFF 維持零筆、PLACES 保留一筆，ADAPTIVE 的一筆危險記憶消退且只增加一次安全通過。三組都符合才算該世界通過。此項只測安全通行的記憶更新，不能證明牛會主動回到已解除的危險區。
- 效能測試各場依序啟動。使用同機 0.6.1 與本版 ADAPTIVE 各一輪，在同一組 100、300、600、1,000 隻牛與村民混合負載下比較，沿用本文開頭的成本門檻。另在本版 OFF、ADAPTIVE 各測模擬玩家附近、交戰、密集回訪和集體落空。集體落空用另外 32 隻牛，在原地進食後把草地移開，記錄補看與再次進食。集體落空取移草後的首 100 刻，包含剛落空時的視線工作。其他場景取 120 刻的末 100 刻。第一輪發現集體落空時有牛已選擇進食但飢餓仍未降低，第二輪保留原始取樣，再將集體落空與密集回訪都追蹤到第 300 刻。每段用遊戲時間核對。

### 重現 0.7.9

先備妥 0.6.1 的 `build/v061.jar`。各負載測試須依序執行，行為測試使用不同目錄與埠號。下列 `memory_report.py` 會檢查已收錄的資料。重跑時請換成上一行印出的報告路徑。

```bash
./build.sh
./test.sh
python3 -B tools/places_test.py
python3 -B tools/memory_benchmark.py --seeds 7911 7912 7913
python3 -B tools/memory_report.py docs/benchmarks/v079/memory.json
python3 -B tools/scale_test.py --jar build/v061.jar --label base079 --profile auto --workers 1 --large --realtime 20
python3 -B tools/scale_test.py --label adaptive079 --memory adaptive --profile auto --workers 1 --large --realtime 20
python3 -B tools/scale_compare.py --memory-gate build/v061/benchmark-base079.json build/v061/benchmark-adaptive079.json
python3 -B tools/memory_load.py --memory off
python3 -B tools/memory_load.py --memory adaptive
```

實測時分別在本機埠號 25591、25592、25593 執行單一種子，將三份報告傳給 `memory_report.py` 合併。首次找回食物時，相同的舊址進入次數仍可有不同的確認落空次數。舊址進入是取樣時進入 1.25 格內，`misses` 是已確認無食物的次數。兩者各自列出，沿用原先以進入次數與實際進食時間比較的門檻。

## v0.7.9.1 尋路與村莊查詢

保留 v0.7.9 的 JAR 與現行模型。第一階段新版使用加入開關前的候選 JAR，兩項優化均已開啟。用最終版重測時需加上啟動選項，JAR 雜湊會不同。兩版均設定 FULL 接管、AUTO 分級、每刻 48 次一般決策、1 條推論執行緒與 ADAPTIVE 記憶。伺服器使用相同的 Java 25、2 個可見處理器、1–3 GiB 堆積及種子 6301。每次以獨立本機世界測試，不同時跑兩個計時工作。先測舊版再測新版，第二組交換順序。這次只比較效能修正，v0.6.1 的預設啟用門檻維持原定義。

每個版本各測兩次混合負載和兩次短場景。混合負載累加到 100、300、600、1,000 隻，牛與村民各半，沒有玩家。各階段暖機 200 刻，取三段各 160 刻的加速耗時中位數。最後一階段另外在正常速度計時 20 秒。P95、P99 為最後 100 刻，與 JEPA 內部計時的取樣範圍不同。短場景獨立觀察玩家附近、戰鬥、回訪與搬遷。搬遷在第 100 刻分開列出 EAT 和已實際進食的數量，另追蹤到第 300 刻。

將原版 JAR 存成 `build/v079.jar`，再以 `./build.sh` 建置新版。以下指令從專案根目錄執行。短場景工具每次會覆寫同一份報告，跑完一場立即複製。

```bash
set -eu
measure_scale() {
    python3 -B tools/scale_test.py --label "$1" --jar "$2" --profile auto --memory adaptive --workers 1 --large --realtime 20
}
measure_load() {
    python3 -B tools/memory_load.py --jar "$2" --memory adaptive
    cp build/memory-load-adaptive.json "build/load-$1.json"
}
measure_scale before0791 build/v079.jar
measure_load before build/v079.jar
export JDK_JAVA_OPTIONS=-Djepa.search=on
measure_scale after0791 build/nano.jar
measure_load after build/nano.jar
measure_load afterb build/nano.jar
measure_scale after0791b build/nano.jar
unset JDK_JAVA_OPTIONS
measure_scale before0791b build/v079.jar
measure_load beforeb build/v079.jar
python3 -B tools/scale_compare.py build/v061/benchmark-{before0791,after0791}.json
python3 -B tools/scale_compare.py build/v061/benchmark-{before0791b,after0791b}.json
```

正確性另外以 `JDK_JAVA_OPTIONS="-Djepa.search=on -Djepa.verifySearch=true"` 分別執行 `python3 -B tools/skills_test.py` 和 `python3 -B tools/memory_load.py --memory adaptive`。此模式會以原版方法重新計算每次命中的基礎路徑類型，並核對每次走到區段搜尋的村莊查詢。任一差異即拋出例外。這些場次不計入效能對照。

### 同一世界的查詢成本

`python3 -B tools/search_probe.py` 僅在臨時測試服載入探針。從 64 個固定位置查詢一座工作站，並要求 64 隻牛分別向前方 10 格尋路，一半路上有三格寬的玻璃牆。全程凍結遊戲時間，兩種呼叫順序交替。村莊組比較原版 `PoiManager.find` 和 `Villages.nearby`。尋路組比較直接呼叫原版 `moveTo` 和啟用單次分類快取的 `moveTo`。兩者都用同一個新版 JAR、同一個世界與原版位置快取，原版呼叫也會通過未啟用的快取檢查。

每種查詢先跑 8 對暖機，再取 12 對。每批 64 次，計時區間不含比對結果的成本。逐一比對工作站有無、尋路接受與否、可達性、節點總數、每個節點的位置、類型及移動懲罰。透過 Java `ThreadMXBean` 量測伺服器主執行緒消耗的 CPU 時間和配置的位元組數。配置量代表期間內建立的物件總量，與常駐記憶體用量不同。這個測試用來分辨局部程式成本，整體效能仍以完整伺服器測試為準。

探針接著清空測試場，在同一伺服器依照混合負載的座標召喚 500 隻牛和 500 名村民。以最終版 JAR 的 `/jepa performance search` 切換兩種模式，關閉和開啟各暖機一次，之後依「關、開、開、關」跑三輪。每段加速 110 刻。指令可能在伺服器刻開始與結束事件之間生效，測試只保留每段最後 110 個有推進世界時間的完整樣本。測試在牛最早進入飢餓搜尋前結束。兩種模式共享持續移動的同一群生物，各段開始的位置與活動會變化。主執行緒計時從 Fabric 伺服器刻開始事件到結束事件，排除等待下一刻的時間。每段保留 CPU、配置量、經過時間和快取命中數，確認關閉時命中數不增加。分開報告每種模式的六個區段，避免把同一群生物當成多個獨立世界。

## v0.7.10 平地碰撞與接近食物

**先固定測法。** 使用 7920 開發試跑，7921、7922、7923 各跑四個場景和三種記憶模式。保留 v0.7.9 的時間、區域與觀察步距，另以近距確認測例隔離食物移除、液體、實體、牆和傷害。最早依舊必須在同一食物格連續兩次確認後才能計入進食。進食距離維持腳部至方塊中心 1.5 格，與原本的 EAT 判斷相同。驗收沿用首次搬遷至少兩場提早 20 刻或少一次空跑的門檻。

### 平地檢查

原版先收集這次移動可能撞到的實體。若清單非空，或有上下台階、離地、入水、邊界、未知方塊等情形，沿用原版方塊碰撞。快速路徑只接受腳部在整數高度、向下移動不超過半格、水平每軸移動不超過半格，且碰撞箱寬度不超過一格、高度不超過兩格的接管牛與村民。檢查整個掃過範圍及外圍一格所在區段的方塊種類，遇到可能伸出方塊的碰撞形狀或活動活塞就退回原版。逐格確認下層是已知的完整方塊，上方是空氣或洞穴空氣。只有在這些條件都成立時才保留水平位移、將向下位移歸零，後續移動及物理效果仍由原版處理。

`python3 -B tools/search_probe.py --feature floor` 沿用 v0.7.9.1 的同服交替程序，固定 search 關閉，只切換 floor。另加 130 刻 verify，比對同一次移動的三軸結果。最後另做跨正負區塊邊界、不同寬度、極小位移共 5,145 組幾何檢查，並在同一刻放置或拆除障礙，檢查落差、流體、半磚、柵欄、蜘蛛網、實體碰撞及跳躍的回退。實驗室不包含第三方碰撞改寫模組，不能由此推定這些模組的相容性。

### 重現

使用已建置的本機伺服器，依次執行計時工作。混合負載使用原始 0.6.1 發行包和新版本，分開測試各自的記憶模式。短場景含有測試服模擬玩家模組，須明確指定平地優化模式。驗證用逐次比對、錄製和計時場次分開。

```bash
set -eu
./build.sh
./test.sh
python3 -B tools/places_test.py
python3 -B tools/perception_test.py
JDK_JAVA_OPTIONS=-Djepa.floor=verify python3 -B tools/memory_benchmark.py --seeds 7921 7922 7923
python3 -B tools/search_probe.py --feature floor
unzip -p dist/mobmind-jepa-v0.6.1-mc26.4.zip mods/nano.jar >build/v061.jar
python3 -B tools/scale_test.py --label base0792 --profile auto --workers 1 --large --realtime 20 --jar build/v061.jar
python3 -B tools/scale_test.py --label adaptive0792 --profile auto --workers 1 --large --realtime 20 --memory adaptive
python3 -B tools/scale_compare.py build/v061/benchmark-{base0792,adaptive0792}.json --memory-gate
JDK_JAVA_OPTIONS=-Djepa.floor=on python3 -B tools/memory_load.py --memory off
JDK_JAVA_OPTIONS=-Djepa.floor=on python3 -B tools/memory_load.py --memory adaptive
```

使用 `tools/memory_report.py` 讀取實際輸出的 `memory-comparison.json`。分開啟動三個種子時可一次傳入三個檔案，附加 `--out` 匯出合併報告。封存的 7921–7923 與同服交替記錄來自 0.7.9.2 候選版。後續 0.7.10 加入安裝環境檢查和短草瞄準修正，兩版的 JAR 雜湊不同。

最終版另以 7931、7932、7933 各跑完整四場和三種模式，採自動平地模式。測試使用相同的原有條件，沒有調整搬遷門檻。可用 `python3 -B tools/memory_benchmark.py --seeds 7931 7932 7933` 重跑。兩輪的幾何場景相同，不能視為六種不同地形。
