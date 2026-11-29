"""JSON 파일 저장소.

저장하는 것: 고민 번호(N), 서버별 고민방/입장방/쉬는방음악 채널, 글별 공감 번호(k)와 스레드.
저장하지 않는 것: 글쓴이의 ID / 이름 / 닉네임 등 사람을 알 수 있는 모든 정보.
"""
import json
import os
import tempfile
from pathlib import Path


class Storage:
    def __init__(self, path):
        self.path = Path(path)
        self._data = {"worry_counter": 0, "channels": {}, "posts": {}, "welcome_channels": {},
                      "idle_music": {}}
        self._load()

    def _load(self):
        if not self.path.exists():
            return
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            # 파일이 깨졌으면 덮어쓰기 전에 백업해 둬요.
            try:
                os.replace(self.path, self.path.with_suffix(".broken"))
            except OSError:
                pass
            return
        for key in self._data:
            if isinstance(loaded.get(key), type(self._data[key])):
                self._data[key] = loaded[key]

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    # --- 고민 번호 ---
    def next_worry_number(self) -> int:
        self._data["worry_counter"] += 1
        self._save()
        return self._data["worry_counter"]

    # --- 채널 설정 (서버 ID -> 채널 ID) ---
    def set_channel(self, guild_id: int, channel_id: int):
        self._data["channels"][str(guild_id)] = channel_id
        self._save()

    def get_channel(self, guild_id: int):
        return self._data["channels"].get(str(guild_id))

    # --- 입장 환영 채널 (서버 ID -> 채널 ID) ---
    def set_welcome_channel(self, guild_id: int, channel_id: int):
        self._data["welcome_channels"][str(guild_id)] = channel_id
        self._save()

    def get_welcome_channel(self, guild_id: int):
        return self._data["welcome_channels"].get(str(guild_id))

    # --- 쉬는방 음악 (서버 ID -> {voice_channel_id, enabled}) ---
    def set_music(self, guild_id: int, voice_channel_id: int, enabled: bool = True):
        self._data["idle_music"][str(guild_id)] = {
            "voice_channel_id": voice_channel_id,
            "enabled": bool(enabled),
        }
        self._save()

    def get_music(self, guild_id: int):
        cfg = self._data["idle_music"].get(str(guild_id))
        return dict(cfg) if cfg else None

    def disable_music(self, guild_id: int):
        cfg = self._data["idle_music"].get(str(guild_id))
        if cfg:
            cfg["enabled"] = False
            self._save()

    # --- 글별 정보 (메시지 ID -> 번호 / 공감 수 / 스레드) ---
    def register_post(self, message_id: int, number: int):
        self._data["posts"][str(message_id)] = {
            "number": number,
            "empathy_count": 0,
            "thread_id": None,
        }
        self._save()

    def get_post(self, message_id: int):
        post = self._data["posts"].get(str(message_id))
        return dict(post) if post else None

    def next_empathy_number(self, message_id: int, number: int = 0) -> int:
        """글 하나에 대한 공감 번호(k)를 올려서 돌려줘요. 모르는 글이면 새로 만들어요."""
        post = self._data["posts"].setdefault(
            str(message_id),
            {"number": number, "empathy_count": 0, "thread_id": None},
        )
        post["empathy_count"] += 1
        self._save()
        return post["empathy_count"]

    def set_thread(self, message_id: int, thread_id: int):
        post = self._data["posts"].setdefault(
            str(message_id), {"number": 0, "empathy_count": 0, "thread_id": None}
        )
        post["thread_id"] = thread_id
        self._save()
