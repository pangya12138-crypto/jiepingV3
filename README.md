# 漫画自动截图与 PDF

新版变化：

- 已移除文字识别和 TXT 输出
- 增加“截屏等待（秒）”设置
- 点击图片后会先检测画面是否稳定，再按设定时间额外等待
- 自动关闭放大图并继续下一张、下一页
- 输出 `screenshots.pdf` 和 `pages` 图片文件夹

上传以下内容到 GitHub：

```text
comic_pdf_capture_gui.py
.github/workflows/build.yml
README.md
```

进入 Actions，运行：

```text
Build ComicPDF Capture EXE
```

构建后下载：

```text
ComicPDF_Capture_portable
```
