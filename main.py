import sys
import cv2
import os
import torch
import numpy as np
import socket
import struct
import time  # 必须导入 time 做延时防抖
from PyQt5.QtWidgets import QApplication, QMainWindow
from PyQt5 import QtCore
from PyQt5.QtCore import QThread, pyqtSignal, Qt, QTimer
from PyQt5.QtGui import QImage, QPixmap
from ui_main import Ui_ben


class VideoThread(QThread):
    change_pixmap_signal = pyqtSignal(QImage)
    update_log_signal = pyqtSignal(str)
    update_action_signal = pyqtSignal(str)
    update_arm_status_signal = pyqtSignal(str, bool)  # 添加机械臂状态更新信号，参数：(状态, 是否自动重置)
    update_fps_signal = pyqtSignal(float)  # 添加FPS更新信号

    def __init__(self):
        super().__init__()
        self.running = True
        self.model = None
        self.sock = None
        self.sock_cmd = None  # 控制用的socket

        # 帧率控制
        self.frame_count = 0
        self.fps = 0
        self.last_fps_update = time.time()
        self.fps_update_interval = 1.0  # 每秒更新一次FPS显示，减少UI更新频率

        # --- 1. 配置信息 ---
        self.server_ip = "192.168.1.11"
        self.video_port = 6500  # 视频流端口
        self.cmd_port = 6000  # 控制指令端口

        # 性能优化参数
        self.frame_skip = 1  # 跳帧处理，1表示不跳帧，2表示每2帧处理1次
        self.frame_counter = 0
        self.process_frame = True  # 是否处理当前帧

        # 动作防抖：防止一秒发送几十次指令
        self.last_send_time = 0

        # 手势确认机制相关变量
        self.last_gesture = None  # 上一个识别到的手势
        self.gesture_count = 0    # 连续识别到相同手势的次数
        self.gesture_threshold = 10  # 提高响应速度
        self.last_gesture_time = 0  # 上次识别到手势的时间
        self.gesture_timeout = 0.8  # 手势超时时间（秒），稍微缩短

        # --- 2. 加载模型 ---
        try:
            print("系统日志：加载模型 my_model.pt ...")
            path_hubconfig = os.path.abspath('yolov5-master')
            path_weight = os.path.join(path_hubconfig, 'my_model.pt')

            if os.path.exists(path_weight):
                self.model = torch.hub.load(path_hubconfig, 'custom', path=path_weight, source='local')
                self.model.conf = 0.50  # 稍微调高一点置信度，防止误判
                print("系统日志：模型加载成功！")
            else:
                print(f"错误：找不到 {path_weight}")
        except Exception as e:
            print(f"模型加载失败: {e}")

    def connect_control(self):
        """连接控制端口 6000"""
        try:
            self.sock_cmd = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock_cmd.settimeout(2)
            self.sock_cmd.connect((self.server_ip, self.cmd_port))
            print("系统日志：控制端口(6000)连接成功！")
            self.update_log_signal.emit("控制端口连接成功！")
        except Exception as e:
            print(f"控制连接失败: {e}")
            self.update_log_signal.emit("控制连接失败，无法发送动作！")

    def run(self):
        self.running = True

        # 1. 先连接控制端口
        self.connect_control()

        # 2. 再连接视频端口
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(5)  # 连接超时
            print(f"正在连接视频流 {self.server_ip}:{self.video_port}...")
            self.sock.connect((self.server_ip, self.video_port))
            # 【关键修改1】不要设置为None，设置为2秒超时。如果2秒没收到图，就报错重连或跳过，防止卡死
            self.sock.settimeout(2.0)
            print("视频连接成功！")
        except Exception as e:
            print(f"视频连接失败: {e}")
            self.update_log_signal.emit(f"视频连接失败: {e}")
            return

        data = b""
        payload_size = struct.calcsize("i")

        while self.running:
            try:
                # 添加FPS计算
                current_time = time.time()
                self.frame_count += 1
                # 更新FPS显示
                if current_time - self.last_fps_update > self.fps_update_interval:
                    self.fps = self.frame_count / (current_time - self.last_fps_update)
                    self.frame_count = 0
                    self.last_fps_update = current_time
                    self.update_fps_signal.emit(self.fps)

                # 接收包头
                while len(data) < payload_size:
                    packet = self.sock.recv(4096)
                    if not packet:
                        print("服务端断开连接")
                        self.running = False
                        break
                    data += packet

                if not self.running: break

                packed_msg_size = data[:payload_size]
                data = data[payload_size:]
                msg_size = struct.unpack("i", packed_msg_size)[0]

                # 【关键修改2】数据包大小校验（防止解析错误导致死循环接收）
                # 假设图片不会超过 1MB (640x480 jpg通常只有30-100KB)
                if msg_size < 0 or msg_size > 1000000:
                    print(f"异常包大小: {msg_size}，跳过此帧")
                    data = b""  # 清空缓冲区
                    continue

                # 接收包体
                while len(data) < msg_size:
                    # 这里recv也会受到 settimeout(2.0) 的保护
                    packet = self.sock.recv(4096)
                    if not packet:
                        self.running = False
                        break
                    data += packet

                frame_data = data[:msg_size]
                data = data[msg_size:]

                # 解码和识别
                frame = cv2.imdecode(np.frombuffer(frame_data, dtype=np.uint8), cv2.IMREAD_COLOR)

                if frame is not None:
                    # --- YOLO 检测部分 ---
                    if self.model and self.process_frame:  # 只在处理帧时进行检测
                        # 如果帧率仍然低，可以进一步缩小检测图像尺寸
                        if frame.shape[1] > 480:  # 如果宽度大于480，则缩小
                            scale = 480 / frame.shape[1]
                            small_frame = cv2.resize(frame, (0, 0), fx=scale, fy=scale)
                            img_rgb = cv2.cvtColor(small_frame, cv2.COLOR_BGR2RGB)
                        else:
                            img_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

                        # 使用半精度推理加速 (如果硬件支持)
                        results = self.model(img_rgb, size=320)  # 减小检测尺寸
                        detections = results.pandas().xyxy[0]

                        if not detections.empty:
                            name = detections.iloc[0]['name']
                            self.update_log_signal.emit(f"检测到: {name}")

                            # 获取当前时间
                            current_time = time.time()

                            # 检查是否超时，如果超过指定时间未检测到手势，则重置状态
                            if current_time - self.last_gesture_time > self.gesture_timeout:
                                if self.gesture_count > 0:  # 只在有计数的状态下才重置
                                    self.update_log_signal.emit(f"手势超时，重置识别状态")
                                self.gesture_count = 0
                                self.last_gesture = None

                            # 更新最后检测到手势的时间
                            self.last_gesture_time = current_time

                            # 动作映射
                            command = None
                            action_display = f"动作: {name}"
                            if name == 'like':
                                command = "like"
                            elif name == 'ok':
                                command = "ok"
                            elif name == 'holy':
                                command = "holy"
                            elif name == 'palm':
                                command = "palm"
                            elif name == 'rock':
                                command = "rock"
                            elif name == 'dislike':
                                command = "dislike"

                            # 更新UI显示当前检测到的手势
                            self.update_action_signal.emit(f"检测到: {name} ({self.gesture_count+1}/{self.gesture_threshold})")

                            # 手势确认逻辑
                            if command:
                                if command == self.last_gesture:
                                    self.gesture_count += 1
                                else:
                                    self.last_gesture = command
                                    self.gesture_count = 1
                                    self.update_log_signal.emit(f"检测新手势: {name}")

                                # 如果连续识别到相同手势达到阈值，则执行命令
                                if self.gesture_count >= self.gesture_threshold:
                                    # 更新机械臂状态为"运动"，并设置自动恢复
                                    self.update_arm_status_signal.emit("运动", True)

                                    # 发送指令 (保持防抖逻辑)
                                    if self.sock_cmd and (current_time - self.last_send_time > 3):
                                        try:
                                            self.sock_cmd.send(command.encode('utf-8'))
                                            self.last_send_time = current_time
                                            self.update_log_signal.emit(f"已确认手势: {name}")
                                            # 重置计数，避免重复执行
                                            self.gesture_count = 0
                                        except Exception as e:
                                            print(f"发送指令失败: {e}")
                                            self.update_log_signal.emit("指令发送失败，连接可能已断开")

                            # 绘图逻辑 (保持你原本的逻辑)
                            for index, row in detections.iterrows():
                                xmin, ymin, xmax, ymax = int(row['xmin']), int(row['ymin']), int(row['xmax']), int(
                                    row['ymax'])
                                cv2.rectangle(frame, (xmin, ymin), (xmax, ymax), (0, 255, 0), 2)
                                cv2.putText(frame, row['name'], (xmin, ymin - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                                            (0, 255, 0), 2)

                    # 跳帧处理
                    self.frame_counter += 1
                    if self.frame_counter % self.frame_skip == 0:
                        self.process_frame = True
                        self.frame_counter = 0
                    else:
                        self.process_frame = False

                    # 显示给 Qt
                    if self.process_frame:
                        # 使用更快的图像缩放方法
                        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                        h, w, ch = frame_rgb.shape
                        bytes_per_line = ch * w

                        # 使用更高效的图像转换方法
                        convert_to_Qt_format = QImage(frame_rgb.data, w, h, bytes_per_line, QImage.Format_RGB888)
                        # 减小显示尺寸，降低UI渲染开销
                        p = convert_to_Qt_format.scaled(640, 480, Qt.KeepAspectRatio, Qt.FastTransformation)
                        self.change_pixmap_signal.emit(p)

            except socket.timeout:
                print("接收视频帧超时，正在重试...")
                # 超时后不退出，而是继续循环，尝试接收下一帧
                continue
            except Exception as e:
                print(f"流错误: {e}")
                break

        if self.sock: self.sock.close()
        if self.sock_cmd: self.sock_cmd.close()

    def stop(self):
        self.running = False
        self.wait()


class MyMainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.ui = Ui_ben()
        self.ui.setupUi(self)
        if hasattr(self.ui, 'btn_start'):
            self.ui.btn_start.clicked.connect(self.start_video)
        if hasattr(self.ui, 'btn_stop'):
            self.ui.btn_stop.clicked.connect(self.stop_video)
        
    def start_video(self):
        self.ui.text_log.append("启动中...")
        self.thread = VideoThread()
        self.thread.change_pixmap_signal.connect(self.update_image)
        self.thread.update_log_signal.connect(self.update_log)
        self.thread.update_action_signal.connect(self.update_action)
        self.thread.update_arm_status_signal.connect(lambda status, auto_reset=True: self.update_arm_status(status, auto_reset))
        self.thread.update_fps_signal.connect(self.update_fps)  
        self.thread.start()

    def stop_video(self):
        if hasattr(self, 'thread'):
            self.thread.running = False
            self.ui.label_video.clear()
            self.ui.label_video.setText("已停止")
            # 停止时更新状态为静止，不自动重置
            self.update_arm_status("静止", False)

    def update_image(self, qt_img):
        self.ui.label_video.setPixmap(QPixmap.fromImage(qt_img))

    def update_log(self, text):
        self.ui.text_log.append(text)
        self.ui.text_log.moveCursor(self.ui.text_log.textCursor().End)

    def update_action(self, text):
        if hasattr(self.ui, 'label_current_action'):
            self.ui.label_current_action.setText(text)

    def update_arm_status(self, status, auto_reset=True):
        """
        更新机械臂状态显示
        :param status: "运动" 或 "静止"
        :param auto_reset: 是否自动重置状态（仅当status为"运动"时有效）
        """
        if status == "运动":
            # 更新UI状态
            self.ui.label_status_connection.setStyleSheet(
                "background-color: green; "
                "color: white; "
                "font-weight: bold; "
                "border: 2px solid darkgreen;"
            )
            self.ui.label_status_arm.setStyleSheet(
                "background-color: lightgray; "
                "color: black; "
                "border: 1px solid gray;"
            )
            
            # 如果是运动状态，设置一个定时器在3秒后自动恢复为静止状态
            if auto_reset and hasattr(self, 'status_timer'):
                self.status_timer.stop()
            
            if auto_reset:
                self.status_timer = QTimer()
                self.status_timer.setSingleShot(True)
                self.status_timer.timeout.connect(lambda: self.update_arm_status("静止", False))
                self.status_timer.start(3000)  # 3秒后自动恢复为静止状态   
        else:  # 静止状态
            self.ui.label_status_connection.setStyleSheet(
                "background-color: lightgray; "
                "color: black; "
                "border: 1px solid gray;"
            )
            self.ui.label_status_arm.setStyleSheet(
                "background-color: #ff4d4d; "
                "color: white; "
                "font-weight: bold; "
                "border: 2px solid #cc0000;"
            )
        # 添加FPS更新方法
    def update_fps(self, fps):
        """更新FPS显示"""
        if hasattr(self.ui, 'label_fps'):
            self.ui.label_fps.setText(f"FPS: {fps:.1f}") 


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MyMainWindow()
    window.show()
    sys.exit(app.exec_())