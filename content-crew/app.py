#!/usr/bin/env python3
"""Content Crew - Web UI with step-by-step control"""

import json
import os
import queue
import threading
import uuid
from datetime import datetime
from pathlib import Path

from flask import Flask, render_template, request, Response, jsonify, stream_with_context
from openai import OpenAI
from dotenv import load_dotenv

from agents import PlannerAgent, WriterAgent, ReviewerAgent, OptimizerAgent

load_dotenv()

app = Flask(__name__)

# Task store: task_id -> task dict
task_store: dict[str, dict] = {}


def get_client(model=None):
    client = OpenAI(
        api_key=os.environ["AI_API_KEY"],
        base_url=os.environ["AI_API_BASE"],
    )
    m = model or os.environ.get("AI_MODEL", "qwen-plus")
    return client, m


def sse_response(task_id: str):
    """Create an SSE response that streams events from the task queue."""
    def generate():
        q = task_store[task_id]["queue"]
        while True:
            try:
                data = q.get(timeout=300)
                if data == "STEP_DONE":
                    yield f"data: {json.dumps({'type': 'step_done'})}\n\n"
                    break
                yield f"data: {data}\n\n"
            except queue.Empty:
                yield f"data: {json.dumps({'type': 'timeout'})}\n\n"
                break

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


def emit(task_id: str, event_type: str, agent: str, message: str, content: str = ""):
    q = task_store[task_id]["queue"]
    q.put(json.dumps({
        "type": event_type,
        "agent": agent,
        "message": message,
        "content": content,
    }, ensure_ascii=False))


# ──────────── Step runners (each runs in a thread) ────────────

def run_plan(task_id: str):
    task = task_store[task_id]
    try:
        emit(task_id, "log", "planner", "正在分析主题、确定角度、生成大纲...")
        client, model = get_client(task.get("model"))
        planner = PlannerAgent(client, model)
        outline = planner.plan(task["topic"], task.get("requirements", ""))
        task["outline"] = outline
        task["state"] = "plan_done"
        emit(task_id, "result", "planner", "大纲生成完成", outline)
    except Exception as e:
        emit(task_id, "error", "planner", str(e))
    task["queue"].put("STEP_DONE")


def run_write(task_id: str):
    task = task_store[task_id]
    try:
        emit(task_id, "log", "writer", "正在根据大纲撰写文章...")
        client, model = get_client(task.get("model"))
        writer = WriterAgent(client, model)
        draft = writer.write(task["outline"], task.get("style", "专业且易读"))
        task["draft"] = draft
        task["state"] = "draft_done"
        emit(task_id, "result", "writer", f"初稿完成 ({len(draft)} 字)", draft)
    except Exception as e:
        emit(task_id, "error", "writer", str(e))
    task["queue"].put("STEP_DONE")


def run_review(task_id: str):
    task = task_store[task_id]
    try:
        emit(task_id, "log", "reviewer", "正在审查文章...")
        client, model = get_client(task.get("model"))
        reviewer = ReviewerAgent(client, model)
        review = reviewer.review(task["draft"], task["outline"])
        task["review"] = review
        task["state"] = "review_done"
        emit(task_id, "result", "reviewer",
             f"评分: {review.get('score', '?')}/10 | 结论: {review.get('verdict', '?')}",
             json.dumps(review, ensure_ascii=False, indent=2))
    except Exception as e:
        emit(task_id, "error", "reviewer", str(e))
    task["queue"].put("STEP_DONE")


def run_revise(task_id: str):
    task = task_store[task_id]
    try:
        feedback = task["review"].get("feedback", "")
        emit(task_id, "log", "writer", "正在根据审稿意见修改文章...")
        client, model = get_client(task.get("model"))
        writer = WriterAgent(client, model)
        draft = writer.revise(task["draft"], feedback)
        task["draft"] = draft
        task["state"] = "draft_done"
        emit(task_id, "result", "writer", f"修改完成 ({len(draft)} 字)", draft)
    except Exception as e:
        emit(task_id, "error", "writer", str(e))
    task["queue"].put("STEP_DONE")


