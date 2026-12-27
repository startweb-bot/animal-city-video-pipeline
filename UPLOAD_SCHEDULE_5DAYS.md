# 🐾 动物城安全小课堂 · 未来 5 天抖音发布排期表（每天 2 集，共 10 集）

> 黄金发布时间推荐：**午间 12:00**（宝妈午休刷视频高峰）+ **晚间 19:30**（亲子睡前共看高峰）。
> 本机先打开 `bash start_mac_linux.sh`（Windows 双击 `start_windows.bat`）启动真实 Chrome 登录抖音后，即可在控制台点按钮上传，或直接复制下方定时发布命令一键排期！

| 天数 | 日期 | 发布时间 | 剧集编号 | 主题名称 | 成品目录 | 一键定时上传命令（本机真实 Chrome CDP） |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Day 1** | 2026-12-28 | 12:00 | 第02集 | 《刷牙大作战》 | `demos/ep02_brush_teeth` | `python uploader/douyin_uploader.py --upload demos/ep02_brush_teeth --schedule "2026-12-28 12:00" --cdp-url http://127.0.0.1:9222` |
| **Day 1** | 2026-12-28 | 19:30 | 第03集 | 《陌生人给糖果能要吗》 | `demos/ep03_stranger_candy` | `python uploader/douyin_uploader.py --upload demos/ep03_stranger_candy --schedule "2026-12-28 19:30" --cdp-url http://127.0.0.1:9222` |
| **Day 2** | 2026-12-29 | 12:00 | 第04集 | 《七步洗手法》 | `demos/ep04_wash_hands` | `python uploader/douyin_uploader.py --upload demos/ep04_wash_hands --schedule "2026-12-29 12:00" --cdp-url http://127.0.0.1:9222` |
| **Day 2** | 2026-12-29 | 19:30 | 第05集 | 《垃圾分类大挑战》 | `demos/ep05_trash_sorting` | `python uploader/douyin_uploader.py --upload demos/ep05_trash_sorting --schedule "2026-12-29 19:30" --cdp-url http://127.0.0.1:9222` |
| **Day 3** | 2026-12-30 | 12:00 | 第06集 | 《蔬菜超人打败挑食》 | `demos/ep06_eat_veggies` | `python uploader/douyin_uploader.py --upload demos/ep06_eat_veggies --schedule "2026-12-30 12:00" --cdp-url http://127.0.0.1:9222` |
| **Day 3** | 2026-12-30 | 19:30 | 第07集 | 《湿手别碰插座》 | `demos/ep07_electricity_safety` | `python uploader/douyin_uploader.py --upload demos/ep07_electricity_safety --schedule "2026-12-30 19:30" --cdp-url http://127.0.0.1:9222` |
| **Day 4** | 2026-12-31 | 12:00 | 第08集 | 《早睡才能长高高》 | `demos/ep08_sleep_early` | `python uploader/douyin_uploader.py --upload demos/ep08_sleep_early --schedule "2026-12-31 12:00" --cdp-url http://127.0.0.1:9222` |
| **Day 4** | 2026-12-31 | 19:30 | 第09集 | 《安全乘梯不蹦跳》 | `demos/ep09_elevator_safety` | `python uploader/douyin_uploader.py --upload demos/ep09_elevator_safety --schedule "2026-12-31 19:30" --cdp-url http://127.0.0.1:9222` |
| **Day 5** | 2027-01-01 | 12:00 | 第10集 | 《好朋友学会分享》 | `demos/ep10_share_toys` | `python uploader/douyin_uploader.py --upload demos/ep10_share_toys --schedule "2027-01-01 12:00" --cdp-url http://127.0.0.1:9222` |
| **Day 5** | 2027-01-01 | 19:30 | 第11集 | 《着火弯腰捂鼻找出口》 | `demos/ep11_fire_escape` | `python uploader/douyin_uploader.py --upload demos/ep11_fire_escape --schedule "2027-01-01 19:30" --cdp-url http://127.0.0.1:9222` |

> 提示：每集目录中都已同步生成 `prompts_for_jimeng_kling.txt`，后续如想将其中任意一集替换为即梦/可灵生成的 3D 皮克斯视频镜头，只需将 4 段 MP4 放入 `assets/<slug>/clips/` 后重新运行 `python run_pipeline.py --episode <slug>` 即可自动复用多角色配音与字幕！
