# 1.0.0-alpha.6　個體記憶與多物種資料

## 遊戲中觀察

管理員使用 `/jepa memory adaptive` 開啟，`/jepa memory places` 使用簡單地點偏好，`/jepa memory off` 關閉。初始設定為關閉。切換時會清除當前追蹤目標，存檔裡的地點仍在。可用 `/execute as @e[type=sheep,sort=nearest,limit=1] run jepa inspect` 讀取一隻羊的資料。

- 延用牛的[地點記憶](memory-v07.md)。開啟生態模式後，狼和使用陸地步行或跳躍、會採食或捕獵的擴充生物也可記憶，排除三種由原版控制的殭屍變體。適用範圍依 [Species.remembers](../src/nano/Species.java) 判斷。寵物、騎乘、交易和原版任務仍有自己的接管條件。
- 每隻最多保留八個地點，四類共用容量。食物地點必須實際扣到食物才建立。狩獵地點只在獵物提供營養時建立，同一次追獵連續命中不會每擊重複加強。記憶只提供方向。真正進食仍需通過可見性、距離、食性和共用存量檢查。
- 找不到現場食物時，最多回想 24 格內、同維度且高度差不超過 3 格的地點。擴充物種沿用原版導航，路徑失敗就停止前進。100 刻沒有進展會暫緩重試。抵達舊址、現場查無食物時，自適應模式降低信心。隔牆或區塊未載入時不應扣除信心。
- 受傷會標記危險。自適應模式下，經過已超過 2,400 刻的舊傷地點並安全離開，會降低危險偏好。擴充物種看見天敵並逃離至少 4 格，最後一次目擊後 40 刻仍安全落地，可記住安全地點。下次只參考遠離天敵、偏角不超過 45 度且沒有已知危險的方向，仍由當前環境與避險決策決定路線。
- `places` 顯示有效地點數，`motion=recall` 表示循記憶尋找，`misses` 表示未找到記憶中的食物。`hunts`、`escapes`、`interrupted_escapes`、`refuge_uses` 分別計算取得營養的狩獵、確認安全、遭受傷害中斷、使用安全方向的次數。次數隨載入重置，地點會保存。[重啟試驗](benchmarks/v106/experience-630901-model.json)包含狐狸、羊、豬以及中途關閉再開啟。

## 隔離與重現

在已配置的本機環境執行。每個隔離世界使用回環位址，錄製與行為評估分開。下列目錄供新一輪結果使用。

```sh
./build.sh --candidate
jar=build/candidate/nano.jar
.venv/bin/python -B tools/stage_experience.py --jar "$jar" --output build/experience
.venv/bin/python -B tools/ecology_memory.py --jar "$jar" --output build/paired
.venv/bin/python -B tools/compare_ecology_memory.py build/paired
.venv/bin/python -B tools/capture_ecology.py --jar "$jar" --output build/capture
manifest=build/capture/manifest.json
.venv/bin/python -B -m training.evaluate_ecology --manifest "$manifest" \
  --manifest-sha256 "$(sha256sum "$manifest" | cut -d' ' -f1)" --jar "$jar" --output build/evaluation.json
```

若重用已有資料，應從先前核對的來源取得清單雜湊。本次[清單](benchmarks/v106/collection/manifest.json)的 SHA-256 為 `9ee91fe5769057afc5625782e988853692f0125bc4f3ed9710ecfeb78ca634ae`。

### 配對場景

- 行為世界 630801 至 630803。每個種子使用四個獨立世界，分別為規則、規則加自適應記憶、模型、模型加自適應記憶。每個物種的三個個體在隔離小室先進食，再把位置和朝向重設到距原食物 10 格處。固定飢餓 90%、疲勞 0%，同時觀察食物保留、移除、牆壁阻隔。180 刻內實際新增營養才算成功，另記能否辨認已移除的食物。首次攝食後可能再次耗盡，需區分之後的落空。
- 逃跑另行移除食物並將飢餓與疲勞設為 0%。使用不移動的狼，測可見、沒有狼、隔牆三種情況。豬不把狼視為威脅，作為額外對照。每 10 刻取樣至 100 刻。這裡的反應只代表開始逃跑。活狼追獵、速度差與野外成活率仍需另測。模型只在逃跑時對候選方向評分，進食資料無法證明模型改善覓食。

### 錄製與預測

每個世界只放一隻羊、一隻豬、一隻兔。來源碼依序為 7、8、10。固定每次 95 刻，生態控制器連續持有控制權才錄下五刻一筆的 JEP2。移動、跳躍與轉向依控制指令取樣。交還原版、跨維度、刻數不連續或位移達 8 格會斷開樣本。小幅瞬移仍可能混入，因此正式錄製期間不傳送個體。每段獨立核對世系、動作、射線、模型、世界、端點連續性及丟棄數，拒絕玩家或舊版來源。訓練、驗證和測試使用不同世界與佈局。這幾段只用來驗證錄製並評估現行權重，未訓練候選模型。

原本的兔子在第二個世界已來到胡蘿蔔上方，但兩次決策之間落地又起跳，跳八次仍無攝食。接近食物時停跳，落地後複查距離與可見性。複測同一世界跳兩次取得 9,180 點。三個新世界各錄製 44 筆，均無丟棄或斷點。[現行模型的預測誤差](benchmarks/v106/evaluation.json)另列於[實驗記錄](../RESULTS.md)。
