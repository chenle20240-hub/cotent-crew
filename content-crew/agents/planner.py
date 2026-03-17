from .base import BaseAgent


class PlannerAgent(BaseAgent):
    name = "planner"
    prompt_file = "planner.txt"

    def plan(self, topic: str, requirements: str = "") -> str:
        message = f"主题：{topic}"
        if requirements:
            message += f"\n额外要求：{requirements}"
        return self.run(message)
