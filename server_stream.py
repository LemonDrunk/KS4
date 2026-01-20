#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import cv2
import socket
import struct
import time
import numpy as np

# 配置参数
HOST = '0.0.0.0'  # 允许任何 IP 连接
PORT = 6500       # 视频流端口
WIDTH = 480       # 减小分辨率以提高帧率
HEIGHT = 360
FRAME_SKIP = 1    # 跳帧处理，1表示不跳帧，2表示每2帧处理1次
JPEG_QUALITY = 40  # JPEG压缩质量 (1-100)，降低质量提高传输速度

def start_server():
    # 1. 创建 Socket
    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # 优化TCP参数
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # 禁用Nagle算法
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65536)  # 增加发送缓冲区
    
    try:
        server_socket.bind((HOST, PORT))
        server_socket.listen(1)
        print(f"服务端已启动! 正在监听 {PORT} 端口...")
        print("请现在运行电脑上的上位机软件...")
    except Exception as e:
        print(f"端口绑定失败: {e}")
        return

    # 2. 等待连接
    client_socket, addr = server_socket.accept()
    print(f"连接成功! 客户端 IP: {addr}")

    # 3. 打开摄像头 (根据Dofbot情况，通常是0)
    cap = cv2.VideoCapture(1)
    # 降低分辨率以提高帧率
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)

    if not cap.isOpened():
        print("无法打开摄像头！")
        return

    try:
        while True:
            ret, frame = cap.read()
            if ret:
                # 压缩图片并调整大小
                resized_frame = cv2.resize(frame, (WIDTH, HEIGHT))
                # 使用更高效的JPEG编码参数
                encode_param = [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY]
                _, img_encoded = cv2.imencode('.jpg', resized_frame, encode_param)
                
                # 转换为字节流
                data = np.array(img_encoded)
                stringData = data.tobytes()
                
                # --- 关键协议：发送包头(长度) + 包体(数据) ---
                # 使用 'i' 格式 (4字节整数)，确保与 Windows 兼容
                header = struct.pack("i", len(stringData))
                
                try:
                    client_socket.send(header + stringData)
                except:
                    print("客户端断开连接")
                    break
            else:
                time.sleep(0.01)
                
    except Exception as e:
        print(f"发送出错: {e}")
    finally:
        cap.release()
        client_socket.close()
        server_socket.close()
        print("服务已结束")

if __name__ == '__main__':
    start_server()