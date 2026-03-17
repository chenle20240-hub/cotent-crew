#!/usr/bin/env python3
"""
Content Crew - 多 Agent 内容创作团队
用法: python main.py "你的文章主题" [--style 风格] [--requirements 额外要求]
"""

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from openai import OpenAI
from dotenv import load_dotenv

from agents import PlannerAgent, WriterAgent, ReviewerAgent, OptimizerAgent

load_dotenv()

# ANSI colors for terminal output
CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
BOLD = "\033[1m"
RESET = "\033[0m"

MAX_REVISIONS = 2


def log(agent_name: str, message: str, color: str = CYAN):
    print(f"\n{color}{BOLD}[{agent_name}]{RESET} {message}")


def divider():
    print(f"\n{CYAN}{'─' * 60}{RESET}")


class Orchestrator:
    """Coordinates the content creation pipeline."""

    def __init__(self, model: str = "qwen-plus"):
        client = OpenAI(
            api_key=os.environ["AI_API_KEY"],
            base_url=os.environ["AI_API_BASE"],
        )
        self.planner = PlannerAgent(client, model)
        self.writer = WriterAgent(client, model)
        self.reviewer = ReviewerAgent(client, model)
        self.optimizer = OptimizerAgent(client, model)

    def run(self, topic: str, style: str = "专业且易读", requirements: str = "") -> str:
        divider()
        log("Orchestrator", f"启动内容创作流水线 | 主题: {topic}")

        # Step 1: Planning
        divider()
        log("策划 Agent", "正在分析主题、确定角度、生成大纲...", CYAN)
        outline = self.planner.plan(topic, requirements)
        log("策划 Agent", "大纲生成完成 ✓", GREEN)
        print(f"\n{outline[:200]}...")

        # Step 2: Writing
        divider()
        log("写作 Agent", "正在根据大纲撰写文章...", CYAN)
        draft = self.writer.write(outline, style)
        log("写作 Agent", f"初稿完成 ✓ ({len(draft)} 字)", GREEN)

        # Step 3: Review loop
        for revision in range(MAX_REVISIONS + 1):
            divider()
            log("审稿 Agent", f"正在审查文章... (第 {revision + 1} 轮)", YELLOW)
            review = self.reviewer.review(draft, outline)

            verdict = review.get("verdict", "pass")
            score = review.get("score", 0)
            feedback = review.get("feedback", "")
            strengths = review.get("strengths", [])
            issues = review.get("issues", [])

            log("审稿 Agent", f"评分: {score}/10 | 结论: {verdict}", GREEN if verdict == "pass" else RED)

            if strengths:
                print(f"  优点: {', '.join(strengths[:3])}")
            if issues:
                print(f"  问题: {', '.join(issues[:3])}")

            if verdict == "pass" or revision == MAX_REVISIONS:
                if verdict != "pass":
                    log("Orchestrator", "已达最大修改轮数，继续进入优化阶段", YELLOW)
                break

            # Revise
            log("写作 Agent", f"正在根据反馈修改文章... (第 {revision + 1} 次修改)", CYAN)
            draft = self.writer.revise(draft, feedback)
            log("写作 Agent", f"修改完成 ✓ ({len(draft)} 字)", GREEN)

        # Step 4: Optimization
        divider()
        log("优化 Agent", "正在进行最终润色...", CYAN)
        final = self.optimizer.optimize(draft)
        log("优化 Agent", f"优化完成 ✓ ({len(final)} 字)", GREEN)

        divider()
        log("Orchestrator", "内容创作流水线完成!", GREEN)

        return final


def save_output(content: str, topic: str) -> Path:
    output_dir = Path(__file__).parent / "output"
    output_dir.mkdir(exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_topic = "".join(c if c.isalnum() or c in "._- " else "_" for c in topic)[:30]
    filename = f"{timestamp}_{safe_topic}.md"
    filepath = output_dir / filename

    filepath.write_text(content, encoding="utf-8")
    return filepath


def main():
    parser = argparse.ArgumentParser(description="Content Crew - 多 Agent 内容创作团队")
    parser.add_argument("topic", help="文章主题")
    parser.add_argument("--style", default="专业且易读", help="写作风格 (默认: 专业且易读)")
    parser.add_argument("--requirements", default="", help="额外要求")
    parser.add_argument("--model", default=None, help="模型名称 (默认读取 .env 中的 AI_MODEL)")
    args = parser.parse_args()

    api_key = os.environ.get("AI_API_KEY")
    api_base = os.environ.get("AI_API_BASE")
    if not api_key or not api_base:
        print(f"{RED}错误: 请在 .env 中设置 AI_API_KEY 和 AI_API_BASE{RESET}")
        sys.exit(1)

    model = args.model or os.environ.get("AI_MODEL", "qwen-plus")
    orchestrator = Orchestrator(model=model)
    result = orchestrator.run(args.topic, args.style, args.requirements)

    filepath = save_output(result, args.topic)

    divider()
    print(f"\n{GREEN}{BOLD}文章已保存到: {filepath}{RESET}\n")

    # Also print the final article
    print(f"\n{'═' * 60}")
    print(result)
    print(f"{'═' * 60}\n")


if __name__ == "__main__":
    main()
