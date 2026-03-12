import asyncio
import math
import time
import threading
from mcpi.minecraft import Minecraft
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("SmartCityServer")

# --- 마인크래프트 연결 ---
try:
    mc = Minecraft.create()
    mc.postToChat("§b[Smart City] §eAdvanced Build Mode")
except Exception as e:
    print(f"Minecraft 연결 실패: {e}")

# 전역 변수
object_states = {}
is_global_locked = False
last_y = -999
last_jump_time = 0

# --- [안전장치] 자동 청소부 ---
def cleanup_ghost_objects():
    while True:
        try:
            current_time = time.time()
            if not is_global_locked:
                for label in list(object_states.keys()):
                    state = object_states[label]
                    # 2초 이상 안 보이면 삭제 (고정된 건 이미 리스트에서 빠져서 삭제 안 됨)
                    if current_time - state['last_seen'] > 2.0:
                        if state['x'] is not None:
                            clear_structure(state['x'], state['y_saved'], state['z'])
                        del object_states[label]
            time.sleep(0.5)
        except: time.sleep(1)

cleaner_thread = threading.Thread(target=cleanup_ghost_objects, daemon=True)
cleaner_thread.start()

# --- 유틸리티 ---
def get_player_facing(direction):
    dx = direction.x
    dz = direction.z
    if abs(dx) > abs(dz): return "WEST" if dx > 0 else "EAST"
    else: return "NORTH" if dz > 0 else "SOUTH"

def clear_structure(bx, by, bz):
    mc.setBlocks(bx-3, by, bz-3, bx+3, by+10, bz+3, 0)

def get_optimized_position(pos, direction, cam_x, cam_z):
    distance = 5 + (cam_z / 100) * 15  
    lateral_offset = (cam_x - 50) * 0.4 
    dx, dz = direction.x, direction.z
    final_x = pos.x + (dx * distance) + (-dz * lateral_offset)
    final_z = pos.z + (dz * distance) + (dx * lateral_offset)
    return int(final_x), int(pos.y), int(final_z)

# --- [디자인] ---
def draw_building(bx, by, bz, facing):
    mc.setBlocks(bx-2, by, bz-2, bx+2, by, bz+2, 5) 
    mc.setBlocks(bx-2, by+1, bz-2, bx+2, by+4, bz+2, 5) 
    mc.setBlocks(bx-1, by+1, bz-1, bx+1, by+3, bz+1, 0)
    # 문 방향 처리
    if facing == "SOUTH": mc.setBlocks(bx, by+1, bz+2, bx, by+2, bz+2, 0)
    elif facing == "NORTH": mc.setBlocks(bx, by+1, bz-2, bx, by+2, bz-2, 0)
    elif facing == "EAST": mc.setBlocks(bx+2, by+1, bz, bx+2, by+2, bz, 0)
    elif facing == "WEST": mc.setBlocks(bx-2, by+1, bz, bx-2, by+2, bz, 0)
    
    # 지붕
    roof_height = 0
    for i in range(3, -1, -1): 
        mc.setBlocks(bx-i, by+5+roof_height, bz-i, bx+i, by+5+roof_height, bz+i, 45)
        roof_height += 1

def draw_lamp(bx, by, bz):
    mc.setBlocks(bx, by, bz, bx, by+3, bz, 85) 
    mc.setBlock(bx, by+4, bz, 89)
    mc.setBlock(bx, by+5, bz, 44)

def draw_tree(bx, by, bz):
    mc.setBlocks(bx, by, bz, bx, by+4, bz, 17)
    mc.setBlocks(bx-2, by+3, bz-2, bx+2, by+4, bz+2, 18)
    mc.setBlock(bx, by+5, bz, 18)

@mcp.tool()
async def sync_object(label: str, cam_x: int, cam_z: int, action: str = "move") -> str:
    global is_global_locked, last_y, last_jump_time

    def sync_sync():
        global is_global_locked, last_y, last_jump_time
        try:
            # 1. 고정(Pin) 명령 처리 (Left Alt)
            if action == "pin":
                if label in object_states:
                    # 건물을 지우지 않고 상태 리스트에서만 제거 -> 영구 보존됨
                    del object_states[label]
                    mc.postToChat(f"§a[FIX] {label} has been pinned!")
                return f"Pinned {label}"

            player_pos = mc.player.getTilePos()
            
            # 2. 점프 감지 (스페이스바) - 임시 위치 잠금
            current_y = player_pos.y
            current_time = time.time()
            if last_y != -999 and (current_y - last_y > 0.5) and (current_time - last_jump_time > 1.5):
                is_global_locked = not is_global_locked
                last_jump_time = current_time
                status = "LOCKED (Spacebar)" if is_global_locked else "UNLOCKED"
                mc.postToChat(f"§e[System] {status}")
            last_y = current_y

            if is_global_locked: return f"{label} Locked."

            # 3. 삭제 명령
            if action == "delete":
                state = object_states.get(label)
                if state:
                    clear_structure(state['x'], state['y_saved'], state['z'])
                    del object_states[label]
                return f"Deleted {label}"

            # 4. 이동(Move) 처리
            direction = mc.player.getDirection()
            tx, ty, tz = get_optimized_position(player_pos, direction, cam_x, cam_z)

            state = object_states.get(label, {'x': None, 'z': None, 'last_seen': 0})

            # 미세 떨림 방지
            if state['x'] is not None:
                dist = math.sqrt((tx - state['x'])**2 + (tz - state['z'])**2)
                if dist < 0.1: # 0.1칸 미만 이동은 무시
                    state['last_seen'] = time.time()
                    object_states[label] = state
                    return f"{label} Steady"

            # 기존 위치 삭제 (잔상 제거)
            if state['x'] is not None:
                prev_y = state.get('y_saved', player_pos.y)
                clear_structure(state['x'], prev_y, state['z'])

            facing = get_player_facing(direction)
            lbl = label.lower()
            
            # 건축 실행
            if "cup" in lbl: draw_building(tx, player_pos.y, tz, facing)
            elif "mouse" in lbl: draw_lamp(tx, player_pos.y, tz)
            elif any(x in lbl for x in ["phone", "cell"]): draw_tree(tx, player_pos.y, tz)

            state['x'], state['z'] = tx, tz
            state['y_saved'] = player_pos.y
            state['last_seen'] = time.time()
            object_states[label] = state
            
            return f"Moved {label} to ({tx}, {tz})"

        except Exception as e:
            return f"Error: {e}"

    return await asyncio.to_thread(sync_sync)

if __name__ == "__main__":
    mcp.run()
