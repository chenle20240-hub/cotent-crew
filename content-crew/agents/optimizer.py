from .base import BaseAgent


class OptimizerAgent(BaseAgent):
    name = "optimizer"
    prompt_file = "optimizer.txt"

    def optimize(self, article: str) -> str:
        message = f"请优化以下文章：\n\n{article}"
        return self.run(message)
