# 动物城儿童动画（类疯狂动物城风格）· 9:16 抖音自动生成 & 本机一键上传流水线

`animal-city-video-pipeline` —— 面向**类似《疯狂动物城》风格的原创儿童动画短视频**（1080×1920, 9:16, 30fps）的自动化生成与本机抖音创作者后台上传工作流。

> 当前仓库已从原 `liaozhai-video-pipeline` 更名为 `animal-city-video-pipeline`，即将切换为**动物城原创儿童动画**全套角色设定、剧本分镜、童趣配音与动画生成管线（原水墨阶段模板与本机抖音上传底座已保留复用）。

---

## 仓库核心能力（沿用并升级）

- **端到端生成管线**：分镜剧本生成（LLM / 内置剧本）+ 多角色神经网络配音（`edge-tts`）+ 无版权程序化配乐 + 9:16 动画渲染 / AI 图生视频（Wan2.1 / 火山即梦 Seedance / 可灵）+ 抖音安全区字幕与 `AIGC` 合规元数据封装。
- **本机一键上传工作室**：内置 `local_studio.py`（`http://127.0.0.1:8787`）与 `uploader/douyin_uploader.py`，支持一键拉起本机真实 Chrome（CDP 9222 端口）扫码登录并自动上传视频、封面、标题话题与勾选「内容由AI生成」。

---

## 快速启动

```bash
git clone https://github.com/startweb-bot/animal-city-video-pipeline.git
cd animal-city-video-pipeline

# macOS / Linux（Windows 双击 start_windows.bat）
bash start_mac_linux.sh
```
