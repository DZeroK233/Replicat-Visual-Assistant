import time
import threading
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageTk
import pyautogui
from pynput import mouse, keyboard

# ================= 预设配置库 =================
# 格式: (列数, 行数): (起始X, 起始Y, 卡牌尺寸)
# 注意: 这里的 Key 是 (cols, rows)
LAYOUT_PRESETS = {
    (4, 4): (675, 273, 175),  # 之前的 4x4 数据
    (5, 4): (592, 289, 175),
    (6, 4): (550, 300, 150),  # 新的 6x4 数据
}

# 默认缺省值 (如果输入的行列没有预设，就用这个)
DEFAULT_CONFIG = (592, 289, 175)


# ============================================

class ReplicatHelper:
    def __init__(self):
        self.is_listening = False
        self.ui_labels = {}
        self.raw_images = {}
        self.tk_images = {}

        # 当前游戏参数
        self.cols = 5
        self.rows = 4
        self.start_x = 0
        self.start_y = 0
        self.card_size = 0  # 既是宽也是高，也是步长
        self.current_zoom = 0.6

        # --- GUI 初始化 ---
        self.root = tk.Tk()
        self.root.title("Replicat 视觉助手（B站零号稳态二极管）")
        self.root.attributes("-topmost", True)

        # 1. 参数设置区域 (两行)
        self.control_frame = tk.Frame(self.root, bd=2, relief="groove")
        self.control_frame.pack(pady=5, fill="x", padx=5)

        # 第一行: 行列设置 + 应用按钮
        frame_row1 = tk.Frame(self.control_frame)
        frame_row1.pack(fill="x", pady=2)

        tk.Label(frame_row1, text="列:").pack(side="left")
        self.entry_cols = tk.Entry(frame_row1, width=3)
        self.entry_cols.pack(side="left", padx=2)

        tk.Label(frame_row1, text="行:").pack(side="left")
        self.entry_rows = tk.Entry(frame_row1, width=3)
        self.entry_rows.pack(side="left", padx=2)

        tk.Button(frame_row1, text="应用布局", command=self.apply_layout, bg="#d0e0ff").pack(side="left", padx=10)

        # 缩放滑块放右边
        tk.Label(frame_row1, text="视图缩放:").pack(side="left", padx=(10, 0))
        self.scale_zoom = tk.Scale(frame_row1, from_=0.2, to=1.0, resolution=0.05, orient="horizontal",
                                   command=self.on_zoom_change, length=80, showvalue=0)
        self.scale_zoom.set(self.current_zoom)
        self.scale_zoom.pack(side="left")

        # 第二行: 坐标微调 (高级设置)
        frame_row2 = tk.Frame(self.control_frame)
        frame_row2.pack(fill="x", pady=2)

        tk.Label(frame_row2, text="起点X:").pack(side="left")
        self.entry_x = tk.Entry(frame_row2, width=5)
        self.entry_x.pack(side="left")

        tk.Label(frame_row2, text=" Y:").pack(side="left")
        self.entry_y = tk.Entry(frame_row2, width=5)
        self.entry_y.pack(side="left")

        tk.Label(frame_row2, text=" 尺寸:").pack(side="left")
        self.entry_size = tk.Entry(frame_row2, width=4)
        self.entry_size.pack(side="left")

        tk.Label(frame_row2, text="(修改后需再次点应用)", fg="gray", font=("Arial", 8)).pack(side="left", padx=5)

        # 2. 状态栏
        self.status_var = tk.StringVar()
        self.lbl_status = tk.Label(self.root, textvariable=self.status_var, fg="blue", font=("Arial", 10, "bold"))
        self.lbl_status.pack()

        # 3. 网格容器
        self.grid_frame = tk.Frame(self.root)
        self.grid_frame.pack(padx=10, pady=10)

        # --- 初始化默认值 ---
        # 默认设为 5列 4行，并加载预设（如果有）或默认值
        self.set_entries(5, 4, *DEFAULT_CONFIG)
        self.apply_layout()  # 应用一次初始化

        # --- 监听线程 ---
        self.mouse_thread = mouse.Listener(on_click=self.on_click)
        self.mouse_thread.start()

        self.key_thread = keyboard.Listener(on_press=self.on_press)
        self.key_thread.start()

        self.status_label_update("按 'T' 开始监听 | 'Y' 重置 | 游戏内左键截图右键清除", "blue")

    def set_entries(self, c, r, x, y, s):
        """辅助函数：填充输入框"""
        self.entry_cols.delete(0, tk.END);
        self.entry_cols.insert(0, str(c))
        self.entry_rows.delete(0, tk.END);
        self.entry_rows.insert(0, str(r))
        self.entry_x.delete(0, tk.END);
        self.entry_x.insert(0, str(x))
        self.entry_y.delete(0, tk.END);
        self.entry_y.insert(0, str(y))
        self.entry_size.delete(0, tk.END);
        self.entry_size.insert(0, str(s))

    def apply_layout(self):
        """应用当前设置，如果有预设则自动覆盖坐标"""
        try:
            # 1. 获取行列
            new_c = int(self.entry_cols.get())
            new_r = int(self.entry_rows.get())

            # 2. 检查是否有预设 (如果用户手动改了坐标框，我们以坐标框为准
            # 逻辑：如果行列变了，就查预设；如果行列没变，就读输入框)

            # 先读取当前输入框里的坐标值作为候选
            cand_x = int(self.entry_x.get())
            cand_y = int(self.entry_y.get())
            cand_s = int(self.entry_size.get())

            preset = LAYOUT_PRESETS.get((new_c, new_r))

            if (new_c != self.cols or new_r != self.rows) and preset:
                cand_x, cand_y, cand_s = preset
                # 更新界面显示
                self.entry_x.delete(0, tk.END);
                self.entry_x.insert(0, str(cand_x))
                self.entry_y.delete(0, tk.END);
                self.entry_y.insert(0, str(cand_y))
                self.entry_size.delete(0, tk.END);
                self.entry_size.insert(0, str(cand_s))
                print(f"检测到预设布局 {new_c}x{new_r}，已自动应用参数。")

            # 3. 应用参数
            self.cols = new_c
            self.rows = new_r
            self.start_x = cand_x
            self.start_y = cand_y
            self.card_size = cand_s

            # 4. 重置数据
            self.raw_images.clear()
            self.init_grid_ui()
            self.status_label_update(f"布局已更新: {self.cols}x{self.rows}, Size:{self.card_size}", "green")

        except ValueError:
            messagebox.showerror("错误", "请输入有效的整数")

    def init_grid_ui(self):
        """生成网格"""
        for widget in self.grid_frame.winfo_children():
            widget.destroy()
        self.ui_labels.clear()
        self.tk_images.clear()

        for r in range(self.rows):
            for c in range(self.cols):
                lbl = tk.Label(self.grid_frame, bd=1, relief="solid")
                lbl.grid(row=r, column=c, padx=2, pady=2)
                self.ui_labels[(r, c)] = lbl

        self.refresh_ui_images()

    def on_zoom_change(self, val):
        self.current_zoom = float(val)
        self.refresh_ui_images()

    def refresh_ui_images(self):
        """刷新显示"""
        display_size = int(self.card_size * self.current_zoom)
        if display_size < 1: display_size = 1

        # 占位图
        placeholder_tk = ImageTk.PhotoImage(Image.new('RGB', (display_size, display_size), '#cccccc'))
        self.tk_images["default"] = placeholder_tk

        for r in range(self.rows):
            for c in range(self.cols):
                key = (r, c)
                if key not in self.ui_labels: continue
                lbl = self.ui_labels[key]

                if key in self.raw_images:
                    # 缩放原图
                    resized = self.raw_images[key].resize((display_size, display_size), Image.Resampling.LANCZOS)
                    tk_img = ImageTk.PhotoImage(resized)
                    self.tk_images[key] = tk_img
                    lbl.config(image=tk_img, width=display_size, height=display_size)
                else:
                    lbl.config(image=placeholder_tk, width=display_size, height=display_size)

    def on_press(self, key):
        try:
            if hasattr(key, 'char'):
                if key.char == 't':
                    self.is_listening = not self.is_listening
                    state = "监听中..." if self.is_listening else "已暂停"
                    color = "green" if self.is_listening else "red"
                    self.root.after(0, lambda: self.status_label_update(state, color))
                elif key.char == 'y':
                    self.root.after(0, self.reset_all)
        except:
            pass

    def status_label_update(self, text, color):
        self.status_var.set(text)
        self.lbl_status.config(fg=color)

    def reset_all(self):
        self.raw_images.clear()
        self.refresh_ui_images()

    def clear_slot(self, row, col):
        if (row, col) in self.raw_images:
            del self.raw_images[(row, col)]
            self.refresh_ui_images()

    def on_click(self, x, y, button, pressed):
        if not pressed or not self.is_listening:
            return

        # 简单的范围判定：是否在棋盘的大致矩形内
        # 宽 = cols * size, 高 = rows * size
        board_w = self.cols * self.card_size
        board_h = self.rows * self.card_size

        if not (self.start_x <= x < self.start_x + board_w and self.start_y <= y < self.start_y + board_h):
            return

        # 计算相对位置
        rel_x = x - self.start_x
        rel_y = y - self.start_y

        col = int(rel_x / self.card_size)
        row = int(rel_y / self.card_size)

        if 0 <= col < self.cols and 0 <= row < self.rows:
            if button == mouse.Button.left:
                threading.Thread(target=self.process_capture, args=(row, col)).start()
            elif button == mouse.Button.right:
                self.root.after(0, lambda: self.clear_slot(row, col))

    def process_capture(self, row, col):
        time.sleep(0.3)  # 翻牌延迟

        # 计算截图位置 (基于当前配置的起始点和尺寸)
        cell_x = self.start_x + col * self.card_size
        cell_y = self.start_y + row * self.card_size

        shot = pyautogui.screenshot(region=(cell_x, cell_y, self.card_size, self.card_size))
        self.root.after(0, lambda: self.save_and_update(row, col, shot))

    def save_and_update(self, row, col, raw_image):
        self.raw_images[(row, col)] = raw_image
        self.refresh_ui_images()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = ReplicatHelper()
    app.run()
