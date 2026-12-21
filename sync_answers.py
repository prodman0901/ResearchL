"""Pick up anything you answered (a standing answer typed in the sheet, or sent on Telegram) and push it through every tab that was waiting on it:
  1. pending_questions: open questions that a standing answer now covers are marked 'answered';
  2. then the workflows that use answers run again: reply engine (replies that waited for your answer), apply batch (forms that stopped on a question),
     Google Forms filler, and the tabs manual_queue / final_product_roles / posts_today are rebuilt so they show current status.
Telegram answers are already ingested every 10 minutes by telegram_poll; this makes the whole chain run now."""
import os, subprocess
import tracker, tg_questions as tq

sp = tracker.open_sheet().spreadsheet
answers = tq.load_answers(sp)
pq = tq._tab(sp, "pending_questions", tq.PQ_H)
rows = pq.get_all_values()
closed = []
for i, r in enumerate(rows[1:], start=2):
    r = r + [""] * 6
    if r[4].strip().lower() == "open" and any(a and a in r[1] for a, _ in answers):
        closed.append(i)
if closed:
    pq.batch_update([{"range": f"E{i}", "values": [["answered"]]} for i in closed], value_input_option="RAW")
print(f"SYNC {len(answers)} standing answers; {len(closed)} open questions now covered and marked answered; {sum(1 for r in rows[1:] if (r + [''] * 6)[4].strip().lower() == 'open') - len(closed)} still open")
repo = os.environ["GH_REPO"]
for wf, inputs in (("replies.yml", ["-f", "inputs[force_draft]=false"]), ("apply-batch.yml", []), ("fill-forms.yml", []), ("manual-queue.yml", []), ("final-roles.yml", [])):
    r = subprocess.run(["gh", "api", "-X", "POST", f"repos/{repo}/actions/workflows/{wf}/dispatches", "-f", "ref=main", *inputs], capture_output=True, text=True)
    print(f"SYNC dispatched {wf}: {'ok' if r.returncode == 0 else r.stderr.strip()[:80]}")
