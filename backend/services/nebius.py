import base64
import re
import threading

import httpx

from config import settings
from runs import Budget, Cancelled, Tally

NUMBER = r"\s*(\d+(?:\.\d+)?)\s*"
BOX = re.compile(r'"bbox(?:_2d)?"\s*:\s*\[' + ",".join([NUMBER] * 4))
NOT_FOUND = re.compile(r'"found"\s*:\s*false')

gate = threading.Semaphore(settings.nebius_concurrency)


class NebiusService:
    def __init__(self, tally: Tally, budget: Budget, cancelled: threading.Event | None = None) -> None:
        self.tally = tally
        self.budget = budget
        self.cancelled = cancelled or threading.Event()

    @property
    def available(self) -> bool:
        return bool(settings.nebius_api_key)

    def checkpoint(self) -> None:
        if self.cancelled.is_set():
            raise Cancelled

    def locate(self, image: bytes, system: str, target: str) -> list[float] | None:
        self.checkpoint()
        with gate:
            seconds = min(self.budget.left("prove"), settings.nebius_timeout)
            if seconds <= 0:
                raise TimeoutError("No time was left to draw the box.")
            response = httpx.post(
                f"{settings.nebius_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {settings.nebius_api_key}"},
                json={
                    "model": settings.nebius_vision_model,
                    "temperature": 0,
                    "max_tokens": 2000,
                    "chat_template_kwargs": {"enable_thinking": False},
                    "messages": [
                        {"role": "system", "content": system},
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "image_url",
                                    "image_url": {"url": f"data:image/jpeg;base64,{base64.standard_b64encode(image).decode()}"},
                                },
                                {"type": "text", "text": target},
                            ],
                        },
                    ],
                },
                timeout=seconds,
            )
        self.checkpoint()
        response.raise_for_status()
        self.tally.add("model_calls")
        answer = response.json()["choices"][0]["message"].get("content") or ""
        match = BOX.search(answer)
        if match:
            x1, y1, x2, y2 = (min(float(value), 1000.0) for value in match.groups())
            return [x1, y1, x2, y2] if x2 > x1 and y2 > y1 else None
        if NOT_FOUND.search(answer):
            return None
        raise ValueError(f"Unreadable box answer: {answer[:160]}")
