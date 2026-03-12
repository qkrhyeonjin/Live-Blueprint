import cv2
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
import socket
import json
import time
import traceback
import keyboard

HOST = '127.0.0.1'
PORT = 3105

def connect_socket():
    while True:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.connect((HOST, PORT))
            print(">>> Host 연결 성공!")
            return s
        except:
            print(">>> Host 연결 대기 중...")
            time.sleep(2)

client_socket = connect_socket()

# 모델 로드
base_options = python.BaseOptions(model_asset_path='efficientdet.tflite')
options = vision.ObjectDetectorOptions(base_options=base_options, score_threshold=0.5, max_results=5)
detector = vision.ObjectDetector.create_from_options(options)

cap = cv2.VideoCapture(0)

last_send_time = 0
SEND_INTERVAL = 0.2

active_objects = {}  
lost_timers = {}     
target_objects = ["cup", "mouse", "cell phone"]

# 고정된 물체 목록
pinned_labels = set()
last_key_press_time = 0

print("\n=== [스마트 시티 컨트롤러: 왼쪽 우선 고정] ===")
print("1. Alt 키: 화면 가장 왼쪽 물체부터 순서대로 고정")
print("2. R 키: 모든 고정 해제 (리셋)")

try:
    while cap.isOpened():
        success, frame = cap.read()
        if not success: break

        current_time = time.time()
        
        # [R키] 리셋
        if keyboard.is_pressed('r') and (current_time - last_key_press_time > 0.5):
            print("\n>>> [RESET] 고정 초기화")
            pinned_labels.clear()
            last_key_press_time = current_time

        # 거울 모드 (Flip)
        frame = cv2.flip(frame, 1) 
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
        detection_result = detector.detect(mp_image)
        
        detected_in_this_frame = set()
        
        # 이번 프레임의 유효한 물체들을 담을 리스트
        current_valid_detections = []

        # 1. 물체 수집 및 필터링
        if detection_result.detections:
            for detection in detection_result.detections:
                category = detection.categories[0]
                label = category.category_name.lower()
                score_pct = int(category.score * 100)
                
                # 타겟 확인
                if not any(obj in label for obj in target_objects): continue

                bbox = detection.bounding_box
                
                # 이미 고정된 물체는 회색 처리 후 리스트 제외 (이미 고정됐으니 순위 경쟁 X)
                if label in pinned_labels:
                    start_point = int(bbox.origin_x), int(bbox.origin_y)
                    end_point = int(bbox.origin_x + bbox.width), int(bbox.origin_y + bbox.height)
                    cv2.rectangle(frame, start_point, end_point, (100, 100, 100), 2)
                    cv2.putText(frame, f"{label} [FIXED]", (start_point[0], start_point[1]-10),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (100, 100, 100), 2)
                    continue

                # 아직 고정 안 된 물체 정보 저장
                cx = bbox.origin_x + (bbox.width / 2) # 중심 X 좌표
                current_valid_detections.append({
                    'label': label,
                    'bbox': bbox,
                    'score': score_pct,
                    'center_x': cx
                })
                
                detected_in_this_frame.add(label)
                active_objects[label] = score_pct
                if label in lost_timers: del lost_timers[label]

        # 2. [핵심] 화면 왼쪽(X좌표 작은 순)으로 정렬
        current_valid_detections.sort(key=lambda x: x['center_x'])

        # 3. Alt 키 입력 시: 가장 왼쪽(0번 인덱스) 물체 고정
        if keyboard.is_pressed('left alt') and (current_time - last_key_press_time > 1.0):
            if current_valid_detections:
                target = current_valid_detections[0] # 정렬했으므로 0번이 가장 왼쪽
                target_label = target['label']
                
                print(f"\n>>> [FIX] 왼쪽 기준 1순위 고정: {target_label}")
                
                # 서버 전송
                data = {'label': target_label, 'action': 'pin'}
                msg = json.dumps(data) + '<EOF>'
                client_socket.sendall(msg.encode('utf-8'))
                
                pinned_labels.add(target_label)
                last_key_press_time = current_time
                
                # 고정된 순간 리스트에서 제거 (잔상 방지)
                current_valid_detections.pop(0)

        # 4. 나머지 물체들(고정 안 된) 그리기 및 이동 전송
        for item in current_valid_detections:
            label = item['label']
            bbox = item['bbox']
            score_pct = item['score']
            
            start_point = int(bbox.origin_x), int(bbox.origin_y)
            end_point = int(bbox.origin_x + bbox.width), int(bbox.origin_y + bbox.height)
            
            # 초록색 박스 (움직이는 중)
            text_y = start_point[1] - 10
            if text_y < 20: text_y = start_point[1] + 20
            
            status_mark = "!" if label in lost_timers else ""
            display_text = f"{label} {score_pct}% {status_mark}"

            cv2.rectangle(frame, start_point, end_point, (0, 255, 0), 2)
            cv2.putText(frame, display_text, (start_point[0], text_y),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

            # 이동 데이터 전송
            if (current_time - last_send_time) > SEND_INTERVAL:
                try:
                    cx_pct = int((item['center_x'] / frame.shape[1]) * 100)
                    cz_pct = int(((bbox.origin_y + bbox.height / 2) / frame.shape[0]) * 100)
                    
                    data = {'label': label, 'x': cx_pct, 'z': cz_pct, 'action': 'move', 'score': score_pct}
                    msg = json.dumps(data) + '<EOF>'
                    client_socket.sendall(msg.encode('utf-8'))
                except: pass

        if (current_time - last_send_time) > SEND_INTERVAL:
            last_send_time = current_time

        # 5. 사라짐 처리
        current_active_labels = list(active_objects.keys()) 
        for label in current_active_labels:
            if label in pinned_labels: continue # 고정된 건 무시
            
            if label not in detected_in_this_frame:
                if label not in lost_timers:
                    lost_timers[label] = current_time
                elif current_time - lost_timers[label] > 1.0:
                    try:
                        last_score = active_objects[label]
                        data = {'label': label, 'action': 'delete', 'score': last_score}
                        msg = json.dumps(data) + '<EOF>'
                        client_socket.sendall(msg.encode('utf-8'))
                        del active_objects[label]
                        del lost_timers[label]
                    except: pass
            else:
                if label in lost_timers: del lost_timers[label]

        cv2.imshow('Smart City Camera', frame)
        if cv2.waitKey(1) & 0xFF == ord('q'): break

except Exception as e:
    print(traceback.format_exc())

cap.release()
cv2.destroyAllWindows()
client_socket.close()