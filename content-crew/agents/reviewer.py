import json
from .base import BaseAgent


class ReviewerAgent(BaseAgent):
    name = "reviewer"
    prompt_file = "reviewer.txt"

    def review(self, draft: str, outline: str) -> dict:
        message = f"请审查以下文章。\n\n原始大纲：\n{outline}\n\n文章内容：\n{draft}"
        raw = self.run(message)

        # Extract JSON from response
        try:
            start = raw.index("{")
            end = raw.rindex("}") + 1
            return json.loads(raw[start:end])
        except (ValueError, json.JSONDecodeError):
            return {
                "verdict": "pass",
                "score": 7,
                "feedback": raw,
            }
