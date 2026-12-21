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

## 在本機重現

先依使用手冊完成 `./setup.sh --training` 和伺服器 EULA 設定。以下工具只在 `build/` 下使用可丟棄的測試世界，請依序執行，尤其量測效能時應避免其他工作負載。

```bash
./test.sh
python3 tools/places_test.py
python3 tools/memory_benchmark.py --baseline --seeds 7100
python3 tools/memory_benchmark.py --seeds 7201 7202 7203
python3 tools/memory_benchmark.py --seeds 7301 7302 7303 --scenarios hazard
python3 tools/memory_benchmark.py --seeds 7401 7402 7403
python3 tools/memory_report.py docs/benchmarks/v071/trials-7400.json
python3 tools/capture_species.py capture 2701:305 2702:305 2703:305
python3 tools/memory_load.py --memory off
python3 tools/memory_load.py --memory adaptive
python3 tools/scale_test.py --label v071 --profile auto --workers 1 --memory adaptive --large --realtime 20
python3 tools/scale_test.py --label v071-off --profile auto --workers 1 --memory off --large --realtime 20
```

- `places_test.py` 在 25571 檢查地點記憶的生命週期。`memory_benchmark.py` 預設使用 25572，也可指定 `--port`，每次啟動會印出專屬目錄。結果檔為 `memory-baseline.json` 或 `memory-comparison.json`。可用 `memory_report.py` 讀取一或多份完整比較結果，以 `--out` 合併。工具會檢查 JAR、模型、設定、世界、個體和場景配對。以 `trials` 分析所有配對，`actions` 只保留取樣時有變化的動作。場景結束後另做一次無傷通過的受控探測，將牛放入再移出原傷害區，`cleared_probe` 只驗證記憶修正機制，不能當成主動回訪。
- `capture_species.py` 在 25570 為每個種子建立獨立世界。使用 `capture --dry-run 2701:305` 預覽，或用 `summarize` 加上既有 JEP2 路徑檢查來源、種子和受傷標籤。錄製資料保留在各自的 `seed-*/jepa/data/`，不能直接混入正式資料或當成六物種模型已驗證。原版任務依舊略過錄製。
- `memory_load.py` 在 25573 透過獨立測試模組加入 Mojang GameTest 模擬玩家，記錄玩家附近、狼與牛交戰及集體回訪。各場景的效能窗口為 120 刻，末段取樣 100 刻。集體回訪另追蹤到第 300 刻，以進食累積增加且飢餓下降計算真正吃到的數量。測試模組只安裝在本次測試世界。模擬玩家不代表真實客戶端的網路或繪圖負載。
- `scale_test.py` 在 25569 量測大規模負載，沿用 `build/v061/` 輸出路徑。隔離世界使用 `sync-chunk-writes=false`，不更動正式伺服器設定。以 `--jar` 指向 v0.6.1 模組做對照時，移除 `--memory adaptive` 並更換標籤。失效比例採 `stale / submitted`，槽滿比例採 `rejected / (submitted + rejected)`。工作跨越量測窗口時分子與分母會有邊界誤差。
- `./test.sh` 會在獨立測試 JVM 以 Instrumentation 量測八筆記憶反序列化後的物件圖，以及同一份資料的 UTF-8 JSON 位元組。這是地點資料本身，未計入 Minecraft 實體、控制器、Fabric 附加資料容器及 NBT 標頭，與整個區域檔壓縮後的增量不同。
