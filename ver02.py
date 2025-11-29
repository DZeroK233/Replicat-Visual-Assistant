import time
import threading
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageTk
import pyautogui
from pynput import mouse, keyboard

# ================= 基础配置 =================
CARD_SIZE = 175  # 游戏内卡牌真实尺寸 (像素)
CARD_STRIDE = 175  # 卡牌步长（含间隙）
FLIP_DELAY = 0.5  # 翻牌等待时间

# 默认缩放比例 (0.5 表示 50%)
DEFAULT_ZOOM = 0.5

# === 几何中心计算 ===
# 原始参考数据: 4x4, 左上角 (675, 273)
_REF_START_X = 675
_REF_START_Y = 273
_REF_COLS = 4
_REF_ROWS = 4

# 计算屏幕上棋盘的绝对中心点
BOARD_CENTER_X = _REF_START_X + (_REF_COLS * CARD_STRIDE / 2)
BOARD_CENTER_Y = _REF_START_Y + (_REF_ROWS * CARD_STRIDE / 2)


# ===========================================

class ReplicatHelper:
    def __init__(self):
        self.is_listening = False

        # 存储 UI 控件: {(row, col): Label}
        self.ui_labels = {}

        # 存储"原始"高清截图，用于缩放时不失真: {(row, col): PIL.Image}
        self.raw_images = {}

        # 存储当前显示的 Tk图片对象，防垃圾回收: {(row, col): ImageTk}
        self.tk_images = {}

        # 默认配置
        self.cols = 5
        self.rows = 4
        self.current_zoom = DEFAULT_ZOOM  # 当前缩放比例

        # 动态计算起点
        self.current_start_x = 0
        self.current_start_y = 0
        self.recalc_coordinates()

        # --- GUI 初始化 ---
        self.root = tk.Tk()
        self.root.title("Replicat 视觉助手 (缩放版)")
        self.root.attributes("-topmost", True)

        # 1. 控制面板 Frame
        self.control_frame = tk.Frame(self.root)
        self.control_frame.pack(pady=5, fill="x")

        # [左侧] 行列设置
        frame_grid_set = tk.Frame(self.control_frame)
        frame_grid_set.pack(side="left", padx=10)

        tk.Label(frame_grid_set, text="列:").pack(side="left")
        self.entry_cols = tk.Entry(frame_grid_set, width=3)
        self.entry_cols.insert(0, str(self.cols))
        self.entry_cols.pack(side="left", padx=2)

        tk.Label(frame_grid_set, text="行:").pack(side="left")
        self.entry_rows = tk.Entry(frame_grid_set, width=3)
        self.entry_rows.insert(0, str(self.rows))
        self.entry_rows.pack(side="left", padx=2)

        tk.Button(frame_grid_set, text="重置网格", command=self.apply_grid_settings, bg="#dddddd").pack(side="left",
                                                                                                        padx=5)

        # [右侧] 缩放滑块
        frame_zoom = tk.Frame(self.control_frame)
        frame_zoom.pack(side="right", padx=10)

        tk.Label(frame_zoom, text="缩放:").pack(side="left")
        # Scale: 从 0.2 (20%) 到 1.0 (100%)
        self.scale_zoom = tk.Scale(frame_zoom, from_=0.2, to=1.0, resolution=0.05, orient="horizontal",
                                   command=self.on_zoom_change, length=100)
        self.scale_zoom.set(self.current_zoom)  # 设置初始值
        self.scale_zoom.pack(side="left")

        # 2. 状态栏
        self.status_var = tk.StringVar()
        self.status_var.set("按 'T' 开关 | 'Y' 清空")
        self.lbl_status = tk.Label(self.root, textvariable=self.status_var, fg="blue", font=("Arial", 10, "bold"))
        self.lbl_status.pack()

        # 3. 卡牌网格容器
        self.grid_frame = tk.Frame(self.root)
        self.grid_frame.pack(padx=10, pady=10)

        # 初始化界面
        self.init_grid_ui()

        # --- 监听线程 ---
        self.mouse_thread = mouse.Listener(on_click=self.on_click)
        self.mouse_thread.start()

        self.key_thread = keyboard.Listener(on_press=self.on_press)
        self.key_thread.start()

    def recalc_coordinates(self):
        """重新计算左上角"""
        self.current_start_x = int(BOARD_CENTER_X - (self.cols * CARD_STRIDE / 2))
        self.current_start_y = int(BOARD_CENTER_Y - (self.rows * CARD_STRIDE / 2))

    def apply_grid_settings(self):
        """应用行列设置"""
        try:
            c = int(self.entry_cols.get())
            r = int(self.entry_rows.get())
            if c > 8 or r > 8:
                messagebox.showwarning("提示", "行列数过大")
                return
            self.cols = c
            self.rows = r
            self.recalc_coordinates()
            self.raw_images.clear()  # 清空已保存的图片
            self.init_grid_ui()
            self.status_label_update("布局已更新", "blue")
        except ValueError:
            pass

    def on_zoom_change(self, val):
        """滑块回调：更新缩放比例并刷新界面"""
        self.current_zoom = float(val)
        self.refresh_ui_images()

    def init_grid_ui(self):
        """初始化网格控件 (Label)"""
        # 清除旧控件
        for widget in self.grid_frame.winfo_children():
            widget.destroy()
        self.ui_labels.clear()
        self.tk_images.clear()

        # 此时只需要创建空的 Label，具体的图片由 refresh_ui_images 填充
        for r in range(self.rows):
            for c in range(self.cols):
                lbl = tk.Label(self.grid_frame, bd=1, relief="solid")
                lbl.grid(row=r, column=c, padx=2, pady=2)
                self.ui_labels[(r, c)] = lbl

        # 立即根据当前缩放比例填充图片
        self.refresh_ui_images()

    def refresh_ui_images(self):
        """根据当前的 raw_images 和 current_zoom 重新生成显示用的图片"""

        # 1. 计算当前显示尺寸
        display_size = int(CARD_SIZE * self.current_zoom)
        if display_size < 1: display_size = 1

        # 2. 生成默认占位图 (灰色)
        placeholder_pil = Image.new('RGB', (display_size, display_size), color='#cccccc')
        placeholder_tk = ImageTk.PhotoImage(placeholder_pil)

        # 3. 遍历所有网格
        for r in range(self.rows):
            for c in range(self.cols):
                key = (r, c)
                if key not in self.ui_labels: continue

                label = self.ui_labels[key]

                # 如果该位置有截图记录
                if key in self.raw_images:
                    raw_img = self.raw_images[key]
                    # 基于原始高清图进行缩放，保证清晰度
                    resized_pil = raw_img.resize((display_size, display_size), Image.Resampling.LANCZOS)
                    tk_img = ImageTk.PhotoImage(resized_pil)

                    self.tk_images[key] = tk_img  # 保持引用
                    label.config(image=tk_img, width=display_size, height=display_size)
                else:
                    # 没有记录，显示默认灰图
                    # 注意：对于占位图，我们不需要为每个格子存一个副本，直接用同一个对象即可，但也需要config
                    # 为了逻辑简单，这里每次重新config
                    label.config(image=placeholder_tk, width=display_size, height=display_size)
                    # 必须保存对 placeholder_tk 的引用，否则最后一张会覆盖前面的引用导致空白？
                    # 其实 Tkinter 只要 keep reference 即可。
                    # 这里把 placeholder 存入字典的一个特殊key防止回收
                    self.tk_images["default"] = placeholder_tk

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
        self.refresh_ui_images()  # 刷新回灰色

    def clear_slot(self, row, col):
        """右键清除"""
        if (row, col) in self.raw_images:
            del self.raw_images[(row, col)]
            self.refresh_ui_images()  # 刷新单个也行，但刷新全部代码更少且也不慢

    def on_click(self, x, y, button, pressed):
        if not pressed or not self.is_listening:
            return

        if x < self.current_start_x or y < self.current_start_y:
            return

        rel_x = x - self.current_start_x
        rel_y = y - self.current_start_y
        col = int(rel_x / CARD_STRIDE)
        row = int(rel_y / CARD_STRIDE)

        if 0 <= col < self.cols and 0 <= row < self.rows:
            if button == mouse.Button.left:
                threading.Thread(target=self.process_capture, args=(row, col)).start()
            elif button == mouse.Button.right:
                self.root.after(0, lambda: self.clear_slot(row, col))

    def process_capture(self, row, col):
        time.sleep(FLIP_DELAY)

        cell_x = self.current_start_x + col * CARD_STRIDE
        cell_y = self.current_start_y + row * CARD_STRIDE

        # 截取原始尺寸 (高清)
        shot = pyautogui.screenshot(region=(cell_x, cell_y, CARD_SIZE, CARD_SIZE))

        # 存入数据层
        # 注意：这里要在主线程更新数据吗？最好是。
        # 但 raw_images 只是数据，可以在这里存，然后通知 UI 刷新
        self.root.after(0, lambda: self.save_and_update(row, col, shot))

    def save_and_update(self, row, col, raw_image):
        """保存原始图并刷新UI"""
        self.raw_images[(row, col)] = raw_image
        self.refresh_ui_images()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = ReplicatHelper()
    app.run()