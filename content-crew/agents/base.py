from openai import OpenAI
from pathlib import Path


class BaseAgent:
    """Base class for all content creation agents."""

    name: str = "base"
    prompt_file: str = ""

    def __init__(self, client: OpenAI, model: str = "qwen-plus"):
        self.client = client
        self.model = model
        self.system_prompt = self._load_prompt()

    def _load_prompt(self) -> str:
        prompt_path = Path(__file__).parent.parent / "prompts" / self.prompt_file
        return prompt_path.read_text(encoding="utf-8").strip()

    def run(self, user_message: str) -> str:
        response = self.client.chat.completions.create(
            model=self.model,
            max_tokens=4096,
            messages=[
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": user_message},
            ],
        )
        return response.choices[0].message.content

    def __repr__(self):
        return f"<{self.__class__.__name__} model={self.model}>"
