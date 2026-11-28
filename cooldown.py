"""메모리에만 있는 도배 방지.

유저 ID를 프로세스 시작 때 만든 무작위 salt와 함께 해시해서 쓰고,
salt도 해시도 파일에 저장하지 않아요. 봇을 끄면 전부 사라져요.
"""
import hashlib
import secrets
import time


class Cooldown:
    def __init__(self, seconds: float, clock=time.monotonic):
        self.seconds = seconds
        self._clock = clock
        self._salt = secrets.token_bytes(32)
        self._until = {}  # 해시 -> 다시 쓸 수 있는 시각

    def _key(self, user_id: int) -> str:
        return hashlib.sha256(self._salt + str(user_id).encode()).hexdigest()

    def remaining(self, user_id: int) -> float:
        """남은 대기 시간(초). 0이면 지금 써도 돼요."""
        now = self._clock()
        key = self._key(user_id)
        left = self._until.get(key, 0) - now
        if left <= 0:
            self._until.pop(key, None)
            return 0.0
        return left

    def start(self, user_id: int):
        now = self._clock()
        # 지난 기록 정리
        self._until = {k: t for k, t in self._until.items() if t > now}
        self._until[self._key(user_id)] = now + self.seconds