def run_optimize(task_id: str):
    task = task_store[task_id]
    try:
        emit(task_id, "log", "optimizer", "正在进行最终润色...")
        client, model = get_client(task.get("model"))
        optimizer = OptimizerAgent(client, model)
        final = optimizer.optimize(task["draft"])
        task["final"] = final
        task["state"] = "complete"

        # Save to file
        output_dir = Path(__file__).parent / "output"
        output_dir.mkdir(exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_topic = "".join(c if c.isalnum() or c in "._- " else "_" for c in task["topic"])[:30]
        filepath = output_dir / f"{timestamp}_{safe_topic}.md"
        filepath.write_text(final, encoding="utf-8")
        task["saved_file"] = filepath.name

        emit(task_id, "result", "optimizer", f"优化完成 ({len(final)} 字) | 已保存: {filepath.name}", final)
    except Exception as e:
        emit(task_id, "error", "optimizer", str(e))
    task["queue"].put("STEP_DONE")


def start_step(task_id: str, runner):
    """Reset queue and start a step in a background thread."""
    task_store[task_id]["queue"] = queue.Queue()
    thread = threading.Thread(target=runner, args=(task_id,), daemon=True)
    thread.start()


# ──────────── API Routes ────────────

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/start", methods=["POST"])
def api_start():
    data = request.json
    topic = data.get("topic", "").strip()
    if not topic:
        return jsonify({"error": "请输入文章主题"}), 400

    task_id = str(uuid.uuid4())[:8]
    task_store[task_id] = {
        "id": task_id,
        "state": "planning",
        "topic": topic,
        "style": data.get("style", "专业且易读"),
        "requirements": data.get("requirements", ""),
        "model": data.get("model"),
        "outline": "",
        "draft": "",
        "review": {},
        "final": "",
        "queue": queue.Queue(),
    }

    start_step(task_id, run_plan)
    return jsonify({"task_id": task_id})



@app.route("/api/task/<task_id>/action", methods=["POST"])
def api_action(task_id):
    if task_id not in task_store:
        return jsonify({"error": "任务不存在"}), 404

    task = task_store[task_id]
    action = request.json.get("action")
    state = task["state"]

    if action == "replan":
        task["state"] = "planning"
        start_step(task_id, run_plan)
    elif action == "write" and state == "plan_done":
        task["state"] = "writing"
        start_step(task_id, run_write)
    elif action == "rewrite" and state in ("draft_done", "review_done"):
        task["state"] = "writing"
        start_step(task_id, run_write)
    elif action == "review" and state in ("draft_done",):
        task["state"] = "reviewing"
        start_step(task_id, run_review)
    elif action == "revise" and state == "review_done":
        task["state"] = "revising"
        start_step(task_id, run_revise)
    elif action == "optimize" and state in ("draft_done", "review_done"):
        task["state"] = "optimizing"
        start_step(task_id, run_optimize)
    elif action == "rereview" and state == "review_done":
        task["state"] = "reviewing"
        start_step(task_id, run_review)
    else:
        return jsonify({"error": f"无效操作: {action} (当前状态: {state})"}), 400

    return jsonify({"ok": True, "state": task["state"]})


@app.route("/api/task/<task_id>/stream")
def api_stream(task_id):
    if task_id not in task_store:
        return jsonify({"error": "任务不存在"}), 404
    return sse_response(task_id)


@app.route("/api/task/<task_id>")
def api_task(task_id):
    if task_id not in task_store:
        return jsonify({"error": "任务不存在"}), 404
    task = task_store[task_id]
    return jsonify({
        "id": task["id"],
        "state": task["state"],
        "topic": task["topic"],
        "outline": task["outline"],
        "draft": task["draft"],
        "review": task["review"],
        "final": task["final"],
    })


@app.route("/api/history")
def api_history():
    output_dir = Path(__file__).parent / "output"
    if not output_dir.exists():
        return jsonify([])
    files = sorted(output_dir.glob("*.md"), reverse=True)[:20]
    return jsonify([{"name": f.stem, "filename": f.name} for f in files])


@app.route("/api/article/<filename>")
def api_article(filename):
    filepath = Path(__file__).parent / "output" / filename
    if not filepath.exists() or filepath.suffix != ".md":
        return jsonify({"error": "文件不存在"}), 404
    return jsonify({"content": filepath.read_text(encoding="utf-8")})


if __name__ == "__main__":
    app.run(debug=False, port=5050, threaded=True)
