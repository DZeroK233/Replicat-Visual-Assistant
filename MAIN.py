import time
import threading
import tkinter as tk
from PIL import Image, ImageTk
import pyautogui
from pynput import mouse, keyboard

# ================= 游戏参数配置 =================
# 棋盘参数
BOARD_START_X = 675  # 左上角 X 坐标
BOARD_START_Y = 273  # 左上角 Y 坐标
CARD_SIZE = 175  # 卡牌宽高 (已更新)
GRID_ROWS = 4  # 行数
GRID_COLS = 4  # 列数

# 卡牌之间的间距步长
# 如果卡牌紧挨着，此值等于 CARD_SIZE
# 如果卡牌之间有缝隙，此值 = 卡牌宽 + 缝隙宽
CARD_STRIDE = 175

# 翻牌等待时间 (秒)
FLIP_DELAY = 0.5


# ===============================================

class ReplicatHelper:
    def __init__(self):
        self.is_listening = False  # 默认不开启，按T开启
        self.ui_cards = {}  # 存储UI上的Label引用 {(row, col): label}
        self.card_images = {}  # 存储图片对象防止回收

        # --- GUI 初始化 ---
        self.root = tk.Tk()
        self.root.title("Replicat 视觉助手")
        self.root.attributes("-topmost", True)  # 置顶

        # 计算窗口大致大小，缩放显示 (0.6倍)，避免窗口太大占满屏幕
        # 175 * 4 = 700像素，稍微缩放一下方便看
        self.display_scale = 0.6
        win_w = int(CARD_SIZE * GRID_COLS * self.display_scale)
        win_h = int(CARD_SIZE * GRID_ROWS * self.display_scale)
        self.root.geometry(f"{win_w + 40}x{win_h + 80}")

        # 顶部状态栏
        self.status_var = tk.StringVar()
        self.status_var.set("按 'T' 开启/暂停 | 按 'Y' 重置 | 游戏内右键清除")
        tk.Label(self.root, textvariable=self.status_var, fg="blue", font=("Arial", 10, "bold")).pack(pady=5)

        # 卡牌容器
        self.grid_frame = tk.Frame(self.root)
        self.grid_frame.pack()

        # 初始化 4x4 网格
        self.init_grid_ui()

        # --- 启动监听 ---
        # 鼠标监听
        self.mouse_thread = mouse.Listener(on_click=self.on_click)
        self.mouse_thread.start()

        # 键盘监听
        self.key_thread = keyboard.Listener(on_press=self.on_press)
        self.key_thread.start()

    def init_grid_ui(self):
        """预先生成4x4的网格"""
        # 计算显示用的图片大小
        disp_size = int(CARD_SIZE * self.display_scale)

        # 生成一个灰色的占位图
        placeholder = Image.new('RGB', (disp_size, disp_size), color='#cccccc')
        self.default_img = ImageTk.PhotoImage(placeholder)

        for r in range(GRID_ROWS):
            for c in range(GRID_COLS):
                # 创建Label
                lbl = tk.Label(self.grid_frame, image=self.default_img, bd=1, relief="solid")
                lbl.grid(row=r, column=c, padx=2, pady=2)

                self.ui_cards[(r, c)] = lbl

    def on_press(self, key):
        """键盘快捷键回调"""
        try:
            if hasattr(key, 'char'):
                if key.char == 't':
                    self.is_listening = not self.is_listening
                    state = "监听中 (左键翻牌 / 右键清除)" if self.is_listening else "已暂停 (按 'T' 继续)"
                    color = "green" if self.is_listening else "red"
                    self.root.after(0, lambda: self.status_label_update(state, color))
                elif key.char == 'y':
                    self.root.after(0, self.reset_all)
        except Exception as e:
            pass

    def status_label_update(self, text, color):
        self.status_var.set(text)
        # 简单的状态提示更新，这里不更改Label颜色了，只改文字

    def reset_all(self):
        """重置所有卡牌"""
        for key in self.ui_cards:
            self.ui_cards[key].config(image=self.default_img)
        self.card_images.clear()
        print("已重置所有卡牌")

    def clear_slot(self, row, col):
        """清除单个卡槽"""
        if (row, col) in self.ui_cards:
            self.ui_cards[(row, col)].config(image=self.default_img)

    def on_click(self, x, y, button, pressed):
        """鼠标点击回调"""
        # 只有按下瞬间触发，且必须处于开启状态
        if not pressed or not self.is_listening:
            return

        # 判断是否在游戏棋盘区域内
        if x < BOARD_START_X or y < BOARD_START_Y:
            return

        # 计算相对坐标
        rel_x = x - BOARD_START_X
        rel_y = y - BOARD_START_Y

        # 计算行列索引
        col = int(rel_x / CARD_STRIDE)
        row = int(rel_y / CARD_STRIDE)

        # 边界检查 (只处理 4x4 范围内的点击)
        if 0 <= col < GRID_COLS and 0 <= row < GRID_ROWS:

            if button == mouse.Button.left:
                # 左键：启动截图
                threading.Thread(target=self.process_capture, args=(row, col)).start()

            elif button == mouse.Button.right:
                # 右键：直接清除对应位置
                self.root.after(0, lambda: self.clear_slot(row, col))

    def process_capture(self, row, col):
        """截图处理逻辑"""
        time.sleep(FLIP_DELAY)

        # 计算该格子左上角的屏幕坐标
        cell_x = BOARD_START_X + col * CARD_STRIDE
        cell_y = BOARD_START_Y + row * CARD_STRIDE

        # 截图
        region = (cell_x, cell_y, CARD_SIZE, CARD_SIZE)
        shot = pyautogui.screenshot(region=region)

        # 缩放图片以适应助手窗口
        disp_size = int(CARD_SIZE * self.display_scale)
        shot_resized = shot.resize((disp_size, disp_size), Image.Resampling.LANCZOS)

        self.root.after(0, lambda: self.update_slot(row, col, shot_resized))

    def update_slot(self, row, col, image):
        """更新GUI"""
        tk_img = ImageTk.PhotoImage(image)
        self.card_images[(row, col)] = tk_img  # 保持引用

        if (row, col) in self.ui_cards:
            self.ui_cards[(row, col)].config(image=tk_img)

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = ReplicatHelper()
    app.run()