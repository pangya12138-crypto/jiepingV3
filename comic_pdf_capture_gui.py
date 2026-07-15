from __future__ import annotations

import hashlib
import sys
import threading
import time
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image
from playwright.sync_api import (
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)


class ComicCaptureApp(tk.Tk):
    """自动点击漫画图片、截图并合并为 PDF。"""

    VIEWPORT_WIDTH = 1740
    VIEWPORT_HEIGHT = 862

    def __init__(self) -> None:
        super().__init__()

        self.title("漫画自动截图与 PDF")
        self.geometry("760x650")
        self.resizable(False, False)

        default_output = Path.home() / "Desktop" / "ComicOutput"

        self.url_var = tk.StringVar(value="https://weread.qq.com/")
        self.output_dir_var = tk.StringVar(value=str(default_output))
        self.page_wait_var = tk.StringVar(value="1.5")
        self.capture_wait_var = tk.StringVar(value="2.0")
        self.max_spreads_var = tk.StringVar(value="1000")
        self.min_area_var = tk.StringVar(value="120000")
        self.status_var = tk.StringVar(value="等待开始")

        self._continue_event = threading.Event()

        self._build_ui()

    def _build_ui(self) -> None:
        padding = {"padx": 10, "pady": 6}
        row = 0

        ttk.Label(self, text="阅读页网址").grid(
            row=row, column=0, sticky="w", **padding
        )
        ttk.Entry(
            self,
            textvariable=self.url_var,
            width=68,
        ).grid(row=row, column=1, columnspan=2, **padding)

        row += 1
        ttk.Label(self, text="输出文件夹").grid(
            row=row, column=0, sticky="w", **padding
        )
        ttk.Entry(
            self,
            textvariable=self.output_dir_var,
            width=54,
        ).grid(row=row, column=1, **padding)
        ttk.Button(
            self,
            text="选择",
            command=self.choose_output_directory,
        ).grid(row=row, column=2, **padding)

        row += 1
        ttk.Label(self, text="翻页等待（秒）").grid(
            row=row, column=0, sticky="w", **padding
        )
        ttk.Entry(
            self,
            textvariable=self.page_wait_var,
            width=15,
        ).grid(row=row, column=1, sticky="w", **padding)
        ttk.Label(
            self,
            text="点击“下一页”后等待",
        ).grid(row=row, column=2, sticky="w", **padding)

        row += 1
        ttk.Label(self, text="截屏等待（秒）").grid(
            row=row, column=0, sticky="w", **padding
        )
        ttk.Entry(
            self,
            textvariable=self.capture_wait_var,
            width=15,
        ).grid(row=row, column=1, sticky="w", **padding)
        ttk.Label(
            self,
            text="图片放大并稳定后额外等待",
        ).grid(row=row, column=2, sticky="w", **padding)

        row += 1
        ttk.Label(self, text="最大跨页数").grid(
            row=row, column=0, sticky="w", **padding
        )
        ttk.Entry(
            self,
            textvariable=self.max_spreads_var,
            width=15,
        ).grid(row=row, column=1, sticky="w", **padding)

        row += 1
        ttk.Label(self, text="图片最小面积").grid(
            row=row, column=0, sticky="w", **padding
        )
        ttk.Entry(
            self,
            textvariable=self.min_area_var,
            width=15,
        ).grid(row=row, column=1, sticky="w", **padding)
        ttk.Label(
            self,
            text="识别不到图片时可调低到 80000",
        ).grid(row=row, column=2, sticky="w", **padding)

        row += 1
        self.open_button = ttk.Button(
            self,
            text="打开 Microsoft Edge",
            command=self.start_browser,
        )
        self.open_button.grid(row=row, column=0, columnspan=3, pady=14)

        row += 1
        self.start_button = ttk.Button(
            self,
            text="已经登录并进入正文第一页，开始自动处理",
            command=self.signal_start,
            state="disabled",
        )
        self.start_button.grid(row=row, column=0, columnspan=3, pady=6)

        row += 1
        ttk.Separator(self).grid(
            row=row,
            column=0,
            columnspan=3,
            sticky="ew",
            padx=10,
            pady=10,
        )

        row += 1
        instructions = (
            "程序流程：\n"
            "1. 打开 Edge 后，手动登录并进入正文第一页。\n"
            "2. 程序自动识别当前页面里的大图片，并按从左到右排序。\n"
            "3. 逐张点击，等待图片放大并稳定后截图。\n"
            "4. 截图后自动按 Escape，并点击黑色空白区域关闭放大层。\n"
            "5. 当前页处理完成后自动点击“下一页”。\n"
            "6. 最终生成 screenshots.pdf 和 pages 图片文件夹。\n\n"
            "仅用于你拥有、已购买且平台允许离线保存的内容。"
        )
        ttk.Label(
            self,
            text=instructions,
            justify="left",
        ).grid(
            row=row,
            column=0,
            columnspan=3,
            sticky="w",
            padx=18,
            pady=6,
        )

        row += 1
        ttk.Label(
            self,
            textvariable=self.status_var,
            wraplength=700,
        ).grid(
            row=row,
            column=0,
            columnspan=3,
            sticky="w",
            padx=18,
            pady=12,
        )

    def choose_output_directory(self) -> None:
        selected = filedialog.askdirectory(
            initialdir=self.output_dir_var.get()
        )
        if selected:
            self.output_dir_var.set(selected)

    def signal_start(self) -> None:
        self._continue_event.set()
        self.start_button.config(state="disabled")
        self.status_var.set("正在自动截图，请不要操作浏览器。")

    def start_browser(self) -> None:
        try:
            page_wait = float(self.page_wait_var.get())
            capture_wait = float(self.capture_wait_var.get())
            max_spreads = int(self.max_spreads_var.get())
            min_area = int(self.min_area_var.get())

            if page_wait < 0 or capture_wait < 0:
                raise ValueError
            if max_spreads <= 0 or min_area <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror(
                "参数错误",
                "等待时间、最大跨页数或图片最小面积格式不正确。",
            )
            return

        url = self.url_var.get().strip()
        output_dir = Path(self.output_dir_var.get().strip())

        if not url:
            messagebox.showerror("参数错误", "阅读页网址不能为空。")
            return

        self.open_button.config(state="disabled")
        self.start_button.config(state="normal")
        self.status_var.set(
            "正在打开 Edge。请登录，并进入漫画正文第一页。"
        )

        args = (
            url,
            output_dir,
            page_wait,
            capture_wait,
            max_spreads,
            min_area,
        )
        threading.Thread(
            target=self.worker,
            args=args,
            daemon=True,
        ).start()

    def set_status(self, text: str) -> None:
        self.after(0, lambda: self.status_var.set(text))

    def finish(self, success: bool, text: str) -> None:
        def done() -> None:
            self.open_button.config(state="normal")
            self.start_button.config(state="disabled")
            self.status_var.set(text)

            if success:
                messagebox.showinfo("完成", text)
            else:
                messagebox.showerror("失败", text)

        self.after(0, done)

    @staticmethod
    def images_to_pdf(
        image_paths: list[Path],
        output_path: Path,
    ) -> None:
        if not image_paths:
            raise RuntimeError("没有截取到任何图片。")

        opened_images: list[Image.Image] = []

        try:
            for image_path in image_paths:
                opened_images.append(
                    Image.open(image_path).convert("RGB")
                )

            first = opened_images[0]
            rest = opened_images[1:]

            first.save(
                output_path,
                "PDF",
                save_all=True,
                append_images=rest,
                resolution=150,
            )
        finally:
            for image in opened_images:
                image.close()

    @staticmethod
    def candidate_image_script(min_area: int) -> str:
        """
        返回当前页面中两个主要漫画图片。

        网站可能同时用 img、canvas、svg 或 role=img 表示同一张图，
        所以不能只按坐标完全相同去重。这里使用重叠率去重，
        并且最多保留左右两张面积最大的独立图片。
        """
        return f"""
        () => {{
            const minimumArea = {min_area};
            const selectors = ['img', 'canvas', 'svg', '[role="img"]'];
            const raw = [];

            function intersectionRatio(a, b) {{
                const left = Math.max(a.left, b.left);
                const top = Math.max(a.top, b.top);
                const right = Math.min(a.right, b.right);
                const bottom = Math.min(a.bottom, b.bottom);

                const width = Math.max(0, right - left);
                const height = Math.max(0, bottom - top);
                const intersection = width * height;
                const smaller = Math.min(a.area, b.area);

                return smaller > 0 ? intersection / smaller : 0;
            }}

            for (const element of document.querySelectorAll(selectors.join(','))) {{
                const rect = element.getBoundingClientRect();
                const style = getComputedStyle(element);

                if (rect.width < 180 || rect.height < 220) continue;
                if (rect.width * rect.height < minimumArea) continue;
                if (rect.bottom < 80 || rect.top > innerHeight - 40) continue;
                if (rect.right < innerWidth * 0.08) continue;
                if (rect.left > innerWidth * 0.92) continue;

                if (
                    style.display === 'none' ||
                    style.visibility === 'hidden' ||
                    Number(style.opacity) < 0.15
                ) continue;

                raw.push({{
                    x: rect.left + rect.width / 2,
                    y: rect.top + rect.height / 2,
                    left: rect.left,
                    top: rect.top,
                    right: rect.right,
                    bottom: rect.bottom,
                    width: rect.width,
                    height: rect.height,
                    area: rect.width * rect.height
                }});
            }}

            // 先保留面积大的元素，避免同一图片的内层小元素重复入选。
            raw.sort((a, b) => b.area - a.area);

            const distinct = [];
            for (const item of raw) {{
                const duplicate = distinct.some(existing =>
                    intersectionRatio(item, existing) >= 0.80
                );

                if (!duplicate) {{
                    distinct.push(item);
                }}

                if (distinct.length >= 2) break;
            }}

            // 最终按从左到右排序。
            distinct.sort((a, b) => a.left - b.left || a.top - b.top);
            return distinct;
        }}
        """

    @staticmethod
    def largest_visible_image_script() -> str:
        """
        找到放大层中当前可见面积最大的图片元素。
        """
        return """
        () => {
            const selectors = [
                'img',
                'canvas',
                'svg',
                '[role="img"]'
            ];

            let best = null;

            for (const element of document.querySelectorAll(selectors.join(','))) {
                const rect = element.getBoundingClientRect();
                const style = getComputedStyle(element);

                if (rect.width < 250 || rect.height < 300) continue;
                if (rect.bottom <= 0 || rect.top >= innerHeight) continue;
                if (
                    style.display === 'none' ||
                    style.visibility === 'hidden' ||
                    Number(style.opacity) < 0.2
                ) continue;

                const visibleWidth = Math.max(
                    0,
                    Math.min(rect.right, innerWidth) - Math.max(rect.left, 0)
                );

                const visibleHeight = Math.max(
                    0,
                    Math.min(rect.bottom, innerHeight) - Math.max(rect.top, 0)
                );

                const visibleArea = visibleWidth * visibleHeight;

                if (!best || visibleArea > best.area) {
                    best = {
                        left: rect.left,
                        top: rect.top,
                        width: rect.width,
                        height: rect.height,
                        area: visibleArea
                    };
                }
            }

            return best;
        }
        """

    def wait_until_visual_stable(
        self,
        page,
        extra_wait: float,
        timeout: float = 8.0,
    ) -> None:
        """
        连续检测可视区域截图是否稳定。
        稳定后，再额外等待用户设置的时间。
        """
        start = time.time()
        previous_hash: str | None = None
        stable_count = 0

        while time.time() - start < timeout:
            screenshot_bytes = page.screenshot(full_page=False)
            current_hash = hashlib.sha256(
                screenshot_bytes
            ).hexdigest()

            if current_hash == previous_hash:
                stable_count += 1
                if stable_count >= 2:
                    break
            else:
                stable_count = 0
                previous_hash = current_hash

            time.sleep(0.35)

        if extra_wait > 0:
            time.sleep(extra_wait)

    def close_enlarged_image(self, page) -> None:
        """
        尽可能可靠地关闭放大图。

        某些阅读器中，“下一页”按钮在遮罩下面仍然算 visible，
        因此不能只用 is_visible() 判断遮罩是否关闭。
        这里会：
        1. 连续按两次 Escape；
        2. 根据放大图位置，点击真正位于图片外侧的遮罩区域；
        3. 同时派发 pointer/mouse/click 事件；
        4. 检查页面是否重新出现至少两张正文大图。
        """
        for _ in range(2):
            page.keyboard.press("Escape")
            time.sleep(0.25)

        viewport = page.viewport_size or {
            "width": self.VIEWPORT_WIDTH,
            "height": self.VIEWPORT_HEIGHT,
        }
        width = float(viewport["width"])
        height = float(viewport["height"])

        enlarged = page.evaluate(
            self.largest_visible_image_script()
        )

        candidate_points: list[tuple[float, float]] = []

        if enlarged:
            left = float(enlarged["left"])
            top = float(enlarged["top"])
            right = left + float(enlarged["width"])
            bottom = top + float(enlarged["height"])

            # 优先点击离放大图最近、但明确在图片外面的区域。
            candidate_points.extend([
                (max(8, left - 30), min(height - 8, max(8, top + enlarged["height"] / 2))),
                (min(width - 8, right + 30), min(height - 8, max(8, top + enlarged["height"] / 2))),
                (min(width - 8, max(8, left + enlarged["width"] / 2)), max(8, top - 25)),
                (min(width - 8, max(8, left + enlarged["width"] / 2)), min(height - 8, bottom + 25)),
            ])

        # 通用备用点。
        candidate_points.extend([
            (20, height / 2),
            (width - 20, height / 2),
            (width / 2, 20),
            (width / 2, height - 20),
            (20, 20),
            (width - 20, 20),
        ])

        # 去重并限制在视口内。
        unique_points: list[tuple[float, float]] = []
        seen: set[tuple[int, int]] = set()
        for x, y in candidate_points:
            x = min(width - 5, max(5, x))
            y = min(height - 5, max(5, y))
            key = (round(x), round(y))
            if key not in seen:
                seen.add(key)
                unique_points.append((x, y))

        click_script = """
        ({x, y}) => {
            const target = document.elementFromPoint(x, y);
            if (!target) return false;

            const options = {
                bubbles: true,
                cancelable: true,
                composed: true,
                clientX: x,
                clientY: y,
                button: 0,
                buttons: 1
            };

            for (const type of [
                'pointerdown',
                'mousedown',
                'pointerup',
                'mouseup',
                'click'
            ]) {
                const EventClass = type.startsWith('pointer')
                    ? PointerEvent
                    : MouseEvent;
                target.dispatchEvent(new EventClass(type, options));
            }

            if (typeof target.click === 'function') {
                target.click();
            }
            return true;
        }
        """

        for x, y in unique_points:
            try:
                # 真实鼠标点击一次。
                page.mouse.click(x, y)
                time.sleep(0.2)

                # 再通过 DOM 派发完整事件链，兼容只监听遮罩事件的网站。
                page.evaluate(click_script, {"x": x, "y": y})
                time.sleep(0.4)

                # 遮罩关闭后，正文双页通常会重新出现至少两张大图。
                candidates = page.evaluate(
                    self.candidate_image_script(60000)
                )
                if len(candidates) >= 2:
                    return
            except Exception:
                continue

        # 最后再尝试一次 Escape，防止网站动画尚未结束。
        page.keyboard.press("Escape")
        time.sleep(0.5)

    def capture_enlarged_image(
        self,
        page,
        output_path: Path,
    ) -> None:
        rect = page.evaluate(
            self.largest_visible_image_script()
        )

        if not rect:
            page.screenshot(
                path=str(output_path),
                full_page=False,
            )
            return

        x = max(0, float(rect["left"]))
        y = max(0, float(rect["top"]))

        width = min(
            float(rect["width"]),
            self.VIEWPORT_WIDTH - x,
        )
        height = min(
            float(rect["height"]),
            self.VIEWPORT_HEIGHT - y,
        )

        if width < 50 or height < 50:
            page.screenshot(
                path=str(output_path),
                full_page=False,
            )
            return

        page.screenshot(
            path=str(output_path),
            clip={
                "x": x,
                "y": y,
                "width": width,
                "height": height,
            },
        )

    def next_button_is_disabled(self, next_button) -> bool:
        classes = (
            next_button.get_attribute("class") or ""
        ).lower()

        aria_disabled = next_button.get_attribute(
            "aria-disabled"
        )

        disabled_attribute = next_button.get_attribute(
            "disabled"
        )

        return (
            "disabled" in classes
            or aria_disabled == "true"
            or disabled_attribute is not None
        )

    def worker(
        self,
        url: str,
        output_dir: Path,
        page_wait: float,
        capture_wait: float,
        max_spreads: int,
        min_area: int,
    ) -> None:
        output_dir.mkdir(parents=True, exist_ok=True)

        pages_dir = output_dir / "pages"
        pages_dir.mkdir(exist_ok=True)

        for old_file in pages_dir.glob("*.png"):
            try:
                old_file.unlink()
            except OSError:
                pass

        captured_images: list[Path] = []
        image_number = 1

        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
                    channel="msedge",
                    headless=False,
                    args=["--start-maximized"],
                )

                context = browser.new_context(
                    viewport={
                        "width": self.VIEWPORT_WIDTH,
                        "height": self.VIEWPORT_HEIGHT,
                    },
                    device_scale_factor=1,
                )

                page = context.new_page()
                page.goto(
                    url,
                    wait_until="domcontentloaded",
                )

                self._continue_event.clear()
                self._continue_event.wait()

                previous_page_hash: str | None = None

                for spread_number in range(
                    1,
                    max_spreads + 1,
                ):
                    time.sleep(page_wait)

                    # 用页面实际画面判断是否翻页成功，而不是用元素坐标判断。
                    # 不同页的左右图位置通常相同，旧逻辑会误判为重复页面。
                    current_page_bytes = page.screenshot(full_page=False)
                    current_page_hash = hashlib.sha256(
                        current_page_bytes
                    ).hexdigest()

                    if (
                        previous_page_hash is not None
                        and current_page_hash == previous_page_hash
                    ):
                        self.set_status(
                            "翻页后画面没有变化，可能已到末页，自动停止。"
                        )
                        break

                    previous_page_hash = current_page_hash

                    candidates = page.evaluate(
                        self.candidate_image_script(min_area)
                    )

                    if candidates:
                        for index, candidate in enumerate(
                            candidates,
                            start=1,
                        ):
                            self.set_status(
                                f"第 {spread_number} 跨页，"
                                f"第 {index}/{len(candidates)} 张："
                                "正在点击并等待画面稳定。"
                            )

                            page.mouse.click(
                                candidate["x"],
                                candidate["y"],
                            )

                            self.wait_until_visual_stable(
                                page,
                                capture_wait,
                            )

                            output_path = (
                                pages_dir
                                / f"{image_number:04d}.png"
                            )

                            self.capture_enlarged_image(
                                page,
                                output_path,
                            )

                            captured_images.append(
                                output_path
                            )
                            image_number += 1

                            self.close_enlarged_image(page)

                    else:
                        self.set_status(
                            f"第 {spread_number} 跨页未识别到大图，"
                            "保存当前视口截图。"
                        )

                        output_path = (
                            pages_dir
                            / f"{image_number:04d}_spread.png"
                        )

                        page.screenshot(
                            path=str(output_path),
                            full_page=False,
                        )

                        captured_images.append(output_path)
                        image_number += 1

                    next_button = page.get_by_text(
                        "下一页",
                        exact=True,
                    ).last

                    if (
                        next_button.count() == 0
                        or not next_button.is_visible()
                    ):
                        self.set_status(
                            "没有找到“下一页”按钮，自动停止。"
                        )
                        break

                    if self.next_button_is_disabled(
                        next_button
                    ):
                        self.set_status(
                            "“下一页”已禁用，已到末页。"
                        )
                        break

                    try:
                        next_button.click(timeout=5000)
                    except PlaywrightTimeoutError:
                        self.set_status(
                            "点击“下一页”超时，自动停止。"
                        )
                        break

                    time.sleep(page_wait)

                browser.close()

            pdf_path = output_dir / "screenshots.pdf"

            self.images_to_pdf(
                captured_images,
                pdf_path,
            )

            self.finish(
                True,
                f"完成，共保存 {len(captured_images)} 张。\n"
                f"PDF：{pdf_path}\n"
                f"单张图片：{pages_dir}",
            )

        except Exception as exc:
            self.finish(
                False,
                f"运行失败：{exc}",
            )


if __name__ == "__main__":
    app = ComicCaptureApp()
    app.mainloop()
