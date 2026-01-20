#!/usr/bin/env python3
# coding=utf-8
import socket
import time
from Arm_Lib import Arm_Device 

# 初始化机械臂
Arm = Arm_Device()
time.sleep(0.1)

# --- 定义动作函数 ---
def do_action(cmd):
    # 1. 数字 5 -> 返回初始位置
    if cmd == "palm":
        print("指令：复位 (five)")
        Arm.Arm_serial_servo_write6(90, 90, 90, 90, 90, 90, 1000)
    
    # 2. OK -> 点点头
    elif cmd == "ok":
        print("指令：点点头 (OK)")
        # 让 3号和4号舵机上下动两次
        for _ in range(3):
            #Arm.Arm_serial_servo_write(3, 80, 500)
            Arm.Arm_serial_servo_write(4, 60, 500)
            time.sleep(0.5)
            #Arm.Arm_serial_servo_write(3, 100, 500)
            Arm.Arm_serial_servo_write(4, 0, 500)
            time.sleep(0.5)
        # 回到中间
        Arm.Arm_serial_servo_write6(90, 90, 90, 0, 90, 90, 1000)

    # 3. 点赞 (like) -> 类似于鼓掌 (夹子开合)
    elif cmd == "like":
        print("指令：鼓掌 (like)")
        Arm.Arm_serial_servo_write6(90, 90, 90, 0, 90, 90, 500)
        time.sleep(0.5)
        for _ in range(3):
            Arm.Arm_serial_servo_write(6, 180, 300) # 张开
            time.sleep(0.3)
            Arm.Arm_serial_servo_write(6, 0, 300)  # 闭合
            time.sleep(0.3)

    # 4. 祈祷 (holy) -> 做出祈祷姿势 (收缩)
    elif cmd == "holy":
        print("指令：祈祷")
        # 这是一个大概的收缩姿势，你可以自己微调角度
        Arm.Arm_serial_servo_write(6, 0, 300)  # 闭合
        time.sleep(0.3)
        Arm.Arm_serial_servo_write6(90, 60, 45, 45, 90, 0, 1000)
        time.sleep(3) # 保持动作2秒
        Arm.Arm_serial_servo_write6(90, 90, 90, 0, 90, 0, 1000)

    # 5. Rock (rock) -> 扑倒下 
    elif cmd == "rock": 
        print("指令：扑倒 (Rock)")
        # 身体压低，头低下
        Arm.Arm_serial_servo_write6(90, 0, 90, 90, 90, 90, 2000)
        time.sleep(3)
        Arm.Arm_serial_servo_write6(90, 90, 90, 0, 90, 90, 1000)

    # 6. 拇指向下 (dislike) -> 马姿态 (等待)
    elif cmd == "dislike":
        print("指令：马姿态 (dislike)")
        # 模拟一个准备起跑的姿势
        Arm.Arm_serial_servo_write6(90, 70, 20,150, 90, 90, 2000)
        time.sleep(2)
        Arm.Arm_serial_servo_write6(90, 90, 90, 0, 90, 90, 1000)

# --- 启动控制服务 (Port 6000) ---
def start_control_server():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(('0.0.0.0', 6000))
    server.listen(1)
    print("控制服务已启动 (Port 6000)，等待连接...")
    
    conn, addr = server.accept()
    print(f"上位机已连接: {addr}")
    
    while True:
        try:
            data = conn.recv(1024)
            if not data: break
            command = data.decode('utf-8')
            do_action(command)
        except Exception as e:
            print(f"错误: {e}")
            break
    
    conn.close()
    server.close()

if __name__ == '__main__':
    try:
        start_control_server()
    except KeyboardInterrupt:
        pass