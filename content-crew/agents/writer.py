from .base import BaseAgent


class WriterAgent(BaseAgent):
    name = "writer"
    prompt_file = "writer.txt"

    def write(self, outline: str, style: str = "专业且易读") -> str:
        message = f"请根据以下大纲撰写完整文章。\n\n写作风格：{style}\n\n大纲：\n{outline}"
        return self.run(message)

    def revise(self, draft: str, feedback: str) -> str:
        message = f"请根据审稿意见修改以下文章。\n\n审稿意见：\n{feedback}\n\n原文：\n{draft}"
        return self.run(message)
