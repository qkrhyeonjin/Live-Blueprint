import asyncio
import sys
import socket
import json
from Client import MCPClientWrapper

RECOGNITION_HOST = '127.0.0.1'
RECOGNITION_PORT = 3105

async def handle_recognition_data(server_socket, mcp):
    loop = asyncio.get_event_loop()
    print(">>> [Host] 실시간 데이터 중계 중...")

    while True:
        conn, addr = await loop.run_in_executor(None, server_socket.accept)
        try:
            while True:
                data = await loop.run_in_executor(None, conn.recv, 4096)
                if not data: break
                
                raw_msg = data.decode('utf-8').strip()
                if not raw_msg: continue

                messages = raw_msg.split('<EOF>')
                for msg in messages:
                    if not msg: continue
                    try:
                        json_data = json.loads(msg)
                        label = json_data.get('label')
                        action = json_data.get('action', 'move')
                        
                        # [확인용] 데이터가 들어올 때마다 출력
                        print(f"-> 전송중: {label} ({action})")

                        result = await mcp.call_tool("sync_object", {
                            "label": label, 
                            "cam_x": json_data.get('x', 0), 
                            "cam_z": json_data.get('z', 0),
                            "action": action
                        })
                        
                        if "Error" in str(result):
                            print(f"!!! 에러: {result}")

                    except Exception as e:
                        print(f"Host 오류: {e}")
        except Exception: pass
        finally: conn.close()

async def main():
    client_wrapper = MCPClientWrapper(script_path="Server.py")
    async with client_wrapper.connect() as mcp:
        print("=== MC Server Connected ===")
        server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_socket.bind((RECOGNITION_HOST, RECOGNITION_PORT))
        server_socket.listen(5)
        await handle_recognition_data(server_socket, mcp)

if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())  