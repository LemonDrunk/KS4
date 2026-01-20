# 机械臂手势控制系统

## 项目概述
这是一个基于计算机视觉的机械臂控制系统，通过摄像头捕捉手势，使用YOLOv5模型进行识别，并控制机械臂执行相应动作。

## 功能特点
- 实时视频流显示
- 手势识别（支持多种手势）
- 机械臂控制
- 状态实时显示

## 系统要求
- Python 3.7+
- PyQt5
- OpenCV
- PyTorch
- YOLOv5

## 文件说明
- `main.py`: 主程序，包含UI和主要逻辑
- `ui_main.py`: 自动生成的UI代码
- `client_ui.ui`: UI设计文件
- `server_control.py`: 机械臂控制服务端
- `server_stream.py`: 视频流服务端
- `yolov5-master/`: YOLOv5模型代码
- `weights/`: 模型权重文件

## 使用方法
1. 确保所有依赖已安装
2. 运行 `server_control.py` 启动控制服务端
3. 运行 `server_stream.py` 启动视频流服务端
4. 运行 `main.py` 启动客户端

## 常见问题
1. 如果遇到流错误，请检查：
   - 服务器IP和端口设置
   - 网络连接
   - 摄像头是否正常工作
2. 如果模型加载失败，请检查权重文件路径

## 性能优化

### 1. 视频流优化

#### 1.1 分辨率与压缩设置
```python
# server_stream.py
WIDTH = 480       # 降低分辨率以提高帧率
HEIGHT = 360
JPEG_QUALITY = 40  # 降低JPEG质量，减少传输数据量

# 在视频捕获设置中
cap = cv2.VideoCapture(1)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)
```

#### 1.2 网络优化
```python
# server_stream.py
# 创建socket时优化TCP参数
server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server_socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # 禁用Nagle算法
server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65536)  # 64KB发送缓冲区
```

#### 1.3 跳帧处理
```python
# main.py 中的 VideoThread 类
self.frame_skip = 1  # 跳帧数，1表示不跳帧，2表示每2帧处理1次
self.frame_counter = 0
self.process_frame = True

# 在视频处理循环中
self.frame_counter += 1
if self.frame_counter % self.frame_skip == 0:
    self.process_frame = True
    self.frame_counter = 0
else:
    self.process_frame = False
```

### 2. 手势识别优化

#### 2.1 手势确认机制
```python
# main.py 中的 VideoThread 类
# 手势确认相关变量
self.last_gesture = None
self.gesture_count = 0
self.gesture_threshold = 2  # 需要连续识别到相同手势2次
self.last_gesture_time = 0
self.gesture_timeout = 0.8  # 0.8秒超时

# 手势确认逻辑
if command:
    current_time = time.time()
    # 检查超时
    if current_time - self.last_gesture_time > self.gesture_timeout:
        self.gesture_count = 0
        self.last_gesture = None
    
    if command == self.last_gesture:
        self.gesture_count += 1
    else:
        self.gesture_count = 1
        self.last_gesture = command
    
    self.last_gesture_time = current_time
```

#### 2.2 YOLO模型优化
```python
# 减小模型输入尺寸
results = self.model(img_rgb, size=320)  # 使用320x320输入尺寸

# 如果帧较大，可以先缩小再处理
if frame.shape[1] > 480:
    scale = 480 / frame.shape[1]
    small_frame = cv2.resize(frame, (0, 0), fx=scale, fy=scale)
    img_rgb = cv2.cvtColor(small_frame, cv2.COLOR_BGR2RGB)
```

### 3. 界面优化

#### 3.1 帧率显示实现
```python
# 在 VideoThread 类中添加FPS相关变量
self.frame_count = 0
self.fps = 0
self.last_fps_update = time.time()
self.fps_update_interval = 1.0  # 每秒更新一次FPS

# 在视频处理循环中更新FPS
self.frame_count += 1
current_time = time.time()
if current_time - self.last_fps_update > self.fps_update_interval:
    self.fps = self.frame_count / (current_time - self.last_fps_update)
    self.frame_count = 0
    self.last_fps_update = current_time
    self.update_fps_signal.emit(self.fps)  # 发送信号更新UI

# 在UI类中更新FPS显示
def update_fps(self, fps):
    if hasattr(self.ui, 'label_fps'):
        self.ui.label_fps.setText(f"FPS: {fps:.1f}")
```

#### 3.2 UI状态更新优化
```python
# 在 VideoThread 类中添加状态更新信号
update_arm_status_signal = pyqtSignal(str, bool)  # 参数: 状态, 是否自动重置

# 在状态变化时发送信号
self.update_arm_status_signal.emit("运动", True)  # 机械臂运动中
# 或者
self.update_arm_status_signal.emit("静止", False)  # 机械臂停止

# 在UI类中处理状态更新
def update_arm_status(self, status, auto_reset=True):
    if status == "运动":
        # 更新UI为运动状态
        self.ui.label_status_arm.setStyleSheet(
            "background-color: #4CAF50;"  # 绿色背景
            "color: white;"
            "font-weight: bold;"
            "border: 2px solid #45a049;"
        )
        self.ui.label_status_arm.setText("运动")
        
        # 如果需要自动重置
        if auto_reset:
            if hasattr(self, 'status_timer'):
                self.status_timer.stop()
            self.status_timer = QTimer()
            self.status_timer.setSingleShot(True)
            self.status_timer.timeout.connect(lambda: self.update_arm_status("静止", False))
            self.status_timer.start(2000)  # 2秒后自动重置为静止
    else:
        # 更新UI为静止状态
        self.ui.label_status_arm.setStyleSheet(
            "background-color: #f44336;"  # 红色背景
            "color: white;"
            "font-weight: bold;"
            "border: 2px solid #d32f2f;"
        )
        self.ui.label_status_arm.setText("静止")
```

#### 3.3 图像显示优化
```python
# 使用更快的图像缩放算法
convert_to_Qt_format = QImage(frame_rgb.data, w, h, bytes_per_line, QImage.Format_RGB888)
p = convert_to_Qt_format.scaled(640, 480, Qt.KeepAspectRatio, Qt.FastTransformation)
self.change_pixmap_signal.emit(p)
```

#### 3.2 减少UI更新频率
```python
# 降低FPS更新频率
self.fps_update_interval = 1.0  # 每秒更新一次FPS

# 在更新FPS时
current_time = time.time()
if current_time - self.last_fps_update > self.fps_update_interval:
    self.fps = self.frame_count / (current_time - self.last_fps_update)
    self.frame_count = 0
    self.last_fps_update = current_time
    self.update_fps_signal.emit(self.fps)
```

#### 3.3 日志输出优化
```python
# 只在状态变化时更新日志
if command and command != self.last_command:
    self.update_log_signal(f"检测到新手势: {command}")
    self.last_command = command
```

## 开发日志
- 2025-01-21: 实现手势确认机制，提高识别稳定性
- 2025-01-21: 优化视频流性能，提高帧率
- 2025-01-21: 修复机械臂状态更新导致的流错误问题
# KS4
