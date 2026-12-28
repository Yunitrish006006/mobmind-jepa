# 1.0.0-alpha.7　同伴、警報與群體覓食

[牛群](herd.md)仍然使用原本的視覺接觸。開啟生態模式時，綿羊、豬、雞、山羊、哞菇與野狼也會辨認同種夥伴。只有成年、未馴服、未騎乘、清醒且可見的個體會參與。幼體的[親子照護](families.md)另行運作。

| 啟動參數 | 生態模式的新增行為 |
|---|---|
| `-Djepa.social=off` | 預設值，不建立這套同伴搜尋 |
| `-Djepa.social=familiar` | 認得同伴、主動靠攏、跟向正在進食或追獵的同伴 |
| `-Djepa.social=alarm` | 加入單跳警報，仍需依物種辨認天敵 |

每隻動物每 20 刻最多搜尋一次，候選上限 12 隻，範圍 8 格。查詢後清除實體參考。3 格內可見的同伴每 20 刻最多加一級，達 3 級後可影響下一次決策，最高 6 級。個體最多記得 8 名同伴，每隔 200 刻沒接觸降低一級。搜尋期間不會強制載入區塊。

- 需要進食、周遭找不到食物時，動物可以靠近正在進食的熟悉同伴。野狼可以跟向正在追獵的同伴。只參考當時看見的同伴位置。靠近後仍需自行看見食物、扣取存量或實際命中獵物。
- 警報只由直接目擊者發出。接收者須在 6 格內看見熟悉的發送者，警報須未滿 15 刻。轉達的內容只有逃離方向。接收者不能接力轉發。警報從目擊起算 20 刻過期，下一次決策檢查。直接威脅、受傷、正在進食、休息和照看幼體等情況優先。
- `/jepa inspect` 的 `company_strength` 表示最強的熟悉度，`company_scans` 是搜尋次數，`company_alerts` 和 `company_id` 顯示接受的警報數和當前發送者。`company_moves`、`company_meals`、`pack_assists` 是選擇靠近、跟向食物或協助追獵的決策次數。實際吃到多少另看 `consumed`。

[隔離服試驗](../RESULTS.md)中的羊群使用固定位置和不可移動的狼來區分目擊、熟悉關係和警報傳遞。為保持觀察幾何，短暫固定羊的移速，驗證方向前恢復接收者的移速。野狼試驗固定獵物移速。以上場景不代表開放世界的勝率。

```sh
./build.sh --candidate
.venv/bin/python -B tools/ecology_stages.py --jar build/candidate/nano.jar company pack grass
taskset -c 1,3 .venv/bin/python -B tools/stage_flock_cost.py --jar build/candidate/nano.jar --output build/flock
```
