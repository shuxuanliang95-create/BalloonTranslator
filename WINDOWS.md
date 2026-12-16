# BalloonTranslator Windows 桌面版

Windows 10 / 11 x64，建议 8 GB 以上内存。运行时需要系统的 Microsoft Edge WebView2 和 Microsoft Visual C++ x64 运行库。使用 CPU 即可，无需安装 Python、Ollama 或显卡驱动。

## 离线完整版（推荐）

下载 **BalloonTranslator-Offline-Windows-x64.zip**，右键选择「全部解压」，打开解压后的文件夹，双击 **BalloonTranslator.exe**。请保持同级的 AI 文件夹和模型文件不动。解压后不需要联网下载模型。

## 小包

下载 **BalloonTranslator-Windows-x64.zip** 后解压运行。如果没有本地翻译模型，点击「下载内置模型」，等候下载约 1.13 GB 并校验。首次下载使用 Hugging Face，失败时尝试 hf-mirror.com。模型保存到 `%LOCALAPPDATA%\BalloonTranslator\AI`，下次可直接离线使用。两个版本的主程序相同。

## 使用方法

1. 选择「Hy-MT2 1.8B · 内置离线」。若本机 Ollama 已有 hy-mt2-7b，软件默认优先选中它，也可手动切回内置模型。
2. 拖入一张图片或整本 ZIP / CBZ / 7Z。点「一键翻译」即可自动识别、翻译和排版。首次加载翻译模型可能要等一会儿。想先修改识别文字和位置时，选「先校对文字框」。
3. 翻译完成后，点「打开本次结果文件夹」。单页保存图片，多页保存 ZIP。校对报告包含原文和译文，请谨慎分享。

### 校对已有译文

在「先校对文字框」里点选文字框，填入中文后该框直接排版，清空则重新机翻。删除拟声词框可以保留原画。选择原图后可用「导入本页校对稿」读入新版校对报告 JSON，尺寸必须一致，多页按当前页码取对应页。导入替换本页框，可撤回。导入的已有译文会直接排版，请核对位置和文字。

报告中 `region_overlap` 表示框重叠，较大框未写入，请缩小、拆分或删除误框。`possible_effect` 表示大块高对比背景疑似特效，请确认后按需填入中文。`layout_overflow` 表示仍放不下，请精简译文或在气泡内扩大框。上述情况计入未完成页。

输出目录为 `%LOCALAPPDATA%\BalloonTranslator\Results`。关闭窗口会停止未完成的任务并关闭内置推理进程，已保存的结果不受影响。模型只在首次使用时加载，内置引擎仅监听本机。OCR、翻译和 OpenCV 擦字都可以离线运行。未附带 LaMa、PyTorch 和 7B 模型。

如果提示模型缺失，请确认解压后存在 `AI\Hy-MT2-1.8B-Q4_K_M.gguf`。如果引擎启动失败，请检查内存和 [VC++ x64 运行库](https://aka.ms/vs/17/release/vc_redist.x64.exe)。如果窗口打不开，请检查 [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/) 和 `%LOCALAPPDATA%\BalloonTranslator\desktop.log`。

此构建未经过代码签名。请核对来源。随附 [腾讯 Hy-MT2 1.8B Q4_K_M](https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF) 及 [llama.cpp CPU b13335](https://github.com/ggml-org/llama.cpp/releases/tag/b13335) 的许可说明，详见 notices。
