# BalloonTranslator 漫画翻译桌面版

适用于 Windows 10 / 11 x64，使用 Microsoft Edge WebView2。解压整个压缩包，双击 **BalloonTranslator.exe**。单文件程序首次启动需要几秒钟解压运行环境。无需安装 Python，也无需运行批处理文件。

1. 在本机启动 Ollama，软件会优先选中已有的 `hy-mt2-7b`。如果先开了翻译软件，等 Ollama 运行后点「重新检测」。
2. 拖入一张图片或整本 ZIP / CBZ / 7Z，点击「一键翻译」。想调整识别文字和框的位置时选「先校对文字框」，确认后再翻译。
3. 完成后点「打开本次结果文件夹」。单页保存图片，多页保存 ZIP。校对报告包含识别文字和译文，请谨慎分享。

普通对白采用半粗体，短促的强烈反问和感叹会加粗。细长气泡使用竖排，其他气泡以横排为主。横排尽量保留完整的数字和标点，竖排两位半角数字在同一格并排显示。字号随文字框自动调整。

默认保存目录为 `%LOCALAPPDATA%\BalloonTranslator\Results`，退出后结果仍然保留。中途关闭窗口会停止尚未完成的任务。若启动出错，请查看 `%LOCALAPPDATA%\BalloonTranslator\desktop.log`，并检查 [WebView2 运行时](https://developer.microsoft.com/microsoft-edge/webview2/)。

软件使用随包 OCR 模型、本机 Ollama 接口和 OpenCV 擦字。请使用本地模型。桌面包没有附带 Ollama、翻译模型、PyTorch 或 LaMa。需要 LaMa 或第三方 API 时可继续使用源码版。

此构建未经过代码签名。请确认下载来源与构建记录。相关字体和 OCR 模型授权说明见 notices 目录。
